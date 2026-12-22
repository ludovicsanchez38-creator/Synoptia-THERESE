"""0.91, troisième vague de personas (08/12) : un taux s'affiche en pourcentage.

- Nadia (Synthetic, mandats) : « Taux honoraires » écrit 0.05, affiché
  0,05 au format Général (Mistral écrivait « 5 % », bien lu) ;
- Karim (Mistral et Synthetic, budget de déplacement) : « Part (%) »
  `=B4/$B$8`, affichée 0,2245.
Les tableaux sont reconstruits depuis leurs classeurs
(`/data/campagne-personas-091c/{nadia,karim}/*/fichiers/`), formules
ramenées à la numérotation du modèle (en-tête en ligne 1).
"""

from __future__ import annotations

from pathlib import Path

import pytest
from app.services.skills.base import SkillParams
from app.services.skills.formules_tableur import valeurs_des_formules, verifier_classeur
from app.services.skills.xlsx_generator import XlsxSkill
from openpyxl import load_workbook

MANDATS_NADIA_SYNTHETIC = """| Bien | Propriétaire | Type de mandat | Date de signature | Prix (€) | Taux honoraires | Date de fin de mandat | Honoraires (€) |
|---|---|---|---|---|---|---|---|
| T3 rue Cardinale, Aix-en-Provence | Claire Rossi | Mandat simple | 02/12/2026 | 285000 | 0.05 | =EDATE(D2,3) | =E2*F2 |
| Maison, Puyricard | Martin | Mandat exclusif | 15/11/2026 | 520000 | 0.04 | =EDATE(D3,3) | =E3*F3 |
| Studio, Encagnane | Dubois | Mandat simple | 20/10/2026 | 98000 | 0.06 | =EDATE(D4,3) | =E4*F4 |
"""

BUDGET_KARIM_MISTRAL = """| Poste de dépense | Montant (€) | Part (%) |
|---|---|---|
| Train | 640 | =B2/$B$6 |
| Hôtel | 1280 | =B3/$B$6 |
| Repas | 410 | =B4/$B$6 |
| Location de voiture | 520 | =B5/$B$6 |
| TOTAL | =SUM(B2:B5) | =SUM(C2:C5) |
"""

BUDGET_KARIM_SYNTHETIC = BUDGET_KARIM_MISTRAL.replace(
    "Poste de dépense | Montant (€) | Part (%)", "Poste de frais | Budget (€) | Part du poste (%)"
).replace("| TOTAL |", "| Total |")

BUDGET_KARIM_GLM = """| Dépense | Montant (€) | % du total |
|---------|-------------|-----------|
| Train | 95 | =B2/$B$4*100 |
| Hôtel | 128 | =B3/$B$4*100 |
| Repas | 42 | =B4/$B$4*100 |
| **Total** | **=SUM(B2:B4)** | 100 |
"""

BUDGET_KARIM_PARTS_SEPAREES = """| Frais | Montant (€) |
|---|---|
| Train | 95 |
| Hôtel | 128 |
| Repas | 42 |
| Total | =SUM(B2:B4) |
| % Train | =B2/C5 |
| % Hôtel | =B3/C5 |
| % Repas | =B4/C5 |
"""

FACTURATION_KARIM = """| Client | Prestation | Montant HT (€) | TVA 20 % | Montant TTC (€) |
|---|---|---|---|---|
| Arvalis Conseil | Mission | 11400 | =C2*0.2 | =C2+D2 |
| Brennus Industrie | Mission | 17100 | =C3*0.2 | =C3+D3 |
| Total | | =SUM(C2:C3) | =SUM(D2:D3) | =SUM(E2:E3) |
"""

TEMPS_KARIM = """| Mission | Jours passés | Taux journalier (€/jour) | Montant mission (€) |
|---|---|---|---|
| Arvalis | 12 | 950 | =B2*C2 |
| Brennus | 18 | 950 | =B3*C3 |
"""


async def _classeur(tmp_path: Path, contenu: str):
    resultat = await XlsxSkill(tmp_path).execute(SkillParams(title="Essai", content=contenu))
    chemin = Path(resultat.file_path)
    assert verifier_classeur(chemin) == []
    return load_workbook(chemin).active


