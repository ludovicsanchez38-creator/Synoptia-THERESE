"""« Écris plus gros » : dans un encadré à hauteur fixe, le numéro du cabinet sortait coupé. Données inventées."""
import pytest
from app.services.retouche.aspect_texte import changer_aspect
from app.services.retouche.commun import NonRetouchable
from docx import Document
from docx.enum.table import WD_ROW_HEIGHT_RULE
from docx.enum.text import WD_LINE_SPACING
from docx.oxml.ns import qn
from docx.shared import Pt
from lxml import etree

FORME = """<w:r xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:drawing><wp:inline xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing">
<wp:extent cx="1800000" cy="{haut}"/><wp:docPr id="7" name="Encadré"/><a:graphic xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><a:graphicData uri="http://schemas.microsoft.com/office/word/2010/wordprocessingShape">
<wps:wsp xmlns:wps="http://schemas.microsoft.com/office/word/2010/wordprocessingShape"><wps:cNvSpPr txBox="1"/><wps:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="1800000" cy="{haut}"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></wps:spPr>
<wps:txbx><w:txbxContent>{lignes}</w:txbxContent></wps:txbx><wps:bodyPr/></wps:wsp></a:graphicData></a:graphic></wp:inline></w:drawing></w:r>"""


def _encadre(d, haut, *lignes):
    texte = "".join(f'<w:p><w:r><w:rPr><w:sz w:val="22"/></w:rPr><w:t>{x}</w:t></w:r></w:p>' for x in lignes)
    d.add_paragraph()._p.append(etree.fromstring(FORME.format(haut=haut, lignes=texte)))


def _agrandir(d, dossier):
    d.save(dossier / "a.docx")
    rendu = changer_aspect("docx", dossier / "a.docx", dossier / "b.docx", "", True)
    return Document(dossier / "b.docx"), rendu.avis


def _cadres(d):
    return [([(int(x.get("cx")), int(x.get("cy"))) for x in f.iter("{*}extent")][0], {int(x.get(qn("w:val"))) / 2 for x in f.iter(qn("w:sz"))}) for f in d.element.body.iter("{*}inline")]


def test_un_encadre_trop_juste_garde_sa_taille_et_la_carte_le_dit(tmp_path):
    d = Document()
    d.add_paragraph("Consultation 65 €")
    _encadre(d, 576000, "Sur rendez-vous", "05 65 00 44 11")
    _encadre(d, 2520000, "Sur rendez-vous", "05 65 00 44 11")
    neuf, avis = _agrandir(d, tmp_path)
    assert _cadres(neuf) == [((1800000, 576000), {11.0}), ((1800000, 2520000), {14.0})], "Un texte agrandi là où il tient, entier partout."
    assert neuf.paragraphs[0].runs[0].font.size == Pt(14) and "Faute de place, 1 cadre garde sa taille." in avis


def test_un_prospectus_tout_en_encadres_dit_la_vraie_raison(tmp_path):
    """« Je n'y trouve pas de texte à agrandir », devant une feuille qui en est pleine."""
    d = Document()
    _encadre(d, 576000, "Sur rendez-vous", "05 65 00 44 11")
    with pytest.raises(NonRetouchable, match="pas de place pour agrandir le texte sans dépasser les cadres"):
        _agrandir(d, tmp_path)


def test_un_encadre_que_word_ajuste_s_agrandit(tmp_path):
    d = Document()
    _encadre(d, 576000, "Sur rendez-vous", "05 65 00 44 11")
    a = "http://schemas.openxmlformats.org/drawingml/2006/main"
    etree.SubElement(next(d.element.body.iter("{*}bodyPr")), f"{{{a}}}spAutoFit")
    neuf, avis = _agrandir(d, tmp_path)
    assert _cadres(neuf)[0][1] == {14.0} and not any("Faute de place" in x for x in avis)


def test_une_hauteur_exacte_suit_aussi(tmp_path):
    d = Document()
    serre = d.add_paragraph("Fermé le lundi")
    serre.paragraph_format.line_spacing_rule, serre.paragraph_format.line_spacing = WD_LINE_SPACING.EXACTLY, Pt(12)
    libre = d.add_paragraph("Ouvert le samedi")
    libre.paragraph_format.line_spacing = 1.5
    t = d.add_table(2, 1)
    t.cell(0, 0).text = "Suivi, 55 €"
    for rang in t.rows:
        rang.height, rang.height_rule = Pt(16), WD_ROW_HEIGHT_RULE.EXACTLY
    neuf, _ = _agrandir(d, tmp_path)
    assert neuf.paragraphs[0].paragraph_format.line_spacing == Pt(15) and neuf.paragraphs[1].paragraph_format.line_spacing == 1.5
    assert [r.height for r in neuf.tables[0].rows] == [Pt(20), Pt(16)], "Une ligne vide garde sa hauteur."
