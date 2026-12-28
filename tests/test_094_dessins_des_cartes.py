"""j-courrier-032. Une offre avec un dessin entouré d’ornements répétés."""

import pytest
from app.services.retouche.geste import retoucher
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN
from pptx.util import Cm, Pt

OFFRES = [
    ["12 €", "par cours", "Dessin", "Au crayon", "Sur papier"],
    ["28 €", "par cours", "Aquarelle", "Sur le motif", "En extérieur"],
    ["35 €", "par cours", "Gravure", "Sur plaque", "À l’atelier"],
    ["19 €", "par cours", "Pastel", "Sur vélin"],
]


def _ecrire(forme, lignes):
    forme.text = "\n".join(lignes)
    forme.text_frame.word_wrap = True
    for p in forme.text_frame.paragraphs:
        p.alignment = PP_ALIGN.CENTER
        for r in p.runs:
            r.font.size = Pt(15)


def fabriquer(source, vertical):
    p = Presentation()
    p.slide_width, p.slide_height = (Cm(24), Cm(33)) if vertical else (Cm(32), Cm(18))
    formes = p.slides.add_slide(p.slide_layouts[6]).shapes
    _ecrire(formes.add_textbox(Cm(1), Cm(0.5), Cm(20), Cm(1.5)), ["Ateliers à la carte"])
    for k, lignes in enumerate(OFFRES[:3]):
        x, y = (3, 5 + 9 * k) if vertical else (4 + 9 * k, 4)
        rond = formes.add_shape(MSO_SHAPE.OVAL, Cm(x), Cm(y), Cm(5), Cm(5))
        _ecrire(rond, lignes[:2])
        for d in (-1.2, 5.7):
            dx, dy = (2, d) if vertical else (d, 2)
            formes.add_shape(MSO_SHAPE.DIAMOND, Cm(x + dx), Cm(y + dy), Cm(0.5), Cm(0.5))
        for i, texte in enumerate([lignes[2:3], lignes[3:]]):
            a, b = (x + 7, y + 1.5 * i) if vertical else (x - 1, y + 6 + 1.5 * i)
            _ecrire(formes.add_textbox(Cm(a), Cm(b), Cm(7), Cm(1.5 + i)), texte)
    p.save(source)


def ajouter(source, sortie, nom_avant, message):
    lignes = [[c[2], *c[:2], *c[3:]] if nom_avant else c for c in OFFRES]
    contenu = "\n".join(["## Ateliers à la carte", *(x for c in lignes for x in c)])
    retoucher("pptx", source, contenu, sortie, message=message)


@pytest.mark.parametrize("vertical", [False, True])
@pytest.mark.parametrize("nom_avant", [False, True])
def test_un_dessin_de_plus(tmp_path, vertical, nom_avant):
    source, sortie = tmp_path / "arts.pptx", tmp_path / "cours.pptx"
    fabriquer(source, vertical)
    ajouter(source, sortie, nom_avant, "Ajoute aussi le pastel sur vélin à 19 € par cours.")
    formes = Presentation(sortie).slides[0].shapes
    ronds = [f for f in formes if f.name.startswith("Oval")]
    ornements = [f for f in formes if f.name.startswith("Diamond")]
    assert [f.text for f in ronds] == ["\n".join(c[:2]) for c in OFFRES]
    assert len(ornements) == 2 * len(OFFRES)
    for k, f in enumerate(ronds):
        assert f.width == f.height
        assert [x.text for x in formes if x.has_text_frame and x.text == OFFRES[k][2]] == [OFFRES[k][2]]
        axe = "top" if vertical else "left"
        a, b = sorted(getattr(x, axe) for x in ornements[2*k:2*k + 2])
        assert a < getattr(f, axe) < getattr(f, axe) + f.width < b
    assert [f.text for f in formes if f.name.startswith("TextBox")] == [
        "Ateliers à la carte", *(x for c in OFFRES for x in (c[2], "\n".join(c[3:])))]


def test_ne_pas_recouvrir_une_annotation_independante(tmp_path):
    from app.services.retouche.commun import NonRetouchable

    source = tmp_path / "arts.pptx"
    fabriquer(source, False)
    p = Presentation(source)
    _ecrire(p.slides[0].shapes.add_textbox(Cm(19.8), Cm(7), Cm(0.9), Cm(1)), ["A"])
    note = tmp_path / "note.pptx"
    p.save(note)
    with pytest.raises(NonRetouchable, match="recouvre"):
        ajouter(note, tmp_path / "cours.pptx", False, "Un atelier en plus, le pastel à 19 € par cours.")


@pytest.mark.parametrize("message", [
    "Il manque une formule, pastel sur vélin, dix-neuf euros.",
    "Mets le cours de pastel en quatrième position avec son tarif de 19 €.",
    "Sur la même page, je voudrais proposer aussi le pastel sur vélin à 19 €.",
])
def test_chaque_nom_reste_avec_son_tarif(tmp_path, message):
    source, sortie = tmp_path / "arts.pptx", tmp_path / "copie.pptx"
    fabriquer(source, False)
    ajouter(source, sortie, True, message)
    formes = Presentation(sortie).slides[0].shapes
    for prix, unite, nom, *_ in OFFRES:
        rond, = [f for f in formes if f.has_text_frame and f.text == f"{prix}\n{unite}"]
        legende, = [f for f in formes if f.has_text_frame and f.text == nom]
        assert abs(rond.left + rond.width / 2 - legende.left - legende.width / 2) <= 1
        assert rond.top + rond.height < legende.top


def test_ne_pas_deplacer_le_tarif_d_une_note_independante():
    from app.services.retouche.cartes_composees import ordre_des_cadres
    from app.services.retouche.commun import Bloc

    cartes = [["12 €", "Dessin"], ["18 €", "Fusain"], ["20 €", "Gravure"]]
    fin = ["Renseignements", "Supplément de 3 €", "Cadre non fourni"]
    lus = [Bloc("texte", t) for t in [*(x for c in cartes for x in reversed(c)), *fin]]
    assert [b.texte for b in ordre_des_cadres(lus, cartes)] == [*(x for c in cartes for x in c), *fin]


def test_nouveau_tarif_quand_les_anciens_sont_identiques():
    from app.services.retouche.cartes_composees import ordre_des_cadres
    from app.services.retouche.commun import Bloc

    cartes = [["20 €", "par cours", nom] for nom in ("Pastel", "Crayon", "Gouache")]
    lus = [Bloc("texte", t) for prix, unite, nom in [*cartes, ["21 €", "par cours", "Buvard"]] for t in (nom, prix, unite)]
    assert [b.texte for b in ordre_des_cadres(lus, cartes)][-3:] == ["21 €", "par cours", "Buvard"]