@pytest.mark.asyncio
async def test_nadia_taux_honoraires_en_pourcentage(tmp_path: Path):
    ws = await _classeur(tmp_path, MANDATS_NADIA_SYNTHETIC)
    assert ws["F4"].value == 0.05
    assert [ws[f"F{r}"].number_format for r in (4, 5, 6)] == ["0%", "0%", "0%"]
    assert "€" in ws["H4"].number_format


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "contenu", [BUDGET_KARIM_MISTRAL, BUDGET_KARIM_SYNTHETIC], ids=["mistral", "synthetic"]
)
async def test_karim_part_en_pourcentage_total_compris(tmp_path: Path, contenu: str):
    ws = await _classeur(tmp_path, contenu)
    assert ws["C4"].value == "=B4/$B$8"
    assert [ws[f"C{r}"].number_format for r in range(4, 9)] == ["0.0\\ %"] * 5
    assert "€" in ws["B4"].number_format


@pytest.mark.asyncio
async def test_karim_les_parts_lisent_le_total_du_budget_et_non_le_dernier_poste(tmp_path: Path):
    ws = await _classeur(tmp_path, BUDGET_KARIM_GLM)
    assert [ws[f"C{r}"].value for r in (4, 5, 6)] == [f"=B{r}/$B$7" for r in (4, 5, 6)]
    valeurs = valeurs_des_formules(ws.parent)
    assert valeurs[ws.title, 7, 2] == 265
    assert [valeurs[ws.title, r, 3] for r in (4, 5, 6)] == pytest.approx([95 / 265, 128 / 265, 42 / 265])


@pytest.mark.asyncio
async def test_karim_les_lignes_de_parts_lisent_le_total_du_budget(tmp_path: Path):
    ws = await _classeur(tmp_path, BUDGET_KARIM_PARTS_SEPAREES)
    assert [ws[f"B{r}"].value for r in (8, 9, 10)] == [f"=B{r}/B7" for r in (4, 5, 6)]
    assert all("%" in ws[f"B{r}"].number_format for r in (8, 9, 10))
    valeurs = valeurs_des_formules(ws.parent)
    assert valeurs[ws.title, 7, 2] == 265
    assert [valeurs[ws.title, r, 2] for r in (8, 9, 10)] == pytest.approx([95 / 265, 128 / 265, 42 / 265])


@pytest.mark.asyncio
async def test_les_lignes_de_parts_gardent_leur_reference_si_elle_est_renseignee(tmp_path: Path):
    contenu = BUDGET_KARIM_PARTS_SEPAREES.replace("Montant (€) |", "Montant (€) | Plafond (€) |")
    contenu = contenu.replace("|---|---|", "|---|---|---|").replace("| Total | =SUM(B2:B4) |", "| Total | =SUM(B2:B4) | 500 |")
    ws = await _classeur(tmp_path, contenu)
    assert [ws[f"B{r}"].value for r in (8, 9, 10)] == [f"=B{r}/C7" for r in (4, 5, 6)]
    valeurs = valeurs_des_formules(ws.parent)
    assert [valeurs[ws.title, r, 2] for r in (8, 9, 10)] == pytest.approx([95 / 500, 128 / 500, 42 / 500])


@pytest.mark.asyncio
async def test_un_ratio_vers_un_poste_de_reference_est_conserve(tmp_path: Path):
    contenu = BUDGET_KARIM_GLM.replace("% du total", "% du repas")
    ws = await _classeur(tmp_path, contenu)
    assert [ws[f"C{r}"].value for r in (4, 5, 6)] == [f"=B{r}/$B$6" for r in (4, 5, 6)]


@pytest.mark.asyncio
async def test_tva_20_pourcent_en_montants_reste_en_euros(tmp_path: Path):
    ws = await _classeur(tmp_path, FACTURATION_KARIM)
    assert "€" in ws["D4"].number_format
    assert "%" not in ws["D4"].number_format


@pytest.mark.asyncio
async def test_taux_journalier_en_euros_n_est_pas_un_pourcentage(tmp_path: Path):
    ws = await _classeur(tmp_path, TEMPS_KARIM)
    assert "%" not in ws["C4"].number_format


@pytest.mark.asyncio
async def test_libelle_de_taux_a_gauche(tmp_path: Path):
    ws = await _classeur(tmp_path, "| Paramètre | Valeur |\n|---|---|\n| Taux de TVA | 0.055 |\n| Délai (jours) | 30 |\n")
    assert ws["B4"].number_format == "0.0\\ %"
    assert "%" not in ws["B5"].number_format


BUDGET_SANS_PARTS = """| Poste | Montant | Pourcentage du total |
| --- | --- | --- |
| Train | 95 |
| Hôtel | 128 |
| Repas | 42 |
| Total | =SUM(B2:B4) | =B5/SUM(B2:B4) |
"""


