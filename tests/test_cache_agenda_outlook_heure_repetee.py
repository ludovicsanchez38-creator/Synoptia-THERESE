"""Une actualisation Outlook ne doit écarter que les événements de sa fenêtre."""

from datetime import datetime

import httpx
import pytest
from app.models.entities import CalendarEvent
from sqlmodel import select

from tests.test_microsoft_agenda import BASE, CHEMIN, evenement
from tests.test_microsoft_agenda import agenda_api as _fixture_agenda_api  # noqa: F401
from tests.test_microsoft_agenda import api_avec_agenda as api_avec_agenda
from tests.test_microsoft_connexion import JETON_SESSION
from tests.test_microsoft_connexion import api_locale as api_locale

JOUR = ("2026-10-25T00:00:00+02:00", "2026-10-26T00:00:00+01:00")
RENDEZ_VOUS = (
    ("ete", "Visite été", "00:25", "00:35"),
    ("hiver", "Visite hiver", "01:25", "01:35"),
    ("transition", "Visite pendant le changement d’heure", "00:55", "01:15"),
)


@pytest.mark.parametrize(
    "profil,debut,fin,ids_conserves",
    [
        ("pro", "02:20:00+01:00", "02:40:00+01:00", {"ete", "transition"}),
        ("perso", "02:20:00+02:00", "02:40:00+02:00", {"hiver", "transition"}),
        ("pro", "02:50:00+02:00", "02:20:00+01:00", {"ete", "hiver"}),
    ],
    ids=[
        "outlook-pro-seconde-occurrence",
        "outlook-com-perso-premiere-occurrence",
        "outlook-pro-fenetre-a-cheval-sur-le-changement-d-heure",
    ],
)
async def test_actualiser_une_occurrence_preserve_l_autre(
    agenda_api, monkeypatch, profil, debut, fin, ids_conserves,
):
    client, sessions, pro, perso = agenda_api
    compte = {"pro": pro, "perso": perso}[profil]
    sous_fenetre = (f"2026-10-25T{debut}", f"2026-10-25T{fin}")
    appels = []

    async def repondre(_transport, requete):
        assert requete.url.host == "graph.microsoft.com"
        assert requete.method == "GET"
        assert requete.headers["Authorization"] == f"Bearer {profil}-fictif"
        if requete.url.path == "/v1.0/me/calendars":
            return httpx.Response(200, json={"value": [{"id": "id-commun", "name": "Agenda"}]})

        assert requete.url.path == f"{CHEMIN}/calendarView"
        bornes = (requete.url.params["startDateTime"], requete.url.params["endDateTime"])
        appels.append(bornes)
        if bornes == JOUR:
            return httpx.Response(200, json={"value": [
                evenement(
                    titre, id=identifiant,
                    start={"dateTime": f"2026-10-25T{heure_debut}:00", "timeZone": "UTC"},
                    end={"dateTime": f"2026-10-25T{heure_fin}:00", "timeZone": "UTC"},
                )
                for identifiant, titre, heure_debut, heure_fin in RENDEZ_VOUS
            ]})
        assert bornes == sous_fenetre
        return httpx.Response(200, json={"value": []})

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", repondre)
    reponse = await client.get(f"{BASE}/calendars", headers=JETON_SESSION, params={"account_id": compte})
    assert reponse.status_code == 200, reponse.text
    agenda, = reponse.json()

    async def lire(bornes):
        reponse = await client.get(f"{BASE}/events", headers=JETON_SESSION, params={
            "account_id": compte, "calendar_id": agenda["id"],
            "time_min": bornes[0], "time_max": bornes[1],
        })
        assert reponse.status_code == 200, reponse.text
        return reponse.json()

    async def titres_en_cache():
        async with sessions() as session:
            return set((await session.scalars(select(CalendarEvent.summary).where(
                CalendarEvent.calendar_id == agenda["id"],
            ))).all())

    avant = await lire(JOUR)
    assert {e["id"]: (e["start_datetime"], e["end_datetime"]) for e in avant} == {
        identifiant: (f"2026-10-25T{heure_debut}:00+00:00", f"2026-10-25T{heure_fin}:00+00:00")
        for identifiant, _, heure_debut, heure_fin in RENDEZ_VOUS
    }
    assert await titres_en_cache() == {titre for _, titre, _, _ in RENDEZ_VOUS}
    assert await lire(sous_fenetre) == []
    assert appels == [JOUR, sous_fenetre]
    assert await titres_en_cache() == {
        titre for identifiant, titre, _, _ in RENDEZ_VOUS if identifiant in ids_conserves
    }


async def test_ancienne_copie_ambigue_attend_une_fenetre_qui_couvre_les_deux_instants(
    agenda_api, monkeypatch,
):
    client, sessions, pro, _ = agenda_api
    sous_fenetre = ("2026-10-25T01:20:00+02:00", "2026-10-25T02:40:00+02:00")
    appels = []

    async def repondre(_transport, requete):
        assert requete.url.host == "graph.microsoft.com"
        assert requete.method == "GET"
        assert requete.headers["Authorization"] == "Bearer pro-fictif"
        if requete.url.path == "/v1.0/me/calendars":
            return httpx.Response(200, json={"value": [{"id": "id-commun", "name": "Agenda"}]})
        assert requete.url.path == f"{CHEMIN}/calendarView"
        appels.append((requete.url.params["startDateTime"], requete.url.params["endDateTime"]))
        return httpx.Response(200, json={"value": []})

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", repondre)
    reponse = await client.get(f"{BASE}/calendars", headers=JETON_SESSION, params={"account_id": pro})
    assert reponse.status_code == 200, reponse.text
    agenda, = reponse.json()
    calendrier = agenda["id"]

    # Anciennes lignes, écrites avant la conservation des instants Outlook.
    async with sessions() as session:
        session.add_all([
            CalendarEvent(
                id="ancien-sans-ambiguite", calendar_id=calendrier, summary="Visite à 01 h 25",
                start_datetime=datetime(2026, 10, 25, 1, 25),
                end_datetime=datetime(2026, 10, 25, 1, 35),
            ),
            CalendarEvent(
                id="ancien-ambigu", calendar_id=calendrier, summary="Visite à 02 h 25",
                start_datetime=datetime(2026, 10, 25, 2, 25),
                end_datetime=datetime(2026, 10, 25, 2, 35),
            ),
        ])
        await session.commit()

    for bornes, identifiants_attendus in [(sous_fenetre, {"ancien-ambigu"}), (JOUR, set())]:
        reponse = await client.get(f"{BASE}/events", headers=JETON_SESSION, params={
            "account_id": pro, "calendar_id": calendrier,
            "time_min": bornes[0], "time_max": bornes[1],
        })
        assert reponse.status_code == 200, reponse.text
        assert reponse.json() == []
        async with sessions() as session:
            ids = await session.scalars(select(CalendarEvent.id).where(CalendarEvent.calendar_id == calendrier))
            assert set(ids.all()) == identifiants_attendus
    assert appels == [sous_fenetre, JOUR]
