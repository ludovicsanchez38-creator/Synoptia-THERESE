"""D7, A7.5. Le fil reste facultatif pour une décision enregistrée en 0.91."""

import json
import sqlite3
from collections.abc import Callable
from contextlib import closing
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory
from app.models.database import apply_adhoc_migrations
from app.services.board import BoardService
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine


def _alembic(base: Path) -> None:
    scripts = ScriptDirectory(str(Path(__file__).parents[1] / "src/backend/alembic"))
    revision = scripts.get_revision("c092fil")
    assert revision.down_revision == "jmicrosoft01organisation"
    moteur = sa.create_engine(f"sqlite:///{base}")
    try:
        with moteur.begin() as connexion, Operations.context(MigrationContext.configure(connexion)):
            revision.module.upgrade()
    finally:
        moteur.dispose()


@pytest.mark.asyncio
@pytest.mark.parametrize("migrer", [apply_adhoc_migrations, _alembic])
async def test_decision_091_reste_lisible_apres_deux_passages(tmp_path: Path, migrer: Callable[[Path], None]) -> None:
    base = tmp_path / "historique.db"
    avis = [{"role": "analyst", "name": "L'Analyste", "emoji": "", "content": "Quatre places.",
             "cost_eur": 0.013, "model": "mistral-large-4-0"}]
    synthese = {"recommendation": "Ouvrir samedi.", "confidence": "medium", "next_steps": ["Réserver."]}
    usage = {"model": "gpt-6-sol", "cost_eur": 0.021}
    with closing(sqlite3.connect(base)) as connexion:
        # Schéma antérieur explicite, indépendant de la version courante du modèle.
        connexion.execute("""CREATE TABLE board_decisions (
            id VARCHAR PRIMARY KEY, question VARCHAR NOT NULL, context VARCHAR,
            opinions VARCHAR NOT NULL, synthesis VARCHAR NOT NULL, confidence VARCHAR NOT NULL,
            recommendation VARCHAR NOT NULL, mode VARCHAR NOT NULL, web_sources VARCHAR NOT NULL,
            synthesis_usage VARCHAR NOT NULL, created_at DATETIME NOT NULL
        )""")
        connexion.execute(
            "INSERT INTO board_decisions VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            ("ancienne", "Ouvrir samedi ?", None, json.dumps(avis), json.dumps(synthese),
             "medium", "Ouvrir samedi.", "cloud", "[]", json.dumps(usage), "2026-12-10 14:00:00"),
        )
        connexion.commit()
        avant = connexion.execute("SELECT * FROM board_decisions").fetchone()

    migrer(base)
    migrer(base)
    with closing(sqlite3.connect(base)) as connexion:
        colonnes = {c[1]: c for c in connexion.execute("PRAGMA table_info(board_decisions)")}
        assert colonnes["fil_debat"][2:5] == ("TEXT", 0, None)
        assert connexion.execute("SELECT * FROM board_decisions").fetchall() == [(*avant, None)]

    moteur = create_async_engine(f"sqlite+aiosqlite:///{base}")
    try:
        async with AsyncSession(moteur) as session:
            decision = await BoardService(session).get_decision("ancienne")
            assert decision.opinions[0].content == avis[0]["content"]
            assert decision.opinions[0].cost_eur == avis[0]["cost_eur"]
            assert decision.synthesis.recommendation == synthese["recommendation"]
            assert decision.synthesis.next_steps == synthese["next_steps"]
            assert decision.synthesis_usage == usage
    finally:
        await moteur.dispose()
