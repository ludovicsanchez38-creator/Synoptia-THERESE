"""0.93 (Plateau, passe 8) : « C'est quoi mon programme ? » avec deux agendas : « choisis-en un dans le panneau Agenda »."""
from datetime import datetime

from app.services.workspace_tools import _create_calendar_event, _list_calendar_events


async def _agenda(client, nom, *evenements):
    r = await client.post("/api/calendar/calendars", params={"summary": nom, "timezone": "Europe/Paris", "provider_type": "local"})
    assert r.status_code in (200, 201), r.text
    agenda = r.json()["id"]
    for titre, jour in evenements:
        r = await client.post("/api/calendar/events", json={
            "calendar_id": agenda, "summary": titre, "start_datetime": f"{jour}T10:00:00", "end_datetime": f"{jour}T11:00:00", "timezone": "Europe/Paris"})
        assert r.status_code in (200, 201), r.text


SEMAINE = {"time_min": "2027-03-01T00:00:00", "time_max": "2027-03-08T00:00:00"}


async def test_les_deux_agendas_repondent_ensemble(client, db_session):
    await _agenda(client, "Perso", ("Dentiste", "2027-03-02"))
    await _agenda(client, "Pro", ("Visite du chantier", "2027-03-03"))
    await _agenda(client, "Vacances")
    lu = await _list_calendar_events(dict(SEMAINE), db_session)
    assert "Dentiste" in lu and "Visite du chantier" in lu and "« Vacances »" in lu.split("Rien sur cette période")[1]
    assert lu.index("Agenda « Perso »") < lu.index("Dentiste") < lu.index("Agenda « Pro »") < lu.index("Visite du chantier")


async def test_un_agenda_choisi_se_lit_seul(client, db_session):
    await _agenda(client, "Perso", ("Dentiste", "2027-03-02"))
    r = await client.post("/api/calendar/calendars", params={"summary": "Pro", "timezone": "Europe/Paris", "provider_type": "local"})
    lu = await _list_calendar_events({**SEMAINE, "calendar_id": r.json()["id"]}, db_session)
    assert "Dentiste" not in lu and "Aucun événement" in lu


async def test_ecrire_demande_toujours_dans_lequel(client, db_session):
    await _agenda(client, "Perso")
    await _agenda(client, "Pro")
    debut = datetime(2027, 3, 4, 9)
    lu = await _create_calendar_event({"summary": "Banque", "start": debut.isoformat(), "end": debut.replace(hour=10).isoformat()}, db_session)
    assert "Plusieurs agendas" in lu
