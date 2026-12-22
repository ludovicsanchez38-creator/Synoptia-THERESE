"""0.93 (Plateau, passe 1) : le relevé d'heures d'une équipe, à remplir.

Le reçu alignait les cinq jours de la semaine (« 0 valeur sur 5 lignes ; … ») sous un
tableau que la personne avait demandé vide."""

from app.services.skills.bilan_classeur import Bilan, phrase_du_vide


def _bilan(colonnes: int) -> Bilan:
    return Bilan(onglets=["Heures"], graphiques=[], formules=10, sur_du_vide=[f"G{i}" for i in range(2, 12)],
                 colonnes_creuses=[f"colonne « Jour {i} » : 0 valeur sur 5 lignes" for i in range(1, colonnes + 1)])


def test_cinq_colonnes_vides_se_disent_en_une():
    phrase = phrase_du_vide(_bilan(5))
    assert "colonne « Jour 1 » : 0 valeur sur 5 lignes; et 4 autres colonnes à remplir" in phrase and "Jour 2" not in phrase


def test_deux_colonnes_vides_restent_nommees():
    phrase = phrase_du_vide(_bilan(2))
    assert "Jour 1" in phrase and "Jour 2" in phrase and "autres" not in phrase
