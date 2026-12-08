"""0.91, sixième vague (08/12), Camille, Synthetic, essai 3.

TVA à 20 % et 10 % selon les lignes, écrite en chiffres (`E4=12.48`,
`E5=4.8`) : si l'on change un HT, la TVA ne suit pas. À taux unique, le repli
posait déjà `=D4*0.2`. Une formule par ligne seulement quand chaque valeur
est, au centime, le HT de sa ligne fois un seul taux français.
Entrée reconstruite depuis `camille/synthetic/fichiers/essai3.txt`.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from app.services.skills.base import SkillParams
from app.services.skills.formules_tableur import verifier_classeur
from app.services.skills.xlsx_generator import XlsxSkill
from openpyxl import load_workbook

ENTETE = "| Date | Collaborateur | Motif | Montant HT | TVA | TTC |\n|---|---|---|---|---|---|\n"
LIGNES = [
    ("03/11/2026", "Camille Roux", "Carburant", "62,40", "12,48"),
    ("06/11/2026", "Julien Mercier", "Déjeuner client", "48,00", "4,80"),
    ("12/11/2026", "Sophie Blanc", "Fournitures de bureau", "35,90", "7,18"),
    ("17/11/2026", "Camille Roux", "Billet de train", "41,00", "4,10"),
    ("21/11/2026", "Julien Mercier", "Hôtel - 1 nuit", "89,00", "8,90"),
    ("26/11/2026", "Sophie Blanc", "Abonnement logiciel", "29,00", "5,80"),
]


def _markdown(lignes, entete: str = ENTETE) -> str:
    corps = "".join(
        f"| {d} | {c} | {m} | {ht} | {tva} | =D{i}+E{i} |\n" for i, (d, c, m, ht, tva) in enumerate(lignes, 2)
    )
    return "# Notes de frais - novembre 2026\n\n" + entete + corps + "| Total général |  |  | =SUM(D2:D7) | =SUM(E2:E7) | =SUM(F2:F7) |\n"


async def _colonne_e(tmp_path: Path, contenu: str) -> list:
    resultat = await XlsxSkill(tmp_path).execute(SkillParams(title="Essai", content=contenu))
    chemin = Path(resultat.file_path)
    assert verifier_classeur(chemin) == []
    ws = load_workbook(chemin).active
    return [ws[f"E{ligne}"].value for ligne in range(4, 10)]


@pytest.mark.asyncio
async def test_tva_a_deux_taux_devient_formule_ligne_par_ligne(tmp_path: Path) -> None:
    assert await _colonne_e(tmp_path, _markdown(LIGNES)) == [
        "=D4*0.2", "=D5*0.1", "=D6*0.2", "=D7*0.1", "=D8*0.1", "=D9*0.2",
    ]


@pytest.mark.asyncio
async def test_taux_reduit_arrondi_au_centime(tmp_path: Path) -> None:
    lignes = [*LIGNES[:5], ("26/11/2026", "Sophie Blanc", "Livres", "35,90", "1,97")]
    colonne = await _colonne_e(tmp_path, _markdown(lignes))
    assert colonne[5] == "=ROUND(D9*0.055,2)"


@pytest.mark.asyncio
async def test_garde_une_ligne_hors_taux_rien_ne_change(tmp_path: Path) -> None:
    lignes = [*LIGNES[:5], ("26/11/2026", "Sophie Blanc", "Abonnement logiciel", "29,00", "5,00")]
    assert await _colonne_e(tmp_path, _markdown(lignes)) == [12.48, 4.8, 7.18, 4.1, 8.9, 5]


@pytest.mark.asyncio
async def test_garde_sans_en_tete_tva_rien_ne_change(tmp_path: Path) -> None:
    entete = ENTETE.replace("| TVA |", "| Remise |")
    assert await _colonne_e(tmp_path, _markdown(LIGNES, entete)) == [12.48, 4.8, 7.18, 4.1, 8.9, 5.8]
