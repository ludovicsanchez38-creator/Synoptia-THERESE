"""Une référence entre guillemets est le nom de la zone à comparer."""

import pytest
from app.services.skills.base import SkillParams
from app.services.skills.formules_tableur import valeurs_des_formules, verifier_classeur
from app.services.skills.xlsx_generator import XlsxSkill
from openpyxl import load_workbook


@pytest.mark.parametrize("code", ["Zone", "B4"])
async def test_code_entre_guillemets(tmp_path, code):
    tableau = f"""| Zone | Places | Places réservées |
|---|---|---|
| Nord | 15 | =IF(A4="Nord",B4,0) |
| {code} | 32 | =IF(A5="{code}",B5,0) |
| Sud | 18 | =IF(A6="Sud",B6,0) |
| Est | 25 | =IF(A7="Est",B7,0) |"""
    params = SkillParams(title="Places par zone", content=tableau)
    fichier = (await XlsxSkill(tmp_path).execute(params)).file_path
    assert verifier_classeur(fichier) == []
    livre = load_workbook(fichier)
    try:
        ws = livre.active
        assert ws["C5"].value == f'=IF(A5="{code}",B5,0)'
        assert valeurs_des_formules(livre)[ws.title, 5, 3] == 32
    finally:
        livre.close()
