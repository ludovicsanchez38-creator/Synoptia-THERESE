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
    # Le POST change aussi le compteur en mémoire. Isoler le profil avant cet envoi.
    monkeypatch.setattr(TokenTracker, "_instance", None)
    monkeypatch.setattr(token_tracker, "_token_tracker", None)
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


@pytest.mark.parametrize("flux", [False, True])
@pytest.mark.parametrize("champ", ["daily_budget_usd", "monthly_budget_eur"])
async def test_chat_par_cle_attend_la_relecture_des_depenses(
    client, monkeypatch, tmp_path, flux, champ,
):
    """Le profil s'ouvre mais le cumul enregistré avant la relance est tronqué."""
    limites = TokenLimits(**{champ: 0.01})
    # Le POST change aussi le compteur en mémoire. Isoler le profil avant cet envoi.
    monkeypatch.setattr(TokenTracker, "_instance", None)
    monkeypatch.setattr(token_tracker, "_token_tracker", None)
    assert (await client.post("/api/escalation/limits", json=limites.to_dict())).status_code == 200
    fichier = tmp_path / "usage.json"
    monkeypatch.setattr(TokenTracker, "_fichier_usage", staticmethod(lambda: fichier))
    monkeypatch.setattr(TokenTracker, "_instance", None)
    TokenTracker().record_usage("fil", "gpt-6-sol", "openai", 5000, 0)
    complet = fichier.read_bytes()
    fichier.write_bytes(complet[:-3])
    monkeypatch.setattr(TokenTracker, "_instance", None)
    double = DoubleBoard(AVIS)
    async with double.client() as transport:
        _preparer(monkeypatch, transport)
        compteur = TokenTracker()
        monkeypatch.setattr(token_tracker, "_token_tracker", compteur)
        texte = await _envoyer(client, flux)
        assert not double.journal
        assert "dépenses" in texte and "Réessaie" in texte and CHEMIN_DES_LIMITES in texte
        assert str(fichier) not in texte
        assert fichier.read_bytes() == complet[:-3]
        fichier.write_bytes(complet)
        texte = await _envoyer(client, flux)
        assert not double.journal
        assert ("Plafond du jour" if champ == "daily_budget_usd" else "Budget mensuel") in texte
        assert compteur.get_daily_usage()["cost_eur"] == pytest.approx(0.01)


@pytest.mark.parametrize("flux", [False, True])
@pytest.mark.parametrize("consommes", [59, 60, 61])
async def test_chat_par_cle_verifie_la_sortie_avant_envoi(client, monkeypatch, flux, consommes):
    double = DoubleBoard(AVIS)
    async with double.client() as transport:
        compteur = _preparer(monkeypatch, transport)
        compteur.set_limits(TokenLimits(daily_output_limit=60))
        compteur.record_usage("fil", "gpt-6-sol", "openai", 10, consommes)
        texte = await _envoyer(client, flux)
        if consommes < 60:
            assert len(double.appels) == 1 and AVIS.texte in texte
        else:
            assert not double.journal
            assert "limite quotidienne de sortie" in texte and "minuit" in texte
            assert CHEMIN_DES_LIMITES in texte
            assert compteur.get_daily_usage()["output_tokens"] == consommes


@pytest.mark.parametrize("flux", [False, True])
@pytest.mark.parametrize("incident", ["depenses", "sortie"])
async def test_chat_local_reste_utilisable(client, monkeypatch, tmp_path, flux, incident):
    double = DoubleBoard(AVIS)
    async with double.client() as transport:
        compteur = _preparer(monkeypatch, transport, local=True)
        fichier = tmp_path / "usage.json"
        if incident == "depenses":
            fichier.write_bytes(b"{")
            monkeypatch.setattr(TokenTracker, "_fichier_usage", staticmethod(lambda: fichier))
            monkeypatch.setattr(TokenTracker, "_instance", None)
            monkeypatch.setattr(token_tracker, "_token_tracker", TokenTracker())
        else:
            compteur.set_limits(TokenLimits(daily_output_limit=60))
            compteur.record_usage("fil", "gpt-6-sol", "openai", 10, 60)
        texte = await _envoyer(client, flux)
        assert len(double.appels) == 1 and double.appels[0].chemin == "/api/chat"
        assert AVIS.texte in texte
        if incident == "depenses":
            assert fichier.read_bytes() == b"{"


@pytest.mark.parametrize("flux", [False, True])
async def test_chat_par_cle_depenses_devenues_illisibles_en_session(
    client, monkeypatch, tmp_path, flux,
):
    fichier = tmp_path / "usage.json"
    monkeypatch.setattr(TokenTracker, "_fichier_usage", staticmethod(lambda: fichier))
    monkeypatch.setattr(TokenTracker, "_instance", None)
    double = DoubleBoard(AVIS)
    async with double.client() as transport:
        _preparer(monkeypatch, transport)
        compteur = TokenTracker()
        monkeypatch.setattr(token_tracker, "_token_tracker", compteur)
        compteur.set_limits(TokenLimits(daily_budget_usd=1))
        compteur.record_usage("fil", "gpt-6-sol", "openai", 1000, 0)
        complet = fichier.read_bytes()
        fichier.write_bytes(complet[:-3])
        texte = await _envoyer(client, flux)
        assert not double.journal
        assert "dépenses" in texte and "Réessaie" in texte
        assert fichier.read_bytes() == complet[:-3]
        fichier.write_bytes(complet)
        assert AVIS.texte in await _envoyer(client, flux)
        assert len(double.appels) == 1
        assert compteur.get_daily_usage()["input_tokens"] == 1000 + AVIS.entree
