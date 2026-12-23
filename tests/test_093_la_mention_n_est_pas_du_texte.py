"""0.93 (Plateau, passe 10) : « Rédigé avec l'IA de THÉRÈSE » s'imprimait en très grand au milieu d'une affiche. Vu à la mesure, corrigé après. Données inventées."""

import pytest
from app.services.skills.demande_de_document import poser_la_demande


@pytest.mark.parametrize("mention", ["Rédigé avec l’IA de THÉRÈSE", "*Rédigé avec l'IA de THÉRÈSE*", "> Rédigé avec l’IA de Thérèse."])
def test_la_mention_de_bas_de_page_ne_se_recopie_pas_dans_l_affiche(mention):
    arguments = {"format": "docx", "content": f"# ATELIER FERMÉ\n\nRéouverture lundi\n\n{mention}\n", "affiche": True}
    poser_la_demande(arguments, ["on ne lit rien de loin"])
    assert arguments["content"] == "# ATELIER FERMÉ\n\nRéouverture lundi"
    autre = {"format": "docx", "content": "Un texte rédigé avec l'IA de THÉRÈSE se relit avant de partir."}
    poser_la_demande(autre, ["une note"])
    assert autre["content"].startswith("Un texte rédigé")
