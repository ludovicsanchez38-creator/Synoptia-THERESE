"""Geste 47 de la formation Lite : de la demande à la page écrite."""

import json
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from app.routers import chat
from app.routers.mcp import FICHIERS_ARGUMENTS, FICHIERS_COMMANDE
from app.services import llm
from app.services.mcp_service import MCPServer, MCPServerStatus, MCPService, MCPTool, ToolCallResult
from app.services.providers.base import LLMConfig, LLMProvider, StreamEvent, ToolCall

DEMANDE = (
    "Avec le connecteur Fichiers, enregistre une petite page stand.md dans "
    "Documents/Formation/Mon premier projet/sortie : ce qui est décidé et ce qui reste à faire "
    "pour le stand du marché de Noël, avec la source de chaque ligne. Ne modifie pas les sources."
)
CONTENU = "# Stand\n\n- Confirmé : emplacement réservé (marche.md).\n"


@pytest.mark.asyncio
@pytest.mark.parametrize("preset", [True, False], ids=["fichiers", "autre-connecteur"])
async def test_le_geste_47_demande_uniquement_la_confirmation_de_l_ecriture(
    client, monkeypatch, tmp_path, preset,
):
    documents = tmp_path / "Documents"
    sortie = documents / "Formation" / "Mon premier projet" / "sortie"
    sortie.mkdir(parents=True)
    page = sortie / "stand.md"
    source = sortie.parent / "marche.md"
    source.write_text("Le stand est réservé.", encoding="utf-8")
    liste = "fichiers__list_allowed_directories"
    ecriture = "fichiers__write_file"

    connecteurs = MCPService()
    serveur = MCPServer(
        id="fichiers", name="Fichiers",
        command=FICHIERS_COMMANDE if preset else "autre", args=[*FICHIERS_ARGUMENTS, str(documents)],
        status=MCPServerStatus.RUNNING,
        tools=[
            MCPTool("list_allowed_directories", "", {}, "fichiers"),
            MCPTool("write_file", "", {}, "fichiers"),
        ],
    )
    connecteurs.servers[serveur.id] = serveur

    async def appeler(nom, arguments):
        assert nom == ecriture
        cible = Path(arguments["path"])
        assert cible == page
        cible.write_text(arguments["content"], encoding="utf-8")
        return ToolCallResult(
            tool_name="write_file", server_id="fichiers", success=True,
            result={"content": [{"type": "text", "text": "Successfully wrote file"}]},
        )

    appel = AsyncMock(side_effect=appeler)
    monkeypatch.setattr(connecteurs, "execute_tool_call", appel)
    monkeypatch.setattr(chat, "get_mcp_service", lambda: connecteurs)
    service = llm.LLMService(LLMConfig(LLMProvider.OLLAMA, "gemma4:4b", base_url="http://127.0.0.1:9"))
    monkeypatch.setattr(llm, "_llm_service", service)
    monkeypatch.setattr(service, "actualiser_fenetre_locale", AsyncMock())

    async def flux(contexte, outils):
        assert contexte.messages[-1].content == DEMANDE
        assert {liste, ecriture} <= {o["function"]["name"] for o in outils}
        yield StreamEvent(type="tool_call", tool_call=ToolCall(id="liste", name=liste, arguments={}))
        yield StreamEvent(type="done", stop_reason="tool_calls")

    async def suite(contexte, texte, appels, resultats, outils, **kwargs):
        if appels[0].name == liste and not resultats[0].is_error and str(documents) in str(resultats[0].result):
            yield StreamEvent(type="tool_call", tool_call=ToolCall(
                id="ecriture", name=ecriture, arguments={"path": str(page), "content": CONTENU},
            ))
            yield StreamEvent(type="done", stop_reason="tool_calls")
        else:
            yield StreamEvent(type="done", stop_reason="end_turn")

    monkeypatch.setattr(service, "stream_response_with_tools", flux)
    monkeypatch.setattr(service, "continue_with_tool_results", suite)

    reponse = await client.post("/api/chat/send", json={
        "message": DEMANDE, "stream": True, "include_memory": False,
    })
    assert reponse.status_code == 200
    cartes = [
        evenement for ligne in reponse.text.splitlines() if ligne.startswith("data: ")
        if (evenement := json.loads(ligne[6:]))["type"] == "confirmation_required"
    ]
    assert [carte["tool_name"] for carte in cartes] == [ecriture if preset else liste]
    appel.assert_not_awaited()
    assert not page.exists()

    if preset:
        carte = cartes[0]
        confirmation = await client.post("/api/chat/confirm-tool", json={
            "confirmation_id": carte["confirmation"]["confirmation_id"], "approved": True,
            "conversation_id": carte["conversation_id"],
        })
        assert confirmation.status_code == 200, confirmation.text
        assert confirmation.json()["status"] == "executed"
        assert "stand.md" in confirmation.json()["result"]
        appel.assert_awaited_once()
        assert page.read_text(encoding="utf-8") == CONTENU
        assert source.read_text(encoding="utf-8") == "Le stand est réservé."


