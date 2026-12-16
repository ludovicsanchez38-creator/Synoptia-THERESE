"""D5. La première lecture des plafonds du chat peut échouer sur un profil ouvert."""

import json
from contextlib import contextmanager
from unittest.mock import AsyncMock

import pytest
from app.models import database
from app.services import token_tracker
from app.services.consentements import TEXT_VERSION, enregistrer_accord
from app.services.llm import LLMConfig, LLMProvider, LLMService
from app.services.token_tracker import CHEMIN_DES_LIMITES, TokenLimits, TokenTracker
from sqlalchemy import event
from sqlalchemy.exc import OperationalError

from tests.doubles_board import AVIS, DoubleBoard

pytestmark = pytest.mark.asyncio


@contextmanager
def _premiere_lecture_impossible():
    """Seule la lecture du budget est en panne. Les accords restent lisibles."""
    incident = False

    def avant_lecture(conn, cursor, statement, parameters, context, executemany):
        nonlocal incident
        if not incident and "token_limits" in parameters and statement.startswith("SELECT"):
            incident = True
            raise OperationalError("lecture", {}, RuntimeError("panne simulée"))

    moteur = database.sync_engine
    event.listen(moteur, "before_cursor_execute", avant_lecture)
    try:
        yield
        assert incident
    finally:
        event.remove(moteur, "before_cursor_execute", avant_lecture)


def _preparer(monkeypatch, transport, local=False):
    fournisseur = LLMProvider.OLLAMA if local else LLMProvider.OPENAI
    if not local:
        enregistrer_accord("llm", "openai", True, TEXT_VERSION, [])
    service = LLMService(LLMConfig(
        provider=fournisseur, model="local:8b" if local else "gpt-6-sol",
        api_key=None if local else "essai",
    ))
    monkeypatch.setattr("app.services.http_client.get_http_client", AsyncMock(return_value=transport))
    monkeypatch.setattr("app.routers.chat.get_llm_service", lambda: service)
    compteur = object.__new__(TokenTracker)
    compteur._initialized = False
    compteur.__init__()
    monkeypatch.setattr(token_tracker, "_token_tracker", compteur)
    return compteur


async def _envoyer(client, flux):
    rep = await client.post("/api/chat/send", json={"message": "Bonjour", "stream": flux})
    assert rep.status_code == 200
    if not flux:
        return rep.json()["content"]
    blocs = [json.loads(ligne[6:]) for ligne in rep.text.splitlines() if ligne.startswith("data: {")]
    return "".join(b["content"] for b in blocs if b["type"] in ("text", "error"))


@pytest.mark.parametrize("flux", [False, True])
@pytest.mark.parametrize(("champ", "montant", "motif"), [
    ("daily_budget_usd", 0.01, "Plafond du jour atteint"),
    ("monthly_budget_eur", 0.01, "Budget mensuel atteint"),
    ("daily_input_limit", 5_000, "limite quotidienne"),
    ("daily_budget_usd", 2.0, None),
])
async def test_chat_cloud_attend_la_lecture_puis_recontrole(client, monkeypatch, flux, champ, montant, motif):
    limites = TokenLimits(**{champ: montant})
    assert (await client.post("/api/escalation/limits", json=limites.to_dict())).status_code == 200
    double = DoubleBoard(AVIS)
    async with double.client() as transport:
        compteur = _preparer(monkeypatch, transport)
        compteur.record_usage("fil", "gpt-6-sol", "openai", 5_000, 0)
        with _premiere_lecture_impossible():
            refus = await _envoyer(client, flux)
        assert not double.journal
        assert "message n’a pas été envoyé" in refus and "plafonds" in refus
        assert "Réessaie" in refus and CHEMIN_DES_LIMITES in refus
        assert "panne simulée" not in refus
        suite = await _envoyer(client, flux)
        assert compteur.get_limits() == limites
        if motif:
            assert not double.journal
            assert motif in suite
        else:
            assert [r.chemin for r in double.appels] == ["/v1/chat/completions"]
            assert AVIS.texte in suite


@pytest.mark.parametrize("flux", [False, True])
@pytest.mark.parametrize("local", [False, True])
async def test_chat_sans_reglage_et_local_restent_utilisables(client, monkeypatch, flux, local):
    double = DoubleBoard(AVIS)
    async with double.client() as transport:
        _preparer(monkeypatch, transport, local=local)
        if local:
            with _premiere_lecture_impossible():
                texte = await _envoyer(client, flux)
        else:
            texte = await _envoyer(client, flux)
        assert [r.chemin for r in double.appels] == ["/api/chat" if local else "/v1/chat/completions"]
        assert AVIS.texte in texte
