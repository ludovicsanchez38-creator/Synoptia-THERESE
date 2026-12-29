"""La tâche de demain n'est pas en retard, quelle que soit la semaine consultée."""
import json
from datetime import date, datetime, time, timedelta

import pytest
from app.models.entities import Task
from app.services.workspace_tools import execute_workspace_tool

pytestmark = pytest.mark.usefixtures("poste_a_paris")


async def test_position_de_chaque_echeance_ouverte(db_session):
    cas = [("Cuire les bols", -1, "todo", "en retard"), ("Tendre les cordes", 1, "in_progress", "demain"),
           ("Livrer les roses", 0, "todo", "aujourd’hui"), ("Fait", -3, "done", None), ("Prévu", 15, "todo", "à venir")]
    for titre, delai, etat, _ in cas:
        jour = date.today() + timedelta(days=delai)
        db_session.add(Task(title=titre, status=etat, due_date=datetime.combine(jour, time.min)))
    await db_session.commit()
    resultat = json.loads(await execute_workspace_tool("list_tasks", {}, db_session))
    taches = {t["title"]: t for t in resultat["tasks"]}
    for titre, _, _, attendu in cas:
        assert taches[titre].get("situation_echeance") == attendu
        assert taches[titre]["echeance"] and taches[titre]["due_date"]
