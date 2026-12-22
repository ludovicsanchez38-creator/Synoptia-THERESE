"""0.93 (Plateau, passe 8) : « •   - Noms, dates », des puces et des tirets tapés à la main. Relue sans rien demander, la présentation les perdait."""
from app.services.file_parser import extract_text
from app.services.retouche.geste import retoucher
from pptx import Presentation
from pptx.util import Cm

LIGNES = ("À préparer", "•   - Noms, dates et montants", "•   - Factures de décembre", "# Compte rendu du 29/10", "Prix : 40 €")


def _presentation(tmp_path):
    p = Presentation()
    s = p.slides.add_slide(p.slide_layouts[6])
    for k, texte in enumerate(LIGNES):
        s.shapes.add_textbox(Cm(2), Cm(1 + 3 * k), Cm(20), Cm(2)).text_frame.text = texte
    p.save(tmp_path / "p.pptx")
    return tmp_path / "p.pptx"


def test_les_marques_de_la_personne_restent(tmp_path):
    source = _presentation(tmp_path)
    contenu = extract_text(source).replace("40 €", "45 €")
    bilan = retoucher("pptx", source, contenu, tmp_path / "s.pptx", message="passe le prix à 45 €")
    textes = [f.text_frame.text for f in Presentation(str(tmp_path / "s.pptx")).slides[0].shapes]
    assert textes == [*LIGNES[:4], "Prix : 45 €"] and bilan.modifies == [("Prix : 40 €", "Prix : 45 €")]


def test_un_texte_change_derriere_sa_puce_change(tmp_path):
    source = _presentation(tmp_path)
    contenu = extract_text(source).replace("Factures de décembre", "Factures de janvier")
    retoucher("pptx", source, contenu, tmp_path / "s.pptx", message="mets janvier au lieu de décembre")
    assert any("Factures de janvier" in f.text_frame.text for f in Presentation(str(tmp_path / "s.pptx")).slides[0].shapes)
