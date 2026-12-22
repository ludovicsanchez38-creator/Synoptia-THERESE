"""0.93 (Plateau, passe 8) : les cartes d'une vraie présentation. Un fond et des cadres de tailles différentes, une vedette, un badge, des
ronds numérotés, un filet, une photo, six cartes sur deux lignes. « Ajoute une formule Prestige » laissait les filets et les descriptions
sur place, écrasait les ronds, ou ajoutait une carte vide."""
import pytest
from app.services.file_parser import extract_text
from app.services.retouche.geste import retoucher
from pptx import Presentation
from pptx.util import Cm, Pt

FORMULES = (("Découverte", "Trois vins, 45 minutes", "8 €"), ("Vigneronne", "Cinq vins et une planche de fromages de la ferme voisine", "19 €"), ("Grand soir", "Sept vins, repas", "52 €"))


class Dessin:
    def __init__(self):
        self.p = Presentation()
        self.p.slide_width, self.p.slide_height = Cm(33.87), Cm(19.05)
        self.s = self.p.slides.add_slide(self.p.slide_layouts[6])
        self.texte(2, 1, 28, 2, "Nos formules", 32)

    def fond(self, x, y, large, haut, genre=5, texte=""):
        f = self.s.shapes.add_shape(genre, Cm(x), Cm(y), Cm(large), Cm(haut))
        f.text_frame.text = texte
        return f

    def texte(self, x, y, large, haut, texte, corps=16):
        t = self.s.shapes.add_textbox(Cm(x), Cm(y), Cm(large), Cm(haut))
        t.text_frame.word_wrap = True
        r = t.text_frame.paragraphs[0].add_run()
        r.text, r.font.size = texte, Pt(corps)

    def garder(self, chemin):
        self.p.save(chemin)
        return chemin


def _formules(tmp_path, *, vedette=False, badge=False, ronds=False):
    d = Dessin()
    for k, (nom, dit, prix) in enumerate(FORMULES):
        x, plus = 2 + 10.2 * k, vedette and k == 1
        d.fond(x - 0.3 * plus, 4.6 - 0.8 * plus, 9.4 + 0.6 * plus, 11 + 1.6 * plus)
        if ronds:
            d.fond(x + 0.6, 5.2, 1.6, 1.6, 9, str(k + 1))
            d.s.shapes.add_connector(1, Cm(x + 0.6), Cm(7.4), Cm(x + 8.8), Cm(7.4))
        d.texte(x + 2.5, 5.2, 6.6, 1.2, nom, 22)
        d.texte(x + 0.6, 7.8, 8.2, (0.9, 2.6, 1.7)[k], dit)
        d.texte(x + 0.6, 13, 8.2, 1.4, prix, 24)
    if badge:
        d.fond(14.2, 3.8, 5.4, 1.1, texte="Le plus choisi")
    return d.garder(tmp_path / "formules.pptx")


