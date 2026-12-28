"""Un agenda distant ou un connecteur reçoit la demande et ne la confirme pas : « pas fait » la faisait refaire (relecture des pannes, 28/12/2026)."""
import json
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest
from app.models.database import get_session_context
from app.models.entities import Activity, Conversation, Message
from app.routers import chat
from app.services import workspace_tools
from app.services.calendar.base_provider import CalendarEventDTO
from app.services.civil_time import PARIS
from app.services.mcp_service import MCPServer, MCPServerStatus, MCPService
from app.services.tool_confirmations import register_pending
from fastapi import HTTPException
from sqlmodel import select

DESTINATION = {"provider": "google", "calendar_id": "pro", "calendar_name": "Pro", "will_create_calendar": False}
DEBUT = datetime(2027, 1, 12, 14)


def _perdu(cause):
    erreur = HTTPException(500, "Calendar API request failed")
    erreur.__context__ = cause
    return erreur


def _google(code):
    """Le client Google Agenda laisse passer l'erreur de la bibliothèque telle quelle."""
    demande = httpx.Request("POST", "https://agenda.test/events")
    return httpx.HTTPStatusError("Invalid Credentials", request=demande, response=httpx.Response(code, request=demande))


@pytest.mark.parametrize(("panne", "cree", "relecture", "issue", "attendu"), [
    (httpx.ReadTimeout(""), True, True, True, "je l’y ai retrouvé"),
    (_google(401), False, False, False, "demande d’être reconnecté"),
    (_google(400), False, False, False, "a refusé ce rendez-vous"),
    (_google(503), False, False, None, "je ne sais pas s’il est créé"),
    (_perdu(httpx.ReadTimeout("")), True, True, True, "je l’y ai retrouvé"),
    (_perdu(httpx.ReadTimeout("")), True, False, None, "je ne sais pas s’il est créé"),
    (_perdu(httpx.RemoteProtocolError("Server disconnected")), False, True, None, "Regarde dans Agenda avant de me le redemander"),
    (_perdu(httpx.ConnectError("Temporary failure in name resolution")), False, False, False, "Vérifie ta connexion internet"),
    (HTTPException(401, "Invalid Credentials"), False, False, False, "demande d’être reconnecté"),
    (HTTPException(400, "Bad Request"), False, False, False, "a refusé ce rendez-vous"),
])
async def test_l_agenda_distant(client, poste_a_paris, monkeypatch, panne, cree, relecture, issue, attendu):
    chez_google = []

    async def creer(demande):
        if cree:
            chez_google.append(CalendarEventDTO(id="e1", calendar_id="pro", summary=demande.summary, start=demande.start.replace(tzinfo=PARIS)))
        raise panne

    async def lister(_calendrier, **_bornes):
        if not relecture:
            raise httpx.ConnectError("toujours coupé")
        return list(chez_google), None

    agenda = SimpleNamespace(provider_name="google", create_event=creer, list_events=lister)
    monkeypatch.setattr(workspace_tools, "_get_calendar_provider", AsyncMock(return_value=(agenda, "pro", None)))
    monkeypatch.setattr(workspace_tools, "get_calendar_confirmation_destination", AsyncMock(return_value=DESTINATION))
    async with get_session_context() as session:
        recu = await workspace_tools.execute_workspace_tool("create_calendar_event", {
            "summary": "Pose chez Zoé", "start": DEBUT.isoformat(), "end": (DEBUT + timedelta(hours=1)).isoformat(), "_confirmation_destination": DESTINATION,
        }, session)
    assert attendu in recu and recu.issue["success"] is issue
    assert "journal" not in recu and "Invalid" not in recu


@pytest.mark.parametrize(("panne", "attendu", "interdit"), [
    (httpx.ConnectError("Temporary failure in name resolution"), "n’a pas pu être relu", "introuvable"),
    (_google(503), "n’a pas pu être relu", "introuvable"),
    (_google(404), "introuvable dans l’agenda", "ne répond pas"),
    (ValueError("Event not found"), "introuvable dans l’agenda", "ne répond pas"),
])
async def test_sans_internet_le_rendez_vous_n_est_pas_dit_introuvable(client, monkeypatch, panne, attendu, interdit):
    from app.services import changements

    agenda = SimpleNamespace(provider_name="google", get_event=AsyncMock(side_effect=panne))
    monkeypatch.setattr(workspace_tools, "_get_calendar_provider", AsyncMock(return_value=(agenda, "pro", None)))
    async with get_session_context() as session:
        recu = json.loads(await changements.executer({
            "geste": "modifier", "element": "« Pose chez Zoé »", "avant": "mardi", "apres": "mercredi", "_valeurs": {},
            "_cible": {"quoi": "rendez_vous", "id": "e1", "agenda": "pro", "compte": None, "debut": "", "fin": ""}}, session))
    assert recu["success"] is False and "Rien n’a été fait" in recu["message"]
    assert attendu in recu["message"] and interdit not in recu["message"]


@pytest.mark.parametrize(("outil", "erreur", "attendu", "issue"), [
    ("whatsapp__send_message", "Request timeout: tools/call", chat.ISSUE_DE_CONNECTEUR_INCONNUE, "indeterminee"),
    ("whatsapp__send_message", "Le serveur s'est arrêté avant de répondre (tools/call, code 1)", chat.ISSUE_DE_CONNECTEUR_INCONNUE, "indeterminee"),
    ("whatsapp__send_message", "Request timed out after 30s", chat.ISSUE_DE_CONNECTEUR_INCONNUE, "indeterminee"),
    ("whatsapp__send_message", "HTTP 401 Unauthorized", "l’action n’a pas été faite. Vérifie son accès", "echouee"),
    ("whatsapp__send_message", "Server not running: whatsapp", "n’est pas démarré", "echouee"),
    ("whatsapp__list_chats", "Request timeout: tools/call", "n’a pas répondu à temps : l’action n’a pas été faite", "echouee"),
])
async def test_le_connecteur_muet(client, monkeypatch, tmp_path, outil, erreur, attendu, issue):
    connecteurs = MCPService(config_path=tmp_path / "non-utilise")
    connecteurs.servers["whatsapp"] = MCPServer(id="whatsapp", name="WhatsApp", command="python3", status=MCPServerStatus.RUNNING)
    monkeypatch.setattr(connecteurs, "_send_request", AsyncMock(side_effect=RuntimeError(erreur)))
    monkeypatch.setattr(chat, "get_mcp_service", lambda: connecteurs)
    async with get_session_context() as session:
        session.add(Conversation(id="fil", title="Prévenir Zoé"))
    carte = register_pending(outil, {"to": "Zoé", "text": "J'arrive"}, "fil")
    rendu = (await client.post("/api/chat/confirm-tool", json={"confirmation_id": carte, "approved": True, "conversation_id": "fil"})).json()
    assert attendu in rendu["result"] and erreur not in rendu["result"]
    async with get_session_context() as session:
        trace = (await session.execute(select(Activity).where(Activity.execution_id == carte))).scalar_one()
        assert json.loads(trace.extra_data) == {"outcome": issue}
        relu = chat._contenu_rejoue((await session.execute(select(Message).where(Message.conversation_id == "fil"))).scalar_one())
    assert ("ne dis pas qu'elle est faite" in relu) is (issue == "indeterminee")
