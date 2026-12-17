"""0.91, point 3 du plan : catalogue Mistral à jour.

Mistral retire `codestral-2508` le 31/12/2026 : il sort du catalogue, et une
préférence qui le vise bascule sur `mistral-large-4-0`, défaut Mistral de la 0.91
(le défaut est Mistral 5 Flash depuis la 0.92.1), sans toucher au fournisseur ni à l'effort choisis. `mistral-large-2512` est
déprécié (retrait le 30/04/2027) mais fonctionne encore : il reste proposé.
"""

import json
import sqlite3
from pathlib import Path

from app.services.modeles_catalogue import (
    MODELES_RETIRES,
    frontier,
    modele_en_service,
    modeles_ordonnes,
)

RACINE = Path(__file__).resolve().parents[1]


def test_codestral_2508_sort_du_catalogue_et_large_4_0_reste_propose():
    assert "codestral-2508" not in modeles_ordonnes("mistral")
    assert frontier("mistral") == "mistral-5-0-flash"
    assert "mistral-large-4-0" in modeles_ordonnes("mistral")
    assert "mistral-large-2512" in modeles_ordonnes("mistral")


def test_le_catalogue_de_l_interface_ne_propose_plus_codestral_2508():
    contenu = json.loads(
        (RACINE / "src/frontend/src/lib/modelesCatalogue.generated.json").read_text(encoding="utf-8")
    )
    ids = [m["id"] for m in contenu["mistral"]]
    assert "codestral-2508" not in ids
    assert ids[0] == "mistral-5-0-flash"


def test_un_modele_retire_bascule_sur_le_defaut_les_autres_traversent():
    assert MODELES_RETIRES["codestral-2508"] == "mistral-large-4-0"
    assert modele_en_service("codestral-2508") == "mistral-large-4-0"
    assert modele_en_service("mistral-large-2512") == "mistral-large-2512"
    assert modele_en_service("qwen3:8b") == "qwen3:8b"
    assert modele_en_service(None) is None


def _base_avec_preferences(valeurs: dict[str, str]) -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.execute(
        "CREATE TABLE preferences (id TEXT PRIMARY KEY, key TEXT UNIQUE, value TEXT, "
        "category TEXT, created_at TEXT, updated_at TEXT)"
    )
    for i, (cle, valeur) in enumerate(valeurs.items()):
        conn.execute(
            "INSERT INTO preferences (id, key, value, category) VALUES (?, ?, ?, 'llm')",
            (str(i), cle, valeur),
        )
    conn.commit()
    return conn


def test_la_preference_codestral_est_reportee_sans_perdre_les_autres_reglages():
    from app.models.database import reporter_les_modeles_retires

    conn = _base_avec_preferences(
        {"llm_provider": "mistral", "llm_model": "codestral-2508", "llm_effort": "high"}
    )
    assert reporter_les_modeles_retires(conn) == 1
    lignes = dict(conn.execute("SELECT key, value FROM preferences").fetchall())
    assert lignes == {
        "llm_provider": "mistral",
        "llm_model": "mistral-large-4-0",
        "llm_effort": "high",
    }
    # Idempotente : le deuxième démarrage ne réécrit rien.
    assert reporter_les_modeles_retires(conn) == 0


def test_une_preference_en_service_ou_une_base_sans_table_ne_bougent_pas():
    from app.models.database import reporter_les_modeles_retires

    conn = _base_avec_preferences({"llm_provider": "mistral", "llm_model": "mistral-large-2512"})
    assert reporter_les_modeles_retires(conn) == 0
    assert conn.execute(
        "SELECT value FROM preferences WHERE key = 'llm_model'"
    ).fetchone()[0] == "mistral-large-2512"
    assert reporter_les_modeles_retires(sqlite3.connect(":memory:")) == 0


def test_le_demarrage_reporte_la_preference_codestral(tmp_path):
    """Le chemin réel : init_db, le lifespan et alembic passent par
    apply_adhoc_migrations."""
    from app.models.database import apply_adhoc_migrations

    chemin = tmp_path / "therese.db"
    conn = sqlite3.connect(chemin)
    conn.execute(
        "CREATE TABLE preferences (id TEXT PRIMARY KEY, key TEXT UNIQUE, value TEXT, "
        "category TEXT, created_at TEXT, updated_at TEXT)"
    )
    conn.executemany(
        "INSERT INTO preferences (id, key, value, category) VALUES (?, ?, ?, 'llm')",
        [("1", "llm_provider", "mistral"), ("2", "llm_model", "codestral-2508"), ("3", "llm_effort", "low")],
    )
    conn.commit()
    conn.close()

    apply_adhoc_migrations(chemin)

    conn = sqlite3.connect(chemin)
    lignes = dict(conn.execute("SELECT key, value FROM preferences").fetchall())
    conn.close()
    assert lignes == {"llm_provider": "mistral", "llm_model": "mistral-large-4-0", "llm_effort": "low"}
