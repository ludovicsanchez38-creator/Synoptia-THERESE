"""0.93 (décision de Ludo du 22/12) : « mets tout en vert » sur un fichier joint garde le fichier, seules ses couleurs changent.

La demande refaisait le document au gabarit de THÉRÈSE. Ici, on compare les deux fichiers sans passer par le contrôle
du moteur : les parties, les octets des images, et chaque partie XML une fois ses codes de couleur masqués.
"""
import json
import re
from datetime import datetime
from io import BytesIO
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

import openpyxl
import pytest
from app.models.entities import Conversation, Message
from app.services.retouche import CLE_REFUS, CLE_RETOUCHE, NonRetouchable, poser_la_retouche
from app.services.retouche.couleurs import recolorer, verifier
from app.services.retouche.geste import retoucher
from app.services.retouche.recoloriage import demande_de_couleur, ecrire, reserves
from app.services.style_document import contraste
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import RGBColor
from openpyxl.chart import BarChart, Reference
from openpyxl.formatting.rule import CellIsRule
from openpyxl.styles import Font, PatternFill
from PIL import Image
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor as CouleurPptx
from pptx.enum.chart import XL_CHART_TYPE
from pptx.util import Inches

VERT = "2E7D4F"
MARINE, BLEU, PALE, ROUGE = "1F3864", "2E75B6", "DEEAF6", "C00000"


def _logo(tmp_path: Path) -> str:
    chemin = tmp_path / "logo.png"
    Image.new("RGB", (40, 20), "#2E75B6").save(chemin)
    return str(chemin)


def _word(tmp_path: Path) -> Path:
    d = Document()
    d.sections[0].header.paragraphs[0].add_run("Atelier Fictif").font.color.rgb = RGBColor.from_string(BLEU)
    d.sections[0].footer.paragraphs[0].text = "Page de garde"
    d.add_heading("Contrat d'entretien", 0)
    d.add_heading("Article 1", 1).runs[0].font.color.rgb = RGBColor.from_string(MARINE)
    d.add_paragraph("Attention : préavis de deux mois.").runs[0].font.color.rgb = RGBColor.from_string(ROUGE)
    d.add_picture(_logo(tmp_path))
    t = d.add_table(2, 2)
    for rang, (a, b) in enumerate((("Prestation", "Prix"), ("Vitres", "240,00 €"))):
        t.rows[rang].cells[0].text, t.rows[rang].cells[1].text = a, b
        for case in t.rows[rang].cells:
            fond = OxmlElement("w:shd")
            for cle, valeur in (("val", "clear"), ("color", "auto"), ("fill", MARINE if rang == 0 else PALE)):
                fond.set(qn(f"w:{cle}"), valeur)
            case._tc.get_or_add_tcPr().append(fond)
    d.save(str(tmp_path / "contrat.docx"))
    return tmp_path / "contrat.docx"


def _excel(tmp_path: Path) -> Path:
    from openpyxl.drawing.image import Image as Dessin

    w = openpyxl.Workbook()
    f = w.active
    f.title, f.oddHeader.center.text, f.sheet_properties.tabColor = "Suivi", "Atelier Fictif", BLEU
    for ligne in (["Mois", "Ventes", "État"], ["Janvier", 1200, "Payé"], ["Février", 900, "Retard"], ["Total", "=SUM(B2:B3)", None]):
        f.append(ligne)
    for case in f[1]:
        case.fill, case.font = PatternFill("solid", fgColor=MARINE), Font(bold=True, color="FFFFFF")
    f["A4"].fill = PatternFill("solid", fgColor=PALE)
    f["C3"].fill, f["C3"].font = PatternFill("solid", fgColor="FFC7CE"), Font(color="9C0006")
    f["C2"].fill = PatternFill("solid", fgColor="70AD47")
    f["B3"].font = Font(color="FF0000")
    f.conditional_formatting.add("B2:B3", CellIsRule(operator="lessThan", formula=["1000"], fill=PatternFill(bgColor="FF0000")))
    g = BarChart()
    g.add_data(Reference(f, min_col=2, min_row=1, max_row=3), titles_from_data=True)
    g.series[0].graphicalProperties.solidFill = BLEU
    f.add_chart(g, "E2")
    f.add_image(Dessin(_logo(tmp_path)), "E20")
    w.save(tmp_path / "suivi.xlsx")
    return tmp_path / "suivi.xlsx"


