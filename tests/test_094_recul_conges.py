"""Le dernier jour fermé est celui de la demande, même avec une fin écrite au lendemain."""

from datetime import date

import pytest
from app.models.database import get_session_context
from app.models.entities import Calendar, CalendarEvent
from sqlmodel import select

from tests.test_093_changer_depuis_la_conversation import outils, ranger
from tests.test_094_cartes_voisines import demander
from tests.test_094_pdf_au_mail import accord


@pytest.mark.parametrize("fin", ["13", "12", "13T00:00:00", "12T23:59:00"])
async def test_le_lendemain_des_conges_reste_libre(client, monkeypatch, fin):
    await ranger(Calendar(id="local", summary="Mon calendrier", provider="local", timezone="Europe/Paris"))
    annee = date.today().year + 1
    appel = outils(("create_calendar_event", {"summary": "Congés", "start": f"{annee}-03-08", "end": f"{annee}-03-{fin}"}))
    fil, (carte,), _, _ = await demander(client, monkeypatch, f"Note mes congés du 8 au 12 mars {annee} inclus", appel)
    assert (await accord(client, fil, carte)).status_code == 200
    async with get_session_context() as session:
        pose = (await session.execute(select(CalendarEvent))).scalar_one()
        assert (pose.start_date, pose.end_date) == (f"{annee}-03-08", f"{annee}-03-12")
