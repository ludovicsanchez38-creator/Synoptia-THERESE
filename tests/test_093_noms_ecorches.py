"""0.93 (Plateau, passe 6) : un nom propre de la demande qui perd une lettre dans le document se corrige avant la carte."""
import pytest
from app.services.noms_ecorches import document_a_revoir, nom_ecorche

ETIQUETTE = "Fais-moi une étiquette pour le Rwanda Nyamasheke, 250 g, torréfié le 4 janvier"


def test_le_nom_qui_a_perdu_une_lettre():
    assert nom_ecorche(ETIQUETTE, "# CAFÉ\n\nRWANDA NYAMSHEKE\n\n250 g") == ("Nyamasheke", "NYAMSHEKE")
    motif = document_a_revoir(ETIQUETTE, "Étiquette Rwanda Nyamasheke", "RWANDA NYAMSHEKE")
    assert motif.startswith("DOCUMENT À REVOIR") and "« Nyamasheke »" in motif and "« NYAMSHEKE »" in motif


@pytest.mark.parametrize(("demande", "contenu"), [
    (ETIQUETTE, "RWANDA NYAMASHEKE, 250 g"),
    ("Écris à Mme Estève", "Madame Esteve"),
    ("Une lettre pour la Boulangerie Masson", "Aux Boulangeries Masson"),
    ("Traduis en anglais la carte des cafés d'Éthiopie", "Ethiopia"),
    ("Une affiche pour Sisteron", "Venez à Forcalquier"),
    ("Prépare une présentation", "Préparer la saison"),
    ("Un mot pour Martine et Martin Delorme", "Chère Martine, cher Martin"),
    ("Résume ce fichier\n\n[Fichiers joints: Nyamasheke.docx]", "NYAMSHEKE"),
])
def test_ce_qui_n_est_pas_une_faute(demande, contenu):
    assert nom_ecorche(demande, contenu) is None