def _powerpoint(tmp_path: Path) -> Path:
    p = Presentation()
    d = p.slides.add_slide(p.slide_layouts[5])
    d.shapes.title.text = "Bilan de l'année"
    d.shapes.title.text_frame.paragraphs[0].runs[0].font.color.rgb = CouleurPptx.from_string(MARINE)
    bloc = d.shapes.add_shape(1, Inches(1), Inches(2), Inches(3), Inches(1))
    bloc.fill.solid()
    bloc.fill.fore_color.rgb = CouleurPptx.from_string(MARINE)
    donnees = CategoryChartData()
    donnees.categories = ["Est", "Ouest"]
    donnees.add_series("Ventes", (19.2, 21.4))
    d.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(5), Inches(2), Inches(4), Inches(3), donnees)
    d.shapes.add_picture(_logo(tmp_path), Inches(1), Inches(5))
    d.notes_slide.notes_text_frame.text = "Remercier l'équipe"
    p.save(str(tmp_path / "bilan.pptx"))
    return tmp_path / "bilan.pptx"


FORMATS = pytest.mark.parametrize(("fmt", "fabriquer"), [("docx", _word), ("xlsx", _excel), ("pptx", _powerpoint)])


def _parties(chemin: Path) -> dict[str, bytes]:
    with ZipFile(chemin) as z:
        return {n: z.read(n) for n in z.namelist()}


def _masque(octets: bytes) -> bytes:
    return re.sub(rb'(?<=["#])(?:[0-9A-Fa-f]{2})?[0-9A-Fa-f]{6}(?=")', b"COULEUR", octets)


def _couleurs(chemin: Path) -> str:
    return " ".join(m.decode().upper() for n, o in _parties(chemin).items() if n.endswith(".xml") for m in re.findall(rb'(?<=["#])[0-9A-Fa-f]{6,8}(?=")', o))


@FORMATS
def test_tout_est_identique_sauf_les_couleurs(tmp_path, fmt, fabriquer):
    source, sortie = fabriquer(tmp_path), tmp_path / f"vert.{fmt}"
    avant_tout = source.read_bytes()
    rendu = recolorer(fmt, source, sortie, [VERT])
    avant, apres = _parties(source), _parties(sortie)
    assert list(avant) == list(apres), "mêmes parties, même ordre"
    changees = [n for n in avant if avant[n] != apres[n]]
    assert changees and all(n.endswith(".xml") for n in changees), "images et classeurs embarqués gardent leurs octets"
    assert all(_masque(avant[n]) == _masque(apres[n]) for n in changees)
    assert source.read_bytes() == avant_tout, "l'original n'est pas touché"
    assert rendu.images and any(a in (MARINE, BLEU) for a, _ in rendu.couples)
    restent = _couleurs(sortie)
    assert not [c for c in (MARINE, BLEU, PALE) if c in restent], "plus aucun bleu du document"


@FORMATS
def test_ce_qui_se_lisait_se_lit_encore(tmp_path, fmt, fabriquer):
    """Chaque teinte garde sa clarté : le blanc sur le bandeau foncé, le texte noir sur le fond pâle."""
    rendu = recolorer(fmt, fabriquer(tmp_path), tmp_path / f"vert.{fmt}", [VERT])
    for avant, apres in rendu.couples:
        assert contraste(avant, apres) <= (1.3 if apres == VERT else 1.03), (avant, apres)