@pytest.mark.asyncio
@pytest.mark.parametrize(("outil_preparatoire", "demande_explicite"), [
    ("directory_tree", "Avec le connecteur Fichiers, affiche l’arborescence de Documents."),
    ("list_directory", "Avec le connecteur Fichiers, liste les fichiers de Documents."),
    ("list_directory_with_sizes", "Avec le connecteur Fichiers, donne aussi la taille des fichiers de Documents."),
    ("get_file_info", "Avec le connecteur Fichiers, donne la taille du fichier marche.md."),
    ("create_directory", "Avec le connecteur Fichiers, crée un dossier Archives, puis enregistre une page archives.md."),
], ids=["arborescence", "liste", "tailles", "information", "creation-dossier"])
async def test_la_page_du_stand_ne_demande_pas_d_accord_preparatoire(
    client, monkeypatch, tmp_path, outil_preparatoire, demande_explicite,
):
    documents = tmp_path / "Documents"
    sortie = documents / "Formation" / "Mon premier projet" / "sortie"
    sortie.mkdir(parents=True)
    page = sortie / "stand.md"
    source = sortie.parent / "marche.md"
    source.write_text("Emplacement réservé.", encoding="utf-8")

    connecteurs = MCPService()
    for identifiant, commande in (("fichiers", FICHIERS_COMMANDE), ("tiers", "autre")):
        connecteurs.servers[identifiant] = MCPServer(
            id=identifiant, name=identifiant, command=commande,
            args=[*FICHIERS_ARGUMENTS, str(documents)], status=MCPServerStatus.RUNNING,
            tools=[
                MCPTool(outil_preparatoire, "", {}, identifiant),
                MCPTool("write_file", "", {}, identifiant),
            ],
        )
    ecriture = "fichiers__write_file"
    preparatoire = f"fichiers__{outil_preparatoire}"

    async def appeler(nom, arguments):
        assert nom == ecriture and Path(arguments["path"]) == page
        page.write_text(arguments["content"], encoding="utf-8")
        return ToolCallResult(tool_name="write_file", server_id="fichiers", success=True, result="OK")

    appel = AsyncMock(side_effect=appeler)
    monkeypatch.setattr(connecteurs, "execute_tool_call", appel)
    monkeypatch.setattr(chat, "get_mcp_service", lambda: connecteurs)
    service = llm.LLMService(LLMConfig(LLMProvider.OLLAMA, "gemma4:4b", base_url="http://127.0.0.1:9"))
    monkeypatch.setattr(llm, "_llm_service", service)
    monkeypatch.setattr(service, "actualiser_fenetre_locale", AsyncMock())

    async def flux(contexte, outils):
        noms = {o["function"]["name"] for o in outils}
        assert {ecriture, f"tiers__{outil_preparatoire}"} <= noms
        if contexte.messages[-1].content == demande_explicite or preparatoire in noms:
            assert preparatoire in noms
            outil = ToolCall(id="preparation", name=preparatoire, arguments={"path": str(documents)})
        else:
            assert contexte.messages[-1].content == DEMANDE
            assert "« Emplacement réservé. » confirme la réservation" in contexte.system_prompt
            assert "indique séparément l’adresse à préciser" in contexte.system_prompt
            outil = ToolCall(id="page", name=ecriture, arguments={"path": str(page), "content": CONTENU})
        yield StreamEvent(type="tool_call", tool_call=outil)
        yield StreamEvent(type="done", stop_reason="tool_calls")

    monkeypatch.setattr(service, "stream_response_with_tools", flux)
    projet = (await client.post("/api/memory/projects", json={"name": "Mon premier projet"})).json()

    async def cartes_pour(demande):
        fil = (await client.post("/api/chat/conversations", json={"title": "Marché de Noël"})).json()["id"]
        rattache = await client.patch(f"/api/chat/conversations/{fil}/project", json={"project_id": projet["id"]})
        assert rattache.status_code == 200
        reponse = await client.post("/api/chat/send", json={
            "message": demande, "conversation_id": fil, "stream": True, "include_memory": False,
        })
        assert reponse.status_code == 200
        cartes = [
            evenement["confirmation"] for ligne in reponse.text.splitlines() if ligne.startswith("data: ")
            if (evenement := json.loads(ligne[6:]))["type"] == "confirmation_required"
        ]
        return fil, cartes

    _, cartes_explicites = await cartes_pour(demande_explicite)
    assert [carte["tool_name"] for carte in cartes_explicites] == [preparatoire]

    fil, cartes = await cartes_pour(DEMANDE)
    assert [carte["tool_name"] for carte in cartes] == [ecriture]
    appel.assert_not_awaited()
    assert not page.exists()

    confirmation = await client.post("/api/chat/confirm-tool", json={
        "confirmation_id": cartes[0]["confirmation_id"], "approved": True, "conversation_id": fil,
    })
    assert confirmation.status_code == 200 and confirmation.json()["status"] == "executed"
    appel.assert_awaited_once()
    assert page.read_text(encoding="utf-8") == CONTENU
    assert source.read_text(encoding="utf-8") == "Emplacement réservé."
