"""0.93 : « je suis en congés du 26 décembre au 3 janvier, bloque mon agenda » posait un rendez-vous
de minuit à minuit, et le reçu disait « le 26/12/2026 00:00 ». Ce sont des journées entières."""
import json
import os
import time

import pytest
from app.models.database import get_session_context
from app.models.entities import CalendarEvent
from app.services.workspace_tools import execute_workspace_tool, normaliser_arguments_agenda
from sqlmodel import select


@pytest.mark.parametrize("debut,fin,premier,dernier,phrase", [
    ("2026-12-26T00:00:00", "2027-01-04T00:00:00", "2026-12-26", "2027-01-03", "du samedi 26 décembre au dimanche 3 janvier, journées entières"),
    ("2026-12-26T00:00:00", "2027-01-03T23:59:00", "2026-12-26", "2027-01-03", "du samedi 26 décembre au dimanche 3 janvier, journées entières"),
    ("2027-01-12", "2027-01-12", "2027-01-12", "2027-01-12", "le mardi 12 janvier, toute la journée"),
    ("2027-07-14T00:00:00", "2027-07-15T00:00:00", "2027-07-14", "2027-07-14", "le mercredi 14 juillet, toute la journée")])
async def test_de_minuit_a_minuit_ce_sont_des_journees(client, debut, fin, premier, dernier, phrase):
    arguments = normaliser_arguments_agenda({"summary": "Congés", "start": debut, "end": fin})
    async with get_session_context() as session:
        recu = await execute_workspace_tool("create_calendar_event", arguments, session)
    assert phrase in recu and "00:00" not in recu
    async with get_session_context() as session:
        pose, = (await session.execute(select(CalendarEvent))).scalars().all()
    assert pose.all_day and (pose.start_date, pose.end_date) == (premier, dernier)


@pytest.mark.parametrize("debut,fin", [("2027-01-12T00:00:00", "2027-01-12T02:00:00"), ("2027-01-12T17:00:00", "2027-01-12T18:00:00")])
async def test_un_rendez_vous_garde_ses_heures(client, debut, fin):
    async with get_session_context() as session:
        recu = await execute_workspace_tool("create_calendar_event", {"summary": "Visite", "start": debut, "end": fin}, session)
        pose, = (await session.execute(select(CalendarEvent))).scalars().all()
    assert not pose.all_day and "12/01/2027" in recu


async def test_une_fin_avant_le_debut_reste_refusee(client):
    async with get_session_context() as session:
        recu = await execute_workspace_tool("create_calendar_event", {
            "summary": "Visite", "start": "2027-01-12T00:00:00", "end": "2027-01-11T00:00:00"}, session)
    assert "postérieure" in str(recu) and json.dumps(str(recu))


@pytest.mark.parametrize("debut,fin", [("2026-12-26T00:00:00", "2027-01-04T00:00:00"), ("2026-12-26T14:00:00", "2027-01-03T12:00:00")])
@pytest.mark.parametrize("jour,suivant", [("2026-12-26", "2026-12-27"), ("2026-12-29", "2026-12-30")])
async def test_des_conges_se_relisent_avec_leur_fin(client, debut, fin, jour, suivant):
    """« C'est quoi mes dates de congés ? » : « le 26 décembre ». Et le 29, rien."""
    async with get_session_context() as session:
        await execute_workspace_tool("create_calendar_event", {"summary": "Congés", "start": debut, "end": fin}, session)
        lu = await execute_workspace_tool("list_calendar_events", {"time_min": jour, "time_max": suivant}, session)
    assert "Congés" in lu and "03/01/2027" in lu


@pytest.fixture(params=["Europe/Paris", "UTC", "Indian/Reunion", "America/Martinique", "Pacific/Noumea"])
def ailleurs(request):
    if not hasattr(time, "tzset"):
        pytest.skip("le fuseau du processus ne se change pas sous Windows ; ses machines d'essai sont en UTC et jouent les essais du dessus")
    avant = os.environ.get("TZ")
    os.environ["TZ"] = request.param
    time.tzset()
    yield request.param
    if avant is None:
        os.environ.pop("TZ", None)
    else:
        os.environ["TZ"] = avant
    time.tzset()


@pytest.mark.parametrize("fige", [True, False], ids=["apres-la-carte", "tel-que-le-modele"])
async def test_les_conges_tombent_les_memes_jours_partout(client, ailleurs, fige):
    """À La Réunion, « du 26 décembre au 3 janvier » posait un rendez-vous le 25 à 21 h ; en Martinique, le 26 à 5 h."""
    arguments = {"summary": "Congés", "start": "2026-12-26T00:00:00", "end": "2027-01-04T00:00:00"}
    async with get_session_context() as session:
        recu = await execute_workspace_tool(
            "create_calendar_event", normaliser_arguments_agenda(arguments) if fige else arguments, session)
        pose, = (await session.execute(select(CalendarEvent))).scalars().all()
    assert "du samedi 26 décembre au dimanche 3 janvier, journées entières" in recu, ailleurs
    assert pose.all_day and (pose.start_date, pose.end_date) == ("2026-12-26", "2027-01-03")
