"""Une demande de texte plus grand vaut aussi pour chaque cadre à l’intérieur des groupes."""

import json
from pathlib import Path

import pytest
from app.models.entities import Conversation, Message
from app.services.file_parser import extract_text
from app.services.retouche import geste
from app.services.skills.demande_de_document import poser_la_demande
from pptx import Presentation
from pptx.util import Cm, Pt


@pytest.mark.parametrize(("offre", "message"), [
    ("Accordéon", "Grossis le texte sur toute la présentation."),
    ("Gravure", "Mets tous les textes en plus grand."),
    ("Doublage", "Je veux lire plus gros sur chaque diapo."),
])
@pytest.mark.parametrize("imbrique", [False, True])
async def test_agrandir_le_texte_des_groupes(tmp_path, db_session, monkeypatch, offre, message, imbrique):
    monkeypatch.setattr("app.services.path_security.validate_file_path", lambda x: Path(x))
    source, copie = tmp_path / "options.pptx", tmp_path / "copie.pptx"
    p = Presentation()
    d = p.slides.add_slide(p.slide_layouts[6])
    d.shapes.add_textbox(Cm(1), Cm(1), Cm(12), Cm(3)).text = "Options"
    g = d.shapes.add_group_shape()
    if imbrique:
        g = g.shapes.add_group_shape()
    for i, t in enumerate([offre, "29 €"]):
        cadre = g.shapes.add_textbox(Cm(1), Cm(5 + i * 4), Cm(9), Cm(3))
        cadre.text = t
        cadre.text_frame.paragraphs[0].runs[0].font.size = Pt(16)
    d.notes_slide.notes_text_frame.text = "À relire"
    p.save(source)
    avant = source.read_bytes()
    db_session.add(Conversation(id="options", title="Options"))
    db_session.add(Message(conversation_id="options", role="user", content=message, extra_data=json.dumps({"attachments": [{"path": str(source)}]})))
    await db_session.commit()
    args = {"format": "pptx", "title": "Options", "content": extract_text(source), "reprise": "corriger", "texte_plus_grand": True}
    poser_la_demande(args, [message])
    await geste.poser_la_retouche(args, db_session, "options", message)
    assert "agrandi" in args[geste.CLE_ECRAN]["bilan"]
    pose = args[geste.CLE_RETOUCHE]
    geste.ecrire_les_couleurs("pptx", source, copie, geste.relire(pose[geste.CLE_COULEURS]), geste.retoucher, message=message)
    groupe = Presentation(copie).slides[0].shapes[1]
    if imbrique:
        groupe = groupe.shapes[0]
    assert [c.text for c in groupe.shapes] == [offre, "29 €"]
    assert all(c.text_frame.paragraphs[0].runs[0].font.size.pt > 16 for c in groupe.shapes)
    assert extract_text(copie) == extract_text(source)
    assert source.read_bytes() == avant
