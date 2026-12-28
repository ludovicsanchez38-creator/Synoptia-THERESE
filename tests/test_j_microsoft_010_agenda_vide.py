"""Le chat restitue le résultat de la lecture de l’agenda sélectionné."""

import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from app.models.entities import Calendar, CalendarEvent, Message
from app.services import workspace_tools
from app.services.calendar.caldav_provider import CalDAVProvider
from app.services.civil_time import PARIS
from app.services.providers.base import StreamEvent, ToolCall
from sqlmodel import select

from tests.test_r2_3_outil import fournisseur  # noqa: F401
from tests.test_r4_3_caldav import setup


@pytest.mark.asyncio
@pytest.mark.parametrize("cas", ["vide", "vide_borne", "panne_sync", "panne_lecture", "demande_mixte"])
async def test_consultation_agenda_caldav_selectionne(
    client, db_session, fournisseur, monkeypatch, poste_a_paris, cas  # noqa: F811
):
    lectures_dav = []
    montage = {"en_panne": False}

    def lire_dav(**bornes):
        lectures_dav.append(bornes)
        if montage["en_panne"]:
            raise ConnectionError("Panne du serveur CalDAV fictif")
        return []

    distant = SimpleNamespace(
        id="distant-vide", url="http://127.0.0.1:9/dav/vide/", name="Agenda vide",
        date_search=lire_dav,
    )
    monkeypatch.setattr(
        CalDAVProvider, "_get_principal", lambda self: SimpleNamespace(calendars=lambda: [distant]),
    )
    choix = await setup(client)
    synchronisation = await client.post("/api/calendar/sync")
    assert synchronisation.status_code == 200, synchronisation.text
    assert synchronisation.json()["events_synced"] == 0
    db_session.add(Calendar(id="autre-agenda", summary="Autre calendrier", provider="local"))
    debut = (datetime.now(PARIS) + timedelta(days=1)).replace(tzinfo=None)
    db_session.add(CalendarEvent(
        id="autre-rdv", calendar_id="autre-agenda", summary="Rendez-vous hors sélection",
        start_datetime=debut, end_datetime=debut + timedelta(hours=1), status="confirmed",
    ))
    await db_session.commit()
    volet = await client.get("/api/calendar/events", params={"calendar_id": choix})
    assert volet.status_code == 200, volet.text
    assert volet.json() == []

    if cas in {"panne_sync", "panne_lecture"}:
        montage["en_panne"] = True
    if cas == "panne_sync":
        refus = await client.post("/api/calendar/sync")
        assert refus.status_code == 502, refus.text
        calendrier = await db_session.get(Calendar, choix)
        await db_session.refresh(calendrier)
        assert calendrier.sync_status == "error"
    lectures_avant = len(lectures_dav)

    fausse_panne = "Impossible de confirmer tes rendez-vous : la synchronisation CalDAV est instable."
    brouillon = "Bonjour, je suis libre cette semaine pour convenir d’un rendez-vous."
    appels_modele = []
    bornes = {"days": 7}
    debut_borne = debut.replace(tzinfo=PARIS, hour=0, minute=0, second=0, microsecond=0)
    fin_borne = debut_borne + timedelta(days=1)
    if cas == "vide_borne":
        bornes = {"time_min": debut_borne.isoformat(), "time_max": fin_borne.isoformat()}

    class Double:
        async def stream(self, _system, _messages, tools=None, **_kwargs):
            assert "list_calendar_events" in {outil["function"]["name"] for outil in tools}
            yield StreamEvent(type="tool_call", tool_call=ToolCall(
                id="lecture-agenda", name="list_calendar_events", arguments=bornes,
            ))
            yield StreamEvent(type="done", stop_reason="tool_calls")

        async def continue_with_tool_results(self, *args, **_kwargs):
            resultat = str(args[4][0].result)
            appels_modele.append(resultat)
            texte = brouillon if cas == "demande_mixte" else fausse_panne
            yield StreamEvent(type="text", content=texte)
            yield StreamEvent(type="done", stop_reason="end_turn")

    fournisseur[0]._provider = Double()
    demande = "Quels sont mes rendez-vous cette semaine ?"
    if cas == "demande_mixte":
        demande = "Lis mon agenda cette semaine et rédige un message pour proposer un rendez-vous."
    elif cas == "vide_borne":
        demande = "Ce calendrier contient-il des événements demain ?"
    reponse = await client.post("/api/chat/send", json={
        "message": demande, "calendar_id": choix, "include_memory": False, "stream": True,
    })
    assert reponse.status_code == 200, reponse.text
    evenements = [json.loads(ligne.removeprefix("data: "))
                  for ligne in reponse.text.splitlines() if ligne.startswith("data: ")]
    texte = "".join(e["content"] for e in evenements if e["type"] == "text")
    assert any(e["type"] == "done" for e in evenements)
    assert len(lectures_dav) == lectures_avant + (cas != "panne_sync")
    messages = (await db_session.execute(select(Message).where(Message.role == "assistant"))).scalars().all()
    assert [message.content for message in messages] == [texte]
    assert "Rendez-vous hors sélection" not in texte

    if cas == "demande_mixte":
        assert texte == brouillon
        assert len(appels_modele) == 1 and "Aucun événement" in appels_modele[0]
    elif cas == "panne_sync":
        assert "La dernière synchronisation a échoué" in texte
        assert "Ouvre Agenda" in texte
        assert "Aucun événement" not in texte
    elif cas == "panne_lecture":
        assert "La lecture de cet agenda est impossible" in texte
        assert "Aucun événement" not in texte
        assert "synchronisation" not in texte
    elif cas == "vide_borne":
        # « Demain » commence à minuit sur l'ordinateur de la personne, ici à Paris.
        debut_lu = debut_borne.strftime("%d/%m/%Y à %H h %M")
        fin_lue = fin_borne.strftime("%d/%m/%Y à %H h %M")
        assert texte == f"Aucun événement dans ce calendrier du {debut_lu} au {fin_lue}."
    else:
        assert texte == "Aucun événement dans ce calendrier pour les 7 prochains jours."


@pytest.mark.asyncio
async def test_page_vide_avec_une_suite_indique_une_lecture_incomplete(db_session, monkeypatch):
    agenda = Calendar(
        id="pagines", summary="Agenda paginé", provider="google", synced_at=datetime.now(UTC),
    )
    db_session.add(agenda)
    await db_session.commit()
    fournisseur_d_agenda = SimpleNamespace(list_events=AsyncMock(return_value=([], "suite-fictive")))
    monkeypatch.setattr(workspace_tools, "_provider_depuis_calendrier", AsyncMock(
        return_value=(fournisseur_d_agenda, "agenda-distant", None),
    ))

    resultat = await workspace_tools.execute_workspace_tool(
        "list_calendar_events", {"calendar_id": agenda.id}, db_session,
    )

    assert "La lecture de ce calendrier est incomplète" in resultat
    assert "Aucun événement" not in resultat
    assert "suite-fictive" not in resultat
