"""0.93 : une base 0.92 reçoit les deux migrations, dans l'ordre, sans rien perdre."""

import importlib.util
import sqlite3
from contextlib import closing
from pathlib import Path

import app.models.entities_agents  # noqa: F401 - les tables se déclarent à l'import
import app.models.entities_sync  # noqa: F401
import app.models.processing  # noqa: F401
import app.services.audit  # noqa: F401
import pytest
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory
from app.models.database import (
    ALEMBIC_HEAD_REVISION,
    SUIVI_REPONSE_COLUMN_DEFINITIONS,
    apply_adhoc_migrations,
    ensure_alembic_stamp,
)
from app.models.entities import Contact
from sqlalchemy import create_engine
from sqlmodel import Session, SQLModel

BACKEND = Path(__file__).parent.parent / "src" / "backend"
VERSIONS = BACKEND / "alembic" / "versions"
NOUVELLES_TABLES = ("programmations", "origines_documentaires")


def _colonnes(conn: sqlite3.Connection, table: str) -> set[str]:
    return {ligne[1] for ligne in conn.execute(f"PRAGMA table_info({table})")}


@pytest.fixture
def base_092(tmp_path: Path) -> Path:
    """Le schéma de la 0.92, estampillé c092fil, avec une fiche déjà enregistrée."""
    base = tmp_path / "therese.db"
    moteur = create_engine(f"sqlite:///{base}")
    SQLModel.metadata.create_all(moteur)
    with Session(moteur) as session:
        session.add(Contact(first_name="Alix"))
        session.commit()
    moteur.dispose()
    apply_adhoc_migrations(base)
    with closing(sqlite3.connect(base)) as conn:
        for table in NOUVELLES_TABLES:
            conn.execute(f"DROP TABLE {table}")
        for colonne in SUIVI_REPONSE_COLUMN_DEFINITIONS:
            conn.execute(f"ALTER TABLE email_follow_ups DROP COLUMN {colonne}")
        conn.execute("ALTER TABLE email_messages DROP COLUMN in_reply_to")
        conn.execute("DROP TABLE IF EXISTS alembic_version")
        conn.execute("CREATE TABLE alembic_version (version_num VARCHAR(32) PRIMARY KEY)")
        conn.execute("INSERT INTO alembic_version VALUES ('c092fil')")
        conn.commit()
    return base


def _verifier_le_schema(base: Path) -> None:
    with closing(sqlite3.connect(base)) as conn:
        for table in (*NOUVELLES_TABLES, "email_follow_ups", "email_messages"):
            attendues = set(SQLModel.metadata.tables[table].columns.keys())
            assert attendues <= _colonnes(conn, table), table
        assert conn.execute("SELECT first_name FROM contacts").fetchall() == [("Alix",)]


def test_une_seule_tete_et_le_courrier_avant_les_documents() -> None:
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "alembic"))
    scripts = ScriptDirectory.from_config(cfg)
    assert scripts.get_heads() == [ALEMBIC_HEAD_REVISION] == ["c094echeance"]
    assert scripts.get_revision(ALEMBIC_HEAD_REVISION).down_revision == "c094annee"
    assert scripts.get_revision("c094annee").down_revision == "c094relecture"
    assert scripts.get_revision("c094relecture").down_revision == "c094numero"
    assert scripts.get_revision("c094numero").down_revision == "c094solde"
    assert scripts.get_revision("c094solde").down_revision == "c094iban"
    assert scripts.get_revision("c094iban").down_revision == "c094reglements"
    assert scripts.get_revision("c094reglements").down_revision == "c094envoipdf"
    assert scripts.get_revision("c094envoipdf").down_revision == "c093origine"
    chaine = [revision.revision for revision in scripts.iterate_revisions("c093origine", "c092fil")]
    assert chaine == ["c093origine", "c093quotidien"]


def test_les_deux_migrations_montent_et_redescendent_sur_une_base_092(base_092: Path) -> None:
    modules = []
    for fichier in ("c093quotidien.py", "c093origine_fiches_apres_document.py"):
        spec = importlib.util.spec_from_file_location(fichier[:-3], VERSIONS / fichier)
        assert spec and spec.loader
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        modules.append(module)
    moteur = create_engine(f"sqlite:///{base_092}")

    def jouer(sens: str, ordre: list) -> None:
        with moteur.begin() as conn, Operations.context(MigrationContext.configure(conn)):
            for module in ordre:
                getattr(module, sens)()

    try:
        jouer("upgrade", modules)
        _verifier_le_schema(base_092)
        jouer("downgrade", modules[::-1])
        with closing(sqlite3.connect(base_092)) as conn:
            assert not any(_colonnes(conn, table) for table in NOUVELLES_TABLES)
            assert "in_reply_to" not in _colonnes(conn, "email_messages")
            assert not set(SUIVI_REPONSE_COLUMN_DEFINITIONS) & _colonnes(conn, "email_follow_ups")
        jouer("upgrade", modules)
        _verifier_le_schema(base_092)
    finally:
        moteur.dispose()


def test_une_base_092_n_est_jamais_declaree_a_jour_sans_ses_nouveautes(base_092: Path) -> None:
    """L'estampille seule, sans les compléments du démarrage, sautait les deux migrations."""
    ensure_alembic_stamp(base_092)
    with closing(sqlite3.connect(base_092)) as conn:
        assert conn.execute("SELECT version_num FROM alembic_version").fetchone() == (ALEMBIC_HEAD_REVISION,)
    _verifier_le_schema(base_092)
