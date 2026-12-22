"""0.91, cinquième vague (08/12) : taux écrits en centièmes sous un en-tête « (%) ».

Nadia (Synthetic) : « Taux honoraires (%) » à 5, 4, 6, honoraires `=G4*H4/100`,
affiché « 5 » au format Standard. Karim (Kimi) : « Part du budget (%) » en
`=B4/$B$8*100`, affiché 22,4561403508772. Les calculs divisent déjà par 100 :
un format pourcentage afficherait 500 %. 0.90.2 (Ludo, 08/12) : le taux
devient une vraie fraction au format pourcentage et les formules perdent
leur `/100` (`tests/test_0902_taux_en_fraction.py`).
"""

from __future__ import annotations

from pathlib import Path

import pytest
from app.services.skills.base import SkillParams
from app.services.skills.formules_tableur import verifier_classeur
from app.services.skills.xlsx_generator import XlsxSkill
from openpyxl import load_workbook

NADIA = """| Bien | Prix affiché (€) | Taux honoraires (%) | Honoraires (€) |
|---|---|---|---|
| T3 rue Cardinale | 285000 | 5 | =B2*C2/100 |
| Maison à Puyricard | 520000 | 4 | =B3*C3/100 |
| Studio Mazarin | 145000 | 6 | =B4*C4/100 |
"""

KARIM = """| Poste | Montant (€) | Part du budget (%) |
|---|---|---|
| Transport | 8130 | =B2/$B$6*100 |
| Hébergement | 16260 | =B3/$B$6*100 |
| Repas | 7810 | =B4/$B$6*100 |
| Divers | 4000 | =B5/$B$6*100 |
| Total | =SUM(B2:B5) | =SUM(C2:C5) |
"""


async def _feuille(tmp_path: Path, contenu: str):  # type: ignore[no-untyped-def]
    resultat = await XlsxSkill(tmp_path).execute(SkillParams(title="Essai", content=contenu))
    chemin = Path(resultat.file_path)
    assert verifier_classeur(chemin) == []
    return load_workbook(chemin).active


@pytest.mark.asyncio
async def test_un_taux_ecrit_5_s_affiche_5_pour_cent_sans_changer_le_calcul(tmp_path: Path) -> None:
    ws = await _feuille(tmp_path, NADIA)
    assert [ws.cell(row=r, column=3).value for r in (4, 5, 6)] == [0.05, 0.04, 0.06]
    assert {ws.cell(row=r, column=3).number_format for r in (4, 5, 6)} == {"0%"}
    assert ws["D4"].value == "=B4*C4"


@pytest.mark.asyncio
async def test_une_part_deja_multipliee_par_cent_s_affiche_a_une_decimale(tmp_path: Path) -> None:
    ws = await _feuille(tmp_path, KARIM)
    assert ws["C4"].value == "=B4/$B$8"
    assert ws["C8"].value == "=SUM(C4:C7)"
    assert {ws.cell(row=r, column=3).number_format for r in range(4, 9)} == {"0.0\\ %"}


@pytest.mark.asyncio
async def test_gardes_fraction_et_montants(tmp_path: Path) -> None:
    """Une fraction garde le format pourcentage (lot docs3) ; une colonne
    « TVA 20 % » qui porte des montants n'en reçoit aucun."""
    ws = await _feuille(
        tmp_path,
        "| Poste | Taux (%) | HT (€) | TVA 20 % |\n|---|---|---|---|\n"
        "| A | 0.05 | 100 | 20 |\n| B | 0.1 | 50 | 10 |\n",
    )
    assert ws["B4"].number_format == "0%"
    assert '" %"' not in ws["D4"].number_format
