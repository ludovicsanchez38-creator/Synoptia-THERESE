"""Contrôle du filtre dans le fichier effectivement écrit après confirmation."""
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from app.services import llm
from app.services.providers.base import LLMConfig, LLMProvider, StreamEvent, ToolCall
from app.services.skills import registry
from app.services.skills.xlsx_generator import XlsxSkill
from openpyxl import load_workbook

from tests import test_chat_dossier_projet as dossier_projet
from tests.test_t4_7_rfc import evenements

conversation = dossier_projet.conversation
racine = dossier_projet.racine

DEMANDE = (
    "Je veux préparer ma réunion avec un petit outil de suivi. À partir des trois notes du dossier, "
    "crée un classeur Excel : une ligne par point, avec les colonnes Point, Statut "
    "(décision confirmée, proposition ou information manquante), Qui et Source. "
    "Mets des filtres sur les colonnes pour que je puisse trier par statut."
)
REPRISE = "Crée maintenant ce classeur Excel avec ce tableau, avec les filtres sur les colonnes."
REPRISE_SANS_FILTRES = "Crée maintenant ce classeur Excel avec ce tableau, sans les filtres sur les colonnes."
CORRECTION = (
    "Pour l’électricité, personne n’est désigné pour demander à la mairie. Dans le classeur, "
    "précise « à désigner » dans Qui, garde le nombre de couronnes parmi les informations manquantes "
    "et refais le classeur avec filtres."
)
TABLEAU = (
    "| Point | Statut | Qui | Source |\n"
    "|---|---|---|---|\n"
    "| Tonnelle | décision confirmée | Inès | réunion.txt |\n"
    "| Électricité | information manquante | | régie.txt |"
)


@pytest.mark.asyncio
@pytest.mark.parametrize("relance_demandee", [REPRISE, CORRECTION], ids=["relance", "correction"])
async def test_filtres_sur_le_classeur_confirme(client, conversation, monkeypatch, tmp_path, relance_demandee):
    monkeypatch.setattr(registry, "settings", SimpleNamespace(data_dir=tmp_path / "sorties"))
    registre = registry.SkillsRegistry()
    registre.register(XlsxSkill(registre.output_dir))
    monkeypatch.setattr(registry, "_registry", registre)

    service = llm.LLMService(LLMConfig(LLMProvider.OLLAMA, "gemma4:4b", base_url="http://127.0.0.1:9"))
    monkeypatch.setattr(llm, "_llm_service", service)
    monkeypatch.setattr(service, "actualiser_fenetre_locale", AsyncMock())

    async def flux(contexte, outils):
        assert contexte.messages[-1].content in (DEMANDE, relance_demandee, REPRISE_SANS_FILTRES)
        assert any(outil["function"]["name"] == "generate_document" for outil in outils)
        tableau = TABLEAU
        if contexte.messages[-1].content == CORRECTION:
            tableau = tableau.replace("| | régie.txt", "| à désigner | régie.txt")
        yield StreamEvent(type="tool_call", tool_call=ToolCall(
            id="classeur", name="generate_document",
            arguments={"format": "xlsx", "title": "Marché fictif", "content": tableau},
        ))
        yield StreamEvent(type="done", stop_reason="tool_calls")

    async def suite(*args, **kwargs):
        yield StreamEvent(type="text", content="Tu peux confirmer la création du classeur.")
        yield StreamEvent(type="done", stop_reason="end_turn")

    monkeypatch.setattr(service, "stream_response_with_tools", flux)
    monkeypatch.setattr(service, "continue_with_tool_results", suite)

    async def produire(message, **apercu):
        avant = set(registre.output_dir.glob("*.xlsx"))
        resultat = await client.post("/api/chat/send", json={
            "conversation_id": conversation, "message": message, "stream": True,
            "include_memory": False, **apercu,
        })
        assert resultat.status_code == 200
        [carte] = [e["confirmation"] for e in evenements(resultat) if e["type"] == "confirmation_required"]
        assert set(registre.output_dir.glob("*.xlsx")) == avant
        reponse = await client.post("/api/chat/confirm-tool", json={
            "confirmation_id": carte["confirmation_id"], "conversation_id": conversation, "approved": True,
        })
        assert reponse.status_code == 200
        assert reponse.json()["status"] == "executed"
        [document] = reponse.json()["skill_files"]
        fichier = registre.output_dir / document["file_name"]
        classeur = load_workbook(fichier)
        try:
            feuille = classeur.active
            assert [cellule.value for cellule in feuille[3][:4]] == ["Point", "Statut", "Qui", "Source"]
            recu = reponse.json()["result"]
            if message == REPRISE_SANS_FILTRES:
                assert "A3:D5" not in recu
            else:
                assert "A3:D5" in recu and "ligne 3" in recu
                historique = await client.get(f"/api/chat/conversations/{conversation}/messages")
                assert any(m["role"] == "assistant" and "A3:D5" in m["content"] for m in historique.json())
            assert feuille["D5"].value == "régie.txt"
            if message == CORRECTION:
                assert feuille["C5"].value == "à désigner"
            return feuille.auto_filter.ref
        finally:
            classeur.close()

    apercu = await dossier_projet.demander_apercu(client, conversation)
    premier = await produire(DEMANDE, dossier_apercu_id=apercu["id"], dossier_confirme=True)
    if relance_demandee == CORRECTION:
        apercu = await dossier_projet.demander_apercu(client, conversation)
        relance = await produire(CORRECTION, dossier_apercu_id=apercu["id"], dossier_confirme=True)
    else:
        relance = await produire(REPRISE)
    print("Première demande après analyse et relance « avec les filtres » :", json.dumps([premier, relance]))
    assert premier == "A3:D5"
    assert relance == "A3:D5"
    sans_filtres = await produire(REPRISE_SANS_FILTRES)
    assert sans_filtres is None


