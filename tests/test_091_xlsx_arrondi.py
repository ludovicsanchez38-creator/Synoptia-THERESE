"""0.91, essai réel du 08/12 à 00:34 (Synthetic, demande de Camille mot pour mot).

Synthetic a écrit la TVA `=ROUND(D2*0,2,2)` : virgule décimale française et
séparateur d'arguments mêlés. Le classeur sortait « créé » avec un ROUND à
trois arguments, que LibreOffice ne calcule pas (TVA, TTC et totaux en
erreur) et qu'Excel refuse. ROUND n'a que deux arguments : la seule lecture
valide est `=ROUND(D2*0.2,2)`. Un ROUND dont l'arité reste fausse refuse le
classeur.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from app.services.skills.base import SkillParams
from app.services.skills.formules_tableur import (
    _erreurs_statiques,
    traduire_formule,
    verifier_classeur,
)
from app.services.skills.xlsx_generator import XlsxSkill
from openpyxl import load_workbook

ESSAI_SYNTHETIC_ARRONDI = """## Suivi des notes de frais — novembre 2026

| Date | Collaborateur | Motif | Montant HT | TVA | TTC |
| --- | --- | --- | --- | --- | --- |
| 03/11/2026 | Camille Durand | Déjeuner client | 82,50 | =ROUND(D2*0,2,2) | =D2+E2 |
| 07/11/2026 | Camille Durand | Train Paris–Lyon | 96,00 | =ROUND(D3*0,2,2) | =D3+E3 |
| 12/11/2026 | Yanis Moreau | Carburant véhicule de service | 68,40 | =ROUND(D4*0,2,2) | =D4+E4 |
| 18/11/2026 | Yanis Moreau | Hôtel 1 nuit | 129,00 | =ROUND(D5*0,2,2) | =D5+E5 |
| 21/11/2026 | Léa Fontaine | Fournitures de bureau | 45,90 | =ROUND(D6*0,2,2) | =D6+E6 |
| 26/11/2026 | Léa Fontaine | Abonnement logiciel | 29,00 | =ROUND(D7*0,2,2) | =D7+E7 |
| Total | Camille Durand |  | =SUMIF($B$2:$B$7,"Camille Durand",D$2:D$7) | =SUMIF($B$2:$B$7,"Camille Durand",E$2:E$7) | =D8+E8 |
| Total | Yanis Moreau |  | =SUMIF($B$2:$B$7,"Yanis Moreau",D$2:D$7) | =SUMIF($B$2:$B$7,"Yanis Moreau",E$2:E$7) | =D9+E9 |
| Total | Léa Fontaine |  | =SUMIF($B$2:$B$7,"Léa Fontaine",D$2:D$7) | =SUMIF($B$2:$B$7,"Léa Fontaine",E$2:E$7) | =D10+E10 |
| TOTAL GÉNÉRAL |  |  | =SUM(D2:D7) | =SUM(E2:E7) | =SUM(F2:F7) |
"""


@pytest.mark.asyncio
async def test_tva_arrondie_a_la_francaise_lue_en_deux_arguments(tmp_path: Path):
    resultat = await XlsxSkill(tmp_path).execute(
        SkillParams(title="Suivi des notes de frais", content=ESSAI_SYNTHETIC_ARRONDI)
    )
    chemin = Path(resultat.file_path)
    assert verifier_classeur(chemin) == []
    ws = load_workbook(chemin).active
    assert [ws[f"E{r}"].value for r in range(4, 10)] == [
        f"=ROUND(D{r}*0.2,2)" for r in range(4, 10)
    ]


@pytest.mark.parametrize(
    ("formule", "attendue"),
    [
        ("=ROUND(D2*0,2,2)", "=ROUND(D2*0.2,2)"),
        ("=ARRONDI(D2*0,055;2)", "=ROUND(D2*0.055,2)"),
        ("=ROUND(A1,2,2)", "=ROUND(A1,2,2)"),
        ("=ROUND(D2*C2,2)", "=ROUND(D2*C2,2)"),
    ],
)
def test_traduction(formule: str, attendue: str):
    assert traduire_formule(formule) == attendue


def test_arrondi_a_trois_arguments_refuse():
    assert any("ROUND attend deux arguments" in e for e in _erreurs_statiques("=ROUND(A1,2,2)"))
    assert _erreurs_statiques("=ROUND(SUM(A1:A3),2)") == []
