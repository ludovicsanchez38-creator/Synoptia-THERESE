"""Une carte plus courte conserve les cadres du modèle et la place du prix."""

import pytest
from app.services.retouche.geste import retoucher
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE
from pptx.util import Cm, Pt


def _texte(formes, x, y, largeur, hauteur, dit):
    cadre = formes.add_textbox(Cm(x), Cm(y), Cm(largeur), Cm(hauteur))
    ligne = cadre.text_frame.paragraphs[0].add_run()
    ligne.text, ligne.font.size = dit, Pt(15)


def _origine(tmp_path, bandes):
    source = tmp_path / "cuisine.pptx"
    p = Presentation()
    p.slide_width, p.slide_height = Cm(30), Cm(19)
    s = p.slides.add_slide(p.slide_layouts[6])
    _texte(s.shapes, 1, 0, 25, 2, "Trois ateliers")
    ateliers = [
        ["Le pain", "Deux heures", "Au levain", "35 €"],
        ["Les pâtes", "Trois heures", "Aux œufs", "49 €"],
        ["Le riz", "Quatre heures", "Au safran", "54 €"],
    ]
    for rang, atelier in enumerate(ateliers):
        if bandes:
            y = 2 + 5 * rang
            s.shapes.add_shape(1, Cm(1), Cm(y), Cm(28), Cm(4))
            for i, dit in enumerate(atelier):
                _texte(s.shapes, 1 + 7 * i, y, 7, 4, dit)
        else:
            groupe = s.shapes.add_group_shape()
            x = 1 + 9 * rang
            groupe.shapes.add_shape(1, Cm(x), Cm(4), Cm(8), Cm(10))
            for i, dit in enumerate(atelier):
                _texte(groupe.shapes, x, 5 + 2 * i, 8, 2, dit)
    _texte(s.shapes, 1, 17, 25, 1, "Ingrédients compris")
    p.save(source)
    return source, ateliers


@pytest.mark.parametrize("rang", [0, 1, 3])
@pytest.mark.parametrize("message", [
    "Une formule en plus pour les glaces",
    "Ce sera quatre cette année. Prévois aussi les glaces à 22 euros.",
    "Autre possibilité pour 22 €, une heure avec la sorbetière.",
    "Il manque le cours de glaces, fais-lui la même place.",
])
def test_groupe_ajoute_sans_laisser_de_texte_du_voisin(tmp_path, rang, message):
    chemin, ateliers = _origine(tmp_path, False)
    nouvelle = ["Les glaces", "Une heure", "22 €"]
    ateliers.insert(rang, nouvelle)
    contenu = "\n".join(["## Quatre ateliers", *(x for a in ateliers for x in a), "Ingrédients compris"])
    sortie = tmp_path / "cours.pptx"
    retoucher("pptx", chemin, contenu, sortie, message=message,
              comprise={"a_retirer": ["Trois ateliers"]})
    formes = Presentation(sortie).slides[0].shapes
    groupes = [f for f in formes if f.shape_type == MSO_SHAPE_TYPE.GROUP]
    assert len(groupes) == 4
    for groupe, textes in zip(groupes, ateliers, strict=True):
        cadres = [f.text for f in groupe.shapes if f.has_text_frame and f.text]
        assert cadres == textes
        assert groupe.shapes[-1].text == textes[-1]
        assert len(groupe.shapes) == 5
    assert [f.text for f in formes if f.has_text_frame] == ["Quatre ateliers", "Ingrédients compris"]


def test_chaque_texte_reste_centre_dans_sa_bande(tmp_path):
    chemin, ateliers = _origine(tmp_path, True)
    ateliers.append(["Les glaces", "Une heure", "À la vanille", "22 €"])
    contenu = "\n".join(["## Quatre ateliers", *(x for a in ateliers for x in a), "Ingrédients compris"])
    sortie = tmp_path / "cours.pptx"
    retoucher("pptx", chemin, contenu, sortie, message="Mets aussi l’atelier des glaces",
              comprise={"a_retirer": ["Trois ateliers"]})
    formes = Presentation(sortie).slides[0].shapes
    fonds = sorted((f for f in formes if f.width == Cm(28)), key=lambda f: f.top)
    assert len(fonds) == 4
    for bande, atelier in zip(fonds, ateliers, strict=True):
        for dit in atelier:
            cadre, = [f for f in formes if f.has_text_frame and f.text == dit]
            assert abs(cadre.top + cadre.height / 2 - bande.top - bande.height / 2) < Cm(0.01)
            assert cadre.height <= bande.height


def test_un_badge_reste_rond_et_le_dernier_cadre_recoit_la_derniere_ligne(tmp_path):
    p = Presentation()
    p.slide_width, p.slide_height = Cm(30), Cm(19)
    s = p.slides.add_slide(p.slide_layouts[6])
    _texte(s.shapes, 1, 0, 25, 2, "Les ateliers")
    offres = [
        ["L’initiation", "160 €", "Cuisson", "Farines", "Le dimanche"],
        ["Le perfectionnement", "210 €", "Levain", "Pétrissage", "Le lundi"],
        ["Le diplôme", "1 490 €", "Crèmes", "Glaces", "Le mardi"],
    ]
    for rang, offre in enumerate(offres):
        groupe = s.shapes.add_group_shape()
        x = 1 + 9 * rang
        groupe.shapes.add_shape(1, Cm(x), Cm(4), Cm(8), Cm(11))
        _texte(groupe.shapes, x, 6, 6, 2, offre[0])
        rond = groupe.shapes.add_shape(9, Cm(x + 5), Cm(3), Cm(3), Cm(3))
        rond.text = offre[1]
        rond.text_frame.paragraphs[0].runs[0].font.size = Pt(17)
        cadre = groupe.shapes.add_textbox(Cm(x), Cm(9), Cm(8), Cm(3))
        cadre.text = "\n".join(offre[2:4])
        bas = groupe.shapes.add_shape(1, Cm(x), Cm(13), Cm(8), Cm(1.5))
        bas.text = offre[-1]
    source, sortie = tmp_path / "prix.pptx", tmp_path / "copie.pptx"
    p.save(source)
    offres.append(["Le stage", "1 220 €", "Entremets", "Le samedi"])
    contenu = "\n".join(["## Les ateliers", *(x for offre in offres for x in offre)])
    retoucher("pptx", source, contenu, sortie, message="Il y a un stage le samedi cette année")
    groupes = [f for f in Presentation(sortie).slides[0].shapes if f.shape_type == MSO_SHAPE_TYPE.GROUP]
    assert len(groupes) == 4
    for groupe, offre in zip(groupes, offres, strict=True):
        assert groupe.shapes[-1].text == offre[-1]
        assert groupe.shapes[2].text == offre[1]
        assert groupe.shapes[2].width == groupe.shapes[2].height
        assert groupe.shapes[1].text_frame.paragraphs[0].runs[0].font.size.pt < 15
