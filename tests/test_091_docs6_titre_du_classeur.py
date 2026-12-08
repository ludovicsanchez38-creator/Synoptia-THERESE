"""0.91, sixième vague de personas (08/12) : Bruno, inventaire, Mistral et Synthetic.

Le modèle écrit « # Inventaire postes informatiques - Hydrosud » au-dessus
de son tableau ; le classeur portait « Données » en A1 (le nom d'onglet par
défaut, posé comme titre depuis le 30/08, déjà là aux vagues 4 et 5). Le
Markdown est reconstruit depuis le classeur créé par Synthetic : rejoué, il
redonne le même classeur cellule pour cellule (sauf A1) et le score de
recalage de `moteur.log` ({2: 0.0, 0: 0.0}).
"""

from __future__ import annotations

from pathlib import Path

import pytest
from app.services.skills.base import SkillParams
from app.services.skills.formules_tableur import verifier_classeur
from app.services.skills.xlsx_generator import XlsxSkill
from openpyxl import load_workbook

_VIDE = "|  |  |  |  |  |  |  |\n"
ENTREE_BRUNO = (
    "# Inventaire postes informatiques - Hydrosud\n\n"
    "| Nom du poste | Utilisateur | Site | Modèle | Date d'achat | Prix HT (€) "
    "| Fin de garantie (3 ans) |\n"
    "|---|---|---|---|---|---|---|\n"
    + _VIDE * 9
    + '| Total Valence HT |  |  |  |  | =SUMIF($C$2:$C$9,"Valence",$F$2:$F$9) |  |\n'
    '| Total Romans HT |  |  |  |  | =SUMIF($C$2:$C$9,"Romans",$F$2:$F$9) |  |\n'
    "| Total général HT |  |  |  |  | =SUM($F$2:$F$9) |  |\n"
)


async def _classeur(tmp_path: Path, contenu: str, titre: str = "Essai"):
    resultat = await XlsxSkill(tmp_path).execute(SkillParams(title=titre, content=contenu))
    chemin = Path(resultat.file_path)
    assert verifier_classeur(chemin) == []
    return load_workbook(chemin)


@pytest.mark.asyncio
async def test_le_titre_du_modele_reste_en_a1(tmp_path: Path) -> None:
    wb = await _classeur(tmp_path, ENTREE_BRUNO)
    ws = wb.active
    assert ws["A1"].value == "Inventaire postes informatiques - Hydrosud"
    assert ws.title == "Données"
    # Le reste du classeur ne bouge pas.
    assert ws["F13"].value == '=SUMIF($C$4:$C$11,"Valence",$F$4:$F$11)'
    assert ws["F15"].value == "=SUM($F$4:$F$11)"


@pytest.mark.asyncio
async def test_sans_titre_markdown_le_titre_demande(tmp_path: Path) -> None:
    contenu = ENTREE_BRUNO.split("\n", 2)[2]
    wb = await _classeur(tmp_path, contenu, titre="Inventaire Hydrosud")
    assert wb.active["A1"].value == "Inventaire Hydrosud"


@pytest.mark.asyncio
async def test_garde_un_intertitre_de_section_reste_le_titre(tmp_path: Path) -> None:
    contenu = "## Récapitulatif\n\n| Poste | Prix |\n|---|---|\n| PC | 800 |\n"
    wb = await _classeur(tmp_path, contenu, titre="Inventaire")
    assert wb.active["A1"].value == "Récapitulatif"
    assert wb.active.title == "Récapitulatif"


@pytest.mark.asyncio
async def test_garde_titre_et_intertitre_l_intertitre_reste_en_a1(tmp_path: Path) -> None:
    contenu = "# Budget 2027\n\n## Dépenses\n\n| Poste | Prix |\n|---|---|\n| PC | 800 |\n"
    wb = await _classeur(tmp_path, contenu)
    assert wb.active["A1"].value == "Dépenses"
    assert wb.active.title == "Dépenses"


@pytest.mark.asyncio
async def test_garde_les_onglets_suivants_gardent_leur_intertitre(tmp_path: Path) -> None:
    contenu = (
        "# Budget 2027\n\n| Poste | Prix |\n|---|---|\n| PC | 800 |\n\n"
        "## Fournisseurs\n\n| Nom | Ville |\n|---|---|\n| Dupont | Lyon |\n"
    )
    wb = await _classeur(tmp_path, contenu)
    assert wb.worksheets[0]["A1"].value == "Budget 2027"
    assert wb.worksheets[-1]["A1"].value == "Fournisseurs"
