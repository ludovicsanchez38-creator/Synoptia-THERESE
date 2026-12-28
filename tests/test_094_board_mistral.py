"""Le tarif lu avant l’accord vient de la grille qui compte vraiment les appels."""

import pytest
from app.services import board, llm, token_tracker

from tests import test_debat_parcours as debat

banc = debat.banc
pytestmark = pytest.mark.cles_du_board_reelles
LARGE = "mistral-large-4-0"


def test_tarif_de_large_et_six_destinations_sans_lancer(client, banc, monkeypatch):
    double, web, compteur = banc
    monkeypatch.setattr(llm, "_get_api_key_from_db", lambda nom: debat.CLE_FICTIVE if nom == "mistral" else None)
    principal = llm.LLMConfig(llm.LLMProvider.MISTRAL, LARGE, api_key=debat.CLE_FICTIVE)
    monkeypatch.setattr(board, "get_llm_service", lambda: llm.LLMService(principal))

    def choix():
        fiche = client.get("/api/board/fournisseurs").json()
        assert fiche["synthese_modele"] == LARGE
        offre, = fiche["disponibles"]
        assert offre["modele"] == "mistral-5-0-flash"
        return fiche["tarif_large_usd_par_million"]

    # Un ancien profil déjà sur Large n'a rien de nouveau à lire.
    assert choix() is None
    choix_du_profil = {"key": "choix_preversion_mistral_1", "value": True, "category": "onboarding"}
    assert client.post("/api/config/preferences", json=choix_du_profil).status_code == 200
    assert choix() == {"entree": 0.70, "sortie": 2.10}
    demande = dict(question=debat.QUESTION, modeles=dict.fromkeys(debat.ROLES, LARGE))
    carte = client.post(debat.URL + "/preparer", json=demande).json()
    assert len(carte["participants"]) == 6
    assert all(p["modele"] == LARGE and p["tarif_connu"] for p in carte["participants"])
    monkeypatch.setitem(token_tracker.TOKEN_PRICES, LARGE, {"input": 1.23, "output": 4.56})
    assert choix() == {
        "entree": compteur.estimate_cost(LARGE, 1_000_000, 0),
        "sortie": compteur.estimate_cost(LARGE, 0, 1_000_000),
    }
    assert not double.journal
    web.assert_not_awaited()
