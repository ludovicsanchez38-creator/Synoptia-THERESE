"""0.91, PowerPoint après recherche : les contenus réels de l'essai du 07/12.

Mistral (mistral-large-4-0) et Synthetic (syn:large:text), recherche web
puis « Fais-moi un PowerPoint de 8 diapositives là-dessus. ». Les arguments
de la carte et les textes montrés sont repris tels quels
(`data_091_pptx_essais_reels.json`). Mistral ouvrait sur « Diapositive 1 —
Titre » et finissait sur « Sources et points de vigilance » ; Synthetic
ouvrait sur « # titre » puis « ## sous-titre » et plaçait « 7. Sources »
avant « 8. Ce qu'il faut retenir ».
"""

import json
from pathlib import Path

import pytest
from app.services.skills.base import SkillParams
from app.services.skills.pptx_generator import PptxSkill, reprendre_plan_vu
from pptx import Presentation

ESSAIS = json.loads((Path(__file__).parent / "data_091_pptx_essais_reels.json").read_text(encoding="utf-8"))
DEMANDE = "Fais-moi un PowerPoint de 8 diapositives là-dessus."


async def _fichier(tmp_path: Path, essai: dict):
    args = reprendre_plan_vu(
        {"format": "pptx", "title": essai["title"], "content": essai["content"]},
        essai["texte_du_tour"], [essai["vu"]], DEMANDE,
    )
    result = await PptxSkill(output_dir=tmp_path).execute(SkillParams(title=args["title"], content=args["content"]))
    prs = Presentation(str(result.file_path))
    textes = [[s.text_frame.text for s in slide.shapes if s.has_text_frame] for slide in prs.slides]
    liens = [
        {r.hyperlink.address for f in slide.shapes if f.has_text_frame
         for p in f.text_frame.paragraphs for r in p.runs if r.hyperlink.address}
        for slide in prs.slides
    ]
    return textes, liens


@pytest.mark.asyncio
async def test_mistral_huit_diapositives_comme_annonce(tmp_path: Path):
    textes, liens = await _fichier(tmp_path, ESSAIS["mistral"])
    titres = [t[0] for t in textes]
    assert len(textes) == 8, titres
    assert "Titre" not in titres
    assert sum("Aides à l'embauche d'un apprenti en France" in t for d in textes for t in d) == 1, textes[:2]
    assert titres[-1] == "Sources et points de vigilance"
    assert len(liens[-1]) == 8 and all(u.startswith("https://") for u in liens[-1])
    assert "Toute information chiffrée" in "".join(textes[-1]), "les notes de vigilance restent"


@pytest.mark.asyncio
async def test_synthetic_un_seul_titre_et_les_sources_a_leur_place(tmp_path: Path):
    textes, liens = await _fichier(tmp_path, ESSAIS["synthetic"])
    titres = [t[0] for t in textes]
    assert titres[1] == "1. Le principe du dispositif", titres
    assert "Montants, conditions, démarches" in textes[0][1], "le sous-titre reste sur la couverture"
    assert sum("Sources" in t and "Sources publiques" not in t for t in titres) == 1, titres
    rang = titres.index("7. Sources")
    assert titres[rang + 1] == "8. Ce qu'il faut retenir"
    assert len(liens[rang]) == 8
