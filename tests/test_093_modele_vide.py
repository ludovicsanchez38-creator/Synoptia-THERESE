"""0.93, Plateau (passe 3) : un tableau à remplir était refusé après l'accord, « référence circulaire »,
parce que le modèle avait compté deux lignes vides de trop. Données inventées."""
from pathlib import Path

import openpyxl
import pytest
from app.services.skills import get_skills_registry, init_skills
from app.services.skills.base import SkillExecuteRequest

ENTETE = "| Client | Vélo | Prix (€) | Payé ou non |\n| --- | --- | --- | --- |\n"


@pytest.mark.parametrize("somme", ["=SUM(C2:C11)", "=SUM(C2:C13)", "=SUM(C4:C13)", "=SUM(C2:C10)"])
async def test_le_total_couvre_les_lignes_a_remplir(somme):
    await init_skills()
    contenu = ENTETE + "|  |  |  |  |\n" * 10 + f"| Total |  | {somme} |  |"
    reponse = await get_skills_registry().execute(
        "xlsx-pro", SkillExecuteRequest(prompt="Suivi", title="Suivi des locations", context={"_demande_lue": True}), contenu)
    assert reponse.success, reponse.error
    f = openpyxl.load_workbook(Path(get_skills_registry().output_dir) / reponse.file_name).worksheets[0]
    entete = next(r[0].row for r in f.iter_rows() if r[0].value == "Client")
    total = next(r[0].row for r in f.iter_rows() if r[0].value == "Total")
    assert total - entete == 11
    assert f[f"C{total}"].value == f"=SUM(C{entete + 1}:C{total - 1})"
