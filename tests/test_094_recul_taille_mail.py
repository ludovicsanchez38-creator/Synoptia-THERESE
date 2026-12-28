"""Une taille relative de police ordinaire reste lisible dans un courriel HTML."""

import pytest
from app.services.html_sanitizer import texte_du_mail


@pytest.mark.parametrize("taille", ["1em", "0.9rem", "1.2em", "90%"])
def test_le_solde_en_taille_relative_reste_lisible(taille):
    html = f'<p>Devis accepté.</p><p style="font-size:{taille}">Solde dû à la pose : 320 €</p>'
    assert "Solde dû à la pose : 320 €" in texte_du_mail(html)


@pytest.mark.parametrize("taille", ["1em", "100%"])
def test_une_taille_relative_ne_revele_pas_le_texte_masque(taille):
    html = f'<div style="font-size:0"><span style="font-size:{taille}">Caché</span></div>'
    assert texte_du_mail(html) == ""
