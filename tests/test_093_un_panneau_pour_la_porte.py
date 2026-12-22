"""0.93 (Plateau, passe 8) : « un panneau à coller sur la porte » sortait en corps 11, en haut d'une page vide."""
import pytest
from app.services.skills.demande_de_document import affiche_demandee


@pytest.mark.parametrize("demande", [
    "Fais-moi un panneau à coller sur la porte du caveau : fermé pour les fêtes", "un mot à scotcher sur la vitrine",
    "il me faut un papier pour mettre sur la porte", "Fais un Word à afficher à l'entrée avec les horaires", "un panneau « ouvert le dimanche »"])
def test_ce_qui_se_colle_sur_une_porte_se_lit_de_loin(demande):
    assert affiche_demandee([demande])


@pytest.mark.parametrize("demande", [
    "Un devis pour un panneau solaire", "Une fiche sur les panneaux solaires pour l'entrée du salon", "Rédige un message à mettre sur la page Facebook",
    "une lettre à mettre dans la boîte", "un texte à poser sur la table"])
def test_le_reste_garde_sa_taille(demande):
    assert not affiche_demandee([demande])
