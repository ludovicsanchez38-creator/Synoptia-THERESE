"""0.93 (Plateau, passe 6) : « enlève la diapo du graphique » vidait aussi le titre de trois cartes.

Mistral Large recopie « La machine » et « Prêtée, entretenue… », deux cadres voisins, en « La machine : prêtée, entretenue… »."""
from pathlib import Path

from app.services.retouche.geste import retoucher
from pptx import Presentation
from pptx.util import Inches

CARTES = (("La machine", "Prêtée, entretenue chaque trimestre."), ("Le café", "24,90 € HT le kilo."), ("La formation", "Une demi-journée pour vos équipes."))


def _presentation(tmp_path: Path) -> Path:
    p = Presentation()

    def ecrire(d, x, y, texte):
        d.shapes.add_textbox(Inches(x), Inches(y), Inches(2.5), Inches(1)).text_frame.text = texte

    d = p.slides.add_slide(p.slide_layouts[6])
    ecrire(d, 1, 0, "Ce que nous vous proposons")
    for rang, (titre, texte) in enumerate(CARTES):
        ecrire(d, 1 + 3 * rang, 2, titre)
        ecrire(d, 1 + 3 * rang, 3, texte)
    ecrire(p.slides.add_slide(p.slide_layouts[6]), 1, 1, "Vos clients en boivent plus")
    p.save(str(tmp_path / "offre.pptx"))
    return tmp_path / "offre.pptx"


def _textes(chemin: Path) -> list[list[str]]:
    return [[s.text_frame.text for s in d.shapes] for d in Presentation(str(chemin)).slides]


def test_retirer_une_diapositive_ne_touche_pas_aux_cartes(tmp_path):
    source = _presentation(tmp_path)
    contenu = ("## Ce que nous vous proposons\n- La machine : prêtée, entretenue chaque trimestre.\n- Le café : 24,90 € HT le kilo.\n"
               "- La formation : une demi-journée pour vos équipes.")
    bilan = retoucher("pptx", source, contenu, tmp_path / "a.pptx", message="enlève la dernière diapo")
    assert _textes(tmp_path / "a.pptx") == _textes(source)[:1] and not bilan.modifies


def test_un_vrai_changement_dans_la_carte_passe(tmp_path):
    source = _presentation(tmp_path)
    contenu = ("## Ce que nous vous proposons\n- La machine : prêtée, entretenue chaque trimestre.\n- Le café : 26,00 € HT le kilo.\n"
               "- La formation : une demi-journée pour vos équipes.\n\n---\n\n## Vos clients en boivent plus")
    retoucher("pptx", source, contenu, tmp_path / "a.pptx", message="passe le café à 26 €")
    assert "26,00 € HT le kilo." in _textes(tmp_path / "a.pptx")[0] and "Le café" in _textes(tmp_path / "a.pptx")[0]
