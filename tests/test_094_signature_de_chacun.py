"""Les deux parties qui prennent un engagement peuvent le signer."""
import pytest
from app.services.skills.guides_de_format import guide_pour


@pytest.mark.parametrize("demande", [
    "Un accord à faire signer pour les livres confiés, chacun garantit sa part.",
    "Fais le contrat Word pour les bijoux en dépôt, on le signe tous les deux.",
    "Prépare le PDF à signer pour les tirages de l’exposition.",
])
def test_chacun_signe_son_engagement(demande):
    assert "signature de chacun" in guide_pour([demande])


@pytest.mark.parametrize("demande", ["Un Word pour mon inventaire", "Change la signature de mes mails", "Un tableau Excel", "Une diapo"])
def test_pas_de_consigne_de_plus_ailleurs(demande):
    assert "signature de chacun" not in guide_pour([demande])
