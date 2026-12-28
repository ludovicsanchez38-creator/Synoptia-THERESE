"""Un agenda exporté d'ailleurs, avec une séance déplacée : elle était prise pour un doublon de sa série.

L'agenda gardait l'ancienne heure, la nouvelle n'y était pas, et l'import disait « 1 doublon ignoré ». Relecture du 28/12/2026."""
import pytest
from app.models.entities import Calendar

from tests.test_093_changer_depuis_la_conversation import ranger


def vevent(*lignes):
    return "\r\n".join(["BEGIN:VEVENT", *lignes, "END:VEVENT"])


SERIE = vevent("UID:yoga@exemple", "SUMMARY:Yoga", "DTSTART;TZID=Europe/Paris:20270104T180000", "DTEND;TZID=Europe/Paris:20270104T190000", "RRULE:FREQ=WEEKLY;BYDAY=MO")
DEPLACEE = vevent("UID:yoga@exemple", "SUMMARY:Yoga (déplacé)", "RECURRENCE-ID;TZID=Europe/Paris:20270111T180000",
                  "DTSTART;TZID=Europe/Paris:20270113T200000", "DTEND;TZID=Europe/Paris:20270113T210000")
ANNULEE = vevent("UID:yoga@exemple", "SUMMARY:Yoga", "RECURRENCE-ID:20270118T170000Z", "DTSTART:20270118T170000Z", "DTEND:20270118T180000Z", "STATUS:CANCELLED")
CONGES = vevent("UID:marche@exemple", "SUMMARY:Marché", "DTSTART;VALUE=DATE:20270106", "DTEND;VALUE=DATE:20270107", "RRULE:FREQ=WEEKLY")
MARCHE_DEPLACE = vevent("UID:marche@exemple", "SUMMARY:Marché de nuit", "RECURRENCE-ID;VALUE=DATE:20270113", "DTSTART;VALUE=DATE:20270115", "DTEND;VALUE=DATE:20270116")


@pytest.mark.parametrize("ordre", [(SERIE, DEPLACEE, ANNULEE, CONGES, MARCHE_DEPLACE), (MARCHE_DEPLACE, ANNULEE, DEPLACEE, CONGES, SERIE)], ids=["série d'abord", "exceptions d'abord"])
async def test_la_seance_deplacee_est_a_sa_nouvelle_heure(client, poste_a_paris, ordre):
    await ranger(Calendar(id="local", summary="Mon calendrier", provider="local", timezone="Europe/Paris"))
    fichier = "\r\n".join(["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Exemple//FR", *ordre, "END:VCALENDAR", ""]).encode()
    for tour in range(2):  # Le même fichier rangé deux fois n'ajoute rien.
        rendu = (await client.post("/api/calendar/import-ics", params={"calendar_id": "local"}, files={"file": ("agenda.ics", fichier, "text/calendar")})).json()
        assert (rendu["imported"], rendu["skipped"]) == ((4, 0) if tour == 0 else (0, 4)), rendu
    lus = (await client.get("/api/calendar/events", params={"calendar_id": "local", "time_min": "2027-01-04T00:00:00", "time_max": "2027-02-01T00:00:00"})).json()
    assert sorted((e["summary"], (e["start_datetime"] or e["start_date"])[:16]) for e in lus) == [
        ("Marché", "2027-01-06"), ("Marché", "2027-01-20"), ("Marché", "2027-01-27"), ("Marché de nuit", "2027-01-15"),
        ("Yoga", "2027-01-04T18:00"), ("Yoga", "2027-01-25T18:00"), ("Yoga (déplacé)", "2027-01-13T20:00")]


@pytest.mark.parametrize("local", [False, True])
async def test_reimporter_une_serie_sans_ecraser_une_retouche_locale(client, poste_a_paris, local):
    from app.models.database import get_session_context
    from app.models.entities import CalendarEvent

    await ranger(Calendar(id="local", summary="Mon calendrier", provider="local", timezone="Europe/Paris"))

    async def importer(*evenements):
        fichier = "\r\n".join(["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Exemple//FR", *evenements, "END:VCALENDAR", ""]).encode()
        return (await client.post("/api/calendar/import-ics", params={"calendar_id": "local"}, files={"file": ("agenda.ics", fichier, "text/calendar")})).json()

    assert (await importer(SERIE))["imported"] == 1
    if local:
        async with get_session_context() as session:
            yoga = await session.get(CalendarEvent, "yoga@exemple")
            yoga.start_datetime = yoga.start_datetime.replace(hour=17)
            await session.commit()
    bilan = await importer(DEPLACEE, SERIE)
    if local:
        assert "conservé" in bilan["message"] and "Yoga" in bilan["message"]
        assert bilan["imported"] == 0
    else:
        assert bilan["imported"] == 2
    async with get_session_context() as session:
        yoga = await session.get(CalendarEvent, "yoga@exemple")
        assert yoga.start_datetime.hour == (17 if local else 18)
        assert ("EXDATE" in yoga.recurrence) == (not local)
