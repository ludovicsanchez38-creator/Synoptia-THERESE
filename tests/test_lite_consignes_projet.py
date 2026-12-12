"""Geste 26 de Lite : la création n'enregistre pas les consignes du projet ouvert."""

import json
from unittest.mock import AsyncMock

import pytest
from app.services import llm
from app.services.providers.base import LLMConfig, LLMProvider, StreamEvent, ToolCall

DEMANDE = (
    "Propose des consignes pour ce projet : son objectif, les sources autorisées, le résultat attendu "
    "et la façon de le vérifier. Demande avant de modifier une source ou de partager quoi que ce soit. "
    "Présente-les-moi avant de les enregistrer."
)
ACCORD = (
    "Souhaites-tu les enregistrer ? Oui, enregistre-les dans la mémoire du projet\n"
    "Quel projet ? Rattacher à « Mon premier projet »"
)


@pytest.mark.parametrize("choix", [
    "Oui, enregistre-les dans la mémoire du projet.",
    "Oui, enregistre ces consignes dans le projet existant « Mon premier projet ». Ne crée pas de nouveau projet.",
    "Enregistre les consignes dans ce projet.",
    "Souhaites-tu les enregistrer ? : Oui, enregistre-les dans la mémoire du projet\n"
    "Quel projet ? : Rattacher à « Mon premier projet »",
])
@pytest.mark.asyncio
async def test_la_demande_explicite_de_sauvegarde_explique_la_limite_sans_relire_les_fichiers(
    client, monkeypatch, choix,
):
    projet = await client.post("/api/memory/projects", json={"name": "Mon premier projet"})
    identifiant = projet.json()["id"]
    nouveau_fil = await client.post("/api/chat/conversations", json={"title": "Premier projet"})
    fil = nouveau_fil.json()["id"]
    liaison = await client.patch(f"/api/chat/conversations/{fil}/project", json={"project_id": identifiant})
    assert liaison.status_code == 200

    service = llm.LLMService(LLMConfig(LLMProvider.OLLAMA, "gemma4:4b", base_url="http://127.0.0.1:9"))
    monkeypatch.setattr(llm, "_llm_service", service)
    monkeypatch.setattr(service, "actualiser_fenetre_locale", AsyncMock())
    envois = []

    async def flux(contexte, outils):
        texte = contexte.messages[-1].content
        envois.append(texte)
        reponse = ("Objectif : préparer le stand d’après les notes jointes." if texte == DEMANDE
                   else "Je lis les sources. Je n’ai trouvé aucun fichier pour cette recherche.")
        yield StreamEvent(type="text", content=reponse)
        yield StreamEvent(type="done", stop_reason="end_turn")

    monkeypatch.setattr(service, "stream_response_with_tools", flux)
    for message in (DEMANDE, choix):
        reponse = await client.post("/api/chat/send", json={
            "conversation_id": fil, "message": message, "stream": True, "include_memory": False,
        })
        assert reponse.status_code == 200
    evenements = [json.loads(ligne[6:]) for ligne in reponse.text.splitlines() if ligne.startswith("data: ")]
    texte = " ".join(e["content"] for e in evenements if e["type"] == "text")
    assert "Les consignes restent dans cette conversation." in texte
    assert "fichier" not in texte
    assert envois == [DEMANDE]
    assert not [e for e in evenements if e["type"] == "confirmation_required"]
    assert not [e for e in evenements if e["type"] == "memory_receipt"]
    fiche = await client.get(f"/api/memory/projects/{identifiant}")
    assert fiche.json()["description"] == projet.json()["description"]


@pytest.mark.parametrize("choix", [ACCORD, "Rattache les consignes à la fiche de ce projet."])
@pytest.mark.asyncio
async def test_consignes_du_projet_existant_sans_carte_de_creation(client, monkeypatch, choix):
    projet = await client.post("/api/memory/projects", json={"name": "Mon premier projet"})
    assert projet.status_code == 200
    identifiant = projet.json()["id"]
    nouveau_fil = await client.post("/api/chat/conversations", json={"title": "Premier projet"})
    assert nouveau_fil.status_code == 200
    fil = nouveau_fil.json()["id"]
    liaison = await client.patch(f"/api/chat/conversations/{fil}/project", json={"project_id": identifiant})
    assert liaison.status_code == 200

    service = llm.LLMService(LLMConfig(LLMProvider.OLLAMA, "gemma4:4b", base_url="http://127.0.0.1:9"))
    monkeypatch.setattr(llm, "_llm_service", service)
    monkeypatch.setattr(service, "actualiser_fenetre_locale", AsyncMock())

    async def flux(contexte, outils):
        if contexte.messages[-1].content == DEMANDE:
            yield StreamEvent(type="text", content="Objectif : préparer le stand d’après les notes jointes.")
            yield StreamEvent(type="done", stop_reason="end_turn")
        else:
            yield StreamEvent(type="tool_call", tool_call=ToolCall(
                id="consignes", name="create_project", arguments={
                    "name": "Mon premier projet", "description": "Objectif : préparer le stand d’après les notes.",
                },
            ))
            yield StreamEvent(type="done", stop_reason="tool_calls")

    async def suite(*args, **kwargs):
        yield StreamEvent(type="done", stop_reason="end_turn")

    monkeypatch.setattr(service, "stream_response_with_tools", flux)
    monkeypatch.setattr(service, "continue_with_tool_results", suite)

    for message in (DEMANDE, choix):
        reponse = await client.post("/api/chat/send", json={
            "conversation_id": fil, "message": message, "stream": True, "include_memory": False,
        })
        assert reponse.status_code == 200
    evenements = [json.loads(ligne[6:]) for ligne in reponse.text.splitlines() if ligne.startswith("data: ")]
    assert [e["tool_name"] for e in evenements if e["type"] == "confirmation_required"] == []
    texte = " ".join(e["content"] for e in evenements if e["type"] == "text")
    assert "Les consignes restent dans cette conversation." in texte
    fiche = await client.get(f"/api/memory/projects/{identifiant}")
    assert fiche.status_code == 200
    assert fiche.json()["description"] == projet.json()["description"]


@pytest.mark.parametrize("texte", [
    "Enregistre ces consignes dans le projet de contrat.",
    "Enregistre-les dans ce projet.",
    "Enregistre ces consignes dans ce projet sous notes/consignes.md.",
    "Oui, enregistre ces consignes dans le projet existant « Mon premier projet ». Puis fais un PDF.",
    "Retiens cette règle pour mes briefings : mets les décisions en tête.",
])
def test_la_limite_des_consignes_ne_remplace_pas_une_autre_demande(texte):
    from app.services.premiers_gestes import demande_de_sauvegarde_des_consignes

    assert not demande_de_sauvegarde_des_consignes(texte)
