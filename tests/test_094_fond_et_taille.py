"""Lecture de la carte, puis du vrai fichier déposé. Les chiffres du modèle sont faux exprès."""

import json
from pathlib import Path
from zipfile import ZipFile

import openpyxl
import pytest
from app.models.entities import Conversation, Message
from app.services.retouche import CLE_REFUS, CLE_RETOUCHE, poser_la_retouche
from app.services.skills import get_skills_registry, init_skills
from app.services.skills.demande_de_document import poser_la_demande
from app.services.style_document import contraste
from app.services.workspace_tools import (
    _generate_document,
    drain_generated_files,
    start_generated_files_collection,
)
from docx import Document
from docx.oxml.ns import qn
from docx.shared import Pt
from openpyxl.styles import Font, PatternFill
from pptx import Presentation
from pptx.util import Inches
from pptx.util import Pt as Points

NUIT = "0F1B3D"
TEXTE = "Réglage de la machine, 35 €"


def _source(chemin):
    if chemin.suffix == ".docx":
        d = Document()
        d.add_heading("Atelier", 1)
        paragraphe = d.add_paragraph()
        morceau = paragraphe.add_run(TEXTE)
        morceau.font.size = Pt(14)
        morceau.bold = True
        d.add_paragraph("Transport compris")
        d.sections[0].footer.paragraphs[0].text = "La couture"
        d.save(chemin)
    elif chemin.suffix == ".pptx":
        p = Presentation()
        for titre in ("Atelier", "Horaires"):
            d = p.slides.add_slide(p.slide_layouts[5])
            d.shapes.title.text = titre
            bloc = d.shapes.add_textbox(Inches(1), Inches(3), Inches(8), Inches(2))
            bloc.text = TEXTE
            bloc.text_frame.paragraphs[0].runs[0].font.size = Points(18)
            d.notes_slide.notes_text_frame.text = "Prévoir la rallonge."
        p.save(chemin)
    else:
        w = openpyxl.Workbook()
        f = w.active
        f.append(["Travail", "Coût"])
        f.append([TEXTE, "=5*7"])
        f["B2"].number_format = '#,##0.00" €"'
        f["A1"].fill = PatternFill("solid", fgColor="F2F2F2")
        f["A2"].font = Font(size=14, bold=True)
        f.column_dimensions["A"].width = 45
        f.column_dimensions["B"].width = 18
        w.save(chemin)


async def _fil(session, chemin):
    session.add(Conversation(id="atelier", title="Atelier"))
    session.add(Message(conversation_id="atelier", role="user", content="Mon fichier", extra_data=json.dumps({
        "attachments": [{"path": str(chemin), "name": chemin.name}]})))
    await session.commit()


def _verifier(chemin, fond, grand):
    if chemin.suffix == ".docx":
        d = Document(chemin)
        texte = d.paragraphs[1].runs[0]
        assert texte.text == TEXTE and texte.bold
        assert d.sections[0].footer.paragraphs[0].text == "La couture"
        if grand:
            assert texte.font.size.pt > 14
            assert d.paragraphs[2].runs[0].font.size.pt > 11
        if fond:
            assert d._element.find(qn("w:background")).get(qn("w:color")) == NUIT
            for p in [*d.paragraphs, d.sections[0].footer.paragraphs[0]]:
                assert contraste(str(p.runs[0].font.color.rgb), NUIT) >= 4.5
    elif chemin.suffix == ".pptx":
        p = Presentation(chemin)
        assert len(p.slides) == 2
        for d in p.slides:
            texte = d.shapes[1].text_frame.paragraphs[0].runs[0]
            assert texte.text == TEXTE and d.notes_slide.notes_text_frame.text == "Prévoir la rallonge."
            if grand:
                assert texte.font.size.pt > 18
            if fond:
                assert str(d.background.fill.fore_color.rgb) == NUIT
                assert contraste(str(texte.font.color.rgb), NUIT) >= 4.5
    else:
        f = openpyxl.load_workbook(chemin).active
        assert f["B2"].value == "=5*7" and f["B2"].number_format == '#,##0.00" €"'
        assert f["A2"].value == TEXTE and f["A2"].font.bold
        if grand:
            assert f["A2"].font.sz > 14 and f["B2"].font.sz > 11
            # Sinon le coût s'imprime seul sur une seconde feuille (LibreOffice).
            assert (f.column_dimensions["A"].width, f.column_dimensions["B"].width) == (45, 18)
        if fond:
            assert f["A2"].fill.fgColor.rgb[-6:] == NUIT
            assert contraste(f["B2"].font.color.rgb[-6:], NUIT) >= 4.5


