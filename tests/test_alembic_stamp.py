"""US-015 : voie de migration unique (Alembic branché).

Avant : deux mécanismes concurrents (create_all + ALTER ad-hoc au boot, et
Alembic jamais appliqué). Une DB legacy n'avait pas d'alembic_version :
`make db-migrate` y échouait en tentant de recréer des tables existantes.
Désormais : init_db estampille la DB à la tête (le bootstrap l'amène AU
schéma courant), et env.py fait le même pré-vol pour les DB legacy.
"""
import os
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path

import pytest
from app.models.database import (
    ALEMBIC_HEAD_REVISION,
    ensure_alembic_stamp,
)

BACKEND = Path(__file__).parent.parent / "src" / "backend"
BOARD_HISTORY_COLUMNS = ("web_sources", "synthesis_usage", "fil_debat")
ATELIER_HISTORY_COLUMNS = (
    "run_phase",
    "plan",
    "test_results",
    "explanation",
    "events",
    "agent_outputs",
    "base_branch",
    "commit_hash",
)


def _read_stamp(db_path: Path) -> str | None:
    # db_connect : la DB peut être CHIFFRÉE (depuis la revue adversariale,
    # make db-migrate sur dossier vierge crée une DB chiffrée d'office)
    from app.models.database import db_connect

    with db_connect(db_path) as conn:
        row = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='alembic_version'"
        ).fetchone()
        if row is None:
            return None
        return conn.execute("SELECT version_num FROM alembic_version").fetchone()[0]


def _make_legacy_db(db_path: Path) -> None:
    """DB « legacy » minimale : tables métier présentes, pas d'alembic_version."""
    with closing(sqlite3.connect(str(db_path))) as conn:
        conn.execute("CREATE TABLE contacts (id VARCHAR PRIMARY KEY, first_name VARCHAR)")
        conn.commit()




def _creer_tables_sync_reelles(db_path: Path) -> None:
    """Les tables sync au VRAI schéma, dérivées des modèles - la preuve
    d'ensure_alembic_stamp exige désormais toutes leurs colonnes."""
    import app.models.entities_sync  # noqa: F401
    from sqlalchemy import create_engine
    from sqlmodel import SQLModel

    engine = create_engine(f"sqlite:///{db_path}")
    try:
        with engine.begin() as conn:
            # B-1766 : SQLite ne démarre pas sa transaction sur le DDL.
            # Sans BEGIN réel, chaque table/index est validé séparément.
            conn.exec_driver_sql("BEGIN")
            SQLModel.metadata.create_all(conn, tables=[
                SQLModel.metadata.tables[t]
                for t in (
                    "project_sync_roots", "project_sync_entries",
                    "sync_plans", "sync_operations",
                )
            ])
    finally:
        engine.dispose()


def _creer_tables_planning_reelles(db_path: Path) -> None:
    """La preuve de tête P-039 couvre les cinq tables et toutes leurs colonnes."""
    from sqlalchemy import create_engine
    from sqlmodel import SQLModel

    engine = create_engine(f"sqlite:///{db_path}")
    try:
        with engine.begin() as conn:
            conn.exec_driver_sql("BEGIN")
            SQLModel.metadata.create_all(
                conn,
                tables=[
                    SQLModel.metadata.tables[table]
                    for table in (
                        "task_schedules",
                        "task_dependencies",
                        "planning_resources",
                        "task_allocations",
                        "planning_snapshots",
                        "memory_cards",
                        "memory_card_uses",
                        "activities",
                        "cloud_consents",
                        "ai_generations",
                        "bot_receipts",
                        "email_local_drafts",
                    )
                ],
            )
    finally:
        engine.dispose()

