"""0.93 (Plateau, passe 11) : une présentation neuve. « ## 1 900 € HT » suivi de « Montant : 1 900 € HT » imprimait deux fois le même prix, côte à côte ; et
« organisationnelles » se coupait en deux dans une carte étroite."""
from app.services.skills.pptx_composition import ChiffreEnTitre, composer
from app.services.skills.pptx_mise_en_page import taille_qui_tient


def test_le_prix_en_titre_redit_dans_la_liste_ne_compte_qu_une_fois():
    c = composer("Mon prix", [ChiffreEnTitre("**1 900 € HT**"), "**Prestation** : accompagnement prévention du bruit", "**Format** : trois visites sur deux mois",
                              "**Montant** : **1 900 € HT**", "**Modalités** : à préciser"])
    assert c.genre == "cartes" and [chef for chef, _ in c.elements] == ["Prestation", "Format", "Montant", "Modalités"]
    assert str(c).count("1 900 €") == 1


def test_un_prix_en_titre_sans_redite_reste_un_grand_chiffre():
    c = composer("Mon prix", [ChiffreEnTitre("**1 900 € HT**"), "Les trois visites et la restitution"])
    assert c.genre == "chiffres" and c.elements == [("1 900 € HT", "Les trois visites et la restitution")]


async def test_un_mot_long_tient_entier_dans_une_carte_etroite(tmp_path):
    from app.services.skills.pptx_mise_en_page import _cartes

    class Toile:
        class p:
            surface = accent = "22D3EE"

        def __init__(self):
            self.tailles = []

        def bloc(self, *_, **__):
            return None

        def texte(self, x, y, large, haut, texte, taille, **_):
            self.tailles.append((large, texte, taille))

    toile = Toile()
    _cartes(toile, [(c, [t]) for c, t in (("Repérer", "sources de bruit"), ("Évaluer", "risques"), ("Agir", "mesures techniques et organisationnelles"), ("Sensibiliser", "équipes"))], 1.8)
    for large, texte, taille in toile.tailles:
        assert max(len(m) for m in texte.split()) * taille * 0.53 <= large * 72 + 1, (texte, taille)
    assert taille_qui_tient("organisationnelles", 2.1, 1, (20, 18, 16, 14, 13, 12)) <= 14
