"""Avis rapide, D4 et D5. Avant le départ et à la réouverture d’une décision."""

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from app.services import board, token_tracker
from app.services.consentements import TEXT_VERSION, enregistrer_accord
from app.services.llm import LLMProvider
from app.services.token_tracker import CHEMIN_DES_LIMITES, TokenLimits, TokenTracker

pytestmark = pytest.mark.asyncio
QUESTION = "Proposer un atelier le samedi matin ?"
MODELE = "mistral-large-latest"
INCONNU = "modele-hors-grille-x"


async def test_carte_conseillers_et_synthese_avant_accord(client, monkeypatch):
    config = SimpleNamespace(provider=LLMProvider.MISTRAL, model=INCONNU)
    monkeypatch.setattr(board, "get_llm_service", lambda: SimpleNamespace(config=config))
    monkeypatch.setattr(board, "fournisseurs_avec_cle", lambda: ["mistral"])
    monkeypatch.setattr(board, "modeles_du_board", AsyncMock(return_value=[MODELE, INCONNU]))
    carte = (await client.get("/api/board/fournisseurs")).json()
    assert carte["synthese_modele"] == INCONNU and carte["synthese_tarif_connu"] is False
    fournisseur, = carte["disponibles"]
    assert fournisseur["tarif_connu"] is True
    assert {m["id"]: m["tarif_connu"] for m in fournisseur["modeles"]} == {MODELE: True, INCONNU: False}


@pytest.mark.parametrize(("champ", "motif"), [
    ("daily_budget_usd", "Plafond du jour atteint"),
    ("monthly_budget_eur", "Budget mensuel atteint"),
])
async def test_le_refus_precede_meme_la_lecture_du_catalogue_en_ligne(client, monkeypatch, champ, motif):
    config = SimpleNamespace(provider=LLMProvider.MISTRAL, model=MODELE)
    monkeypatch.setattr(board, "get_llm_service", lambda: SimpleNamespace(config=config))
    catalogue = AsyncMock(return_value=[])
    monkeypatch.setattr(board, "modeles_du_board", catalogue)
    compteur = object.__new__(TokenTracker)
    compteur._initialized = False
    compteur.__init__()
    compteur.set_limits(TokenLimits(**{champ: 0.01}))
    compteur.record_usage("fil", MODELE, "mistral", 5_000, 0)
    monkeypatch.setattr(token_tracker, "_token_tracker", compteur)
    enregistrer_accord("llm", "board", True, TEXT_VERSION, [
        "question", "contexte utile", "profil local utile", "résultats web",
    ])
    rep = await client.post("/api/board/deliberate", json={
        "question": QUESTION, "advisors": ["analyst"], "modeles": {"analyst": INCONNU},
    })
    catalogue.assert_not_awaited()
    flux = [json.loads(ligne[6:]) for ligne in rep.text.splitlines() if ligne.startswith("data: ")]
    assert [evenement["type"] for evenement in flux] == ["task", "error"]
    assert motif in flux[-1]["content"] and CHEMIN_DES_LIMITES in flux[-1]["content"]
    assert (await client.get("/api/board/decisions")).json() == []


async def test_decision_de_091_sans_drapeau_de_tarif(client):
    from app.models.database import get_sync_session
    from app.models.entities import BoardDecisionDB

    ancien = {
        "provider": "mistral", "model": MODELE, "input_tokens": 400, "output_tokens": 67, "cost_eur": 0.001202,
    }
    avis = {"role": "analyst", "name": "Analyste", "emoji": "", "content": "Un avis.", **ancien}
    synthese = {"recommendation": "Essayer", "confidence": "high", "consensus_points": ["OK"],
                "divergence_points": [], "next_steps": ["Préparer"]}
    with get_sync_session() as session:
        session.add(BoardDecisionDB(
            id="ancienne", question=QUESTION, opinions=json.dumps([avis]),
            synthesis=json.dumps(synthese), synthesis_usage=json.dumps(ancien),
            recommendation=synthese["recommendation"], confidence=synthese["confidence"],
        ))
        session.commit()
    assert (await client.get("/api/board/decisions")).json()[0]["id"] == "ancienne"
    decision = (await client.get("/api/board/decisions/ancienne")).json()
    assert decision["question"] == QUESTION
    assert decision["synthesis"] == synthese
    assert decision["synthesis_usage"] == ancien
    relu, = decision["opinions"]
    assert {champ: relu[champ] for champ in avis} == avis
    assert relu.get("tarif_connu") is None
