"""0.92, vague de personas du 16/12 (défaut D-13) : deux graphiques
identiques, le second annoncé « sur le T4 ».

Constat (Karim, Mistral) : le classeur porte deux tableaux Date / Clôture,
toute la période puis le trimestre. Deux consignes de courbe sur les mêmes
colonnes prenaient toutes deux le premier tableau.

Données inventées.
"""
from __future__ import annotations

import datetime
from pathlib import Path

import pytest
from app.services.skills.base import SkillParams
from app.services.skills.xlsx_generator import XlsxSkill
from openpyxl import load_workbook


def _tableau(titre: str, debut: datetime.date, n: int) -> str:
    lignes = [f"## {titre}", "", "| Date | Clôture |", "|---|---|"]
    for i in range(n):
        lignes.append(f"| {(debut + datetime.timedelta(days=i)).strftime('%d/%m/%Y')} | {40 + i * 0.5:.2f} |")
    return "\n".join(lignes) + "\n\n"


@pytest.mark.asyncio
async def test_deux_courbes_sur_les_memes_colonnes_tracent_deux_tableaux(tmp_path: Path):
    contenu = (
        _tableau("Toute la période", datetime.date(2031, 1, 5), 40)
        + _tableau("Dernier trimestre", datetime.date(2031, 1, 25), 20)
        + "Graphique : courbe ; X = Date ; Y = Clôture ; titre = Clôture sur toute la période\n"
        + "Graphique : courbe ; X = Date ; Y = Clôture ; titre = Clôture du trimestre\n"
    )
    resultat = await XlsxSkill(tmp_path).execute(SkillParams(title="Action fictive", content=contenu))
    wb = load_workbook(resultat.file_path)
    series = [
        s.val.numRef.f for ws in wb.worksheets for graphique in ws._charts for s in graphique.series
    ]
    assert len(series) == 2, series
    assert series[0] != series[1], series


@pytest.mark.asyncio
async def test_un_seul_tableau_garde_ses_deux_graphiques(tmp_path: Path):
    contenu = (
        _tableau("Toute la période", datetime.date(2031, 1, 5), 30)
        + "Graphique : courbe ; X = Date ; Y = Clôture ; titre = Clôture\n"
        + "Graphique : histogramme ; X = Date ; Y = Clôture ; titre = Clôture en barres\n"
    )
    resultat = await XlsxSkill(tmp_path).execute(SkillParams(title="Action fictive", content=contenu))
    wb = load_workbook(resultat.file_path)
    assert sum(len(ws._charts) for ws in wb.worksheets) == 2
