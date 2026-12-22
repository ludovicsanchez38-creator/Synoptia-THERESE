"""0.93 : en congés du 26 décembre au 3 janvier, « j'ai quoi le 29 ? » répondait « aucun événement ».

La lecture de l'agenda local ne gardait que ce qui commence dans la période. Ce qui a commencé avant et
dure encore en fait partie, dans la conversation comme à l'écran. Données inventées."""
from datetime import datetime

import pytest
from app.models.database import get_session_context
from app.models.entities import Calendar, CalendarEvent
from app.services.calendar.local_provider import LocalCalendarProvider


@pytest.fixture
async def agenda(client):
    async with get_session_context() as session:
        session.add(Calendar(id="agenda", summary="Mon calendrier", provider="local"))
        session.add_all([
            CalendarEvent(id="conges", calendar_id="agenda", summary="Congés", all_day=True, start_date="2026-12-26", end_date="2027-01-03"),
            CalendarEvent(id="nuit", calendar_id="agenda", summary="Astreinte", start_datetime=datetime(2026, 12, 28, 22), end_datetime=datetime(2026, 12, 29, 6)),
            CalendarEvent(id="veille", calendar_id="agenda", summary="Visite", start_datetime=datetime(2026, 12, 28, 9), end_datetime=datetime(2026, 12, 28, 10)),
            CalendarEvent(id="sans-fin", calendar_id="agenda", summary="Note", start_datetime=datetime(2026, 12, 20, 9)),
        ])


@pytest.mark.parametrize("recurrences", [True, False])
@pytest.mark.parametrize("jour,attendus", [
    (29, {"conges", "nuit"}), (28, {"conges", "nuit", "veille"}), (30, {"conges"}), (25, set())])
async def test_ce_qui_dure_encore_fait_partie_du_jour(agenda, jour, attendus, recurrences):
    async with get_session_context() as session:
        lus, _ = await LocalCalendarProvider(session).list_events(
            "agenda", time_min=datetime(2026, 12, jour), time_max=datetime(2026, 12, jour, 23, 59), expand_recurring=recurrences)
    assert {e.id for e in lus} == attendus


@pytest.mark.parametrize("jour,present", [("2027-01-03", True), ("2027-01-04", False)])
async def test_le_dernier_jour_est_compris(agenda, jour, present):
    async with get_session_context() as session:
        lus, _ = await LocalCalendarProvider(session).list_events(
            "agenda", time_min=datetime.fromisoformat(jour), time_max=datetime.fromisoformat(jour + "T23:59"), expand_recurring=True)
    assert ("conges" in {e.id for e in lus}) is present
