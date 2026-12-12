"""Le total doit rester visible quand on filtre les deux lignes du relevé."""

import pytest
from app.services.skills.base import SkillParams
from app.services.skills.xlsx_generator import XlsxSkill
from openpyxl import load_workbook


@pytest.mark.parametrize("synthese", [False, True])
async def test_total_hors_filtre(tmp_path, synthese):
    texte = "| Poste | Statut | Heures |\n|---|---|---|\n| Pose | Fait | 4 |\n| Livraison | En cours | 2 |\n"
    if synthese:
        texte += "| TOTAL | | =SUM(C2:C3) |\n"
    sortie = await XlsxSkill(tmp_path).execute(
        SkillParams(title="Temps", content=texte, metadata={"_filtres_colonnes": True})
    )
    livre = load_workbook(sortie.file_path)
    if synthese:
        assert livre.active["C6"].value == "=SUM(C4:C5)"
    assert livre.active.auto_filter.ref == "A3:C5"
    livre.close()
