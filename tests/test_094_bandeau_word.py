"""La bordure répétée n’est pas le bandeau sous le texte en blanc."""

import json
from pathlib import Path

import pytest
from app.models.entities import Conversation, Message
from app.services.file_parser import extract_text
from app.services.retouche import CLE_RETOUCHE, poser_la_retouche
from app.services.retouche.couleurs import recolorer
from app.services.retouche.geste import retoucher
from app.services.retouche.recoloriage import ecrire, relire
from app.services.skills.demande_de_document import poser_la_demande
from app.services.style_document import COULEURS, contraste
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import RGBColor


def _menu(tmp_path):
    source = tmp_path / "cuisine.docx"
    doc = Document()
    doc.add_heading("Cantine", 1)
    t = doc.add_table(rows=3, cols=2)
    for i, ligne in enumerate(t.rows):
        for j, case in enumerate(ligne.cells):
            fond = OxmlElement("w:shd")
            fond.set(qn("w:fill"), "283652" if i == 0 else "FAE3BC")
            case._tc.get_or_add_tcPr().append(fond)
            mot = case.paragraphs[0].add_run([["Menu", "Prix"], ["Soupe", "10 €"], ["Plat", "18 €"]][i][j])
            mot.font.color.rgb = RGBColor.from_string("FFFFFF" if i == 0 else "111111")
    doc.save(source)
    return source


def _verifier(chemin, nom):
    t = Document(chemin).tables[0]
    for case in t.rows[0].cells:
        fond = case._tc.tcPr.find(qn("w:shd")).get(qn("w:fill"))
        texte = str(case.paragraphs[0].runs[0].font.color.rgb)
        assert texte == "FFFFFF" and contraste(fond, texte) >= 3
        assert contraste(fond, COULEURS[nom]) <= 1.30
    assert t.cell(1, 0).text == "Soupe" and t.cell(2, 1).text == "18 €"
    assert contraste(t.cell(2, 1)._tc.tcPr.find(qn("w:shd")).get(qn("w:fill")), "111111") >= 4.5


@pytest.mark.parametrize("nom", ["vieux rose", "aubergine"])
def test_la_couleur_demandee_sur_le_bandeau(tmp_path, nom):
    sortie = tmp_path / "sortie.docx"
    recolorer("docx", _menu(tmp_path), sortie, (COULEURS[nom],))
    _verifier(sortie, nom)


async def _copie(tmp_path, db_session, monkeypatch, message):
    monkeypatch.setattr("app.services.path_security.validate_file_path", lambda x: Path(x))
    chemin = _menu(tmp_path)
    origine = chemin.read_bytes()
    db_session.add(Conversation(id="menu", title="Menu"))
    db_session.add(Message(conversation_id="menu", role="user", content=message,
                           extra_data=json.dumps({"attachments": [{"path": str(chemin)}]})))
    await db_session.commit()
    a = {"format": "docx", "title": "Cantine", "content": extract_text(chemin), "couleur_generale": "vieux rose", "reprise": "corriger"}
    poser_la_demande(a, [message])
    await poser_la_retouche(a, db_session, "menu", message)
    demande = relire(a[CLE_RETOUCHE]["couleurs"])
    assert demande.cibles == (COULEURS["vieux rose"],)
    sortie = tmp_path / "copie.docx"
    ecrire("docx", chemin, sortie, demande, retoucher)
    _verifier(sortie, "vieux rose")
    assert chemin.read_bytes() == origine


async def test_couleur_comprise_sur_la_carte_et_dans_la_copie(tmp_path, db_session, monkeypatch):
    await _copie(tmp_path, db_session, monkeypatch, "Montre-moi ce menu dans les roses, un vieux rose un peu poudré")


@pytest.mark.parametrize("message", [
    "Essaie le ton du ruban de l’invitation sur cette carte.",
    "Le bleu me lasse, va vers un rose un peu passé.",
    "L’ancienne teinte des menus de famille, celle du faire-part.",
])
async def test_la_nuance_du_champ_suffit(tmp_path, db_session, monkeypatch, message):
    await _copie(tmp_path, db_session, monkeypatch, message)
