"""0.93 (Plateau, passe 10) : « nouvelle formule Duo » : le bandeau de titre posé au-dessus du fond de sa carte. Vu à la mesure, corrigé après. Données inventées."""
from pathlib import Path

import pytest
from app.services.file_parser import extract_text
from app.services.retouche.cartes_composees import grille
from app.services.retouche.geste import retoucher
from pptx import Presentation
from pptx.util import Cm, Pt

STAGES = (("Découverte", "35 € par personne", "Deux heures"), ("Tournage", "65 € par personne", "Une demi-journée"), ("Week-end", "180 € par personne", "Deux jours"))


def _stages(chemin: Path, *, bandeau_en_bas: bool = False) -> Path:
    """Chaque carte : un bandeau de titre, puis un fond clair dessous, bord à bord. Le titre est dans le bandeau, pas sur le fond."""
    p = Presentation()
    p.slide_width, p.slide_height = Cm(33.87), Cm(19.05)
    s = p.slides.add_slide(p.slide_layouts[6])

    def texte(x, y, large, dit, corps):
        run = s.shapes.add_textbox(Cm(x), Cm(y), Cm(large), Cm(1.5)).text_frame.paragraphs[0].add_run()
        run.text, run.font.size = dit, Pt(corps)

    texte(2, 1, 28, "Trois façons de venir", 32)
    for k, (nom, prix, duree) in enumerate(STAGES):
        x = 2 + 10.2 * k
        bande = s.shapes.add_shape(1, Cm(x), Cm(13.4 if bandeau_en_bas else 4.4), Cm(9.4), Cm(2)).text_frame
        bande.text = nom
        s.shapes.add_shape(1, Cm(x), Cm(4.4 if bandeau_en_bas else 6.4), Cm(9.4), Cm(9))
        texte(x + 0.5, 7, 8.4, prix, 18)
        texte(x + 0.5, 9, 8.4, duree, 16)
    p.save(chemin)
    return chemin


@pytest.mark.parametrize("bandeau_en_bas", [False, True])
def test_le_bandeau_de_titre_fait_partie_de_sa_carte(tmp_path, bandeau_en_bas):
    """« Duo, 90 € pour deux » : trois bandeaux restaient au-dessus de quatre cartes, et « Duo » s'écrivait dans la description du Week-end. Trois fois sur trois."""
    chemin = _stages(tmp_path / "s.pptx", bandeau_en_bas=bandeau_en_bas)
    cartes = grille(Presentation(str(chemin)).slides[0].shapes._spTree)
    assert cartes is not None and [len(c) for c in cartes.cartes] == [4, 4, 4]
    lues = [x for x in extract_text(chemin).split("\n") if x.strip() and not x.startswith("---")]
    neuf = "## " + "\n".join([*lues, *(["Duo", "90 € pour deux", "2 h"] if not bandeau_en_bas else ["Duo", "90 € pour deux", "2 h"])])
    bilan = retoucher("pptx", chemin, neuf, tmp_path / "r.pptx", message="nouvelle formule Duo, 90 € pour deux, 2 h")
    apres = grille(Presentation(str(tmp_path / "r.pptx")).slides[0].shapes._spTree)
    assert [len(c) for c in apres.cartes] == [4] * 4 and not bilan.gardes and len(bilan.ajoutes) == 1
    from app.services.retouche.cartes_composees import _texte

    assert sorted(t for f in apres.cartes[3] if (t := _texte(f))) == ["2 h", "90 € pour deux", "Duo"]
    assert sorted(t for f in apres.cartes[2] if (t := _texte(f))) == sorted(STAGES[2])
