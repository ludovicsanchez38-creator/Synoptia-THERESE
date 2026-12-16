"""0.92 (défauts du 14/12, point 7) : le bloc Python se reconnaît sous ses
variantes courantes.

Avant : seuls « ```python » et « ```py » suivis d'un retour à la ligne
étaient reconnus. « ```Python », « ```python3 », « ~~~python » ou
« ```python title=classeur.py » faisaient écrire au journal « Pas de bloc
Python détecté, fallback vers parser legacy » : le classeur partait par les
tableaux, et les graphiques écrits dans le code disparaissaient.

Données inventées : une action fictive, des cours fabriqués.
"""

from __future__ import annotations

import zipfile
from pathlib import Path

import pytest
from app.services.skills import code_executor
from app.services.skills.base import SkillParams
from app.services.skills.code_executor import extract_python_code, retirer_code_python
from app.services.skills.xlsx_generator import XlsxSkill

CODE = """from openpyxl import Workbook
from openpyxl.chart import LineChart, Reference
wb = Workbook()
ws = wb.active
ws.title = "Cours"
ws.append(["Jour", "Cours"])
for i in range(1, 11):
    ws.append([i, 40 + i * 1.5])
graphique = LineChart()
graphique.add_data(Reference(ws, min_col=2, min_row=1, max_row=11), titles_from_data=True)
ws.add_chart(graphique, "D2")
wb.save(output_path)"""


@pytest.mark.parametrize("ouverture,fermeture", [
    ("```Python", "```"),
    ("```PYTHON", "```"),
    ("```python3", "```"),
    ("```py3", "```"),
    ("```python title=classeur.py", "```"),
    ("``` python", "```"),
    ("~~~python", "~~~"),
])
def test_les_variantes_du_bloc_python_sont_reconnues(ouverture, fermeture):
    reponse = f"Voici le classeur :\n\n{ouverture}\n{CODE}\n{fermeture}\n"
    assert extract_python_code(reponse) == CODE


def test_un_bloc_tronque_en_majuscules_est_reconnu():
    assert extract_python_code(f"```Python\n{CODE}") == CODE


def test_un_autre_langage_n_est_pas_pris_pour_du_python():
    assert extract_python_code("```pyspark\nx = 1\n```") is None


def test_le_repli_retire_aussi_les_blocs_tildes():
    contenu = f"## Cours\n| Jour | Cours |\n|---|---|\n| 1 | 41 |\n\n~~~Python\n{CODE}\n~~~\n"
    reste = retirer_code_python(contenu)
    assert "LineChart" not in reste and "| 1 | 41 |" in reste


@pytest.mark.asyncio
async def test_le_code_en_python_majuscule_est_execute_et_garde_son_graphique(tmp_path, monkeypatch):
    executes: list[str] = []

    async def executer(code: str, output_path: str, title: str, format_type: str, nb_slides: int = 10) -> None:
        executes.append(code)
        exec(compile(code, "<classeur>", "exec"), {"output_path": output_path})  # noqa: S102 - code fabriqué par l'essai

    monkeypatch.setattr(code_executor, "execute_sandboxed", executer)
    resultat = await XlsxSkill(tmp_path).execute(
        SkillParams(title="Action fictive", content=f"```Python\n{CODE}\n```")
    )
    assert executes, "le bloc ```Python devait partir à l'exécution, pas au repli"
    assert resultat.gabarit_standard is False
    with zipfile.ZipFile(Path(resultat.file_path)) as archive:
        assert any(nom.startswith("xl/charts/chart") for nom in archive.namelist())
