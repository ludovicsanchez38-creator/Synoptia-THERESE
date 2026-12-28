"""On peut noter les interventions passées quand leur date est explicite."""

from datetime import date, timedelta

import pytest
from app.models.database import get_session_context
from app.models.entities import Calendar, CalendarEvent, Task
from sqlmodel import select

from tests.test_093_changer_depuis_la_conversation import outils, ranger
from tests.test_094_cartes_voisines import demander
from tests.test_094_pdf_au_mail import accord


@pytest.mark.parametrize("agenda", [True, False])
async def test_reporter_une_intervention_ancienne_datee(client, monkeypatch, agenda):
    await ranger(Calendar(id="local", summary="Mon calendrier", provider="local", timezone="Europe/Paris"))
    jour = date.today() - timedelta(days=95)
    demande = (f"Note la visite du {jour:%d/%m/%Y} à 10 h chez Zoé" if agenda else
               f"Ajoute la tâche Relance de Zoé, elle était due le {jour:%d/%m/%Y}")
    appel = (("create_calendar_event", {"summary": "Visite chez Zoé", "start": f"{jour}T10:00:00", "end": f"{jour}T11:00:00"})
             if agenda else ("create_task", {"title": "Relance de Zoé", "due_date": jour.isoformat()}))
    fil, cartes, _, appels = await demander(client, monkeypatch, demande, outils(appel))
    assert len(cartes) == 1, appels[1]["messages"][-1]["content"]
    assert "Cette date est déjà passée" in cartes[0]["arguments"]["a_savoir"]
    assert (await accord(client, fil, cartes[0])).status_code == 200
    async with get_session_context() as session:
        champ = CalendarEvent.start_datetime if agenda else Task.due_date
        assert (await session.execute(select(champ))).scalar_one().date() == jour