@pytest.mark.asyncio
@pytest.mark.parametrize(("demande", "tableau", "attendu"), [
    (DEMANDE, TABLEAU, True),
    (CORRECTION, TABLEAU, True),
    ("Refais le classeur avec les filtres.", TABLEAU, True),
    ("Refais le classeur sans filtres.", TABLEAU, False),
    ("Crée un classeur de commandes avec filtres à café et tasses.", TABLEAU, False),
    (REPRISE_SANS_FILTRES, TABLEAU, False),
    (DEMANDE, "| Point | Statut | Qui | Source |\n|---|---|---|---|", False),
])
async def test_annonce_des_filtres_selon_le_classeur_prepare(
    client, conversation, monkeypatch, tmp_path, demande, tableau, attendu,
):
    monkeypatch.setattr(registry, "settings", SimpleNamespace(data_dir=tmp_path / "sorties"))
    registre = registry.SkillsRegistry()
    registre.register(XlsxSkill(registre.output_dir))
    monkeypatch.setattr(registry, "_registry", registre)
    service = llm.LLMService(LLMConfig(LLMProvider.OLLAMA, "gemma4:4b", base_url="http://127.0.0.1:9"))
    monkeypatch.setattr(service, "actualiser_fenetre_locale", AsyncMock())
    monkeypatch.setattr(llm, "_llm_service", service)
    retours = []

    async def flux(contexte, outils):
        yield StreamEvent(type="tool_call", tool_call=ToolCall(
            id="suivi", name="generate_document", arguments={
                "format": "xlsx", "title": "Marché fictif", "content": tableau, "_filtres_colonnes": True,
            },
        ))
        yield StreamEvent(type="done", stop_reason="tool_calls")

    async def suite(contexte, texte, appels, resultats, *args, **kwargs):
        retours.append(resultats[0].result)
        yield StreamEvent(type="text", content="Tu peux confirmer la création du classeur.")
        yield StreamEvent(type="done", stop_reason="end_turn")

    monkeypatch.setattr(service, "stream_response_with_tools", flux)
    monkeypatch.setattr(service, "continue_with_tool_results", suite)
    apercu = await dossier_projet.demander_apercu(client, conversation)
    reponse = await client.post("/api/chat/send", json={
        "conversation_id": conversation, "message": demande, "stream": True, "include_memory": False,
        "dossier_apercu_id": apercu["id"], "dossier_confirme": True,
    })
    [carte] = [e["confirmation"] for e in evenements(reponse) if e["type"] == "confirmation_required"]
    assert carte["tool_name"] == "generate_document"
    assert not list(registre.output_dir.glob("*.xlsx"))
    [retour] = retours
    assert "en attente de validation" in retour
    assert ("les filtres seront actifs" in retour) is attendu
    if attendu:
        assert "A3:D5" in retour and "ligne 3" in retour
    else:
        assert "A3:D5" not in retour



