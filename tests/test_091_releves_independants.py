"""Une proportion approximative entre relevés ne justifie pas de perdre un centime."""

from decimal import Decimal

import pytest
from app.services.skills.base import SkillParams
from app.services.skills.formules_tableur import valeurs_des_formules, verifier_classeur
from app.services.skills.xlsx_generator import XlsxSkill
from openpyxl import load_workbook


@pytest.mark.parametrize("centime", [0, 1, -1])
async def test_releves_independants(tmp_path, centime):
    attendus = [Decimal(n) + Decimal(centime) / 100 for n in (20, 40)]
    tableau = f"""| Boutique | Relevé janvier (€) | Relevé février (€) |
|---|---|---|
| Nord | 100 | {attendus[0]:.2f} |
| Sud | 200 | {attendus[1]:.2f} |"""
    params = SkillParams(title="Relevés", content=tableau)
    fichier = (await XlsxSkill(tmp_path).execute(params)).file_path
    assert verifier_classeur(fichier) == []
    livre = load_workbook(fichier)
    try:
        ws = livre.active
        valeurs = valeurs_des_formules(livre)
        lus = [valeurs.get((ws.title, ligne, 3), ws.cell(ligne, 3).value) for ligne in (4, 5)]
        assert [Decimal(str(v)) for v in lus] == attendus
    finally:
        livre.close()
