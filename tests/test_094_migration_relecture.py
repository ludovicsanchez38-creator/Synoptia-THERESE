"""j-factures-022, j-courrier-021. Portée des fiches, y compris au retour d'une ancienne version."""

import importlib.util
from pathlib import Path

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from app.models.database import completer_le_schema_094
from sqlalchemy import create_engine


@pytest.mark.parametrize("demarrage", [True, False])
def test_la_portee_est_facultative_et_ne_disparait_pas(tmp_path, demarrage):
    fichier = Path(__file__).parents[1] / "src/backend/alembic/versions/c094relecture.py"
    moteur = create_engine(f"sqlite:///{tmp_path / 'fiches.db'}")
    try:
        with moteur.begin() as conn, Operations.context(MigrationContext.configure(conn)):
            requete = conn.exec_driver_sql
            requete("CREATE TABLE memory_cards (id INTEGER PRIMARY KEY, title TEXT NOT NULL)")
            requete("INSERT INTO memory_cards VALUES (1, 'Atelier')")
            if demarrage:
                completer_le_schema_094(conn.connection)
                assert "relecture" in {c[1] for c in requete("PRAGMA table_info(memory_cards)")}
            spec = importlib.util.spec_from_file_location("c094relecture", fichier)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            module.upgrade()
            assert requete("SELECT title, relecture FROM memory_cards").all() == [("Atelier", None)]
            module.downgrade()
            assert [c[1] for c in requete("PRAGMA table_info(memory_cards)")] == ["id", "title"]
            module.upgrade()
            colonne = next(c for c in requete("PRAGMA table_info(memory_cards)") if c[1] == "relecture")
            assert colonne[2:5] == ("TEXT", 0, None)
            requete("INSERT INTO memory_cards VALUES (2, 'Tarifs', 'sujet'), (3, 'Ton', 'reponses')")
            module.upgrade()
            completer_le_schema_094(conn.connection)
            with pytest.raises(RuntimeError, match="relecture"):
                module.downgrade()
            assert requete("SELECT title, relecture FROM memory_cards ORDER BY id").all() == [
                ("Atelier", None), ("Tarifs", "sujet"), ("Ton", "reponses")]
    finally:
        moteur.dispose()
