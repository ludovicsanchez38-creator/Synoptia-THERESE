"""Un fichier d'agenda corrigé ne doit ni doubler la séance ni défaire un déplacement local."""
import sqlite3
from contextlib import closing
from datetime import datetime

import pytest
from app.models.database import apply_adhoc_migrations, get_session_context
from app.models.entities import Calendar, CalendarEvent

from tests.test_093_changer_depuis_la_conversation import ranger
from tests.test_094_import_ics_seance_deplacee import ANNULEE, DEPLACEE, SERIE, vevent


async def importer(client, *contenu, invitation=False):
    corps = "\r\n".join(["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Atelier//FR", *contenu, "END:VCALENDAR", ""])
    reponse = await client.post("/api/calendar/import-ics", params={"calendar_id": "local", "invitation": invitation},
                                files={"file": ("atelier.ics", corps.encode(), "text/calendar")})
    assert reponse.status_code == 200
    return reponse.json()


def visite(jour):
    return vevent("UID:zoe@exemple", "SUMMARY:Zoé", f"DTSTART:202701{jour}T090000", f"DTEND:202701{jour}T100000")


def test_une_ancienne_base_ne_recoit_pas_de_fausse_reference(tmp_path):
    chemin = tmp_path / "agenda.db"
    with closing(sqlite3.connect(chemin)) as base:
        base.execute("CREATE TABLE calendar_events (id TEXT PRIMARY KEY, summary TEXT)")
        base.execute("INSERT INTO calendar_events VALUES ('visite', 'Zoé')")
        base.commit()
    apply_adhoc_migrations(chemin)
    apply_adhoc_migrations(chemin)
    with closing(sqlite3.connect(chemin)) as base:
        assert base.execute("SELECT id, summary, empreinte_ics FROM calendar_events").fetchall() == [("visite", "Zoé", None)]


@pytest.mark.parametrize("cas", ["déplacement", "retouche locale", "invitation"])
async def test_le_meme_rendez_vous_reimporte(client, poste_a_paris, cas):
    await ranger(Calendar(id="local", summary="Mon calendrier", provider="local", timezone="Europe/Paris"))
    assert (await importer(client, visite("05")))["imported"] == 1
    if cas == "retouche locale":
        async with get_session_context() as session:
            local = await session.get(CalendarEvent, "zoe@exemple")
            local.start_datetime = datetime(2027, 1, 6, 9)
            local.end_datetime = datetime(2027, 1, 6, 10)
            await session.commit()
    resultat = await importer(client, visite("07"), invitation=cas == "invitation")
    async with get_session_context() as session:
        relu = await session.get(CalendarEvent, "zoe@exemple")
        jour = {"déplacement": 7, "retouche locale": 6, "invitation": 5}[cas]
        assert relu.start_datetime == datetime(2027, 1, jour, 9)
        assert relu.end_datetime == datetime(2027, 1, jour, 10)
    if cas == "déplacement":
        assert "mis à jour" in resultat["message"]
        assert (await importer(client, visite("07")))["skipped"] == 1
    elif cas == "retouche locale":
        assert "conservé" in resultat["message"]


async def test_la_serie_reimportee_perd_ses_anciennes_seances(client, poste_a_paris):
    await ranger(Calendar(id="local", summary="Mon calendrier", provider="local", timezone="Europe/Paris"))
    await importer(client, SERIE)
    await importer(client, DEPLACEE, SERIE, ANNULEE)
    lus = (await client.get("/api/calendar/events", params={"calendar_id": "local", "time_min": "2027-01-04T00:00:00",
                                                           "time_max": "2027-02-01T00:00:00"})).json()
    assert sorted(e["start_datetime"][:16] for e in lus) == ["2027-01-04T18:00", "2027-01-13T20:00", "2027-01-25T18:00"]
