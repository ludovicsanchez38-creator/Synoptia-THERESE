"""j-courrier-012. Les trois agendas distants sur doubles, jusqu’au contenu de l’écriture."""

import json
from copy import deepcopy
from datetime import UTC, datetime, time, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest
from app.models.entities import Calendar, EmailAccount
from app.services import calendar_service, workspace_tools
from app.services.calendar.caldav_provider import CalDAVProvider
from app.services.calendar.google_provider import GoogleCalendarProvider
from app.services.calendar.microsoft_provider import MicrosoftCalendarProvider
from app.services.civil_time import PARIS
from caldav.elements import dav
from icalendar import Calendar as ICalendar

from tests.test_093_changer_depuis_la_conversation import confirmer, preparer, ranger
from tests.test_094_series_du_fil import DEBUT, DEMANDE, LUNDI, REGLE


async def installer(monkeypatch, fournisseur):
    nom = fournisseur.provider_name
    boite = None
    if nom != "caldav":
        boite = "boite"
        await ranger(EmailAccount(id=boite, email="agenda@exemple.test", provider="gmail" if nom == "google" else nom))
    await ranger(Calendar(id="vue", summary="Collectif", provider=nom, account_id=boite, remote_id="atelier"))
    workspace_tools.poser_ecran()
    monkeypatch.setattr(workspace_tools, "_provider_depuis_calendrier", AsyncMock(return_value=(fournisseur, "atelier", None)))


def instant(jour, heure=9):
    return datetime.combine(jour, time(heure), PARIS)


def google(jour, identifiant):
    return {
        "id": identifiant, "summary": "Réunion d’équipe", "etag": '"version-1"',
        "start": {"dateTime": instant(jour).isoformat(), "timeZone": "Europe/Paris"},
        "end": {"dateTime": instant(jour, 10).isoformat(), "timeZone": "Europe/Paris"},
        "attendees": [{"email": "lea@exemple.test", "responseStatus": "accepted"}],
        **({"recurrence": [REGLE]} if identifiant == "souche" else {"recurringEventId": "souche"}),
    }


@pytest.mark.parametrize("portee", ["jour", "serie"])
@pytest.mark.parametrize("jours", [0, 1])
async def test_google_conserve_les_invites_et_la_regle(client, poste_a_paris, monkeypatch, portee, jours):
    ecritures = []
    evenements = {"souche": google(DEBUT, "souche"), "lundi": google(LUNDI, "lundi")}

    def repondre(requete):
        nom = requete.url.path.split("/")[-1]
        assert "/calendars/atelier/events" in requete.url.path
        if requete.method == "GET":
            if nom == "events":
                assert requete.url.params["singleEvents"] == "true"
                return httpx.Response(200, json={"items": [evenements["lundi"]]})
            return httpx.Response(200, json=evenements[nom])
        assert requete.method == "PUT" and requete.headers["If-Match"] == '"version-1"'
        ecritures.append((nom, json.loads(requete.content)))
        return httpx.Response(200, json=ecritures[0][1])

    async with httpx.AsyncClient(transport=httpx.MockTransport(repondre)) as http:
        monkeypatch.setattr(calendar_service, "get_http_client", AsyncMock(return_value=http))
        await installer(monkeypatch, GoogleCalendarProvider("essai"))
        carte = await preparer(**DEMANDE, date=str(LUNDI + timedelta(days=jours)))
        assert "participant" in carte["a_savoir"] and not ecritures
        recu = await confirmer({**carte, "_portee_rendez_vous": portee})
        assert recu["success"], recu
    (cible, corps), = ecritures
    assert cible == ("lundi" if portee == "jour" else "souche")
    assert corps["attendees"] == evenements[cible]["attendees"]
    jour = (LUNDI if portee == "jour" else DEBUT) + timedelta(days=jours)
    assert datetime.fromisoformat(corps["start"]["dateTime"]) == instant(jour, 11)
    assert datetime.fromisoformat(corps["end"]["dateTime"]) == instant(jour, 12)
    if portee == "serie":
        assert "BYDAY=" + ("TU" if jours else "MO") in corps["recurrence"][0]
    else:
        assert "recurrence" not in corps


def outlook(jour, identifiant):
    def horaire(heure):
        return {"dateTime": instant(jour, heure).astimezone(UTC).replace(tzinfo=None).isoformat(), "timeZone": "UTC"}

    return {
        "id": identifiant, "subject": "Réunion d’équipe", "@odata.etag": '"version-1"',
        "start": horaire(9), "end": horaire(10), "originalStartTimeZone": "Romance Standard Time",
        **({"type": "seriesMaster", "recurrence": {
            "pattern": {"type": "weekly", "interval": 1, "daysOfWeek": ["monday"], "firstDayOfWeek": "monday"},
            "range": {"type": "numbered", "startDate": str(DEBUT), "numberOfOccurrences": 8, "recurrenceTimeZone": "Romance Standard Time"},
        }} if identifiant == "souche" else {"type": "occurrence", "seriesMasterId": "souche"}),
    }


