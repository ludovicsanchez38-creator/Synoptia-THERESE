"""0.93 : « quels rappels j'ai ? » répondait qu'il n'y en a pas, et « j'ai quoi demain ? » les oubliait.

La liste des tâches, l'agenda de la période et le point du jour citent maintenant les rappels posés ;
la 0.94 garde le point du matin quand on ajoute celui du vendredi. Données inventées."""
import json
from datetime import datetime, time, timedelta

import pytest
from app.models.database import get_session_context
from app.models.entities import Programmation
from app.services import programmations
from app.services.point_du_jour import composer_le_point
from app.services.workspace_tools import execute_workspace_tool


async def poser(texte, jours=1, heure="09:00"):
    async with get_session_context() as session:
        session.add(Programmation(genre="rappel", texte=texte, heure=heure, derniere_echeance="2026-01-01T00:00",
                                  le=(datetime.now().date() + timedelta(days=jours)).isoformat()))


async def executer(nom, arguments):
    async with get_session_context() as session:
        return await execute_workspace_tool(nom, arguments, session)


async def test_la_liste_des_taches_cite_les_rappels_et_le_point(client):
    await poser("Appeler le maçon")
    await executer("programmer", {"type": "point", "heure": "08:00", "jours": "12345"})
    lu = json.loads(await executer("list_tasks", {}))
    assert lu["rappels_poses"] == [{"quand": "demain à 9\u00a0h", "quoi": "Appeler le maçon"}]
    assert "du lundi au vendredi" in lu["point_qui_revient"] and "accueil" in lu["ou_les_changer"]


async def test_sans_rappel_la_liste_reste_telle_quelle(client):
    assert set(json.loads(await executer("list_tasks", {}))) == {"tasks", "limit"}


@pytest.mark.parametrize("statut", ["done", "cancelled"])
async def test_une_liste_de_taches_finies_ne_parle_pas_de_rappels(client, statut):
    await poser("Appeler le maçon")
    assert "rappels_poses" not in json.loads(await executer("list_tasks", {"status": statut}))


async def test_l_agenda_d_une_journee_cite_ses_rappels_et_pas_les_autres(client):
    assert (await client.post("/api/calendar/calendars", json={"summary": "Mon calendrier", "provider_type": "local"})).status_code < 300
    await poser("Appeler le maçon")
    await poser("Payer le loyer", jours=9)
    demain = datetime.combine(datetime.now().date() + timedelta(days=1), time.min).astimezone()
    lu = await executer("list_calendar_events", {
        "time_min": demain.isoformat(), "time_max": (demain + timedelta(days=1)).isoformat()})
    assert "Appeler le maçon" in lu and "Payer le loyer" not in lu
    # La phrase toute faite « aucun événement » s'afficherait seule à l'écran.
    assert type(lu) is str


async def test_le_point_du_jour_ouvre_sur_les_rappels(client):
    matin = datetime.combine(datetime.now().date(), time(7, 30))
    await poser("Appeler le maçon", jours=0, heure="14:30")
    await poser("Payer le loyer", jours=1)
    async with get_session_context() as session:
        point = await composer_le_point(session, matin)
    assert "**Rappels**\n- 14\u00a0h\u00a030 : Appeler le maçon" in point and "loyer" not in point


async def test_un_second_point_garde_le_premier_sans_doublon(client):
    premier = json.loads(await executer("programmer", {"type": "point", "heure": "08:00", "jours": "1234567"}))["message"]
    assert "remplace" not in premier
    second = json.loads(await executer("programmer", {"type": "point", "heure": "17:00", "jours": "5"}))["message"]
    assert "remplace" not in second and "le vendredi" in second and "17\u00a0h" in second
    assert "remplace" not in json.loads(await executer("programmer", {"type": "point", "heure": "17:00", "jours": "5"}))["message"]
    points = (await client.get("/api/programmations")).json()
    assert [(p["jours"], p["heure"]) for p in points] == [("1234567", "08:00"), ("5", "17:00")]


async def test_un_rappel_passe_ne_se_liste_plus(client):
    await poser("Hier", jours=-1)
    async with get_session_context() as session:
        assert await programmations.rappels_a_venir(session) == []


async def test_l_accueil_compte_les_rappels_du_jour(client, monkeypatch):
    from app.services import programmations as service

    vrai = service.rappels_a_venir
    matin = datetime.combine(datetime.now().date(), time(7, 30))
    monkeypatch.setattr(service, "rappels_a_venir", lambda session, _maintenant=None, **bornes: vrai(session, matin, **bornes))
    await poser("Appeler le maçon", jours=0, heure="14:30")
    await poser("Payer le loyer", jours=1)
    assert (await client.get("/api/dashboard/today")).json()["summary"]["reminders_count"] == 1