def test_une_couleur_demandee_plus_foncee_se_prend_telle_quelle(tmp_path):
    """« En bleu marine » : le vert moyen des titres devient ce bleu marine, pas un bleu gris de même clarté."""
    d = Document()
    d.add_heading("Article 1", 1).runs[0].font.color.rgb = RGBColor.from_string("2F6B3A")
    d.add_heading("Article 2", 1).runs[0].font.color.rgb = RGBColor.from_string("2F6B3A")
    d.save(str(tmp_path / "vert.docx"))
    rendu = recolorer("docx", tmp_path / "vert.docx", tmp_path / "marine.docx", ["14284B"])
    assert ("2F6B3A", "14284B") in rendu.couples


def test_les_formules_les_regles_et_les_etats_du_classeur_restent(tmp_path):
    source, sortie = _excel(tmp_path), tmp_path / "vert.xlsx"
    rendu = recolorer("xlsx", source, sortie, [VERT])
    f = openpyxl.load_workbook(sortie).active
    assert f["B4"].value == "=SUM(B2:B3)" and f.oddHeader.center.text == "Atelier Fictif" and len(f._charts) == 1 and len(f._images) == 1
    assert f["C3"].fill.fgColor.rgb[-6:] == "FFC7CE" and f["C3"].font.color.rgb[-6:] == "9C0006" and f["B3"].font.color.rgb[-6:] == "FF0000"
    regle = next(iter(f.conditional_formatting)).rules[0]
    assert regle.dxf.fill.bgColor.rgb[-6:] == "FF0000"
    assert rendu.etats_gardes and rendu.regles_gardees


def test_une_couleur_dont_parle_le_texte_reste(tmp_path):
    """« Les cases à fond jaune se modifient » deviendrait faux."""
    w = openpyxl.load_workbook(_excel(tmp_path))
    w.active["A6"], w.active["B2"].fill = "Les cases à fond jaune se modifient.", PatternFill("solid", fgColor="FFF2CC")
    w.save(tmp_path / "saisies.xlsx")
    rendu, _ = ecrire("xlsx", tmp_path / "saisies.xlsx", tmp_path / "vert.xlsx", demande_de_couleur("Mets tout en vert"), retoucher)
    f = openpyxl.load_workbook(tmp_path / "vert.xlsx").active
    assert f["B2"].fill.fgColor.rgb[-6:] == "FFF2CC" and f["A1"].fill.fgColor.rgb[-6:] != MARINE
    assert "Le jaune reste, parce que le texte du fichier en parle." in reserves(rendu, "xlsx")


def test_remplacer_le_bleu_ne_touche_qu_aux_bleus(tmp_path):
    source, sortie = _word(tmp_path), tmp_path / "vert.docx"
    demande = demande_de_couleur("Remplace le bleu par du vert")
    ecrire("docx", source, sortie, demande, retoucher)
    restent = _couleurs(sortie)
    assert ROUGE in restent and BLEU not in restent and MARINE not in restent
    orange = demande_de_couleur("Remplace le orange par du vert")
    with pytest.raises(NonRetouchable, match="pas la couleur à remplacer"):
        ecrire("docx", source, tmp_path / "rien.docx", orange, retoucher)


@pytest.mark.parametrize(("nom", "avant", "apres"), [
    ("word/document.xml", "240,00 €", "250,00 €"), ("word/document.xml", "<w:tblGrid>", "<w:tblGrid><w:gridCol/>"),
    ("word/header1.xml", "Atelier Fictif", "Atelier"), ("word/media/image1.png", None, None),
])
def test_un_ecart_qui_n_est_pas_une_couleur_est_refuse(tmp_path, nom, avant, apres):
    source, faux = _word(tmp_path), tmp_path / "faux.docx"
    recolorer("docx", source, tmp_path / "vert.docx", [VERT])
    parties = _parties(tmp_path / "vert.docx")
    verifier(source, tmp_path / "vert.docx")
    falsifiee = parties[nom].replace(avant.encode(), apres.encode()) if avant else b"autre image"
    assert falsifiee != parties[nom]
    with ZipFile(faux, "w", ZIP_DEFLATED) as z:
        for n, o in parties.items():
            z.writestr(n, falsifiee if n == nom else o)
    with pytest.raises(NonRetouchable, match="autre chose que les couleurs"):
        verifier(source, faux)