@pytest.mark.parametrize("portee", ["jour", "serie"])
@pytest.mark.parametrize("jours", [0, 1])
async def test_outlook_vise_le_bon_identifiant_et_garde_le_fuseau(client, poste_a_paris, monkeypatch, portee, jours):
    ecritures = []
    evenements = {"souche": outlook(DEBUT, "souche"), "lundi": outlook(LUNDI, "lundi")}

    async def repondre(methode, chemin, **options):
        nom = chemin.split("/")[-1]
        assert chemin.startswith("/me/calendars/atelier/")
        if methode == "GET":
            return {"value": [evenements["lundi"]]} if nom == "calendarView" else deepcopy(evenements[nom])
        assert methode == "PATCH" and options["version"] == '"version-1"'
        ecritures.append((nom, options["corps"]))
        return {**evenements[nom], **options["corps"]}

    fournisseur = MicrosoftCalendarProvider("essai")
    monkeypatch.setattr(fournisseur._graph, "objet", repondre)
    await installer(monkeypatch, fournisseur)
    carte = await preparer(**DEMANDE, date=str(LUNDI + timedelta(days=jours)))
    assert not ecritures
    recu = await confirmer({**carte, "_portee_rendez_vous": portee})
    assert recu["success"], recu
    (cible, corps), = ecritures
    assert cible == ("lundi" if portee == "jour" else "souche")
    jour = (LUNDI if portee == "jour" else DEBUT) + timedelta(days=jours)
    for champ, heure in (("start", 11), ("end", 12)):
        horaire = corps[champ]
        assert horaire["timeZone"] in (("Europe/Paris", "Romance Standard Time") if portee == "serie" else ("UTC",))
        zone = UTC if horaire["timeZone"] == "UTC" else PARIS
        assert datetime.fromisoformat(horaire["dateTime"]).replace(tzinfo=zone) == instant(jour, heure)
    if jours and portee == "serie":
        assert corps["recurrence"]["pattern"]["daysOfWeek"] == ["tuesday"]
        assert corps["recurrence"]["range"]["startDate"] == str(jour)
        assert corps["recurrence"]["range"]["numberOfOccurrences"] == 8
    elif portee == "jour":
        assert "recurrence" not in corps


def bloc(jour, statut):
    return (
        "BEGIN:VEVENT\r\nUID:souche\r\nSUMMARY:Réunion d’équipe\r\n"
        f"DTSTART;TZID=Europe/Paris:{jour:%Y%m%d}T090000\r\nDTEND;TZID=Europe/Paris:{jour:%Y%m%d}T100000\r\n"
        f"{statut}\r\nBEGIN:VALARM\r\nACTION:DISPLAY\r\nTRIGGER:-PT10M\r\nEND:VALARM\r\nEND:VEVENT\r\n"
    )


def ressource(contenu):
    return "BEGIN:VCALENDAR\r\nVERSION:2.0\r\n" + contenu + "END:VCALENDAR\r\n"


async def caldav(monkeypatch, statut=204, exception=""):
    ecritures = []

    def appliquer(url, donnees, entetes):
        assert entetes["If-Match"] == '"version-1"'
        ecritures.append(ICalendar.from_ical(donnees).walk("VEVENT"))
        return SimpleNamespace(status=statut)

    evenement = SimpleNamespace(
        data=ressource(exception + bloc(DEBUT, REGLE)), client=SimpleNamespace(put=appliquer),
        props={dav.GetEtag().tag: '"version-1"'}, load=lambda: None, url="https://agenda.exemple.test/cal.ics",
    )
    occurrence = bloc(LUNDI, f"RECURRENCE-ID;TZID=Europe/Paris:{LUNDI:%Y%m%d}T090000")
    agenda = SimpleNamespace(id="atelier", url="atelier", event_by_uid=lambda uid: evenement,
                             date_search=lambda **kwargs: [SimpleNamespace(data=ressource(occurrence))])
    fournisseur = CalDAVProvider(url="https://agenda.exemple.test", username="essai", password="essai")
    monkeypatch.setattr(fournisseur, "_get_principal", lambda: SimpleNamespace(calendars=lambda: [agenda]))
    await installer(monkeypatch, fournisseur)
    return evenement, ecritures


