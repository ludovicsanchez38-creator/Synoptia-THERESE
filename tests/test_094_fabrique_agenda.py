"""Suites de gestes tirées au sort dans l'agenda, contre un registre tenu à part. Relecture du 28/12/2026.

Créer, déplacer, allonger, annuler, déplacer encore ; pour une série, un jour ou toutes les séances, ou en retirer une. Les cartes
s'acceptent dans le désordre, parfois après qu'une autre a déplacé le rendez-vous : elles s'exécutent juste, ou se refusent en le
disant. Horloge déplacée sur deux ans, changements d'heure et passages d'année compris. Rendez-vous inventés."""
import json
import random
from datetime import date, datetime, time, timedelta

import pytest
from app.models.database import get_session_context
from app.models.entities import Calendar, CalendarEvent
from app.services import carte_executable, changements
from app.services.calendar.local_provider import LocalCalendarProvider
from app.services.workspace_tools import execute_workspace_tool, normaliser_arguments_agenda

from tests.argent_094 import horloge
from tests.test_093_changer_depuis_la_conversation import confirmer, preparer, ranger

NOMS = ["Zoé Vidal", "Paul d'Hauteville", "Mme Le Goff", "Karim, chantier", "Salon de l'habitat", "Dentiste", "Garde de nuit"]
CODES = ["MO", "TU", "WE", "TH", "FR", "SA", "SU"]


@pytest.fixture
async def agenda(client, monkeypatch, poste_a_paris):
    horloge.installer(monkeypatch)
    await ranger(Calendar(id="local", summary="Mon calendrier", provider="local", timezone="Europe/Paris"))


async def lire(debut, fin):
    async with get_session_context() as session:
        agenda_local = LocalCalendarProvider(session)
        tout, suite = await agenda_local.list_events("local", debut, fin, max_results=1000, expand_recurring=True)
        assert suite is None and not agenda_local.recurrence_warnings
        return sorted((e.summary, e.start.isoformat(), e.end.isoformat()) for e in tout)


