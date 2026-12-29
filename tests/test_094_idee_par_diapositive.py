"""Si toutes les places sont demandées, la couverture présente elle aussi une idée."""

import pytest
from app.services.skills.base import SkillParams
from app.services.skills.guides_de_format import guide_pour
from app.services.skills.pptx_generator import PptxSkill
from pptx import Presentation


@pytest.mark.parametrize(("demande", "idees"), [
    ("Trois diapos, une étape par page", ["Pétrir", "Laisser lever", "Cuire"]),
    ("Une idée par slide, fais-en trois", ["Dessiner", "Découper", "Assembler"]),
    ("Mes trois services sur trois pages PowerPoint", ["Portrait", "Reportage", "Tirage"]),
])
async def test_la_premiere_idee_prend_la_premiere_place(tmp_path, demande, idees):
    assert "première idée" in guide_pour([demande])
    texte = "\n\n---\n\n".join(f"## {idee}\nDémonstration" for idee in idees)
    produit = await PptxSkill(tmp_path).execute(SkillParams(title="Découverte", content=texte, metadata={"_nb_diapositives": 3}))
    slides = Presentation(str(produit.file_path)).slides
    assert len(slides) == len(idees)
    for diapo, idee in zip(slides, idees, strict=True):
        assert idee in " ".join(f.text for f in diapo.shapes if f.has_text_frame)
