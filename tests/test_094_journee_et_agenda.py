"""« Ta journée », la semaine et le point du matin montrent ce que montre l'agenda.

Relecture du 28/12/2026. Ils lisaient les lignes de la base : une série importée d'un autre agenda ne se voyait qu'à sa
première date, une séance déplacée restait à l'ancienne, un salon de trois jours disparaissait au deuxième, une astreinte
commencée la veille aussi. Le point pouvait dire « aucun rendez-vous » un jour où l'agenda en avait. Personnes inventées."""
import json
import random
from datetime import UTC, date, datetime, timedelta

import pytest
from app.models.database import get_session_context
from app.models.entities import Calendar, CalendarEvent, Notification, Task
from app.routers import dashboard
from app.services import notification_service
from app.services.calendar.local_provider import LocalCalendarProvider
from app.services.calendar.periode import rendez_vous_de_la_periode
from app.services.point_du_jour import composer_le_point
from sqlmodel import select

from tests.test_093_changer_depuis_la_conversation import ranger

LUNDI = date(2026, 12, 28)


def rdv(titre, debut, minutes=60, regles=None, **champs):
    return CalendarEvent(id=titre, calendar_id="local", summary=titre, start_datetime=debut, end_datetime=debut + timedelta(minutes=minutes),
                         recurrence=json.dumps(regles) if regles else None, **champs)


def journees(titre, premier, dernier, regles=None, **champs):
    return CalendarEvent(id=titre, calendar_id="local", summary=titre, all_day=True, start_date=premier.isoformat(), end_date=dernier.isoformat(),
                         recurrence=json.dumps(regles) if regles else None, **champs)


@pytest.fixture
async def agenda(client, poste_a_paris, monkeypatch):
    figer(monkeypatch, datetime(2026, 12, 28, 6, tzinfo=UTC))
    await ranger(Calendar(id="local", summary="Mon calendrier", provider="local", timezone="Europe/Paris"))
    return client


def figer(monkeypatch, instant):
    class Horloge(datetime):
        @classmethod
        def now(cls, tz=None):
            return instant.astimezone(tz) if tz else instant.replace(tzinfo=None)

    for module in (dashboard, notification_service):
        monkeypatch.setattr(module, "datetime", Horloge)


SEMAINE = ["RRULE:FREQ=WEEKLY;BYDAY=MO"]


def situations():
    return [
        rdv("Yoga", datetime(2026, 12, 7, 18), regles=SEMAINE),
        rdv("Séance déplacée", datetime(2026, 12, 28, 9), regles=[*SEMAINE, "EXDATE;TZID=Europe/Paris:20261228T090000"]),
        rdv("Salon", datetime(2026, 12, 27, 9), 60 * 57), rdv("Astreinte", datetime(2026, 12, 27, 20), 720),
        rdv("Garde du week-end", datetime(2026, 11, 6, 18), 60 * 62, regles=["RRULE:FREQ=WEEKLY;BYDAY=FR"]),
        rdv("Zoé Vidal", datetime(2026, 12, 28, 14)), rdv("Annulé", datetime(2026, 12, 28, 15), status="cancelled"),
        journees("Congés de Paul", date(2026, 12, 24), date(2027, 1, 2)), journees("Anniversaire", date(2020, 12, 28), date(2020, 12, 28), ["RRULE:FREQ=YEARLY"]),
        rdv("Demain", datetime(2026, 12, 29, 9)), rdv("Point quotidien", datetime(2026, 12, 1, 8), 15, ["RRULE:FREQ=DAILY"]),
    ]


async def test_la_journee_et_le_point_disent_l_agenda(agenda):
    await ranger(*situations())
    jour = (await agenda.get("/api/dashboard/today")).json()
    assert jour["indisponibles"] == []
    # La garde commencée vendredi à 18 h, soixante-deux heures, finit lundi à 8 h.
    assert {e["summary"] for e in jour["events"]} == {
        "Yoga", "Salon", "Astreinte", "Garde du week-end", "Zoé Vidal", "Congés de Paul", "Anniversaire", "Point quotidien"}
    async with get_session_context() as session:
        point = (await composer_le_point(session, datetime(2026, 12, 28, 7))).replace("\u00a0", " ")
    lignes = [ligne[2:] for ligne in point.splitlines() if ligne.startswith("- ")]
    assert lignes == ["Toute la journée : Congés de Paul", "Toute la journée : Anniversaire", "Jusqu’à 8 h : Garde du week-end",
                      "Toute la journée : Salon", "Jusqu’à 8 h : Astreinte", "8 h : Point quotidien", "et 2 autres"], point


async def test_la_semaine_a_une_ligne_par_serie(agenda):
    await ranger(*situations())
    semaine = (await agenda.get("/api/dashboard/semaine")).json()["a_venir"]
    assert [(e["titre"], e["date"][:16]) for e in semaine] == [
        ("Point quotidien", "2026-12-29T08:00"), ("Demain", "2026-12-29T09:00"), ("Garde du week-end", "2027-01-01T18:00"),
        ("Séance déplacée", "2027-01-04T09:00"), ("Yoga", "2027-01-04T18:00")]
    assert len({e["id"] for e in semaine}) == len(semaine)


