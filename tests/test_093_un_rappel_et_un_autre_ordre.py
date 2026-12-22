"""0.93 (Plateau, passe 7) : « Rappelle-moi demain à 7 h 45 de sortir la voiture, et réponds à M. Untel que c'est bon » posait un seul
rappel, dont le texte avalait la réponse à écrire. Rien ne disait que le mail n'existait pas."""
import pytest
from app.services.premiers_gestes import demande_de_rappel_horaire


@pytest.mark.parametrize("message", [
    "Rappelle-moi demain à 7 h 45 de sortir la voiture de prêt, et réponds à M. Untel que c'est bon pour le 6",
    "rappelle moi à 9h d'appeler Yvan et envoie-lui le devis",
    "Rappelle-moi demain à 9 h d'appeler Yvan. Prépare aussi un mail pour la mairie",
    "Rappelle-moi le 6 janvier à 8 h de préparer la voiture puis écris à Hugues pour confirmer",
])
def test_deux_ordres_partent_ensemble_au_modele(message):
    assert not demande_de_rappel_horaire(message)


@pytest.mark.parametrize("message", [
    "Rappelle-moi demain à 9 h d'appeler Yvan",
    "Rappelle-moi demain à 9 h de préparer le devis et d'envoyer le mail à la mairie",
    "Rappelle-moi à 14h30 que Coralie finit plus tôt et que Yanis ferme",
    "Rappelle-moi demain à 9 h : appelle Yvan, envoie le devis",
    "Rappelle-moi à 18 h",
    "Rappelle-moi demain à 8 h de sortir le dossier note de frais",
    "Rappelle-moi demain à 8 h de vérifier si Paul a fait son devis et le mien",
])
def test_un_rappel_seul_reste_sur_le_poste(message):
    assert demande_de_rappel_horaire(message)
