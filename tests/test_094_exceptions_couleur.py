"""L'exception s'applique à la zone, même quand d'autres ont exactement sa couleur."""

from zipfile import ZipFile

import openpyxl
import pytest
from app.services.retouche import NonRetouchable
from app.services.retouche.geste import retoucher
from app.services.retouche.recoloriage import (
    a_poser,
    demande_de_couleur,
    ecrire,
    relire,
    reserves,
    suite_de_couleur,
)
from docx import Document
from docx.shared import RGBColor
from openpyxl.styles import PatternFill
from pptx import Presentation
from pptx.dml.color import RGBColor as CouleurPptx
from pptx.util import Inches

BLEU = "1F5FBF"


def _word(chemin):
    d = Document()
    d.add_heading("Pose à domicile", 1)
    d.add_paragraph("Déplacements inclus")
    d.add_table(1, 1).cell(0, 0).text = "Atelier 25 €"
    pied = d.sections[0].footer.paragraphs[0]
    pied.text = "Atelier de la rue Haute"
    for p in [*d.paragraphs, d.tables[0].cell(0, 0).paragraphs[0], pied]:
        p.runs[0].font.color.rgb = RGBColor.from_string(BLEU)
    d.save(chemin)


@pytest.mark.parametrize(("exception", "gardes"), [
    ("sauf les titres", {0}), ("en gardant le pied de page", {3}),
    ("sans toucher au tableau", {2}), ("sauf les titres et les tableaux", {0, 2}),
    ("sauf les titres et le pied", {0, 3}),
])
def test_zones_word(tmp_path, exception, gardes):
    source, sortie = tmp_path / "pose.docx", tmp_path / "copie.docx"
    _word(source)
    demande = demande_de_couleur(f"Tout en vert, {exception}")
    copie = relire(a_poser(demande, texte=False))
    rendu, _ = ecrire("docx", source, sortie, copie, retoucher)
    d = Document(sortie)
    zones = [*d.paragraphs, d.tables[0].cell(0, 0).paragraphs[0], d.sections[0].footer.paragraphs[0]]
    assert {i for i, p in enumerate(zones) if str(p.runs[0].font.color.rgb) == BLEU} == gardes
    assert "gard" in " ".join(reserves(rendu, "docx")) and "aussi" not in " ".join(rendu.avis)


def test_titre_du_theme_et_nuance_suivante(tmp_path):
    source, copie = tmp_path / "pose.docx", tmp_path / "copie.docx"
    d = Document()
    d.add_heading("La pose", 1)
    d.add_paragraph("Transport compris").runs[0].font.color.rgb = RGBColor.from_string(BLEU)
    d.save(source)
    demande = suite_de_couleur("Un vert plus clair", ["Mets tout en vert sauf les titres"])
    ecrire("docx", source, copie, demande, retoucher)
    with ZipFile(source) as avant, ZipFile(copie) as apres:
        for partie in ("word/styles.xml", "word/theme/theme1.xml"):
            assert avant.read(partie) == apres.read(partie)
    assert str(Document(copie).paragraphs[1].runs[0].font.color.rgb) != BLEU


def test_titre_powerpoint(tmp_path):
    source, copie = tmp_path / "pose.pptx", tmp_path / "copie.pptx"
    p = Presentation()
    d = p.slides.add_slide(p.slide_layouts[5])
    d.shapes.title.text = "Pose"
    corps = d.shapes.add_textbox(Inches(1), Inches(3), Inches(8), Inches(2))
    corps.text = "Transport compris"
    for forme in [d.shapes.title, corps]:
        forme.text_frame.paragraphs[0].runs[0].font.color.rgb = CouleurPptx.from_string(BLEU)
    p.save(source)
    ecrire("pptx", source, copie, demande_de_couleur("Tout en vert sauf le titre"), retoucher)
    titre, texte = [str(f.text_frame.paragraphs[0].runs[0].font.color.rgb) for f in Presentation(copie).slides[0].shapes]
    assert titre == BLEU and texte != BLEU


def test_style_partage_excel(tmp_path):
    source, copie = tmp_path / "pose.xlsx", tmp_path / "copie.xlsx"
    livre = openpyxl.Workbook()
    feuille = livre.active
    feuille.append(["Poste", "Coût"])
    feuille.append(["Pose", "=3*25"])
    for ligne in feuille:
        for case in ligne:
            case.fill = PatternFill("solid", fgColor=BLEU)
    livre.save(source)
    ecrire("xlsx", source, copie, demande_de_couleur("Tout en vert sauf les en-têtes"), retoucher)
    lu = openpyxl.load_workbook(copie).active
    assert all(c.fill.fgColor.rgb[-6:] == BLEU for c in lu[1])
    assert all(c.fill.fgColor.rgb[-6:] != BLEU for c in lu[2])
    assert lu["B2"].value == "=3*25"


@pytest.mark.parametrize("exception", ["le troisième paragraphe", "les titres de la page 4", "les titres et la dernière ligne"])
def test_exception_non_reconnue_ne_colore_pas_tout(tmp_path, exception):
    source, sortie = tmp_path / "pose.docx", tmp_path / "copie.docx"
    _word(source)
    with pytest.raises(NonRetouchable, match="à part"):
        ecrire("docx", source, sortie, demande_de_couleur(f"Tout en vert sauf {exception}"), retoucher)
    assert not sortie.exists()


def test_la_carte_ne_montre_pas_les_couleurs_de_theme_restees_en_place(tmp_path):
    source, copie = tmp_path / "pose.docx", tmp_path / "copie.docx"
    _word(source)
    rendu, _ = ecrire("docx", source, copie, demande_de_couleur("Tout en vert sauf les titres"), retoucher)
    assert rendu.couples == [(BLEU, "2E7D4F")]