def _touche(debut, minutes, jour):
    """Le calcul à part : cet intervalle rencontre-t-il ce jour ?"""
    minuit = datetime.combine(jour, datetime.min.time())
    return debut < minuit + timedelta(days=1) and (debut >= minuit or debut + timedelta(minutes=minutes) > minuit)


@pytest.mark.parametrize("graine", range(4))
async def test_n_importe_quel_jour_d_un_agenda_tire_au_sort(agenda, graine):
    """Deux ans, séries, exceptions, nuits et journées : l'accueil, l'écran et la conversation nomment les mêmes rendez-vous."""
    tirage = random.Random(graine)
    registre, lignes = {}, []
    for n in range(40):
        debut = datetime(2026, 1, 1) + timedelta(days=tirage.randrange(730), hours=tirage.randrange(24), minutes=tirage.choice([0, 30]))
        pas = tirage.choice([0, 0, 1, 7, 14])
        if tirage.random() < 0.3:
            premier, duree = debut.date(), tirage.choice([0, 1, 3])
            ligne = journees(f"J{n}", premier, premier + timedelta(days=duree), [f"RRULE:FREQ=DAILY;INTERVAL={pas}"] if pas else None)
            debut, minutes = datetime.combine(premier, datetime.min.time()), 1440 * (duree + 1)
        else:
            minutes = tirage.choice([30, 60, 600, 1500, 4000])
            ligne = rdv(f"R{n}", debut, minutes, [f"RRULE:FREQ=DAILY;INTERVAL={pas}"] if pas else None)
        exclus = set()
        if pas and tirage.random() < 0.5:
            exclue = debut + timedelta(days=pas * tirage.randrange(4))
            exclus.add(exclue)
            forme = f"EXDATE;VALUE=DATE:{exclue:%Y%m%d}" if ligne.all_day else f"EXDATE;TZID=Europe/Paris:{exclue:%Y%m%dT%H%M%S}"
            ligne.recurrence = json.dumps([*json.loads(ligne.recurrence), forme])
        lignes.append(ligne)
        registre[ligne.summary] = (debut, minutes, pas, exclus)
    await ranger(*lignes)
    for _ in range(12):
        jour = date(2026, 1, 1) + timedelta(days=tirage.randrange(760))
        attendus = set()
        for titre, (debut, minutes, pas, exclus) in registre.items():
            seances = [debut] if not pas else [debut + timedelta(days=pas * k) for k in range((jour - debut.date()).days // pas + 2) if k >= 0]
            if any(_touche(s, minutes, jour) for s in seances if s not in exclus):
                attendus.add(titre)
        async with get_session_context() as session:
            vus = await rendez_vous_de_la_periode(session, select(CalendarEvent), jour, jour + timedelta(days=1))
            ecran, _ = await LocalCalendarProvider(session).list_events(
                "local", datetime.combine(jour, datetime.min.time()), datetime.combine(jour + timedelta(days=1), datetime.min.time()),
                max_results=250, expand_recurring=True)
        assert {e.summary for e in vus} == attendus, (graine, jour, {e.summary for e in vus} ^ attendus)
        assert {e.summary for e in ecran} == attendus, (graine, jour, {e.summary for e in ecran} ^ attendus)


async def test_une_regle_illisible_se_montre_a_sa_date(agenda):
    await ranger(rdv("Règle abîmée", datetime(2026, 12, 28, 11), regles=["RRULE:FREQ=PARFOIS"]))
    jour = (await agenda.get("/api/dashboard/today")).json()
    assert [e["summary"] for e in jour["events"]] == ["Règle abîmée"] and jour["indisponibles"] == []


async def test_une_seance_commencee_hier_ne_s_annonce_pas_pour_demain(agenda):
    await ranger(rdv("Salon de quatre jours", datetime(2026, 12, 28, 9), 60 * 80, ["RRULE:FREQ=MONTHLY"]), rdv("Demain", datetime(2026, 12, 29, 9)))
    async with get_session_context() as session:
        assert await notification_service._check_upcoming_events(session) == 1


async def test_la_tache_du_jour_n_est_pas_en_retard(agenda):
    """« Tâche en retard de moins d'un jour », le matin du jour où elle est à faire."""
    await ranger(Task(title="Rappeler Zoé", due_date=datetime(2026, 12, 28)), Task(title="Devis de Karim", due_date=datetime(2026, 12, 27)),
                 Task(title="Livrer Paul", due_date=datetime(2026, 12, 28, 5)))
    async with get_session_context() as session:
        assert await notification_service._check_overdue_tasks(session) == 2
        messages = {n.message for n in (await session.execute(select(Notification))).scalars()}
    assert not any("Zoé" in m for m in messages) and any("Karim" in m for m in messages) and any("Paul" in m for m in messages)