def test_un_word_en_noir_et_blanc_a_ses_titres_colores(tmp_path):
    d = Document()
    d.add_paragraph().add_run("Objet du contrat").bold = True
    d.add_paragraph("Le contrat porte sur le nettoyage des vitres.")
    source, sortie = tmp_path / "nb.docx", tmp_path / "vert.docx"
    d.save(str(source))
    rendu, _ = ecrire("docx", source, sortie, demande_de_couleur("Mets tout en vert"), retoucher)
    lu = Document(str(sortie))
    assert rendu.titres == 1 and str(lu.paragraphs[0].runs[0].font.color.rgb) == VERT and lu.paragraphs[0].runs[0].bold
    assert lu.paragraphs[1].runs[0].font.color.rgb is None
    assert [p.text for p in lu.paragraphs] == [p.text for p in d.paragraphs]


@pytest.mark.parametrize("cas", ["noir et blanc", "signé", "protégé"])
def test_ce_qui_ne_se_recolore_pas_dit_pourquoi(tmp_path, cas):
    chemin = tmp_path / "fichier.xlsx"
    if cas == "noir et blanc":
        w = openpyxl.Workbook()
        w.active["A1"] = "Zone"
        w.save(chemin)
    elif cas == "signé":
        contenu = BytesIO(_excel(tmp_path).read_bytes())
        with ZipFile(contenu, "a") as z:
            z.writestr("_xmlsignatures/sig1.xml", "<Signature/>")
        chemin.write_bytes(contenu.getvalue())
    else:
        chemin.write_bytes(b"\xd0\xcf\x11\xe0 classeur chiffre")
    attendu = {"noir et blanc": "noir, blanc et gris", "signé": "signature électronique", "protégé": "mot de passe"}[cas]
    with pytest.raises(NonRetouchable, match=attendu):
        ecrire("xlsx", chemin, tmp_path / "sortie.xlsx", demande_de_couleur("Mets tout en vert"), retoucher)
    assert not (tmp_path / "sortie.xlsx").exists()


@pytest.mark.parametrize(("message", "cibles", "seule"), [
    ("Mets tout en vert", (VERT,), True), ("Mets-le en vert", (VERT,), True), ("Fais le tableau en vert", (VERT,), True), ("Fais-moi une copie en vert", (VERT,), True), ("Je veux tout en vert foncé", ("1D5033",), True),
    ("Mets mon devis en vert et garde tout le reste", (VERT,), True), ("Même fichier mais en vert", (VERT,), True),
    ("Peux-tu le mettre aux couleurs de ma charte, vert #1B5E20 ?", ("1B5E20",), True), ("Mets-moi ce PowerPoint en vert et blanc", (VERT,), True),
    ("Remplace le bleu par du vert", (VERT,), True), ("Mets tout en vert et change la date au 12 janvier", (VERT,), False),
])
def test_la_demande_se_lit(message, cibles, seule):
    lue = demande_de_couleur(message)
    assert lue.cibles == cibles and lue.seule is seule and not lue.titres


@pytest.mark.parametrize("message", [
    "Mets-les en rouge", "Mets la ligne Total en vert", "Mets « Volpi » en vert", "Ajoute une ligne « Peinture en vert » à 300 €",
    "Fond vert et écriture blanche", "Fais-moi un Word en vert avec ces notes", "Rédige la lettre en vert", "Mets les dates en bleu", "Mets la page 2 en vert", "Mets la caution à 300 €", "Écris plus gros",
])
def test_ce_qui_vise_autre_chose_garde_son_chemin(message):
    assert demande_de_couleur(message) is None