@pytest.mark.parametrize("fmt", ["docx", "xlsx", "pptx"])
@pytest.mark.parametrize("message", ["Mets un fond bleu nuit", "Écris plus gros", "Écris plus gros et mets un fond bleu nuit"])
async def test_carte_et_relecture(db_session, tmp_path, fmt, message):
    await init_skills()
    chemin = tmp_path / f"couture.{fmt}"
    _source(chemin)
    original = chemin.read_bytes()
    await _fil(db_session, chemin)
    arguments = {"format": fmt, "title": "Atelier", "content": "Le réglage coûte 3 500 €."}
    poser_la_demande(arguments, [message])
    note = await poser_la_retouche(arguments, db_session, "atelier", message)
    assert CLE_RETOUCHE in arguments and CLE_REFUS not in arguments and "_aspect_inchange" not in arguments
    assert arguments[CLE_RETOUCHE]["contenu"] == ""
    bilan = arguments["_retouche_ecran"]["bilan"]
    assert bilan in note
    start_generated_files_collection()
    recu = await _generate_document(arguments, db_session)
    assert bilan in recu and "original" in recu
    if "fond" in message:
        assert "fond bleu nuit" in bilan
    if "plus gros" in message:
        assert "agrandi" in bilan
    [carte] = drain_generated_files()
    copie = Path(get_skills_registry().output_dir) / carte["file_name"]
    _verifier(copie, "fond" in message, "plus gros" in message)
    assert chemin.read_bytes() == original
    with ZipFile(chemin) as avant, ZipFile(copie) as apres:
        for nom in avant.namelist():
            if "/media/" in nom or "notesSlides/" in nom or nom.endswith(".rels"):
                assert avant.read(nom) == apres.read(nom)


@pytest.mark.parametrize("fmt", ["docx", "xlsx", "pptx"])
async def test_ne_pas_recreer_un_fichier_signe(db_session, tmp_path, fmt):
    chemin = tmp_path / f"couture.{fmt}"
    _source(chemin)
    with ZipFile(chemin, "a") as z:
        z.writestr("_xmlsignatures/sig1.xml", "<Signature/>")
    await _fil(db_session, chemin)
    arguments = {"format": fmt, "content": TEXTE}
    await poser_la_retouche(arguments, db_session, "atelier", "Écris plus gros")
    assert CLE_RETOUCHE not in arguments and "signature électronique" in arguments[CLE_REFUS]


async def test_fond_deja_pose_pas_de_fausse_confirmation(db_session, tmp_path):
    chemin = tmp_path / "fonce.xlsx"
    _source(chemin)
    w = openpyxl.load_workbook(chemin)
    for ligne in w.active:
        for case in ligne:
            case.fill = PatternFill("solid", fgColor=NUIT)
    w.save(chemin)
    await _fil(db_session, chemin)
    arguments = {"format": "xlsx", "content": TEXTE}
    await poser_la_retouche(arguments, db_session, "atelier", "Mets un fond bleu nuit")
    assert CLE_RETOUCHE not in arguments and "case à modifier" in arguments[CLE_REFUS]


async def test_trop_peu_de_place_pas_de_faux_agrandissement(db_session, tmp_path):
    chemin = tmp_path / "pleine.pptx"
    p = Presentation()
    d = p.slides.add_slide(p.slide_layouts[6])
    bloc = d.shapes.add_textbox(Inches(1), Inches(3), Inches(1), Inches(0.5))
    bloc.text = "Atelier"
    bloc.text_frame.paragraphs[0].runs[0].font.size = Points(26)
    p.save(chemin)
    await _fil(db_session, chemin)
    arguments = {"format": "pptx", "content": "Atelier"}
    await poser_la_retouche(arguments, db_session, "atelier", "Écris plus gros")
    assert CLE_RETOUCHE not in arguments and "pas de place" in arguments[CLE_REFUS]