@pytest.mark.asyncio
@pytest.mark.parametrize(("fin", "appel", "accord", "cible"), [
    (" Place le résultat dans sortie.", True, True, True),
    (" Enregistre-le dans le dossier « sortie ».", False, True, True),
    (" Place le résultat dans sortie.", True, False, True),
    ("", True, True, False),
    (" Ajoute une colonne de sortie.", True, True, False),
    (" Compte les notes dans sortie.", True, True, False),
    (" Place le résultat dans sortie.csv.", True, True, False),
], ids=["eric", "tableau-de-repli", "refus", "sans-cible", "colonne", "sources", "nom-de-fichier"])
async def test_emplacement_reel_du_classeur(
    client, conversation, racine, monkeypatch, tmp_path, fin, appel, accord, cible,
):
    from app.models.database import get_sync_session
    from app.models.entities import Message
    from app.routers import chat

    sortie = racine / "sortie"
    sortie.mkdir()
    monkeypatch.setattr(registry, "settings", SimpleNamespace(data_dir=tmp_path / "donnees"))
    registre = registry.SkillsRegistry()
    registre.register(XlsxSkill(registre.output_dir))
    monkeypatch.setattr(registry, "_registry", registre)
    moteur = llm.LLMService(LLMConfig(LLMProvider.OLLAMA, "gemma4:4b", base_url="http://127.0.0.1:9"))
    monkeypatch.setattr(moteur, "actualiser_fenetre_locale", AsyncMock())
    monkeypatch.setattr(llm, "_llm_service", moteur)

    async def flux(contexte, outils):
        if appel:
            yield StreamEvent(type="tool_call", tool_call=ToolCall(
                id="suivi", name="generate_document", arguments={
                    "format": "xlsx", "title": "Marché fictif", "content": TABLEAU,
                    "_sortie_demandee": not cible,
                },
            ))
            yield StreamEvent(type="done", stop_reason="tool_calls")
        else:
            yield StreamEvent(type="text", content=TABLEAU)
            yield StreamEvent(type="done", stop_reason="end_turn")

    async def suite(*args, **kwargs):
        yield StreamEvent(type="text", content="Tu peux confirmer la création du classeur.")
        yield StreamEvent(type="done", stop_reason="end_turn")

    monkeypatch.setattr(moteur, "stream_response_with_tools", flux)
    monkeypatch.setattr(moteur, "continue_with_tool_results", suite)
    # Demande originale après analyse, puis repli sur tableau avec une demande directe.
    options = {}
    if appel:
        apercu = await dossier_projet.demander_apercu(client, conversation)
        options = {"dossier_apercu_id": apercu["id"], "dossier_confirme": True}
    demande = DEMANDE if appel else "Crée un classeur Excel avec ce tableau."
    envoi = await client.post("/api/chat/send", json={
        "message": demande + fin, "conversation_id": conversation, "include_memory": False, "stream": True,
        **options,
    })
    [carte] = [e["confirmation"] for e in evenements(envoi) if e["type"] == "confirmation_required"]
    assert carte["tool_name"] == "generate_document"
    assert not list(registre.output_dir.glob("*.xlsx")) and not list(sortie.iterdir())
    retour = await client.post("/api/chat/confirm-tool", json={
        "conversation_id": conversation, "confirmation_id": carte["confirmation_id"], "approved": accord,
    })
    assert retour.status_code == 200 and not list(sortie.iterdir())
    corps = retour.json()
    if not accord:
        assert corps["status"] == "cancelled" and "skill_files" not in corps
        assert not list(registre.output_dir.glob("*.xlsx"))
        return
    [fichier] = corps["skill_files"]
    assert list(registre.output_dir.glob("*.xlsx")) == [registre.output_dir / fichier["file_name"]]
    with get_sync_session() as session:
        recu = session.get(Message, corps["message_id"])
        assert recu.content == corps["result"]
        assert ("« sortie »" in recu.content) == cible
        if cible:
            assert "dossier des fichiers générés" in recu.content and "« Télécharger »" in recu.content
            assert "aucune copie" in chat._contenu_rejoue(recu)
            assert str(tmp_path) not in recu.content
