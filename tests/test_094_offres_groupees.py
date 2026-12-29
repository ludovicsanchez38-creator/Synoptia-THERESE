"""Une offre peut être un groupe PowerPoint entier, en ligne ou en colonne."""

import pytest
from app.services.retouche.geste import retoucher
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Cm


@pytest.mark.parametrize(("nom", "message"), [
    ("Plaque", "Je ne propose plus la plaque."),
    ("Micro", "Supprime la formule Micro."),
    ("Carte", "Enlève l’offre Carte du milieu."),
])
@pytest.mark.parametrize("vertical", [True, False])
def test_le_prix_part_avec_le_groupe(tmp_path, nom, message, vertical):
    p = Presentation()
    s = p.slides.add_slide(p.slide_layouts[6]).shapes
    s.add_textbox(Cm(1), Cm(0), Cm(18), Cm(1)).text = "Nos offres"
    for k, (libelle, prix) in enumerate([("Découverte", "29 €"), (nom, "71 €"), ("Intégrale", "95 €")]):
        x, y = (2, 2 + 5 * k) if vertical else (1 + 8 * k, 3)
        g = s.add_group_shape().shapes
        g.add_shape(MSO_SHAPE.RECTANGLE, Cm(x), Cm(y), Cm(7), Cm(4))
        g.add_textbox(Cm(x), Cm(y), Cm(6), Cm(1)).text = libelle
        g.add_textbox(Cm(x), Cm(y + 2), Cm(6), Cm(1)).text = prix
    src, dst = tmp_path / "gamme.pptx", tmp_path / "copie.pptx"
    p.save(src)
    avant = src.read_bytes()
    bilan = retoucher("pptx", src, "## Nos offres\nDécouverte\n29 €\nIntégrale\n95 €", dst, message=message,
                      comprise={"reprise": "corriger", "a_retirer": [f"**{nom}**"]})
    groupes = [f for f in Presentation(dst).slides[0].shapes if f.shape_type == 6]
    assert [[x.text for x in g.shapes if x.has_text_frame and x.text] for g in groupes] == [["Découverte", "29 €"], ["Intégrale", "95 €"]]
    assert groupes[0].top + groupes[0].height <= groupes[1].top if vertical else groupes[0].left + groupes[0].width <= groupes[1].left
    assert bilan.retires == [f"{nom} / 71 €"] and not bilan.gardes
    assert src.read_bytes() == avant