# --- Dans la conversation ------------------------------------------------------------------------


async def _fil(session, chemin: Path):
    session.add(Conversation(id="fil", title="Fichier"))
    session.add(Message(conversation_id="fil", role="user", content="…", created_at=datetime(2027, 1, 4, 9),
                        extra_data=json.dumps({"attachments": [{"path": str(chemin), "name": chemin.name}]})))
    await session.commit()


@FORMATS
async def test_la_carte_puis_la_copie(db_session, tmp_path, fmt, fabriquer):
    from app.services.skills import get_skills_registry, init_skills
    from app.services.workspace_tools import (
        _generate_document,
        drain_generated_files,
        start_generated_files_collection,
    )

    await init_skills()
    source = fabriquer(tmp_path)
    await _fil(db_session, source)
    # Le modèle a mal recopié le texte : pour une demande de couleur seule, son texte ne compte pas.
    arguments = {"format": fmt, "title": "Copie", "content": "Un résumé de travers.", "_style_demande": {"accents": [VERT]}}
    note = await poser_la_retouche(arguments, db_session, "fil", "Mets tout en vert")
    assert arguments["_retouche_ecran"]["bilan"] == "ses couleurs passées en vert" and "ses couleurs passées en vert" in note
    assert arguments["_retouche_ecran"]["couleurs"] and "_aspect_inchange" not in arguments
    start_generated_files_collection()
    recu = await _generate_document(arguments, db_session)
    [carte] = drain_generated_files()
    assert f"c'est ton fichier « {source.name} », avec ses couleurs passées en vert" in recu and "Les images et les logos gardent leurs couleurs" in recu
    produit = _parties(Path(get_skills_registry().output_dir) / carte["file_name"])
    origine = _parties(source)
    assert all(_masque(origine[n]) == _masque(produit[n]) for n in origine if not n.startswith(("docProps/", "_rels/", "[Content")))


async def test_couleurs_et_texte_dans_la_meme_phrase(db_session, tmp_path):
    from app.services.file_parser import extract_text

    source = _word(tmp_path)
    await _fil(db_session, source)
    arguments = {"format": "docx", "content": extract_text(source).replace("240,00 €", "260,00 €")}
    await poser_la_retouche(arguments, db_session, "fil", "Mets tout en vert et passe les vitres à 260 €")
    assert arguments["_retouche_ecran"]["bilan"] == "ses couleurs passées en vert et 1 passage modifié"


async def test_un_autre_document_en_vert_n_est_ni_une_copie_ni_un_refus(db_session, tmp_path):
    """« Résume-le en trois points, en vert » : le texte n'est plus celui du fichier, le gabarit l'écrit."""
    await _fil(db_session, _word(tmp_path))
    arguments = {"format": "docx", "content": "# Contrat d'entretien\n\n- Vitres, 240 €\n- Préavis de deux mois\n- Atelier Fictif",
                 "_style_demande": {"accents": [VERT]}}
    await poser_la_retouche(arguments, db_session, "fil", "Résume ce document en 3 points et mets-le en vert")
    assert CLE_RETOUCHE not in arguments and CLE_REFUS not in arguments


async def test_un_refus_ne_refait_pas_le_fichier(db_session, tmp_path):
    chemin = tmp_path / "zones.xlsx"
    w = openpyxl.Workbook()
    w.active.append(["Zone", "Trajet"])
    w.save(chemin)
    await _fil(db_session, chemin)
    arguments = {"format": "xlsx", "content": "| Zone | Trajet |\n| --- | --- |\n| 1 | 10 |", "_style_demande": {"accents": [VERT]}}
    assert await poser_la_retouche(arguments, db_session, "fil", "Mets tout en vert") == ""
    assert CLE_RETOUCHE not in arguments
    assert "noir, blanc et gris" in arguments[CLE_REFUS] and "Ne prépare aucun autre document" in arguments[CLE_REFUS]