def _make_patched_tracked_db(
    db_path: Path, missing_column: str | None = None, sans_date_d_envoi: bool = False,
) -> None:
    """Construit une DB ancienne dont les patches ad-hoc simulent le schéma head."""
    board_columns = [
        column
        for column in BOARD_HISTORY_COLUMNS
        if column != missing_column
    ]
    atelier_columns = [
        column
        for column in ATELIER_HISTORY_COLUMNS
        if column != missing_column
    ]
    with closing(sqlite3.connect(str(db_path))) as conn:
        conn.execute("CREATE TABLE contacts (id VARCHAR PRIMARY KEY)")
        conn.execute("CREATE TABLE variables (id VARCHAR PRIMARY KEY)")
        conn.execute(
            "CREATE TABLE board_decisions (id VARCHAR PRIMARY KEY, "
            + ", ".join(f"{column} TEXT" for column in board_columns)
            + ")"
        )
        conn.execute(
            "CREATE TABLE agent_tasks (id VARCHAR PRIMARY KEY, "
            + ", ".join(f"{column} TEXT" for column in atelier_columns)
            + ")"
        )
        conn.execute("CREATE TABLE alembic_version (version_num VARCHAR(32) PRIMARY KEY)")
        conn.execute("INSERT INTO alembic_version VALUES ('c3d4e5f6a7b8')")
        conn.commit()
    from app.models.entities import Invoice
    from sqlalchemy import create_engine

    moteur = create_engine(f"sqlite:///{db_path}")
    try:
        Invoice.__table__.create(moteur)
    finally:
        moteur.dispose()
    if sans_date_d_envoi:
        with closing(sqlite3.connect(db_path)) as conn:
            conn.execute("ALTER TABLE invoices DROP COLUMN sent_at")
            conn.commit()
    _creer_tables_sync_reelles(db_path)
    _creer_tables_planning_reelles(db_path)


def test_constante_epinglee_suit_la_vraie_tete():
    """ALEMBIC_HEAD_REVISION (épinglée pour l'app packagée) doit suivre la
    tête réelle de alembic/versions - sinon une nouvelle migration serait
    silencieusement ignorée par le stamp."""
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "alembic"))
    head = ScriptDirectory.from_config(cfg).get_current_head()
    assert head == ALEMBIC_HEAD_REVISION, (
        f"Tête Alembic réelle {head} != constante épinglée {ALEMBIC_HEAD_REVISION}. "
        "Mettre à jour ALEMBIC_HEAD_REVISION dans database.py après toute "
        "nouvelle migration."
    )


def test_stamp_db_legacy(tmp_path):
    db = tmp_path / "legacy.db"
    _make_legacy_db(db)
    ensure_alembic_stamp(db)
    assert _read_stamp(db) is None  # Le schéma minimal ne prouve pas la tête.


def test_stamp_idempotent_et_ne_regresse_pas(tmp_path):
    db = tmp_path / "tracked.db"
    _make_legacy_db(db)
    # DB déjà suivie par Alembic à une révision plus ancienne
    with closing(sqlite3.connect(str(db))) as conn:
        conn.execute("CREATE TABLE alembic_version (version_num VARCHAR(32) PRIMARY KEY)")
        conn.execute("INSERT INTO alembic_version VALUES ('21b429e036ef')")
        conn.commit()
    ensure_alembic_stamp(db)
    # Pas d'écrasement : upgrade head fera avancer cette DB normalement
    assert _read_stamp(db) == "21b429e036ef"


def test_stamp_ignore_db_vide(tmp_path):
    """Une DB sans tables métier ne doit PAS être estampillée (elle doit être
    créée par les migrations ou par create_all d'abord)."""
    db = tmp_path / "empty.db"
    sqlite3.connect(str(db)).close()
    ensure_alembic_stamp(db)
    assert _read_stamp(db) is None


def _run_upgrade_head(data_dir: Path) -> subprocess.CompletedProcess:
    env = {**os.environ, "THERESE_DATA_DIR": str(data_dir)}
    return subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        capture_output=True, text=True, cwd=str(BACKEND), env=env, timeout=120,
    )


@pytest.mark.slow
def test_make_db_migrate_sur_db_legacy(tmp_path):
    """Scénario du plan : `make db-migrate` sur une DB legacy (create_all,
    sans alembic_version) doit réussir - le pré-vol d'env.py l'estampille
    au lieu de laisser Alembic recréer des tables existantes."""
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    _make_legacy_db(data_dir / "therese.db")

    result = _run_upgrade_head(data_dir)
    assert result.returncode == 0, result.stderr[-800:]
    assert _read_stamp(data_dir / "therese.db") == ALEMBIC_HEAD_REVISION
    with closing(sqlite3.connect(str(data_dir / "therese.db"))) as conn:
        tables = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
    assert {
        "task_schedules",
        "task_dependencies",
        "planning_resources",
        "task_allocations",
        "planning_snapshots",
    } <= tables


