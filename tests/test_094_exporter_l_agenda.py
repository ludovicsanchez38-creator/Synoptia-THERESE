"""Exporter son agenda, puis le ranger ailleurs : les mêmes rendez-vous aux mêmes heures.

Relecture du 28/12/2026. Seule la règle d'une série partait dans le fichier : la séance déplacée ou annulée « ce jour seulement »,
geste neuf de la 0.94, revenait à son ancienne date dans l'agenda exporté. Rendez-vous inventés."""
import json
import random
from datetime import datetime, time, timedelta

import pytest
from app.models.database import get_session_context
from app.models.entities import Calendar, CalendarEvent
from app.services.calendar.local_provider import LocalCalendarProvider

from tests.test_093_changer_depuis_la_conversation import confirmer, preparer, ranger
from tests.test_094_fabrique_agenda import serie


async def lire(agenda):
    async with get_session_context() as session:
        fournisseur = LocalCalendarProvider(session)
        tout, suite = await fournisseur.list_events(agenda, datetime(2026, 1, 1), datetime(2029, 6, 1), max_results=2000, expand_recurring=True)
        assert suite is None and not fournisseur.recurrence_warnings
        return sorted((e.summary, e.start.isoformat(), e.end.isoformat()) for e in tout)


async def copier(client):
    fichier = (await client.get("/api/calendar/export-ics", params={"calendar_id": "local"})).content
    rendu = (await client.post("/api/calendar/import-ics", params={"calendar_id": "copie"}, files={"file": ("agenda.ics", fichier, "text/calendar")})).json()
    assert rendu["skipped"] == 0, rendu
    return fichier.decode()


@pytest.fixture
async def agendas(client, poste_a_paris):
    await ranger(*(Calendar(id=i, summary=i, provider="local", timezone="Europe/Paris") for i in ("local", "copie")))
    return client


async def test_la_seance_deplacee_et_la_seance_annulee_restent_ainsi(agendas):
    demain = datetime.combine(datetime.now().date() + timedelta(days=1), time(18))
    await ranger(CalendarEvent(id="yoga", calendar_id="local", summary="Yoga", start_datetime=demain, end_datetime=demain + timedelta(hours=1),
                               recurrence=json.dumps(["RRULE:FREQ=WEEKLY;COUNT=6"])))
    for semaine, geste in ((1, {"geste": "modifier", "date": (demain + timedelta(days=9)).date().isoformat()}), (2, {"geste": "annuler"})):
        carte = await preparer(quoi="rendez_vous", cible="Yoga", moment_actuel=(demain + timedelta(weeks=semaine)).date().isoformat(), **geste)
        assert (await confirmer({**carte, "_portee_rendez_vous": "jour"}))["success"]
    avant = await lire("local")
    assert len(avant) == 5
    fichier = await copier(agendas)
    assert fichier.count("EXDATE") == 2 and await lire("copie") == avant


@pytest.mark.parametrize("graine", range(3))
async def test_un_agenda_tire_au_sort_revient_entier(agendas, graine):
    r = random.Random(graine)
    for n in range(12):
        debut = datetime(2026, 1, 5) + timedelta(days=r.randrange(700), hours=r.randrange(7, 21))
        regle, dates = serie(r, debut)
        exclues = [d for d in dates[1:] if r.random() < 0.3]
        if r.random() < 0.3:
            jours = [debut.date() + timedelta(days=7 * k) for k in range(5)]
            await ranger(CalendarEvent(id=f"j{n}", calendar_id="local", summary=f"Journée {n}", all_day=True, start_date=str(jours[0]), end_date=str(jours[0] + timedelta(days=2)),
                                       recurrence=json.dumps(["RRULE:FREQ=WEEKLY;COUNT=5", f"EXDATE;VALUE=DATE:{jours[2]:%Y%m%d}"])))
            continue
        await ranger(CalendarEvent(id=f"s{n}", calendar_id="local", summary=f"Série {n}", start_datetime=dates[0], end_datetime=dates[0] + timedelta(minutes=90),
                                   recurrence=json.dumps(["RRULE:" + regle, *(f"EXDATE;TZID=Europe/Paris:{d:%Y%m%dT%H%M%S}" for d in exclues)])))
    avant = await lire("local")
    await copier(agendas)
    assert await lire("copie") == avant and avant
