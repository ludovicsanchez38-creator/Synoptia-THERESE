"""Une nouvelle mise en page distingue le titre lisible des ornements dorés."""

import pytest
from app.services.retouche import CLE_RETOUCHE, poser_la_retouche
from app.services.skills.base import SkillParams
from app.services.skills.demande_de_document import poser_la_demande
from app.services.skills.pptx_generator import PptxSkill
from app.services.style_document import contraste, palette_des_diapositives
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.util import Inches, Pt

from tests.test_093_arrange_moi_ca import _joint

OR, ENCRE = "BC8628", "192F50"
PLAN = """# Atelier du bois
---
## Nos services
**Portes**
- Pose et réglage
- 35 €
**Volets**
- Décapage et peinture
- 120 €
**Escaliers**
- Mesure et fabrication
- 760 €
"""


def _presentation(source, forme, encre):
    p = Presentation()
    for titre in ("Atelier du bois", "Nos services"):
        diapo = p.slides.add_slide(p.slide_layouts[5 if forme == "titre" else 6])
        cadre = diapo.shapes.title or diapo.shapes.add_textbox(Inches(1), Inches(0.5), Inches(8), Inches(1))
        cadre.text = titre
        para = cadre.text_frame.paragraphs[0]
        police = para.font if forme == "paragraphe" else para.runs[0].font
        police.size = Pt(32)
        if encre:
            police.color.rgb = RGBColor.from_string(encre)
        if titre == "Nos services":
            for k, texte in enumerate(("Portes\nPose et réglage\n35 €", "Volets\nDécapage et peinture\n120 €", "Escaliers\nMesure et fabrication\n760 €")):
                bloc = diapo.shapes.add_textbox(Inches(0.5 + 3 * k), Inches(3), Inches(2.8), Inches(3))
                bloc.text = texte
                for n in (1, 2):
                    bande = diapo.shapes.add_shape(1, Inches(0.5 + 3 * k), Inches(2 + n * 0.3), Inches(2.8), Inches(0.1))
                    bande.fill.solid()
                    bande.fill.fore_color.rgb = RGBColor.from_string(OR)
    p.save(source)


@pytest.mark.parametrize(("forme", "encre"), [("titre", ENCRE), ("cadre", "2F5D3A"), ("paragraphe", ENCRE), ("titre", None), ("titre", "FDFDCF")])
async def test_les_titres_du_menuisier_gardent_leur_encre(db_session, tmp_path, forme, encre):
    chemin = tmp_path / "atelier.pptx"
    _presentation(chemin, forme, encre)
    avant = chemin.read_bytes()
    message = "Refais la présentation, rends-la plus lisible"
    await _joint(db_session, chemin, message)
    a = {"format": "pptx", "content": PLAN, "reprise": "refaire_la_presentation"}
    poser_la_demande(a, [message])
    note = await poser_la_retouche(a, db_session, "fil", message)
    assert CLE_RETOUCHE not in a and "dans ses couleurs" in note
    assert a["_style_demande"]["accents"] == [OR]
    produit = await PptxSkill(output_dir=tmp_path).execute(SkillParams(title="Atelier du bois", content=a["content"], metadata=a))
    lu = Presentation(str(produit.file_path))
    assert chemin.read_bytes() == avant
    titres = {f.text: str(f.text_frame.paragraphs[0].font.color.rgb) for d in lu.slides for f in d.shapes
              if f.has_text_frame and f.text in ("Atelier du bois", "Nos services", "Portes", "Volets", "Escaliers")}
    assert len(titres) == 5
    palette = palette_des_diapositives(a["_style_demande"])
    assert len(set(titres.values())) == 1
    assert all(contraste(c, fond) >= 4.5 for c in titres.values() for fond in ("FFFFFF", palette.surface))
    if encre and contraste(encre, palette.surface) >= 4.5:
        assert set(titres.values()) == {encre}
    assert any(f.shape_type == 1 and f.fill.type == 1 and str(f.fill.fore_color.rgb) == OR for f in lu.slides[1].shapes)


async def test_les_titres_demandes_passent_avant_ceux_du_fichier(db_session, tmp_path):
    chemin = tmp_path / "atelier.pptx"
    _presentation(chemin, "cadre", ENCRE)
    message = "Refais la présentation, titres en vert"
    await _joint(db_session, chemin, message)
    a = {"format": "pptx", "content": PLAN, "reprise": "refaire_la_presentation"}
    poser_la_demande(a, [message])
    demandee = a["_style_demande"]["titres"]
    await poser_la_retouche(a, db_session, "fil", message)
    assert a["_style_demande"]["titres"] == demandee != ENCRE
    assert OR not in a["_style_demande"].get("accents", [])


@pytest.mark.parametrize("consigne", ["un accent doré", "un accent doré et les titres en bleu"])
async def test_l_accent_demande_ne_remplace_pas_les_titres_de_carte(db_session, tmp_path, consigne):
    chemin = tmp_path / "atelier.pptx"
    _presentation(chemin, "cadre", ENCRE)
    message = "Refais la présentation avec la police Arial, " + consigne
    await _joint(db_session, chemin, message)
    a = {"format": "pptx", "content": PLAN, "reprise": "refaire_la_presentation"}
    poser_la_demande(a, [message])
    note = await poser_la_retouche(a, db_session, "fil", message)
    assert CLE_RETOUCHE not in a and "nouvelle mise en page" in note
    palette = palette_des_diapositives(a["_style_demande"])
    assert palette.accent == "C9A24A" and palette.accent_texte != palette.titre
    produit = await PptxSkill(output_dir=tmp_path).execute(SkillParams(title="Atelier du bois", content=a["content"], metadata=a))
    lu = Presentation(str(produit.file_path))
    lus = [str(f.text_frame.paragraphs[0].font.color.rgb) for f in lu.slides[1].shapes
           if f.has_text_frame and f.text in ("Nos services", "Portes", "Volets", "Escaliers")]
    assert lus == [palette.titre] * 4
