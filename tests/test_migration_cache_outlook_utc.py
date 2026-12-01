"""Les heures murales restent lisibles après la migration du cache Outlook."""

import sqlite3
from contextlib import closing

import pytest
import sqlcipher3
from app.models import database
from app.services import encryption


@pytest.mark.parametrize("chiffree", [False, True], ids=["sqlite", "sqlcipher"])
@pytest.mark.parametrize("colonne_presente", [None, "start_datetime_utc", "end_datetime_utc"])
def test_migration_des_instants_outlook(tmp_path, monkeypatch, chiffree, colonne_presente):
    chemin = tmp_path / "agenda.db"
    monkeypatch.setattr(encryption, "get_db_key_hex", lambda: "17" * 32)
    ouvrir = sqlcipher3.connect if chiffree else sqlite3.connect
    avec_utc = "2026-10-25 01:25:00"

    with closing(ouvrir(str(chemin))) as connexion:
        if chiffree:
            assert connexion.execute("PRAGMA cipher_version").fetchone()[0]
            connexion.execute(database._db_key_pragma())
        connexion.execute("CREATE TABLE calendar_events (id TEXT PRIMARY KEY, start_datetime DATETIME)")
        connexion.execute("INSERT INTO calendar_events VALUES (?, ?)", ("visite", "2026-10-25 02:25:00"))
        if colonne_presente:
            connexion.execute(f"ALTER TABLE calendar_events ADD COLUMN {colonne_presente} DATETIME")
            connexion.execute(f"UPDATE calendar_events SET {colonne_presente} = ?", (avec_utc,))
        connexion.commit()

    for _ in range(2):
        database.apply_adhoc_migrations(chemin)
        assert database.db_is_encrypted(chemin) == chiffree
        with closing(database.db_connect(chemin)) as connexion:
            colonnes = {ligne[1]: ligne for ligne in connexion.execute("PRAGMA table_info(calendar_events)")}
            attendues = ("start_datetime_utc", "end_datetime_utc")
            assert set(attendues) <= colonnes.keys()
            assert all(colonnes[nom][3] == 0 for nom in attendues)
            assert connexion.execute(
                "SELECT start_datetime, start_datetime_utc, end_datetime_utc FROM calendar_events WHERE id = ?",
                ("visite",),
            ).fetchone() == (
                "2026-10-25 02:25:00",
                avec_utc if colonne_presente == "start_datetime_utc" else None,
                avec_utc if colonne_presente == "end_datetime_utc" else None,
            )