@pytest.mark.parametrize("portee", ["jour", "serie"])
@pytest.mark.parametrize("jours", [0, 1])
async def test_caldav_une_seule_ecriture_avec_la_bonne_date_originale(client, poste_a_paris, monkeypatch, portee, jours):
    _, ecritures = await caldav(monkeypatch)
    carte = await preparer(**DEMANDE, date=str(LUNDI + timedelta(days=jours)))
    assert not ecritures
    recu = await confirmer({**carte, "_portee_rendez_vous": portee})
    assert recu["success"], recu
    (blocs,) = ecritures
    assert all(str(b["uid"]) == "souche" and len(b.walk("VALARM")) == 1 for b in blocs)
    if portee == "jour":
        assert len(blocs) == 2
        souche, copie = blocs
        assert souche["dtstart"].dt == instant(DEBUT)
        assert copie["recurrence-id"].dt == instant(LUNDI) and "rrule" not in copie
        assert copie["dtstart"].dt == instant(LUNDI + timedelta(days=jours), 11)
        assert copie["dtend"].dt == instant(LUNDI + timedelta(days=jours), 12)
    else:
        (souche,) = blocs
        assert souche["dtstart"].dt == instant(DEBUT + timedelta(days=jours), 11)
        assert souche["rrule"]["BYDAY"] == ["TU" if jours else "MO"]
        assert str(souche["rrule"]["COUNT"][0]) == "8"


async def test_caldav_ne_remplace_pas_une_autre_exception(client, poste_a_paris, monkeypatch):
    hier = LUNDI - timedelta(weeks=1)
    autre = bloc(hier, f"RECURRENCE-ID;TZID=Europe/Paris:{hier:%Y%m%d}T090000")
    _, ecritures = await caldav(monkeypatch, exception=autre)
    carte = await preparer(**DEMANDE)
    assert (await confirmer({**carte, "_portee_rendez_vous": "jour"}))["success"]
    (blocs,) = ecritures
    assert len(blocs) == 3 and blocs[0]["dtstart"].dt == instant(hier)


async def test_caldav_conflit_de_version_sans_seconde_ecriture(client, poste_a_paris, monkeypatch):
    _, ecritures = await caldav(monkeypatch, statut=412)
    carte = await preparer(**DEMANDE)
    assert not (await confirmer({**carte, "_portee_rendez_vous": "jour"}))["success"]
    assert len(ecritures) == 1


@pytest.mark.parametrize("portee", ["jour", "serie"])
async def test_google_changement_entre_la_relecture_et_le_put(client, poste_a_paris, monkeypatch, portee):
    lectures = []
    evenements = {"souche": google(DEBUT, "souche"), "lundi": google(LUNDI, "lundi")}
    ecritures = []

    def repondre(requete):
        nom = requete.url.path.split("/")[-1]
        if requete.method != "GET":
            ecritures.append(nom)
            return httpx.Response(412)
        lectures.append(nom)
        if nom == "events":
            return httpx.Response(200, json={"items": [evenements["lundi"]]})
        resultat = deepcopy(evenements[nom])
        if lectures.count("events") == 2:
            resultat["etag"] = '"version-2"'
        return httpx.Response(200, json=resultat)

    async with httpx.AsyncClient(transport=httpx.MockTransport(repondre)) as http:
        monkeypatch.setattr(calendar_service, "get_http_client", AsyncMock(return_value=http))
        await installer(monkeypatch, GoogleCalendarProvider("essai"))
        carte = await preparer(**DEMANDE)
        resultat = await confirmer({**carte, "_portee_rendez_vous": portee})
        assert not resultat["success"] and "changé" in resultat["message"]
        assert not ecritures and lectures.count("events") == 2


async def test_caldav_sans_version_ou_client_aucune_ecriture(client, poste_a_paris, monkeypatch):
    evenement, ecritures = await caldav(monkeypatch)
    carte = await preparer(**DEMANDE)
    evenement.client = None
    retour = await confirmer({**carte, "_portee_rendez_vous": "jour"})
    assert not retour["success"] and "vérifie" in retour["message"].lower()
    evenement.props = {}
    retour = await confirmer({**carte, "_portee_rendez_vous": "serie"})
    assert not retour["success"] and not ecritures


async def test_aucun_choix_global_sur_une_exception_non_deplacable(client, poste_a_paris, monkeypatch):
    autre = bloc(DEBUT + timedelta(weeks=1), f"RECURRENCE-ID;TZID=Europe/Paris:{DEBUT:%Y%m%d}T090000")
    _, ecritures = await caldav(monkeypatch, exception=autre)
    carte = await preparer(**DEMANDE)
    assert "limite" in carte["_choix_serie"] and "ensemble" not in carte["_choix_serie"]
    assert not (await confirmer({**carte, "_portee_rendez_vous": "serie"}))["success"]
    assert not ecritures


def test_caldav_une_ressource_sans_evenement_est_refusee():
    fournisseur = CalDAVProvider(url="https://agenda.exemple.test", username="essai", password="essai")
    with pytest.raises(ValueError, match="VEVENT"):
        fournisseur._caldav_event_to_dto(SimpleNamespace(data=ressource("")), "atelier")
