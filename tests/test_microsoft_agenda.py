"""Contrat de l'agenda Outlook avec Entra et Microsoft Graph simulés."""

import json
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
import pytest_asyncio
from app.models.entities import Calendar, CalendarEvent, EmailAccount, Preference
from app.services.encryption import decrypt_value, encrypt_value

from tests.test_microsoft_connexion import JETON_SESSION, ouvrir
from tests.test_microsoft_connexion import api_locale as _fixture_api_locale  # noqa: F401
from tests.test_microsoft_courrier import ajouter_compte

BASE = "/api/calendar"
PORTEES = '["User.Read","Mail.ReadWrite","Mail.Send","Calendars.ReadWrite"]'
PERIODE = {
    "time_min": "2026-06-01T00:00:00+02:00", "time_max": "2026-07-01T00:00:00+02:00",
}
CHEMIN = "/v1.0/me/calendars/id-commun"


@pytest_asyncio.fixture
async def api_avec_agenda(api_locale):
    client, sessions = api_locale
    async with sessions() as session:
        connexion = await session.connection()
        for table in (Calendar.__table__, CalendarEvent.__table__, Preference.__table__):
            await connexion.run_sync(table.create)
        await session.commit()
    return client, sessions


@pytest_asyncio.fixture(name="agenda_api")
async def agenda_api(api_avec_agenda):
    client, sessions = api_avec_agenda
    async with sessions() as session:
        pro = await ajouter_compte(session, "pro", portees=PORTEES)
        perso = await ajouter_compte(session, "perso", portees=PORTEES)
    return client, sessions, pro, perso


def evenement(titre, **champs):
    return {
        "id": "rdv",
        "subject": titre,
        "start": {"dateTime": "2026-06-10T07:30:00.0000000", "timeZone": "UTC"},
        "end": {"dateTime": "2026-06-10T08:30:00.0000000", "timeZone": "UTC"},
        **champs,
    }


@pytest.mark.asyncio
async def test_autorisation_agenda_demandee_par_pkce(api_locale):
    client, _ = api_locale
    flux = await ouvrir(client)
    portees = parse_qs(urlsplit(flux["auth_url"]).query)["scope"][0].split()
    assert "Calendars.ReadWrite" in portees


@pytest.mark.asyncio
async def test_compte_courrier_sans_consentement_agenda_demande_reconnexion(api_avec_agenda, monkeypatch):
    client, sessions = api_avec_agenda
    async with sessions() as session:
        compte = await ajouter_compte(session, "pro")
        autre = await ajouter_compte(session, "perso", portees=PORTEES)
        session.add_all([
            Calendar(id="copie-perso", account_id=autre, summary="Agenda personnel", provider="microsoft"),
            Calendar(id="caldav", summary="Agenda partagé", provider="caldav"),
        ])
        await session.commit()

    appels = []

    async def interdit(_transport, requete):
        appels.append(requete.url.host)
        return httpx.Response(503, json={})

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", interdit)
    reponse = await client.get(f"{BASE}/calendars", headers=JETON_SESSION, params={"account_id": compte})
    assert reponse.status_code == 401
    assert "autoriser l’accès à l’agenda" in reponse.json()["message"]

    local = await client.get(f"{BASE}/calendars", headers=JETON_SESSION, params={"provider": "local"})
    assert local.status_code == 200
    agenda_local, = local.json()
    assert agenda_local["provider"] == "local"
    assert agenda_local["account_id"] is None
    caldav = await client.get(f"{BASE}/calendars", headers=JETON_SESSION, params={"provider": "caldav"})
    assert caldav.status_code == 200
    assert [agenda["id"] for agenda in caldav.json()] == ["caldav"]
    assert appels == []


