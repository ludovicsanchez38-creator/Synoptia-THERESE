"""0.91, essai réel du 08/12 (Mistral, demande de Camille mot pour mot).

Mistral a écrit la TVA du taxi d'Alice `=D2*0.1` sur la ligne 3, quand les
cinq autres lignes lisent leur propre montant : 12,00 € de TVA pour 45,00 €
HT, classeur annoncé « créé ». Le contenu ci-dessous est l'argument
`content` de generate_document tel quel.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from app.services.skills.base import SkillParams
from app.services.skills.formules_tableur import verifier_classeur
from app.services.skills.xlsx_generator import XlsxSkill
from openpyxl import load_workbook

ESSAI_MISTRAL = """# Suivi des notes de frais — Novembre 2026

Exemple sur 6 lignes réparties entre 3 collaborateurs. TVA à 10 % (repas, transport, hôtel) et 20 % (carburant, fournitures). Les sous-totaux et le total général sont calculés par formule.

| Date | Collaborateur | Motif | Montant HT | TVA | TTC |
|---|---|---|---|---|---|
| 05/11/2026 | Alice Martin | Déjeuner client — Restaurant Le Gourmet | 120.00 | =D2*0.1 | =D2+E2 |
| 12/11/2026 | Alice Martin | Taxi gare — aéroport | 45.00 | =D2*0.1 | =D3+E3 |
| Sous-total Alice Martin | | | =SUM(D2:D3) | =SUM(E2:E3) | =SUM(F2:F3) |
| 07/11/2026 | Karim Benali | Carburant — déplacement client | 80.00 | =D5*0.2 | =D5+E5 |
| 18/11/2026 | Karim Benali | Hôtel — déplacement Lyon (2 nuits) | 150.00 | =D6*0.1 | =D6+E6 |
| Sous-total Karim Benali | | | =SUM(D5:D6) | =SUM(E5:E6) | =SUM(F5:F6) |
| 20/11/2026 | Sophie Durand | Fournitures de bureau | 60.00 | =D8*0.2 | =D8+E8 |
| 25/11/2026 | Sophie Durand | Repas d'équipe | 95.00 | =D9*0.1 | =D9+E9 |
| Sous-total Sophie Durand | | | =SUM(D8:D9) | =SUM(E8:E9) | =SUM(F8:F9) |
| TOTAL GÉNÉRAL NOVEMBRE 2026 | | | =D4+D7+D10 | =E4+E7+E10 | =F4+F7+F10 |
"""


async def _feuille(tmp_path: Path, contenu: str):
    resultat = await XlsxSkill(tmp_path).execute(SkillParams(title="Essai", content=contenu))
    chemin = Path(resultat.file_path)
    assert verifier_classeur(chemin) == []
    return load_workbook(chemin).active


@pytest.mark.asyncio
async def test_la_tva_du_taxi_lit_son_propre_montant(tmp_path: Path):
    ws = await _feuille(tmp_path, ESSAI_MISTRAL)
    assert ws["B5"].value == "Alice Martin"
    assert ws["E5"].value == "=D5*0.1"
    assert ws["E4"].value == "=D4*0.1"
    assert ws["F5"].value == "=D5+E5"


@pytest.mark.asyncio
async def test_un_cumul_n_est_pas_corrige(tmp_path: Path):
    contenu = (
        "| Date | Montant | Cumul |\n|---|---|---|\n| 01/11/2026 | 10 | =B2 |\n"
        "| 02/11/2026 | 20 | =C2+B3 |\n| 03/11/2026 | 30 | =C3+B4 |\n"
        "| 04/11/2026 | 40 | =C4+B5 |\n| 05/11/2026 | 50 | =C5+B6 |\n"
    )
    ws = await _feuille(tmp_path, contenu)
    assert [ws[f"C{r}"].value for r in range(4, 9)] == [
        "=B4", "=C4+B5", "=C5+B6", "=C6+B7", "=C7+B8"
    ]


@pytest.mark.asyncio
async def test_trop_peu_de_voisines_pas_de_correction(tmp_path: Path):
    contenu = (
        "| Poste | HT | TVA |\n|---|---|---|\n| A | 100 | =B2*0.2 |\n"
        "| B | 50 | =B2*0.2 |\n| C | 20 | =B4*0.2 |\n"
    )
    ws = await _feuille(tmp_path, contenu)
    assert ws["C5"].value == "=B4*0.2"
