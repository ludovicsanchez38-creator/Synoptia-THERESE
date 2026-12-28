"""Deux confirmations successives, avec Synthetic et Anthropic simulés."""

import json

import httpx
import pytest
from app.routers import chat
from app.services import carte_executable
from app.services.llm import LLMService
from app.services.providers.anthropic import AnthropicProvider
from app.services.providers.base import LLMConfig, LLMProvider
from app.services.providers.synthetic import SyntheticProvider

from tests.test_anthropic_blocs_de_reflexion import _flux, _outil
from tests.test_chat_tool_confirmation import _parse_chunks

CONTACT = {"first_name": "Jeanne", "last_name": "Martin", "company": "Atelier Martin"}
TACHE = {"title": "Rappeler Jeanne Martin", "due_date": "2026-12-07T09:00:00",
         "lier_au_contact_en_attente": True}


def flux_outils(fournisseur, appels):
    if fournisseur == LLMProvider.ANTHROPIC:
        return "\n".join(_flux(*[_outil(i, f"{nom}_{i}", nom, args)
                                for i, (nom, args) in enumerate(appels)])) + "\n"
    blocs = [{"choices": [{"delta": {"tool_calls": [
        {"index": i, "id": f"{nom}_{i}", "type": "function",
         "function": {"name": nom, "arguments": json.dumps(args)}}
        for i, (nom, args) in enumerate(appels)
    ]}}]}, {"choices": [{"delta": {}, "finish_reason": "tool_calls"}]}]
    return "".join(f"data: {json.dumps(bloc)}\n\n" for bloc in blocs)


@pytest.mark.asyncio
@pytest.mark.parametrize("fournisseur,adaptateur,modele", [
    (LLMProvider.SYNTHETIC, SyntheticProvider, "syn:large:text"),
    (LLMProvider.ANTHROPIC, AnthropicProvider, "claude-sonnet-5-5"),
])
@pytest.mark.parametrize("decision", ["accepter", "annuler", "contact_invalide"])
@pytest.mark.parametrize("meme_tour", [False, True])
async def test_contact_puis_tache(client, monkeypatch, fournisseur, adaptateur, modele, decision, meme_tour):
    appels = []
    contact_demande = CONTACT | ({"email": "invalide"} if decision == "contact_invalide" else {})
    if decision == "contact_invalide":
        # 0.94 : cette adresse revient au modèle avant la carte (test_094_carte_executable). Ici, c'est
        # l'enregistrement qui refuse : la tâche ne doit pas suivre.
        monkeypatch.setattr(carte_executable, "motif", lambda nom, arguments: None)

    def simuler(requete):
        corps = json.loads(requete.content)
        appels.append(corps)
        assert corps["model"] == modele
        if len(appels) == 1:
            noms = {o.get("function", o)["name"] for o in corps["tools"]}
            assert {"create_contact", "create_task"} <= noms
            demandes = [("create_contact", contact_demande)]
            if meme_tour:
                demandes.insert(0, ("create_task", TACHE))
        else:
            assert len(appels) == 2
            assert "en attente de validation" in json.dumps(corps["messages"], ensure_ascii=False)
            # Un rappel parasite ne doit pas produire une seconde carte de contact.
            demandes = [("create_contact", contact_demande), ("create_task", TACHE)]
        return httpx.Response(200, text=flux_outils(fournisseur, demandes),
                              headers={"Content-Type": "text/event-stream"})

    assert (await client.post("/api/consents", json={
        "purpose": "llm", "provider": fournisseur.value, "granted": True,
        "text_version": "3", "data_categories": ["messages", "contexte utile"],
    })).status_code == 200
    assert (await client.post("/api/config/preferences", json={
        "key": "auto_extract_entities", "value": False, "category": "memory",
    })).status_code == 200
    async with httpx.AsyncClient(transport=httpx.MockTransport(simuler)) as transport:
        config = LLMConfig(fournisseur, modele, api_key="identifiant-fictif-de-recette")
        service = LLMService(config)
        service._provider = adaptateur(config, client=transport)
        monkeypatch.setattr(chat, "get_llm_service", lambda: service)

        reponse = await client.post("/api/chat/send", json={
            "message": "Ajoute un contact : Jeanne Martin, société Atelier Martin à Digne, puis crée une tâche pour la rappeler lundi.",
            "include_memory": False, "stream": True,
        })
        evenements = _parse_chunks(reponse.text.splitlines())
        proposition, = [e for e in evenements if e["type"] == "confirmation_required"]
        carte = proposition["confirmation"]
        fil = proposition["conversation_id"]
        assert carte["tool_name"] == "create_contact"
        assert (await client.get("/api/memory/contacts")).json() == []
        assert (await client.get("/api/tasks/")).json() == []
        confirmation = {
            "confirmation_id": carte["confirmation_id"], "approved": decision != "annuler", "conversation_id": fil,
        }
        resultat = await client.post("/api/chat/confirm-tool", json=confirmation)
        assert resultat.status_code == 200, resultat.text

        texte = "".join(e["content"] for e in evenements if e["type"] == "text")
        assert "attend ta confirmation" in texte, (texte, resultat.json())
        assert "Je n'ai pas réussi" not in texte
        assert len(appels) == 2
        assert (await client.get("/api/tasks/")).json() == []
        assert (await client.post("/api/chat/confirm-tool", json=confirmation)).status_code == 404
        if decision != "accepter":
            if decision == "annuler":
                assert resultat.json()["status"] == "cancelled"
            else:
                assert "adresse e-mail" in resultat.json()["result"]
            assert "confirmation" not in resultat.json()
            assert (await client.get("/api/memory/contacts")).json() == []
            return

        contact, = (await client.get("/api/memory/contacts")).json()
        assert contact["first_name"] == "Jeanne"
        suite = resultat.json()["confirmation"]
        assert suite["tool_name"] == "create_task"
        assert suite["arguments"]["contact_name"] == "Jeanne Martin"
        assert suite["arguments"]["due_date"] == TACHE["due_date"]
        assert "lier_au_contact_en_attente" not in suite["arguments"]
        assert suite["confirmation_id"] != carte["confirmation_id"]
        accord_tache = {"confirmation_id": suite["confirmation_id"], "approved": True, "conversation_id": fil}
        assert (await client.post("/api/chat/confirm-tool", json=accord_tache)).status_code == 200
        tache, = (await client.get("/api/tasks/")).json()
        assert tache["title"] == TACHE["title"]
        assert tache["contact_id"] == contact["id"]
        assert (await client.post("/api/chat/confirm-tool", json=accord_tache)).status_code == 404
