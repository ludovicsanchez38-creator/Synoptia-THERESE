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
