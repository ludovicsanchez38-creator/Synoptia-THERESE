"""0.93 : une réunion posée le 29 décembre, au milieu des congés, sans un mot. Le reçu le dit. Données inventées."""
from datetime import datetime

import pytest
from app.models.database import get_session_context
from app.models.entities import Calendar, CalendarEvent
from app.services.workspace_tools import execute_workspace_tool


@pytest.mark.parametrize("debut,fin,attendu", [
    ("2026-12-29T08:30:00", "2026-12-29T09:30:00", "« Congés »"), ("2026-12-26T00:00:00", "2026-12-27T00:00:00", "« Congés »"),
    ("2027-01-12T09:30:00", "2027-01-12T10:30:00", "« Dentiste »"),
    # Bout à bout, ou un autre jour : rien à dire.
    ("2027-01-12T11:00:00", "2027-01-12T12:00:00", None), ("2027-01-04T08:00:00", "2027-01-04T09:00:00", None)])
async def test_le_recu_dit_ce_qui_occupe_deja_ce_moment(client, debut, fin, attendu, poste_a_paris):
    async with get_session_context() as session:
        session.add(Calendar(id="agenda", summary="Mon calendrier", provider="local", primary=True))
        session.add_all([
            CalendarEvent(id="c", calendar_id="agenda", summary="Congés", all_day=True, start_date="2026-12-26", end_date="2027-01-03"),
            CalendarEvent(id="d", calendar_id="agenda", summary="Dentiste", start_datetime=datetime(2027, 1, 12, 10), end_datetime=datetime(2027, 1, 12, 11))])
    async with get_session_context() as session:
        recu = await execute_workspace_tool("create_calendar_event", {"summary": "Réunion", "start": debut, "end": fin}, session)
    assert "Événement créé" in recu
    assert (f"ton agenda a déjà : {attendu}" in recu) if attendu else ("a déjà" not in recu)
