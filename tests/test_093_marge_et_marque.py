"""0.93 (Plateau, passe 6) : « Je gagne combien au kilo et en % ? » nommait « taux de marge » le taux de marque, et l'inverse."""
from app.services.tool_capabilities import capacites_outils


def test_les_deux_taux_sont_definis():
    assert "Taux de marge = marge / coût ; taux de marque = marge / prix de vente" in capacites_outils(["calculer"])
