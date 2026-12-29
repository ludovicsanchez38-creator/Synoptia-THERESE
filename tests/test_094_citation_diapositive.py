"""Après un oubli, recopier exactement la citation proposée doit suffire pour enlever la diapositive."""

import re
from pathlib import Path

import pytest
from app.services.file_parser import extract_text
from app.services.retouche import CLE_A_REVOIR, CLE_RETOUCHE, poser_la_retouche
from app.services.retouche.geste import retoucher
from app.services.skills.demande_de_document import poser_la_demande
from pptx import Presentation

from tests.test_093_sur_une_page_dit_autrement import _joint


@pytest.mark.parametrize(("titre", "message"), [
    ("Les carnets", "Enlève la dernière diapositive sur les carnets."),
    ("Les émaux", "Retire la page sur les émaux."),
    ("Casques", "Je ne propose plus les casques, supprime cette diapo."),
])
async def test_la_citation_proposee_suffit(tmp_path, db_session, monkeypatch, titre, message):
    monkeypatch.setattr("app.services.path_security.validate_file_path", lambda x: Path(x))
    p = Presentation()
    for nom in ("Bienvenue", "Le catalogue", titre):
        s = p.slides.add_slide(p.slide_layouts[1])
        s.shapes.title.text = nom
        s.placeholders[1].text = "Une sélection à la demande"
    src, dst = tmp_path / "gamme.pptx", tmp_path / "copie.pptx"
    p.save(src)
    avant = src.read_bytes()
    await _joint(db_session, src, message)
    contenu = extract_text(src).split("--- Diapositive 3 ---")[0]

    async def proposer(citations):
        args = {"format": "pptx", "content": contenu, "reprise": "corriger", "a_retirer": citations}
        poser_la_demande(args, [message])
        await poser_la_retouche(args, db_session, "fil", message)
        return args

    essai = await proposer([])
    assert titre in str(essai["_retouche_ecran"]["avis"])
    citation = re.search("ton texte n'a plus « (.+?) », mais", essai[CLE_A_REVOIR])[1]
    suite = await proposer([citation])
    assert CLE_A_REVOIR not in suite
    assert suite["_retouche_ecran"]["retires"] == [f"diapositive « {titre} »"]
    pose = suite[CLE_RETOUCHE]
    retoucher("pptx", src, pose["contenu"], dst, message=message, comprise=pose["_demande_comprise"])
    assert [s.shapes.title.text for s in Presentation(dst).slides] == ["Bienvenue", "Le catalogue"]
    assert src.read_bytes() == avant
