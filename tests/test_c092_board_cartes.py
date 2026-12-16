"""Les deux indications de la carte se lisent sans lancer de génération."""

import pytest
from app.services import board, llm
from app.services.token_tracker import TokenLimits

from tests import test_debat_parcours as debat
from tests.test_debat_parcours import DEMANDE, LOCAL, URL

banc = debat.banc

pytestmark = pytest.mark.cles_du_board_reelles


@pytest.mark.parametrize(("jour", "mois", "periode", "reste"), [
    (0.032, 2, "jour", 0.02),
    (2, 0.032, "mois", 0.02),
    (0.013, 0, "jour", 0.001),
    (0.0120000000001, 0, "jour", 1e-13),
    (0, 0.012, "mois", 0),
    (0.01, 1, "jour", 0),
    (0.032, 0.032, "jour_mois", 0.02),
    (3.012, 8, None, None),
    (0, 0, None, None),
])
def test_preparation_nomme_le_solde_inferieur(client, banc, jour, mois, periode, reste):
    double, web, compteur = banc
    compteur.set_limits(TokenLimits(daily_budget_usd=jour, monthly_budget_eur=mois))
    compteur.record_usage("fil", "mistral-large-latest", "mistral", 6000, 0)
    assert compteur.get_daily_usage()["cost_eur"] == 0.012
    for demande in (DEMANDE, LOCAL):
        rep = client.post(URL + "/preparer", json=demande)
        assert rep.status_code == 200
        carte = rep.json()
        assert carte["plafond_usd"] == 3
        if periode and demande is DEMANDE:
            assert carte["plafond_proche"] == {"periode": periode, "reste_usd": reste}
        else:
            assert "plafond_proche" not in carte
    assert not double.journal
    web.assert_not_awaited()


@pytest.mark.parametrize(("modele", "adresse", "local"), [
    ("qwen3:8b", "http://127.0.0.1:11434", True),
    ("qwen3:cloud", "http://127.0.0.1:11434", False),
    ("qwen3:8b", "http://serveur-essai.invalid:11434", False),
])
def test_destination_de_la_synthese_avant_accord(client, banc, monkeypatch, modele, adresse, local):
    config = llm.LLMConfig(llm.LLMProvider.OLLAMA, modele, base_url=adresse)
    monkeypatch.setattr(board, "get_llm_service", lambda: llm.LLMService(config))
    monkeypatch.setattr(board, "fournisseurs_avec_cle", lambda: [])
    fiche = client.get("/api/board/fournisseurs").json()
    assert fiche["synthese"] == "ollama" and fiche["synthese_modele"] == modele
    assert fiche["synthese_locale"] is local
    assert adresse not in str(fiche)
    assert not banc[0].journal
