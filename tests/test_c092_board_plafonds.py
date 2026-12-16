"""D5. Le même contrôle pour le débat et pour Avis rapide, sans fournisseur."""

from types import SimpleNamespace

import pytest
from app.services import board, token_tracker
from app.services.llm import LLMProvider
from app.services.token_tracker import CHEMIN_DES_LIMITES, TokenLimits, TokenTracker

MODELE = "mistral-large-latest"  # 2 $ le million de jetons d'entrée.
INCONNU = "modele-hors-grille-x"


@pytest.fixture
def traceur(monkeypatch):
    compteur = object.__new__(TokenTracker)
    compteur._initialized = False
    compteur.__init__()
    compteur.set_limits(TokenLimits())
    monkeypatch.setattr(token_tracker, "_token_tracker", compteur)
    return compteur


def _service(modele=MODELE, fournisseur=LLMProvider.MISTRAL):
    return SimpleNamespace(config=SimpleNamespace(provider=fournisseur, model=modele))


@pytest.mark.parametrize(("champ", "motif"), [
    ("daily_budget_usd", "Plafond du jour atteint"),
    ("monthly_budget_eur", "Budget mensuel atteint"),
])
def test_un_centime_consomme_bloque_avant_envoi_et_indique_les_reglages(traceur, champ, motif):
    traceur.set_limits(TokenLimits(**{champ: 0.01}))
    traceur.record_usage("fil", MODELE, "mistral", 5_000, 0)
    with pytest.raises(board.PlafondBoardAtteint, match=motif) as refus:
        board.verifier_plafonds_board(_service(), "Quelle option choisir ?")
    assert CHEMIN_DES_LIMITES in str(refus.value)
    assert not traceur.get_usage_history(conversation_id="board")


def test_le_fil_pese_dans_le_budget_mais_pas_dans_la_taille_de_la_question(traceur):
    traceur.set_limits(TokenLimits(max_input_tokens=10, monthly_budget_eur=0.01))
    board.verifier_plafonds_board(_service(), "avis " * 100, message="Et demain ?")
    with pytest.raises(board.PlafondBoardAtteint, match="Budget mensuel atteint"):
        board.verifier_plafonds_board(_service(), "avis " * 2_500, message="Et demain ?")


def test_une_reponse_vide_payee_bloque_l_appel_suivant(traceur):
    traceur.set_limits(TokenLimits(daily_budget_usd=0.01))
    board.verifier_plafonds_board(_service(), "premier appel")
    usage = board.BoardService().compter_appel(
        _service(), "premier appel", "", {"input_tokens": 2_000, "output_tokens": 1_000},
    )
    assert usage["tarif_connu"] is True
    assert usage["cost_eur"] == pytest.approx(0.01)
    assert traceur.get_monthly_usage()["cost_eur"] == pytest.approx(0.01)
    with pytest.raises(board.PlafondBoardAtteint, match="Plafond du jour atteint"):
        board.verifier_plafonds_board(_service(), "seconde chance")


def test_hors_grille_les_jetons_restent_sans_inventer_un_prix(traceur):
    usage = board.BoardService()._track_usage(_service(INCONNU), "la question", "un avis")
    assert usage["cost_eur"] is None
    assert usage["tarif_connu"] is False
    assert board.tarif_connu_board("mistral", INCONNU) is False
    board.verifier_plafonds_board(_service(INCONNU), "suite")
    historique, = traceur.get_usage_history(conversation_id="board")
    assert historique["cost_eur"] is None and historique["tarif_connu"] is False
    assert traceur.get_daily_usage()["total_tokens"] == 8


def test_panne_du_compteur_aucun_prix_invente(traceur, monkeypatch):
    def panne(*args, **kwargs):
        raise RuntimeError("panne du compteur")

    service = board.BoardService()
    monkeypatch.setattr(traceur, "record_usage", panne)
    usage = service._track_usage(_service(), "question", "réponse")
    assert usage["cost_eur"] is None and usage["tarif_connu"] is False
    monkeypatch.setattr(service, "_track_usage", panne)
    usage = service.compter_appel(_service(), "question", "réponse", {"output_tokens": 17})
    assert usage["cost_eur"] is None and usage["tarif_connu"] is False
    assert usage["output_tokens"] == 17


def test_ollama_reste_sans_cout_meme_si_le_nom_est_dans_la_grille(traceur):
    traceur.set_limits(TokenLimits(daily_budget_usd=0.01, monthly_budget_eur=0.01))
    traceur.record_usage("fil", MODELE, "mistral", 5_000, 0)
    service = _service(MODELE, LLMProvider.OLLAMA)
    assert traceur.check_limits(2, model=MODELE, local=True, board=True)["allowed"]
    board.verifier_plafonds_board(service, "avis local")
    usage = board.BoardService().compter_appel(service, "avis local", "réponse")
    assert usage["cost_eur"] == 0 and usage["tarif_connu"] is True
    assert board.tarif_connu_board("ollama", INCONNU) is True
    assert traceur.get_monthly_usage()["cost_eur"] == pytest.approx(0.01)


