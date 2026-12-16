"""0.92 (défauts du 14/12, point 3, suite de la campagne du 08/12) : les
totaux d'un second onglet ne restent plus figés.

La synthèse de la campagne des personas du 08/12 laissait ouvert « totaux
d'un second onglet encore figés ». Vérifié sur la candidate 0.92 : un onglet
« Synthèse » qui recopiait 165, 340, 62 (par catégorie) et 505 (total des
dépenses) gardait ces chiffres ; changer une dépense ne changeait rien.

Données inventées : des notes de frais fictives.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from app.services.skills.base import SkillParams
from app.services.skills.formules_tableur import valeurs_des_formules
from app.services.skills.xlsx_generator import XlsxSkill
from openpyxl import load_workbook

PAR_CATEGORIE = """## Dépenses
| Poste | Catégorie | Montant (€) |
|---|---|---|
| Train | Transport | 120 |
| Hôtel | Hébergement | 340 |
| Taxi | Transport | 45 |
| Repas | Restauration | 62 |

## Synthèse
| Catégorie | Total (€) |
|---|---|
| Transport | 165 |
| Hébergement | 340 |
| Restauration | 62 |
| Total | 567 |
"""

TOTAL_GENERAL = """## Dépenses
| Poste | Montant (€) |
|---|---|
| Train | 120 |
| Hôtel | 340 |
| Taxi | 45 |

## Synthèse
| Indicateur | Valeur |
|---|---|
| Total des dépenses | 505 |
| Plafond accordé | 600 |
"""


async def _synthese(tmp_path: Path, contenu: str):
    resultat = await XlsxSkill(tmp_path).execute(SkillParams(title="Notes fictives", content=contenu))
    wb = load_workbook(resultat.file_path)
    return wb, wb["Synthèse"]


def _ligne(ws, libelle: str) -> int:
    return next(c.row for c in ws["A"] if c.value == libelle)


@pytest.mark.asyncio
async def test_les_totaux_par_categorie_lisent_l_onglet_des_depenses(tmp_path):
    wb, ws = await _synthese(tmp_path, PAR_CATEGORIE)
    transport = ws.cell(row=_ligne(ws, "Transport"), column=2).value
    assert isinstance(transport, str) and transport.startswith("=SUMIF('Dépenses'!")
    valeurs = valeurs_des_formules(wb)
    assert valeurs[("Synthèse", _ligne(ws, "Transport"), 2)] == 165
    assert valeurs[("Synthèse", _ligne(ws, "Restauration"), 2)] == 62
    assert valeurs[("Synthèse", _ligne(ws, "Total"), 2)] == 567


@pytest.mark.asyncio
async def test_le_total_general_lit_la_colonne_de_l_autre_onglet(tmp_path):
    wb, ws = await _synthese(tmp_path, TOTAL_GENERAL)
    assert ws.cell(row=_ligne(ws, "Total des dépenses"), column=2).value == "=SUM('Dépenses'!$B$4:$B$6)"
    # Un chiffre qui ne correspond à aucune colonne reste celui du modèle.
    assert ws.cell(row=_ligne(ws, "Plafond accordé"), column=2).value == 600
    assert valeurs_des_formules(wb)[("Synthèse", _ligne(ws, "Total des dépenses"), 2)] == 505


@pytest.mark.asyncio
async def test_un_total_qui_ne_correspond_pas_reste_le_chiffre_du_modele(tmp_path):
    _wb, ws = await _synthese(tmp_path, TOTAL_GENERAL.replace("| 505 |", "| 500 |"))
    assert ws.cell(row=_ligne(ws, "Total des dépenses"), column=2).value == 500
