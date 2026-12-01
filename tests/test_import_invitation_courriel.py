import asyncio

import pytest

ICS = (
    "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//THERESE//Essai//FR\r\n"
    "METHOD:REQUEST\r\nBEGIN:VEVENT\r\nUID:rendez-vous@example.test\r\n"
    "DTSTAMP:20261130T100000Z\r\nDTSTART:20261202T090000Z\r\nDURATION:PT45M\r\n"
    "SUMMARY:Revue de devis\r\nLOCATION:Atelier\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n"
)


def _fichier(calendrier=ICS):
    return {"file": ("invitation.ics", calendrier.encode(), "text/calendar")}


@pytest.mark.asyncio
async def test_apercu_sans_ecriture_puis_import_dans_l_agenda_choisi(client):
    vide = await client.get("/api/calendar/calendars?provider=local&create_default=false")
    assert vide.json() == []
    apercu = await client.post("/api/calendar/import-ics/preview", files=_fichier())
    assert apercu.status_code == 200, apercu.text
    assert apercu.json() == {
        "summary": "Revue de devis", "location": "Atelier",
        "start": "2026-12-02T10:00:00", "end": "2026-12-02T10:45:00",
        "all_day": False, "recurring": False,
    }
    toujours_vide = await client.get("/api/calendar/calendars?provider=local&create_default=false")
    assert toujours_vide.json() == []

    agendas = []
    for nom in ("Personnel", "Terrain"):
        creation = await client.post("/api/calendar/calendars", json={"summary": nom, "provider_type": "local"})
        agendas.append(creation.json()["id"])
    url = f"/api/calendar/import-ics?invitation=true&calendar_id={agendas[1]}"
    reponses = await asyncio.gather(*(
        asyncio.to_thread(client.post, url, files=_fichier()) for _ in range(2)
    ))
    assert all(reponse.status_code == 200 for reponse in reponses), [r.text for r in reponses]
    assert sorted(reponse.json()["imported"] for reponse in reponses) == [0, 1]
    assert (await client.get(f"/api/calendar/events?calendar_id={agendas[0]}")).json() == []
    evenements = (await client.get(f"/api/calendar/events?calendar_id={agendas[1]}")).json()
    assert [evenement["summary"] for evenement in evenements] == ["Revue de devis"]
    assert evenements[0]["end_datetime"].startswith("2026-12-02T10:45:00")


@pytest.mark.asyncio
async def test_agenda_annonce_et_journees_entieres(client):
    contenu = ICS.replace("DTSTART:20261202T090000Z\r\nDURATION:PT45M",
                         "DTSTART;VALUE=DATE:20261202\r\nDURATION:P2D")
    apercu = await client.post("/api/calendar/import-ics/preview", files=_fichier(contenu))
    assert apercu.status_code == 200, apercu.text
    assert (apercu.json()["start"], apercu.json()["end"]) == ("2026-12-02", "2026-12-03")
    assert apercu.json()["all_day"] is True

    creation = await client.post("/api/calendar/calendars", json={"summary": "Autre", "provider_type": "local"})
    assert creation.status_code == 200, creation.text
    url = "/api/calendar/import-ics?invitation=true"
    initial = await client.post(url, files=_fichier(contenu))
    assert initial.status_code == 200, initial.text
    assert initial.json()["calendar_name"] == "Mon calendrier"
    assert initial.json()["calendar_id"] != creation.json()["id"]
    rejeu = await client.post(url, files=_fichier(contenu))
    assert rejeu.json()["calendar_id"] == initial.json()["calendar_id"]
    assert rejeu.json()["skipped"] == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("contenu, message", [
    ("invalide", "Fichier ICS invalide, impossible de le lire."),
    (
        ICS.replace("METHOD:REQUEST", "METHOD:CANCEL"),
        "Ce message iCal n’est pas une invitation à ajouter.",
    ),
    (
        ICS.replace("SUMMARY:", "RECURRENCE-ID:20261202T090000Z\r\nSUMMARY:"),
        "Ce fichier doit décrire un rendez-vous ou une série entière.",
    ),
    (
        ICS.replace("UID:rendez-vous@example.test\r\n", ""),
        "Cette invitation ne contient pas d’identifiant ou de date de début.",
    ),
], ids=["texte", "annulation", "occurrence-seule", "uid-absent"])
async def test_une_invitation_inexploitable_ne_peut_pas_etre_importee(client, contenu, message):
    for route in ("/api/calendar/import-ics/preview", "/api/calendar/import-ics?invitation=true"):
        reponse = await client.post(route, files=_fichier(contenu))
        assert reponse.status_code == 400, reponse.text
        assert reponse.json()["message"] == message
    assert (await client.get("/api/calendar/calendars?create_default=false")).json() == []