def serie(r, debut):
    """(règle, débuts des séances), comptés à la main."""
    genre, combien = r.choice(["jour", "trois", "semaine", "deux jours", "quinzaine", "mois"]), r.randrange(4, 12)
    if genre == "mois":
        rang = debut.year * 12 + debut.month - 1
        dates = [debut.replace(year=(rang + k) // 12, month=(rang + k) % 12 + 1, day=min(debut.day, 28)) for k in range(combien)]
        regle = "FREQ=MONTHLY"
    elif genre == "deux jours":
        jours = sorted({debut.weekday(), (debut.weekday() + r.randrange(1, 6)) % 7})
        dates = [j for j in (debut + timedelta(days=k) for k in range(80)) if j.weekday() in jours][:combien]
        regle = "FREQ=WEEKLY;BYDAY=" + ",".join(CODES[j] for j in jours)
    else:
        pas, regle = {"jour": (1, "FREQ=DAILY"), "trois": (3, "FREQ=DAILY;INTERVAL=3"), "semaine": (7, f"FREQ=WEEKLY;BYDAY={CODES[debut.weekday()]}"),
                      "quinzaine": (14, "FREQ=WEEKLY;INTERVAL=2")}[genre]
        dates = [debut + timedelta(days=pas * k) for k in range(combien)]
    return regle + (f";COUNT={combien}" if r.random() < 0.5 else f";UNTIL={dates[-1]:%Y%m%dT%H%M%S}"), dates


@pytest.mark.parametrize("graine", range(6))
async def test_series(agenda, graine):
    r = random.Random(graine)
    for tour in range(3):
        depart = date(2026, 1, 5) + timedelta(days=r.randrange(680))
        horloge.regler(depart.year, depart.month, depart.day, 7)
        duree, titre = timedelta(minutes=r.choice([30, 90, 600])), f"Cours {tour}"
        regle, dates = serie(r, datetime.combine(depart + timedelta(days=r.randrange(1, 6)), time(r.randrange(8, 20), r.choice([0, 30]))))
        await ranger(CalendarEvent(id=titre, calendar_id="local", summary=titre, start_datetime=dates[0], end_datetime=dates[0] + duree, recurrence=json.dumps(["RRULE:" + regle])))
        dans, apart = list(dates), []
        for _ in range(4):
            if not dans:
                break
            seance, geste = r.choice(dans), r.choice(["jour", "serie", "serie", "annuler"])
            ou = (graine, tour, regle, geste, seance.isoformat())
            repere = {"quoi": "rendez_vous", "cible": titre, "moment_actuel": seance.strftime("%Y-%m-%dT%H:%M")}
            if geste == "annuler":
                assert (await confirmer(await preparer(**repere, geste="annuler")))["success"], ou
                dans.remove(seance)
            else:
                nouveau = datetime.combine(seance.date() + timedelta(days=r.choice([0, 1, 2, -1, 5])), time(r.randrange(7, 21), 15))
                if nouveau == seance:
                    continue
                carte =await preparer(**repere, geste="modifier", date=nouveau.date().isoformat(), heure=nouveau.strftime("%H:%M"))
                if geste == "serie" and "ensemble" not in carte["_choix_serie"]:
                    assert "MONTHLY" in regle and nouveau.date() != seance.date(), ou  # Le même jour du mois ne se décale pas.
                    continue
                recu = await confirmer({**carte, "_portee_rendez_vous": geste})
                assert recu["success"], (ou, recu)
                if geste == "jour":
                    dans.remove(seance)
                    apart.append(nouveau)
                else:
                    dans = [d + (nouveau - seance) for d in dans]
            attendu = sorted((titre, d.isoformat(), (d + duree).isoformat()) for d in dans + apart)
            assert [x for x in await lire(dates[0] - timedelta(days=60), dates[-1] + timedelta(days=90)) if x[0] == titre] == attendu, ou


@pytest.mark.parametrize("graine", range(6))
async def test_creer_deplacer_annuler_dans_le_desordre(agenda, graine):
    r = random.Random(100 + graine)
    depart = date(2026, 1, 5) + timedelta(days=r.randrange(690))
    horloge.regler(depart.year, depart.month, depart.day, 9)
    registre, attente, refus = {}, [], 0
    for pas in range(30):
        maintenant = horloge.FauxDT.now()
        a_venir = [t for t, (debut, _) in registre.items() if debut > maintenant]
        geste = r.random()
        if geste < 0.4 or not a_venir:
            titre = f"{r.choice(NOMS)} {pas}"
            debut = datetime.combine(maintenant.date() + timedelta(days=r.randrange(1, 70)), time(r.randrange(6, 22), r.choice([0, 30])))
            fin = debut + timedelta(minutes=r.choice([30, 60, 600]))
            arguments = normaliser_arguments_agenda({"summary": titre, "start": debut.isoformat(), "end": fin.isoformat()})
            assert carte_executable.motif("create_calendar_event", arguments) is None
            async with get_session_context() as session:
                assert str(await execute_workspace_tool("create_calendar_event", arguments, session)).startswith("Événement créé")
            registre[titre] = (debut, fin)
        elif geste < 0.85:
            titre = r.choice(a_venir)
            debut, fin = registre[titre]
            nouveau = datetime.combine(maintenant.date() + timedelta(days=r.randrange(1, 90)), time(r.randrange(6, 22), 0) if r.random() < 0.5 else debut.time())
            if nouveau == debut:
                continue
            carte = await preparer(quoi="rendez_vous", geste="modifier", cible=titre, date=nouveau.date().isoformat(), heure=nouveau.strftime("%H:%M"))
            attente.append((carte, titre, (debut, fin), (nouveau, nouveau + (fin - debut))))
        elif geste < 0.93:
            titre = r.choice(a_venir)
            attente.append((await preparer(quoi="rendez_vous", geste="annuler", cible=titre), titre, registre[titre], None))
        else:
            horloge.avancer(jours=r.choice([1, 5]), heures=r.choice([0, 6]))
        if attente and (r.random() < 0.6 or len(attente) > 3):
            r.shuffle(attente)
            for carte, titre, avant, apres in attente:
                recu = await confirmer(carte)
                assert recu["success"] is (registre.get(titre) == avant), (graine, pas, titre, recu)
                if not recu["success"]:
                    assert "Rien n’a été fait" in recu["message"]
                    refus += 1
                elif apres is None:
                    del registre[titre]
                else:
                    registre[titre] = apres
            attente = []
        attendu = sorted((t, a.isoformat(), b.isoformat()) for t, (a, b) in registre.items())
        assert await lire(datetime(2025, 12, 1), datetime(2028, 12, 1)) == attendu, (graine, pas)
    assert registre and refus >= 0


async def test_une_carte_perimee_ne_bouge_rien(agenda):
    """Deux déplacements du même rendez-vous, puis les deux cartes acceptées : la seconde le dit et ne fait rien."""
    horloge.regler(2026, 12, 28, 9)
    debut = datetime(2027, 1, 5, 14)
    await ranger(CalendarEvent(id="z", calendar_id="local", summary="Zoé Vidal", start_datetime=debut, end_datetime=debut + timedelta(hours=1)))
    cartes = [await preparer(quoi="rendez_vous", geste="modifier", cible="Zoé", date=f"2027-01-0{jour}") for jour in (6, 7)]
    assert [(await confirmer(c))["success"] for c in cartes] == [True, False]
    assert await lire(datetime(2027, 1, 1), datetime(2027, 2, 1)) == [("Zoé Vidal", "2027-01-06T14:00:00", "2027-01-06T15:00:00")]
    with pytest.raises(changements.Refus, match="rien ne change"):
        await preparer(quoi="rendez_vous", geste="modifier", cible="Zoé", date="2027-01-06")