@pytest.mark.slow
def test_make_db_migrate_sur_db_neuve(tmp_path):
    """`make db-migrate` sur une DB neuve (aucun fichier) doit dérouler les
    migrations depuis la racine sans erreur."""
    data_dir = tmp_path / "data"
    data_dir.mkdir()

    result = _run_upgrade_head(data_dir)
    assert result.returncode == 0, result.stderr[-800:]
    assert _read_stamp(data_dir / "therese.db") == ALEMBIC_HEAD_REVISION

def test_stamp_sur_db_chiffree(tmp_path):
    """Revue adversariale : ensure_alembic_stamp passe par db_connect, donc
    doit fonctionner sur une DB SQLCipher (et pas avaler une erreur de clé
    en silence)."""
    from app.models.database import db_connect, ensure_db_encrypted

    db = tmp_path / "therese.db"
    _make_patched_tracked_db(db)
    with closing(sqlite3.connect(db)) as conn:
        conn.execute("DROP TABLE alembic_version")
        conn.commit()
    ensure_db_encrypted(db)

    ensure_alembic_stamp(db)
    assert _read_stamp(db) == ALEMBIC_HEAD_REVISION
    with db_connect(db) as conn:
        assert conn.execute("SELECT COUNT(*) FROM contacts").fetchone() is not None


def test_realignement_db_trackee_ancienne_schema_patche(tmp_path):
    """Revue adversariale US-015 : une DB trackée à une révision ancienne dont
    le schéma a déjà été patché par les migrations ad-hoc doit être
    ré-estampillée à la tête - sinon upgrade head replante en duplicate
    column. Variables V4 finding Codex 8 : la preuve de schéma exige DÉSORMAIS
    chaque élément apporté depuis (table variables comprise) - dans le flux
    desktop réel, apply_adhoc_migrations tourne AVANT et la crée. La preuve
    couvre également toutes les colonnes Board et Atelier de la 0.40."""
    db = tmp_path / "therese.db"
    _make_patched_tracked_db(db)

    ensure_alembic_stamp(db)
    assert _read_stamp(db) == ALEMBIC_HEAD_REVISION


def test_realignement_refuse_sans_la_date_d_envoi(tmp_path):
    """P-139 : sans invoices.sent_at, ré-estampiller à la tête ferait sauter
    la migration b8c9d0e1f2a3."""
    db = tmp_path / "therese.db"
    _make_patched_tracked_db(db, sans_date_d_envoi=True)

    ensure_alembic_stamp(db)
    assert _read_stamp(db) != ALEMBIC_HEAD_REVISION


@pytest.mark.parametrize("table", ["bot_receipts", "email_local_drafts"])
def test_realignement_refuse_sans_une_table_des_ecritures_bot(tmp_path, table):
    db = tmp_path / "therese.db"
    _make_patched_tracked_db(db)
    with closing(sqlite3.connect(db)) as conn:
        conn.execute(f"DROP TABLE {table}")

    ensure_alembic_stamp(db)
    assert _read_stamp(db) == "c3d4e5f6a7b8"


def _poser_des_prestations(db_path: Path, *phases: str) -> None:
    with closing(sqlite3.connect(str(db_path))) as conn:
        conn.execute("CREATE TABLE prestations (id VARCHAR PRIMARY KEY, phase VARCHAR NOT NULL)")
        for numero, phase in enumerate(phases):
            conn.execute("INSERT INTO prestations VALUES (?, ?)", (f"p{numero}", phase))
        conn.commit()