@pytest.mark.asyncio
async def test_agendas_des_deux_comptes_et_occurrences_paginees(agenda_api, monkeypatch):
    client, _, pro, perso = agenda_api
    appels = []
    suivant = f"https://graph.microsoft.com{CHEMIN}/calendarView?$skiptoken=page%2B2"

    async def repondre(_transport, requete):
        appels.append(str(requete.url))
        if requete.url.host != "graph.microsoft.com":
            return httpx.Response(503, json={})
        profil = requete.headers["Authorization"].removeprefix("Bearer ")
        assert profil in ("pro-fictif", "perso-fictif")
        if requete.url.path == "/v1.0/me/calendars":
            return httpx.Response(200, json={"value": [
                {"id": "id-commun", "name": f"Agenda {profil}", "isDefaultCalendar": True},
            ]})
        assert requete.url.path == f"{CHEMIN}/calendarView"
        if requete.url.params.get("$skiptoken"):
            assert str(requete.url) == suivant
            return httpx.Response(200, json={"value": [evenement(
                f"Congé {profil}", id="conge", isAllDay=True, originalStartTimeZone="Romance Standard Time",
                start={"dateTime": "2026-06-09T22:00:00.0000000", "timeZone": "UTC"},
                end={"dateTime": "2026-06-11T22:00:00.0000000", "timeZone": "UTC"},
            )]})
        assert requete.url.params["startDateTime"] == PERIODE["time_min"]
        assert requete.url.params["endDateTime"] == PERIODE["time_max"]
        return httpx.Response(200, json={"value": [
            evenement(f"Visite {profil}", seriesMasterId="serie", type="occurrence"),
        ], "@odata.nextLink": suivant})

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", repondre)
    ids = []
    for compte, profil in [(pro, "pro-fictif"), (perso, "perso-fictif")]:
        params = {"account_id": compte}
        reponse = await client.get(f"{BASE}/calendars", headers=JETON_SESSION, params=params)
        assert reponse.status_code == 200, reponse.text
        agenda, = reponse.json()
        assert agenda["summary"] == f"Agenda {profil}"
        assert agenda["provider"] == "microsoft"
        assert agenda["primary"] is True
        ids.append(agenda["id"])
        liste = await client.get(f"{BASE}/events", headers=JETON_SESSION, params={
            **params, **PERIODE, "calendar_id": agenda["id"],
        })
        assert liste.status_code == 200, liste.text
        visite, conge = liste.json()
        assert visite["summary"] == f"Visite {profil}"
        assert visite["start_datetime"] == "2026-06-10T07:30:00+00:00"
        assert visite["recurring_event_id"] == "serie"
        assert (conge["start_date"], conge["end_date"]) == ("2026-06-10", "2026-06-11")

    assert ids[0] != ids[1]
    total = len(appels)
    for methode, chemin, corps in [
        ("GET", "events", None),
        ("GET", "events/rdv", None),
        ("POST", "events", {"calendar_id": ids[0], "summary": "Interdit",
                            "start_date": "2026-06-10", "end_date": "2026-06-10"}),
        ("PUT", "events/rdv", {"summary": "Interdit"}),
        ("DELETE", "events/rdv", None),
    ]:
        refuse = await client.request(methode, f"{BASE}/{chemin}", headers=JETON_SESSION,
                                      params={"account_id": perso, "calendar_id": ids[0]}, json=corps)
        assert refuse.status_code == 404, refuse.text
    assert len(appels) == total

    # Même identifiant distant et deux calendriers principaux, mais un seul choix pour le fil.
    choix = await client.put(f"{BASE}/agenda-par-defaut", headers=JETON_SESSION, json={"calendar_id": ids[0]})
    assert choix.status_code == 200 and len(appels) == total
    for compte in (perso, pro):
        reponse = await client.get(f"{BASE}/calendars", headers=JETON_SESSION, params={"account_id": compte})
        calendrier, = reponse.json()
        assert calendrier["primary"] is True
        assert calendrier["par_defaut"] is (compte == pro)


