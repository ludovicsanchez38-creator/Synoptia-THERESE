"""0.93 (Plateau, passe 2) : « Fais une affiche Word pour mon stand… et ajoute mon logo ».

Le modèle cherchait le logo dans les fichiers, ne trouvait rien, et le tour se
fermait sur « Je n'ai trouvé aucun fichier » sans affiche : « affiche », « Word »
ou « menu » ne comptaient pas comme une création."""

import pytest
from app.services.outils_metier import OUTILS_METIER
from app.services.skills.intent_detector import demande_explicite_de_creation


@pytest.mark.parametrize("message", [
    "Fais une affiche Word pour mon stand du marché : Tajine 13,50 €. Souligne les prix et ajoute mon logo",
    "Fais-moi un Word avec le menu du réveillon", "Prépare un flyer pour le marché", "Écris-moi un Excel de suivi",
    "Je veux une carte des vins en Word", "Tu peux me faire un joli menu ?", "Il me faut un planning d'équipe Excel",
    "Fais des étiquettes pour les plats", "Prépare un contrat pour une cliente",
])
def test_ce_qui_se_cree_se_reconnait(message):
    assert demande_explicite_de_creation(message)


@pytest.mark.parametrize("message", [
    "Retrouve le Word du menu et ajoute mon logo", "Fais un Word à partir de mon compte rendu", "Fais un devis à Claire en PDF",
    "Fais un résumé Word du document sur la cantine", "Mets le tableau en rouge", "Le menu Word est où ?", "Fais une fiche contact",
])
def test_lire_ou_facturer_n_est_pas_creer_un_document(message):
    assert not demande_explicite_de_creation(message)


def test_la_date_de_validite_a_son_champ():
    """« Valable jusqu'au 31 janvier » finissait en note, sous un PDF valable jusqu'au 21."""
    champs = next(o for o in OUTILS_METIER if o["function"]["name"] == "create_invoice")["function"]["parameters"]["properties"]
    assert "valable jusqu" in champs["due_date"]["description"] and "Jamais dans notes" in champs["due_date"]["description"]