def test_realignement_refuse_une_phase_de_prestation_heritee(tmp_path):
    """P-132 : la révision c9d0e1f2a3b4 n'ajoute aucune colonne, sa preuve est
    un état des données. Une prestation encore « gagne » dit que la réécriture
    n'a pas eu lieu : ré-estampiller ferait sauter la migration."""
    db = tmp_path / "therese.db"
    _make_patched_tracked_db(db)
    _poser_des_prestations(db, "signature", "gagne")

    ensure_alembic_stamp(db)

    assert _read_stamp(db) == "c3d4e5f6a7b8"


def test_realignement_accepte_des_prestations_au_vocabulaire_du_pipeline(tmp_path):
    """Une valeur étrangère (ni héritée, ni du pipeline) ne bloque pas la base :
    la preuve ne regarde que les valeurs héritées."""
    db = tmp_path / "therese.db"
    _make_patched_tracked_db(db)
    _poser_des_prestations(db, "signature", "proposition", "peut-etre")

    ensure_alembic_stamp(db)

    assert _read_stamp(db) == ALEMBIC_HEAD_REVISION


@pytest.mark.parametrize(
    "missing_column",
    [
        *BOARD_HISTORY_COLUMNS,
        *ATELIER_HISTORY_COLUMNS,
    ],
)
def test_realignement_refuse_si_une_colonne_v040_manque(tmp_path, missing_column):
    """Aucune migration Board/Atelier ne doit être sautée par un stamp abusif."""
    db = tmp_path / "therese.db"
    _make_patched_tracked_db(db, missing_column=missing_column)

    ensure_alembic_stamp(db)

    assert _read_stamp(db) == "c3d4e5f6a7b8"


@pytest.mark.slow
def test_make_db_migrate_sur_db_chiffree(tmp_path):
    """`make db-migrate` doit fonctionner sur une DB CHIFFRÉE (env.py
    _make_engine pose la clé SQLCipher)."""
    from app.models.database import ensure_db_encrypted

    data_dir = tmp_path / "data"
    data_dir.mkdir()
    db = data_dir / "therese.db"
    _make_legacy_db(db)
    ensure_db_encrypted(db)

    result = _run_upgrade_head(data_dir)
    assert result.returncode == 0, result.stderr[-800:]
    assert _read_stamp(db) == ALEMBIC_HEAD_REVISION


def test_une_base_044_n_est_pas_reestampillee_sans_les_tables_sync(tmp_path):
    """B4 (revue jalon) : la preuve de schéma doit exiger les tables sync.

    Sans cela, une base 0.44 suivie par Alembic était ré-estampillée à la
    tête e5f6a7b8c9d0 AVANT `upgrade head` - la migration des quatre tables
    était sautée pour toujours."""
    db = tmp_path / "base-044.db"
    _make_patched_tracked_db(db)
    with closing(sqlite3.connect(str(db))) as conn:
        for table in (
            "project_sync_roots", "project_sync_entries",
            "sync_plans", "sync_operations",
        ):
            conn.execute(f"DROP TABLE {table}")
        conn.execute("UPDATE alembic_version SET version_num = 'd9e0f1a2b3c4'")
        conn.commit()

    ensure_alembic_stamp(db)

    assert _read_stamp(db) == "d9e0f1a2b3c4", (
        "ré-estampiller sans les tables sync ferait sauter leur migration"
    )

def test_des_tables_sync_malformees_ne_passent_pas_la_preuve(tmp_path):
    """Passe 2 de revue : quatre tables au bon NOM mais réduites à `id`
    étaient estampillées head - la preuve vérifie les colonnes réelles."""
    db = tmp_path / "malformee.db"
    _make_patched_tracked_db(db)
    with closing(sqlite3.connect(str(db))) as conn:
        for table in (
            "project_sync_roots", "project_sync_entries",
            "sync_plans", "sync_operations",
        ):
            conn.execute(f"DROP TABLE {table}")
            conn.execute(f"CREATE TABLE {table} (id VARCHAR PRIMARY KEY)")
        conn.execute("UPDATE alembic_version SET version_num = 'd9e0f1a2b3c4'")
        conn.commit()

    ensure_alembic_stamp(db)

    assert _read_stamp(db) == "d9e0f1a2b3c4", (
        "un schéma sync inutilisable ne doit jamais être estampillé head"
    )
