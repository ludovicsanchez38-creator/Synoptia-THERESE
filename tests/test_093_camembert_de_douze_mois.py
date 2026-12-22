"""0.93 (Plateau, passe 2) : « Je veux un camembert à la place des barres ».

Douze mois sortaient en quatre couleurs répétées (janvier, mai et septembre de la
même) et les chiffres des petites parts se recouvraient. Chiffres inventés."""

from pathlib import Path

import pytest
from app.services.skills.base import SkillParams
from app.services.skills.demande_de_document import demande_lue
from app.services.skills.pptx_generator import PptxSkill
from app.services.style_document import contraste, palette_des_diapositives, palette_des_pages
from pptx import Presentation
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION
from pptx.oxml.ns import qn

VENTES = [4250, 4020, 6750, 9450, 13600, 19300, 16300, 14500, 14500, 8700, 5600, 9000]


@pytest.mark.parametrize("palette", [
    palette_des_diapositives(None), palette_des_pages(None), palette_des_diapositives({"fond": "FFFFFF", "accents": ["2E7D4F"]}),
    palette_des_diapositives({"fond": "111111", "accents": ["C9A24A"]}),
], ids=["défaut", "pages", "vert sur blanc", "doré sur noir"])
def test_douze_parts_ont_douze_couleurs_visibles(palette):
    couleurs = palette.suite(12)
    assert len(set(couleurs)) == 12 and all(contraste(c, palette.fond) >= 1.2 for c in couleurs)
    assert palette.suite(3) == couleurs[:3], "peu de parts : les couleurs ne changent pas"


async def _graphique(tmp_path: Path, valeurs):
    lignes = "\n".join(f"| P{i} | {v} |" for i, v in enumerate(valeurs))
    contenu = f"## Ventes\nBilan\n---\n## Détail\n| Mois | Ventes (€) |\n| --- | --- |\n{lignes}\nGraphique : secteurs ; X = Mois ; Y = Ventes (€)\n"
    resultat = await PptxSkill(output_dir=tmp_path).execute(
        SkillParams(title="Ventes", content=contenu, metadata=demande_lue(["Un PowerPoint"], "pptx")))
    return next(f.chart for s in Presentation(str(resultat.file_path)).slides for f in s.shapes if f.has_chart)


@pytest.mark.asyncio
async def test_douze_mois_ont_leurs_chiffres_autour(tmp_path):
    graphique = await _graphique(tmp_path, VENTES)
    points = graphique.plots[0].series[0].points
    assert graphique.chart_type == XL_CHART_TYPE.PIE
    assert len({str(points[i].format.fill.fore_color.rgb) for i in range(12)}) == 12
    assert all(points[i].data_label.position == XL_LABEL_POSITION.OUTSIDE_END for i in range(12))
    camembert = graphique._chartSpace.find(f".//{qn('c:pieChart')}")
    assert camembert[-1].tag == qn("c:firstSliceAng")
    milieu = 360 * (sum(VENTES[:1]) + VENTES[1] / 2) / sum(VENTES)
    assert abs((int(camembert[-1].get("val")) + milieu) % 360 - 90) < 1, "la plus petite part est à trois heures"


@pytest.mark.asyncio
async def test_trois_parts_gardent_l_anneau(tmp_path):
    assert (await _graphique(tmp_path, [58900, 35220, 31850])).chart_type == XL_CHART_TYPE.DOUGHNUT