@pytest.mark.asyncio
async def test_les_parts_omises_par_le_modele_figurent_sur_la_carte_et_dans_le_budget(tmp_path: Path):
    from app.services.skills.apercu_classeur import apercu_du_classeur

    apercu = apercu_du_classeur(BUDGET_SANS_PARTS, "Essai")
    assert not list(tmp_path.glob("*.xlsx"))
    ws = await _classeur(tmp_path, BUDGET_SANS_PARTS)
    assert [ws[f"C{r}"].value for r in (4, 5, 6)] == [f"=B{r}/$B$7" for r in (4, 5, 6)]
    assert apercu and all(ws[f"C{r}"].value in apercu for r in (4, 5, 6))
    assert all("%" in ws[f"C{r}"].number_format for r in (4, 5, 6, 7))
    valeurs = valeurs_des_formules(ws.parent)
    assert valeurs[ws.title, 7, 2] == 265
    assert [valeurs[ws.title, r, 3] for r in (4, 5, 6)] == pytest.approx([95 / 265, 128 / 265, 42 / 265])


@pytest.mark.asyncio
@pytest.mark.parametrize("contenu", [
    BUDGET_SANS_PARTS.replace("Pourcentage du total", "Part du plafond"),
    BUDGET_SANS_PARTS.replace("=B5/SUM(B2:B4)", "100 %"),
    BUDGET_SANS_PARTS.replace("=B5/SUM(B2:B4)", "=B5/SUM(B2:B3)"),
    BUDGET_SANS_PARTS.replace("| Hôtel | 128 |", "| Hôtel | 128 | 25 % |"),
    BUDGET_SANS_PARTS.replace("| Hôtel | 128 |", "| Hôtel | |"),
])
async def test_ne_pas_completer_des_parts_ambigues_ou_deja_renseignees(tmp_path: Path, contenu: str):
    ws = await _classeur(tmp_path, contenu)
    assert ws["C4"].value is None and ws["C6"].value is None
    if "25 %" in contenu:
        assert ws["C5"].value == 0.25


# Karim, Qwen3.8-27B, vague 15. La somme des parts valait bien 1, affiché « 1 ».
BUDGET_KARIM_QWEN = """| Poste de frais | Montant (€) | Part du total (%) |
| --- | --- | --- |
| Train | 95 | =B2/SUM($B$2:$B$4) |
| Hôtel | 128 | =B3/SUM($B$2:$B$4) |
| Repas | 42 | =B4/SUM($B$2:$B$4) |
| Total | =SUM(B2:B4) | =SUM(C2:C4) |
"""


@pytest.mark.asyncio
@pytest.mark.parametrize("plage", ["$B$2:$B$4", "B2:B4"])
async def test_les_parts_sur_une_somme_restent_des_pourcentages(tmp_path: Path, plage: str):
    ws = await _classeur(tmp_path, BUDGET_KARIM_QWEN.replace("$B$2:$B$4", plage))
    attendue = "$B$4:$B$6" if "$" in plage else "B4:B6"
    assert [ws[f"C{r}"].value for r in range(4, 7)] == [f"=B{r}/SUM({attendue})" for r in range(4, 7)]
    assert ws["C7"].value == "=SUM(C4:C6)"
    valeurs = valeurs_des_formules(ws.parent)
    assert valeurs[ws.title, 7, 2] == 265
    assert [valeurs[ws.title, r, 3] for r in range(4, 8)] == pytest.approx([95 / 265, 128 / 265, 42 / 265, 1])
    assert [ws[f"C{r}"].number_format for r in range(4, 8)] == ["0.00\\ %"] * 4
    assert "€" in ws["B4"].number_format


@pytest.mark.asyncio
@pytest.mark.parametrize("contenu", [
    BUDGET_KARIM_QWEN.replace("Part du total (%)", "Indice"),
    BUDGET_KARIM_QWEN.replace("Part du total (%)", "Part en €"),
    BUDGET_KARIM_QWEN.replace("=B3/SUM($B$2:$B$4)", "=B3/SUM($B$2:$B$4)*100"),
])
async def test_ne_pas_imposer_un_pourcentage_aux_colonnes_ambigues(tmp_path: Path, contenu: str):
    ws = await _classeur(tmp_path, contenu)
    assert all("%" not in ws[f"C{r}"].number_format for r in range(4, 8))