def _cartes(chemin):
    """Ce qui se trouve vraiment sur chaque fond, dans l'ordre de lecture."""
    formes = list(Presentation(str(chemin)).slides[0].shapes)
    fonds = sorted((f for f in formes if f.shape_type == 1 and f.width > Cm(6) and f.height > Cm(3)), key=lambda f: (f.top + f.height // 2, f.left))
    reste = [f for f in formes if f.has_text_frame and f.text_frame.text.strip() and f not in fonds and f.text_frame.text != "Nos formules"]
    sur = [[z for z in reste if f.left <= z.left + z.width // 2 <= f.left + f.width and f.top - Cm(1) <= z.top + z.height // 2 <= f.top + f.height] for f in fonds]
    assert sum(len(x) for x in sur) == len(reste), "un texte n'est sur aucune carte"
    assert all(z.left >= f.left and z.left + z.width <= f.left + f.width + Cm(0.1) for f, x in zip(fonds, sur, strict=True) for z in x)
    return [[z.text_frame.text for z in sorted(x, key=lambda z: (z.top, z.left))] for x in sur], fonds, formes


def _ajouter(source, tmp_path, *neuves, apres="52 €"):
    texte = extract_text(source)
    fin = texte.rindex(apres) + len(apres)
    contenu = texte[:fin] + "\n" + "\n".join(neuves) + texte[fin:]
    return retoucher("pptx", source, contenu, tmp_path / "s.pptx", message="ajoute " + " ".join(neuves))


NEUVE = ("Prestige", "Six vins, deux heures", "35 €")


@pytest.mark.parametrize("dessin", [{}, {"vedette": True}, {"badge": True}])
def test_une_formule_de_plus_garde_chaque_texte_sur_sa_carte(tmp_path, dessin):
    bilan = _ajouter(_formules(tmp_path, **dessin), tmp_path, *NEUVE)
    lues, _, _ = _cartes(tmp_path / "s.pptx")
    attendues = [list(f) for f in FORMULES] + [list(NEUVE)]
    if dessin.get("badge"):
        attendues[1].insert(0, "Le plus choisi")
    assert sorted(lues) == sorted(attendues) and len(bilan.ajoutes) == 1


def test_les_ronds_restent_ronds_et_les_filets_suivent(tmp_path):
    _ajouter(_formules(tmp_path, ronds=True), tmp_path, "4", *NEUVE)
    _, fonds, formes = _cartes(tmp_path / "s.pptx")
    ronds = [f for f in formes if f.shape_type == 1 and f.width < Cm(3)]
    filets = [f for f in formes if f.shape_type is None or f.element.tag.endswith("cxnSp")]
    assert len(ronds) == len(filets) == len(fonds) == 4 and all(abs(r.width - r.height) < Cm(0.05) for r in ronds)
    assert all(any(f.left <= t.left and t.left + t.width <= f.left + f.width for f in fonds) for t in filets)


@pytest.mark.parametrize("dessin", [{}, {"vedette": True}, {"badge": True}])
def test_une_formule_de_moins_emporte_tout_ce_qui_est_sur_sa_carte(tmp_path, dessin):
    source = _formules(tmp_path, **dessin)
    contenu = "\n".join(ligne for ligne in extract_text(source).split("\n") if ligne.strip() not in FORMULES[1])
    retoucher("pptx", source, contenu, tmp_path / "s.pptx", message="enlève la formule Vigneronne")
    assert _cartes(tmp_path / "s.pptx")[0] == [list(FORMULES[0]), list(FORMULES[2])]


VINS = (("Rosé", "Frais, 7 €"), ("Blanc", "Vif, 10 €"), ("Rouge", "Rond, 9 €"), ("Vieilles vignes", "De garde, 18 €"), ("Bulles", "Festif, 12 €"), ("Magnum", "Pour douze, 20 €"))


def _damier(tmp_path, colonnes, combien):
    d = Dessin()
    large = 9.4 if colonnes == 3 else 14.4
    for k, (nom, dit) in enumerate(VINS[:combien]):
        x, y = 2 + (large + 0.8) * (k % colonnes), 4.2 + 6.6 * (k // colonnes)
        d.fond(x, y, large, 5.8)
        d.texte(x + 0.6, y + 0.6, large - 1.2, 1.4, nom, 22)
        d.texte(x + 0.6, y + 2.6, large - 1.2, 2, dit)
    return d.garder(tmp_path / "damier.pptx")


@pytest.mark.parametrize(("colonnes", "combien"), [(3, 6), (2, 4), (3, 5)])
def test_une_carte_de_plus_dans_un_damier(tmp_path, colonnes, combien):
    _ajouter(_damier(tmp_path, colonnes, combien), tmp_path, "Garance", "Épicé, 14 €", apres=VINS[combien - 1][1])
    lues, fonds, _ = _cartes(tmp_path / "s.pptx")
    assert lues == [*(list(v) for v in VINS[:combien]), ["Garance", "Épicé, 14 €"]]
    assert max(f.left + f.width for f in fonds) <= Cm(33.87) and max(f.top + f.height for f in fonds) <= Cm(19.05)


def test_une_carte_de_moins_dans_un_damier_ne_laisse_pas_de_trou(tmp_path):
    source = _damier(tmp_path, 3, 6)
    contenu = "\n".join(ligne for ligne in extract_text(source).split("\n") if ligne.strip() not in VINS[1])
    retoucher("pptx", source, contenu, tmp_path / "s.pptx", message="enlève le Blanc")
    lues, fonds, _ = _cartes(tmp_path / "s.pptx")
    assert lues == [list(v) for k, v in enumerate(VINS) if k != 1] and len({(f.left, f.top) for f in fonds}) == 5 and fonds[1].left > fonds[0].left
