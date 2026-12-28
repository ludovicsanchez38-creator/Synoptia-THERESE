"""« J'ai quoi cette semaine ? » : tout se lit, ou la limite se dit.

Relecture du 28/12/2026. La lecture s'arrêtait au cinquantième rendez-vous et annonçait « 50 événement(s) » pour la semaine
entière : le samedi d'une coiffeuse passait pour libre. Un rendez-vous annulé dans l'agenda d'origine était lu comme les autres."""
from datetime import datetime, timedelta

import pytest
from app.models.database import get_session_context
from app.models.entities import Calendar, CalendarEvent
from app.services.workspace_tools import execute_workspace_tool

from tests.test_093_changer_depuis_la_conversation import ranger


async def lire(**arguments):
    async with get_session_context() as session:
        return str(await execute_workspace_tool("list_calendar_events", arguments, session))


def clientes(jours, par_jour=10):
    depart = datetime(2027, 1, 4, 8)
    return [CalendarEvent(id=f"{j}-{r}", calendar_id="local", summary=f"Cliente {j}-{r}", start_datetime=depart + timedelta(days=j, minutes=30 * r),
                          end_datetime=depart + timedelta(days=j, minutes=30 * r + 30)) for j in range(jours) for r in range(par_jour)]


@pytest.fixture
async def agenda(client, poste_a_paris):
    await ranger(Calendar(id="local", summary="Mon calendrier", provider="local", timezone="Europe/Paris"))


SEMAINE = {"time_min": "2027-01-04T00:00:00", "time_max": "2027-01-11T00:00:00"}


async def test_la_semaine_d_une_coiffeuse_se_lit_jusqu_au_samedi(agenda):
    await ranger(*clientes(6))
    lu = await lire(**SEMAINE)
    assert lu.count("Cliente ") == 60 and "**60 événement(s)" in lu and "samedi 09/01/2027" in lu and "INCOMPLÈTE" not in lu


async def test_au_dela_la_limite_se_dit_et_nomme_le_jour(agenda):
    await ranger(*clientes(12, 20))
    lu = await lire(time_min="2027-01-04T00:00:00", time_max="2027-02-04T00:00:00")
    assert lu.count("Cliente ") == 200 and "200 premiers événement(s)" in lu
    # Vingt par jour : le deux centième est le dernier du mercredi 13.
    assert lu.startswith("LECTURE INCOMPLÈTE") and "s'arrêtent au mercredi 13/01/2027" in lu and "Ne dis libre" in lu


async def test_un_rendez_vous_annule_n_occupe_plus_le_jour(agenda):
    await ranger(CalendarEvent(id="a", calendar_id="local", summary="Réunion annulée", start_datetime=datetime(2027, 1, 5, 9),
                               end_datetime=datetime(2027, 1, 5, 10), status="cancelled"))
    assert "Aucun événement dans ce calendrier local" in await lire(**SEMAINE)
    await ranger(*clientes(1, 2))
    lu = await lire(**SEMAINE)
    assert "**2 événement(s)" in lu and "annulée" not in lu
