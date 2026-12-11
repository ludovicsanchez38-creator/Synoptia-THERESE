"""0.91, quatrième vague de personas (08/12) : Bruno, inventaire, Synthetic.

Synthetic livre un modèle d'inventaire sans lignes remplies ; « Fin de
garantie (3 ans) » vaut `=IF($E4="","",EDATE($E4,36))` au format Standard.
Une fois les dates d'achat saisies, la colonne affichait 46096, 46397… Le
Markdown ci-dessous est reconstruit depuis le classeur créé : rejoué, il
redonne les mêmes formules et le même score de recalage que `moteur.log`
({2: 16.0, 0: 0.0}).
"""

from __future__ import annotations

from pathlib import Path

import pytest
from app.services.skills.base import SkillParams
from app.services.skills.formules_tableur import verifier_classeur
from app.services.skills.xlsx_generator import XlsxSkill
from openpyxl import load_workbook

ENTREE_BRUNO = """# Inventaire postes informatiques - Hydro Garnier

| Nom du poste | Utilisateur | Site | Modèle | Date d'achat | Prix HT (€) | Fin de garantie (3 ans) |
|---|---|---|---|---|---|---|
|  |  |  |  |  |  | =IF($E2="","",EDATE($E2,36)) |
|  |  |  |  |  |  | =IF($E3="","",EDATE($E3,36)) |
|  |  |  |  |  |  | =IF($E4="","",EDATE($E4,36)) |
|  |  |  |  |  |  | =IF($E5="","",EDATE($E5,36)) |
|  |  |  |  |  |  | =IF($E6="","",EDATE($E6,36)) |
|  |  |  |  |  |  | =IF($E7="","",EDATE($E7,36)) |
|  |  |  |  |  |  | =IF($E8="","",EDATE($E8,36)) |
|  |  |  |  |  |  | =IF($E9="","",EDATE($E9,36)) |
| Total HT Valence |  |  |  |  | =SUMIF($C$2:$C$9,"Valence",$F$2:$F$9) |  |
| Total HT Romans |  |  |  |  | =SUMIF($C$2:$C$9,"Romans",$F$2:$F$9) |  |
| Total général |  |  |  |  | =SUM($F$2:$F$9) |  |
"""


async def _feuille(tmp_path: Path, contenu: str):
    resultat = await XlsxSkill(tmp_path).execute(SkillParams(title="Essai", content=contenu))
    chemin = Path(resultat.file_path)
    assert verifier_classeur(chemin) == []
    return load_workbook(chemin).active


@pytest.mark.asyncio
async def test_la_fin_de_garantie_est_au_format_date_meme_vide(tmp_path: Path):
    ws = await _feuille(tmp_path, ENTREE_BRUNO)
    assert ws["G3"].value == "Fin de garantie (3 ans)"
    for ligne in range(4, 12):
        assert ws[f"G{ligne}"].value == f'=IF($E{ligne}="","",EDATE($E{ligne},36))'
        assert ws[f"G{ligne}"].number_format == "DD/MM/YYYY"
    assert ws["F14"].value == "=SUM($F$4:$F$11)"


@pytest.mark.asyncio
async def test_une_echeance_date_plus_delai_dans_un_si_est_une_date(tmp_path: Path):
    contenu = (
        "| Fournisseur | Date de facture | Échéance |\n|---|---|---|\n"
        '| A | | =IF(B2="","",B2+30) |\n| B | | =IF(B3="","",B3+30) |\n'
    )
    ws = await _feuille(tmp_path, contenu)
    assert ws["C4"].number_format == "DD/MM/YYYY"
    assert ws["C5"].number_format == "DD/MM/YYYY"


@pytest.mark.asyncio
async def test_un_ecart_de_dates_n_est_pas_une_date(tmp_path: Path):
    contenu = (
        "| Poste | Date d'achat | Date de fin | Date écart |\n|---|---|---|---|\n"
        '| A | | | =IF(B2="","",C2-B2) |\n| B | | | =IF(B3="","",C3-B3) |\n'
    )
    ws = await _feuille(tmp_path, contenu)
    assert ws["D4"].number_format == "General"


@pytest.mark.asyncio
async def test_des_jours_avant_echeance_restent_un_nombre(tmp_path: Path):
    contenu = (
        "| Contrat | Fin de contrat | Jours avant échéance |\n|---|---|---|\n"
        '| A | | =IF(B2="","",B2-TODAY()) |\n| B | | =IF(B3="","",B3-TODAY()) |\n'
    )
    ws = await _feuille(tmp_path, contenu)
    assert ws["C4"].number_format == "General"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("echeance", "formule"),
    [("30 jours", "=B{ligne}+30"), ("1 mois", "=EDATE(B{ligne},1)")],
)
async def test_echeance_de_facturation_respecte_l_unite_annoncee(tmp_path: Path, echeance, formule):
    contenu = (
        f"| Désignation | Date | Montant HT | TVA 20 % | Montant TTC | Échéance ({echeance}) |\n"
        "| --- | --- | --- | --- | --- | --- |\n"
        "| Mission A | 02/12/2026 | 950 | =C2*0.2 | =C2+D2 | =EDATE(B2,1) |\n"
        "| Mission B | 04/12/2026 | 1900 | =C3*0.2 | =C3+D3 | =EDATE(B3,1) |\n"
        "| Total |  | =SUM(C2:C3) | =SUM(D2:D3) | =SUM(E2:E3) |  |\n"
    )
    ws = await _feuille(tmp_path, contenu)
    for ligne in (4, 5):
        assert ws[f"F{ligne}"].value == formule.format(ligne=ligne)
        assert ws[f"F{ligne}"].number_format == "DD/MM/YYYY"