def _avec_horaires(debut: str, fin: str, regle: str = "") -> str:
    bloc = f"{debut}\r\n{fin}"
    if regle:
        bloc += f"\r\n{regle}"
    return ICS.replace("DTSTART:20261202T090000Z\r\nDURATION:PT45M", bloc)


@pytest.mark.parametrize(("debut", "duree", "heures"), [
    ("20260329T023000", "PT1H", ("2026-03-29T03:30:00", "2026-03-29T04:30:00")),
    ("20260329T013000", "PT2H", ("2026-03-29T01:30:00", "2026-03-29T04:30:00")),
    ("20260328T120000", "P1D", ("2026-03-28T12:00:00", "2026-03-29T12:00:00")),
], ids=["heure-inexistante", "heures-ecoulees", "jour-civil"])
async def test_invitation_au_saut_de_mars(client, debut, duree, heures):
    contenu = _avec_horaires(f"DTSTART;TZID=Europe/Paris:{debut}", f"DURATION:{duree}")
    apercu = await client.post("/api/calendar/import-ics/preview", files=_fichier(contenu))
    assert apercu.status_code == 200, apercu.text
    assert (apercu.json()["start"], apercu.json()["end"]) == heures
    assert (await client.get("/api/calendar/calendars?create_default=false")).json() == []

    ajout = await client.post("/api/calendar/import-ics?invitation=true", files=_fichier(contenu))
    assert ajout.status_code == 200, ajout.text
    agenda = ajout.json()["calendar_id"]
    relecture = await client.get(f"/api/calendar/events?calendar_id={agenda}")
    assert relecture.status_code == 200, relecture.text
    evenement, = relecture.json()
    assert tuple(evenement[cle][:19] for cle in ("start_datetime", "end_datetime")) == heures


@pytest.mark.parametrize(("debut", "fin", "regle", "message"), [
    ("DTSTART:20261025T004500Z", "DTEND:20261025T011500Z", "", "seconde occurrence"),
    ("DTSTART;TZID=Exemple/Inconnu:20260304T090000", "DURATION:PT1H", "", "fuseau horaire inconnu"),
    (
        "DTSTART;TZID=America/New_York:20260304T090000", "DURATION:PT1H", "RRULE:FREQ=WEEKLY;COUNT=4",
        "conserver les horaires de cette série",
    ),
    (
        "DTSTART:20260318T140000Z", "DURATION:PT1H", "RRULE:FREQ=WEEKLY;COUNT=4",
        "conserver les horaires de cette série",
    ),
    (
        "DTSTART;TZID=Europe/Paris:20260329T023000", "DURATION:PT1H", "RRULE:FREQ=WEEKLY;COUNT=2",
        "conserver les horaires de cette série",
    ),
    (
        "DTSTART;TZID=Europe/Paris:20260329T013000", "DURATION:PT2H", "RRULE:FREQ=WEEKLY;COUNT=2",
        "conserver les horaires de cette série",
    ),
], ids=["heure-repetee", "fuseau-inconnu", "serie-new-york", "serie-utc", "serie-saut", "serie-duree"])
async def test_invitation_refuse_un_horaire_que_l_agenda_ne_peut_pas_conserver(client, debut, fin, regle, message):
    fichier = _fichier(_avec_horaires(debut, fin, regle))
    for route in ("/api/calendar/import-ics/preview", "/api/calendar/import-ics?invitation=true"):
        reponse = await client.post(route, files=fichier)
        assert reponse.status_code == 400, reponse.text
        assert message in reponse.json()["message"]
    assert (await client.get("/api/calendar/calendars?create_default=false")).json() == []


async def test_la_serie_parisienne_outlook_garde_son_heure(client):
    contenu = _avec_horaires(
        "DTSTART;TZID=Romance Standard Time:20260325T090000", "DURATION:PT1H", "RRULE:FREQ=WEEKLY;COUNT=2",
    )
    ajout = await client.post("/api/calendar/import-ics?invitation=true", files=_fichier(contenu))
    assert ajout.status_code == 200, ajout.text
    relecture = await client.get("/api/calendar/events", params={
        "calendar_id": ajout.json()["calendar_id"], "time_min": "2026-03-24", "time_max": "2026-04-04",
    })
    assert relecture.status_code == 200, relecture.text
    assert [ligne["start_datetime"] for ligne in relecture.json()] == [
        "2026-03-25T09:00:00+01:00", "2026-04-01T09:00:00+02:00",
    ]
