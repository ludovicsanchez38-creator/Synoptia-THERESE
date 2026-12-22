"""0.93 (Plateau, passe 2) : un plafond atteint nomme le champ qui le relève."""

from app.services.token_tracker import TokenLimits, TokenTracker


def test_le_refus_nomme_le_champ_a_relever():
    compteur = object.__new__(TokenTracker)
    compteur._initialized = False
    compteur.__init__()
    compteur.set_limits(TokenLimits(daily_output_limit=10))
    compteur._today_output = 10
    verdict = compteur.check_limits(input_tokens=1, output_tokens=0, model="mistral-5-0-flash", provider="mistral", board=True)
    assert verdict["allowed"] is False
    assert any("Pour la relever" in erreur and "champ « Limite quotidienne de sortie »" in erreur and "minuit" in erreur
               for erreur in verdict["errors"])