@pytest.mark.parametrize("local", [True, False])
def test_valeurs_du_bureau_dans_les_deux_modes(client, traceur, local):
    limites = board.plafonds_debat(local=local)
    assert (limites.plafond_usd, limites.duree_s, limites.replique_s) == (3, 900, 210)


def test_la_synthese_reste_lisible_si_son_tarif_est_inconnu(traceur):
    from app.models.board import BoardDecision

    mesure = board.BoardService().compter_appel(_service(INCONNU), "question", "réponse")
    decision = BoardDecision.model_validate({
        "id": "essai",
        "question": "Faut-il lancer cet atelier ?",
        "opinions": [{"role": "analyst", "name": "Analyste", "emoji": "", "content": "Avis", **mesure}],
        "synthesis": {"recommendation": "Essayer", "confidence": "medium"},
        "synthesis_usage": mesure,
    })
    for usage in (decision.opinions[0].model_dump(), decision.synthesis_usage):
        assert usage["tarif_connu"] is False
        assert usage["cost_eur"] is None


@pytest.mark.parametrize("champ", ["daily_budget_usd", "monthly_budget_eur"])
def test_la_projection_atteint_exactement_dix_centimes_sans_arrondir_au_centime(traceur, champ):
    traceur.set_limits(TokenLimits(**{champ: 0.10}))
    for _ in range(9):
        traceur.record_usage("fil", MODELE, "mistral", 5_000, 0)
    # Quatre millionièmes de dollar disponibles, puis égalité exacte.
    board.verifier_plafonds_board(_service(), "avis " * 2_499)
    with pytest.raises(board.PlafondBoardAtteint) as refus:
        board.verifier_plafonds_board(_service(), "avis " * 2_500)
    assert CHEMIN_DES_LIMITES in str(refus.value)


def test_la_sortie_inconnue_ne_reserve_pas_de_jetons_avant_la_reponse(traceur):
    traceur.set_limits(TokenLimits(daily_output_limit=100))
    traceur.record_usage("fil", MODELE, "mistral", 1, 99)
    board.verifier_plafonds_board(_service(INCONNU), "Un avis ?")
    assert traceur.get_daily_usage()["output_tokens"] == 99
    board.BoardService().compter_appel(
        _service(INCONNU), "Un avis ?", "Oui", {"input_tokens": 4, "output_tokens": 2},
    )
    with pytest.raises(board.PlafondBoardAtteint, match="101 jetons sur 100"):
        board.verifier_plafonds_board(_service(INCONNU), "Ensuite ?")


def test_deux_budgets_atteints_un_seul_chemin_vers_les_reglages(traceur):
    traceur.set_limits(TokenLimits(daily_budget_usd=0.001, monthly_budget_eur=0.015))
    traceur._month_cost = 0.014
    # Une projection, pas une dépense déjà engagée.
    with pytest.raises(board.PlafondBoardAtteint) as refus:
        board.verifier_plafonds_board(_service(), "avis " * 250)
    message = str(refus.value)
    assert "Plafond du jour atteint" in message and "Budget mensuel atteint" in message
    assert message.count("0,001 $") == 2 and message.count("0,015 $") == 2
    assert "porterait" in message
    assert "minuit, heure de Paris" in message
    assert message.count(CHEMIN_DES_LIMITES) == 1
    assert traceur.get_daily_usage()["cost_eur"] == 0


@pytest.mark.parametrize("champ", ["daily_budget_usd", "monthly_budget_eur"])
def test_le_refus_ne_compte_pas_le_prochain_appel_quand_le_budget_est_deja_epuise(traceur, champ):
    traceur.set_limits(TokenLimits(**{champ: 0.001}))
    traceur.record_usage("fil", MODELE, "mistral", 500, 0)
    with pytest.raises(board.PlafondBoardAtteint) as refus:
        board.verifier_plafonds_board(_service(), "avis " * 250)
    assert str(refus.value).count("0,001 $") == 2
    assert "0,002 $" not in str(refus.value)
    assert traceur.get_daily_usage()["cost_eur"] == 0.001


def test_tarif_inconnu_limite_a_la_periode_du_board(traceur, monkeypatch):
    from datetime import date

    jour = date(2026, 12, 30)
    monkeypatch.setattr(token_tracker, "date_civile_paris", lambda instant: jour)
    service = board.BoardService()
    service.compter_appel(_service(INCONNU, LLMProvider.OLLAMA), "question", "réponse")
    traceur.record_usage("fil", MODELE, "chatgpt", 100, 100)
    for cumul in (traceur.get_daily_usage(), traceur.get_monthly_usage()):
        assert not cumul.get("tarif_inconnu_board")
    service.compter_appel(_service(INCONNU), "question", "réponse")
    traceur.record_usage("fil", MODELE, "mistral", 5_000, 0)
    for cumul in (traceur.get_daily_usage(), traceur.get_monthly_usage()):
        assert cumul.get("tarif_inconnu_board") is True
        assert cumul["cost_eur"] == pytest.approx(0.01)

    jour = date(2026, 12, 31)
    assert not traceur.get_daily_usage().get("tarif_inconnu_board")
    assert traceur.get_monthly_usage()["tarif_inconnu_board"] is True
    jour = date(2027, 1, 1)
    assert not traceur.get_monthly_usage().get("tarif_inconnu_board")
