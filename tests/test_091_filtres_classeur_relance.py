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
