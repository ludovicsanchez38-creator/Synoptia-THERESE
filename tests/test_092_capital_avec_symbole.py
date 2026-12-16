"""0.92, vague de personas du 16/12 (défaut D-12) : le capital « 5 000 € »
saisi dans le profil était refusé au moment du PDF du devis.

Le profil se disait complet ; le PDF réclamait le « capital social », sans
dire qu'il fallait l'écrire en chiffres seuls. Données inventées.
"""
from decimal import Decimal

import pytest
from app.services.user_profile import UserProfile, montant_du_capital


@pytest.mark.parametrize("saisie", ["5 000 €", "5000€", "5 000 EUR", "5 000 euros", "5000,00", "5 000"])
def test_le_capital_s_ecrit_comme_on_le_tape(saisie):
    assert montant_du_capital(saisie) == Decimal("5000")


@pytest.mark.parametrize("saisie", ["", "cinq mille", "€", "-10 €"])
def test_un_capital_illisible_reste_refuse(saisie):
    assert montant_du_capital(saisie) is None


def test_le_profil_ne_reclame_plus_un_capital_saisi_avec_le_symbole():
    profil = UserProfile(
        name="Alix Fictive", company="Atelier Fictif", legal_form="SARL", share_capital="5 000 €",
        address="1 rue de l'Essai, 00000 Ville", siret="00000000000000",
    )
    assert "capital social" not in profil.missing_invoice_identity_fields()
