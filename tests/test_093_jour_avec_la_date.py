"""0.93 : « vendredi 24 décembre » annoncé pour un jeudi. L'agenda, les tâches et les mails donnaient au
modèle une date sans son jour ; Mistral Large le calculait, mal."""
import json
from datetime import datetime

from app.models.database import get_session_context
from app.models.entities import Calendar, CalendarEvent, Task
from app.services.workspace_tools import _heure_du_mail, execute_workspace_tool


async def test_l_agenda_et_les_taches_disent_le_jour(client, poste_a_paris):
    async with get_session_context() as session:
        session.add(Calendar(id="agenda", summary="Mon calendrier", provider="local", primary=True))
        session.add_all([
            CalendarEvent(id="v", calendar_id="agenda", summary="Visite", start_datetime=datetime(2026, 12, 24, 17), end_datetime=datetime(2026, 12, 24, 18)),
            CalendarEvent(id="c", calendar_id="agenda", summary="Congés", all_day=True, start_date="2026-12-26", end_date="2027-01-03"),
            Task(title="Commander", due_date=datetime(2026, 12, 24)), Task(title="Ranger")])
    async with get_session_context() as session:
        agenda = await execute_workspace_tool("list_calendar_events", {"time_min": "2026-12-20", "time_max": "2027-01-10"}, session)
        taches = json.loads(await execute_workspace_tool("list_tasks", {}, session))["tasks"]
    assert "jeudi 24/12/2026 17:00-18:00" in agenda
    assert "du samedi 26/12/2026 au dimanche 03/01/2027 inclus" in agenda
    assert {t["title"]: t.get("echeance") for t in taches} == {"Commander": "jeudi 24 décembre 2026", "Ranger": None}


def test_un_mail_porte_le_jour_de_sa_date():
    assert _heure_du_mail(datetime(2026, 12, 21, 12)).startswith("lundi 21/12 ")