@pytest.mark.asyncio
@pytest.mark.parametrize("index,profil", [(2, "pro-fictif"), (3, "perso-fictif")], ids=["pro", "perso"])
async def test_rendez_vous_cree_lu_modifie_supprime(agenda_api, monkeypatch, index, profil):
    client = agenda_api[0]
    compte = agenda_api[index]
    fuseau = "Europe/Paris" if index == 2 else "America/New_York"
    courant = {}
    actions = []

    async def repondre(_transport, requete):
        if requete.url.host != "graph.microsoft.com":
            return httpx.Response(503, json={})
        assert requete.headers["Authorization"] == f"Bearer {profil}"
        chemin = requete.url.path
        actions.append((requete.method, chemin))
        if chemin == "/v1.0/me/calendars":
            return httpx.Response(200, json={"value": [{"id": "id-commun", "name": "Travail"}]})
        if requete.method == "POST":
            assert chemin == f"{CHEMIN}/events"
            donnees = json.loads(await requete.aread())
            assert donnees["isAllDay"] is True
            assert donnees["start"] == {"dateTime": "2026-06-10T00:00:00", "timeZone": fuseau}
            assert donnees["end"] == {"dateTime": "2026-06-11T00:00:00", "timeZone": fuseau}
            courant.update(donnees, id="rdv")
            return httpx.Response(201, json=courant)
        assert chemin == f"{CHEMIN}/events/rdv"
        if requete.method == "PATCH":
            assert json.loads(await requete.aread()) == {"subject": "Rendez-vous déplacé"}
            courant["subject"] = "Rendez-vous déplacé"
        if requete.method == "DELETE":
            return httpx.Response(204)
        return httpx.Response(200, json=courant)

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", repondre)
    params = {"account_id": compte}
    liste = await client.get(f"{BASE}/calendars", headers=JETON_SESSION, params=params)
    assert liste.status_code == 200, liste.text
    agenda, = liste.json()
    assert agenda["provider"] == "microsoft"
    corps = {"calendar_id": agenda["id"], "summary": "Rendez-vous",
             "start_date": "2026-06-10", "end_date": "2026-06-10", "timezone": fuseau}
    cree = await client.post(f"{BASE}/events", headers=JETON_SESSION, params=params, json=corps)
    assert cree.status_code == 200, cree.text
    assert cree.json()["end_date"] == "2026-06-10"
    url = f"{BASE}/events/{cree.json()['id']}"
    params["calendar_id"] = agenda["id"]
    lu = await client.get(url, headers=JETON_SESSION, params=params)
    assert lu.json()["summary"] == "Rendez-vous"
    modifie = await client.put(url, headers=JETON_SESSION, params=params, json={"summary": "Rendez-vous déplacé"})
    assert modifie.status_code == 200, modifie.text
    assert modifie.json()["summary"] == "Rendez-vous déplacé"
    supprime = await client.delete(url, headers=JETON_SESSION, params=params)
    assert supprime.status_code == 200, supprime.text
    assert actions[-1] == ("DELETE", f"{CHEMIN}/events/rdv")


@pytest.mark.asyncio
async def test_rotation_agenda_et_deconnexion_effacent_seulement_le_cache_du_compte(agenda_api, monkeypatch):
    client, sessions, pro, perso = agenda_api
    async with sessions() as session:
        compte = await session.get(EmailAccount, pro)
        compte.token_expiry = (datetime.now(UTC) - timedelta(minutes=5)).replace(tzinfo=None)
        compte.refresh_token = encrypt_value("renouvellement-fictif")
        compte.client_id = encrypt_value("client-fictif")
        await session.commit()

    appels = []

    async def repondre(_transport, requete):
        appels.append((requete.method, str(requete.url)))
        if requete.url.host == "login.microsoftonline.com":
            formulaire = parse_qs((await requete.aread()).decode())
            assert formulaire["grant_type"] == ["refresh_token"]
            assert set(formulaire["scope"][0].split()) == {
                "User.Read", "offline_access", "Mail.ReadWrite", "Mail.Send", "Calendars.ReadWrite",
            }
            return httpx.Response(200, json={
                "access_token": "pro-renouvele", "refresh_token": "rotation-fictive",
                "expires_in": 3600, "scope": "User.Read Mail.ReadWrite Mail.Send Calendars.ReadWrite",
            })
        assert requete.url.host == "graph.microsoft.com"
        jeton = requete.headers["Authorization"].removeprefix("Bearer ")
        assert jeton in ("pro-renouvele", "perso-fictif")
        if requete.url.path == "/v1.0/me/calendars":
            return httpx.Response(200, json={"value": [{"id": "id-commun", "name": jeton}]})
        assert requete.url.path == f"{CHEMIN}/calendarView"
        return httpx.Response(200, json={"value": [evenement(jeton)]})

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", repondre)
    agendas = []
    for compte_id in (pro, perso):
        resultat = await client.get(f"{BASE}/calendars", headers=JETON_SESSION, params={"account_id": compte_id})
        assert resultat.status_code == 200, resultat.text
        agenda, = resultat.json()
        agendas.append(agenda["id"])
        resultat = await client.get(f"{BASE}/events", headers=JETON_SESSION, params={
            **PERIODE, "calendar_id": agenda["id"], "account_id": compte_id,
        })
        assert resultat.status_code == 200, resultat.text
    async with sessions() as session:
        compte = await session.get(EmailAccount, pro)
        assert compte.refresh_token != "rotation-fictive"
        assert decrypt_value(compte.refresh_token) == "rotation-fictive"

    total = len(appels)
    deconnexion = await client.delete(f"/api/email/auth/disconnect/{pro}", headers=JETON_SESSION)
    assert deconnexion.status_code == 200, deconnexion.text
    assert len(appels) == total
    async with sessions() as session:
        assert await session.get(Calendar, agendas[0]) is None
        assert await session.get(Calendar, agendas[1]) is not None
