"""Le choix du numéro recommence avant la première émission de chaque année."""

from pathlib import Path

import pytest
from app.services.mode_d_emploi import note_du_mode_d_emploi


@pytest.mark.parametrize("question", [
    "Comment choisir mon premier numéro de facture pour 2027 ?",
    "Où changer mon premier numéro de facture en janvier ?",
    "Comment régler mon premier numéro de facture cette année ?",
    "Comment choisir mon premier numéro de facture ?",
])
def test_la_carte_du_premier_numero_concerne_une_annee(question):
    aide = note_du_mode_d_emploi([question])
    ligne, = (texte for texte in aide.splitlines() if "Confirmer ce numéro" in texte)
    assert "avant la première émission de chaque année" in ligne
    assert "Vérifier le numéro" in ligne and "année de la carte" in ligne
    assert "définitif" in ligne and "aucune facture" in ligne


def test_le_guide_renouvelle_le_choix():
    guide = (Path.cwd() / "docs/USER_GUIDE_ALPHA.md").read_text(encoding="utf-8")
    aide = guide.split("**Reprendre ta numérotation.**", 1)[1].split("\n\n")[0]
    assert "avant la première émission de chaque année" in aide.lower()
    assert "année" in aide and "carte" in aide and "42" in aide
    assert "définitif" in aide and "aucune facture" in aide and "série des devis" in aide
