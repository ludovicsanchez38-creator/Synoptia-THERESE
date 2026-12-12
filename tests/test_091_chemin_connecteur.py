"""Le chemin local reste sur le poste sans accord pour les documents."""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from app.routers import chat
from app.routers.mcp import FICHIERS_ARGUMENTS, FICHIERS_COMMANDE
from app.services import consentements, llm
from app.services.mcp_service import MCPServer, MCPServerStatus, MCPService, MCPTool, ToolCallResult
from app.services.providers.base import LLMConfig, LLMProvider, StreamEvent

from tests.test_t4_7_rfc import evenements


def fichiers(monkeypatch, dossier):
    service = MCPService()
    service.servers["fichiers"] = MCPServer(
        id="fichiers",
        name="Fichiers",
        command=FICHIERS_COMMANDE,
        args=[*FICHIERS_ARGUMENTS, str(dossier)],
        status=MCPServerStatus.RUNNING,
        tools=[
            MCPTool("list_allowed_directories", "", {}, "fichiers"),
            MCPTool("write_file", "", {"properties": {"path": {}, "content": {}}}, "fichiers"),
        ],
    )
    # Aucun serveur de fichiers. Le double ne fait qu'enregistrer les appels.
    observation = AsyncMock(
        return_value=ToolCallResult(
            tool_name="write_file", server_id="fichiers", success=True, result="OK"
        )
    )
    monkeypatch.setattr(service, "execute_tool_call", observation)
    monkeypatch.setattr(chat, "get_mcp_service", lambda: service)
    return observation


def moteur(monkeypatch, simulation, *, distant=False):
    choix = (
        LLMConfig(LLMProvider.SYNTHETIC, "syn:small:text", context_window=64000)
        if distant
        else LLMConfig(
            LLMProvider.OLLAMA, "gemma4:4b", base_url="http://127.0.0.1:9", context_window=64000
        )
    )
    service = llm.LLMService(choix)
    monkeypatch.setattr(llm, "_llm_service", service)
    monkeypatch.setattr(chat, "get_llm_service", lambda: service)
    monkeypatch.setattr(service, "actualiser_fenetre_locale", AsyncMock())
    monkeypatch.setattr(service, "_ensure_provider", AsyncMock())
    monkeypatch.setattr(service, "_provider", simulation)
    monkeypatch.setattr(service, "_provider_pour", AsyncMock(return_value=simulation))
    monkeypatch.setattr(chat, "_get_memory_context", AsyncMock(return_value=""))
    return service


def cartes(flux):
    assert flux.status_code == 200
    return [e["confirmation"] for e in evenements(flux) if e["type"] == "confirmation_required"]


@pytest.mark.parametrize("actif", [False, True])
async def test_question_sans_fichier(client, tmp_path, monkeypatch, actif):
    chemin = tmp_path / "Atelier-Fictif-832"
    chemin.mkdir()
    if actif:
        fichiers(monkeypatch, chemin)
    lectures = []

    async def lire(systeme, messages, outils):
        noms = [o["function"]["name"] for o in outils or []]
        lectures.append(
            ("fichiers__list_allowed_directories" in noms, str(chemin) in str((systeme, messages)))
        )
        yield StreamEvent(type="text", content="Bonjour.")
        yield StreamEvent(type="done", stop_reason="end_turn")

    moteur(monkeypatch, SimpleNamespace(stream=lire), distant=True)
    consentements.enregistrer_accord("llm", "synthetic", True, "3", ["messages"])
    assert not consentements.accord_valide("documents", "synthetic")
    flux = await client.post(
        "/api/chat/send",
        json={
            "message": "Propose une formule de bienvenue pour notre boutique.",
            "include_memory": False,
        },
    )
    assert flux.status_code == 200
    assert lectures and lectures[0][0] == actif
    assert all(not present for _, present in lectures), ("outil, nom dans les messages", lectures)


@pytest.mark.parametrize("accord", [False, True])
async def test_reponse_du_connecteur_suit_accord_documents(client, tmp_path, monkeypatch, accord):
    from app.services.providers.base import ToolCall

    dossier = tmp_path / "Projet-Fictif-74"
    dossier.mkdir()
    appel = fichiers(monkeypatch, dossier)
    resultats = []

    async def lire(systeme, messages, outils):
        yield StreamEvent(type="tool_call", tool_call=ToolCall(
            id="verification", name="fichiers__list_allowed_directories", arguments={},
        ))
        yield StreamEvent(type="done", stop_reason="tool_calls")

    async def suite(contexte, texte, appels, retours, outils, **kwargs):
        resultats.extend(retours)
        yield StreamEvent(type="text", content="Vérification terminée.")
        yield StreamEvent(type="done", stop_reason="end_turn")

    service = moteur(monkeypatch, SimpleNamespace(stream=lire), distant=True)
    monkeypatch.setattr(service, "continue_with_tool_results", suite)
    consentements.enregistrer_accord("llm", "synthetic", True, "3", ["messages"])
    if accord:
        consentements.enregistrer_accord("documents", "synthetic", True, "3", ["documents"])
    flux = await client.post("/api/chat/send", json={
        "message": "Quel dossier est accessible ?", "include_memory": False,
    })
    assert flux.status_code == 200
    appel.assert_not_awaited()
    retour, = resultats
    assert (str(dossier) in str(retour.result)) is accord
    assert retour.is_error is not accord
