"""Le récapitulatif facturation de Karim doit reprendre les totaux des lignes."""

from pathlib import Path

import pytest
from app.services.skills.apercu_classeur import poser_apercu_du_classeur
from app.services.skills.base import SkillParams
from app.services.skills.code_executor import LivrableFaux
from app.services.skills.formules_tableur import (
    totaux_sans_onglet,
    valeurs_des_formules,
    verifier_classeur,
)
from app.services.skills.xlsx_generator import XlsxSkill
from openpyxl import load_workbook

LIGNES = """## Lignes de facturation
| Date | Mission | Montant HT (€) | TVA 20 % (€) | TTC (€) | Échéance (30 jours) |
|---|---|---|---|---|---|
| 02/12/2026 | Mission A | 950 | =C2*0.2 | =C2+D2 | =A2+30 |
| 04/12/2026 | Mission B | 1900 | =C3*0.2 | =C3+D3 | =A3+30 |
| Total | | =SUM(C2:C3) | =SUM(D2:D3) | =SUM(E2:E3) | |
"""

RECAPITULATIF = """
## Récapitulatif
| Poste | Montant (€) |
|---|---|
| Total HT | =C4 |
| Total TVA (20 %) | =D4 |
| Total TTC | =E4 |
"""

RECAPITULATIF_HORIZONTAL = """
## Récapitulatif
| Total HT (€) | Total TVA (€) | Total TTC (€) |
|---|---|---|
| =C4 | =D4 | =E4 |
"""


def _parametres(contenu: str) -> SkillParams:
    return SkillParams(title="Classeur de facturation", content=contenu)


@pytest.mark.parametrize(
    ("total_propose", "total_attendu"),
    [
        (
            "| | **Total TTC** | **=SUM(B2:B3)** | **=SUM(C2:C3)** | **=SUM(D2:D3)** | **=D4** |",
            ["", "Total TTC", "=SUM(C4:C5)", "=SUM(D4:D5)", "=SUM(E4:E5)"],
        ),
        (
            "| - | - | - | - | =SUM(D2:D3) | - |",
            ["-", "-", "-", "-", "=SUM(E4:E5)", "-"],
        ),
    ],
)
@pytest.mark.asyncio
async def test_le_total_decale_reprend_les_montants_de_sa_colonne(
    tmp_path: Path, total_propose: str, total_attendu: list[str],
) -> None:
    contenu = """| Date de facturation | Mission | Montant HT (€) | TVA 20% (€) | Montant TTC (€) | Échéance (30 jours) |
| --- | --- | --- | --- | --- | --- |
| 02/12/2026 | Mission A | 950 | =B2*0.2 | =B2+C2 | =C2+30 |
| 04/12/2026 | Mission B | 1900 | =B3*0.2 | =B3+C3 | =C3+30 |
""" + total_propose
    parametres = _parametres(contenu)
    arguments = {"format": "xlsx", "title": parametres.title, "content": contenu}
    poser_apercu_du_classeur(
        arguments, demande="Crée un classeur de facturation. Mission A le 2 décembre 2026 pour 950 € HT, "
        "mission B le 4 décembre pour 1 900 € HT.",
    )
    assert arguments["_apercu_classeur"]["feuilles"][0]["lignes"][4] == total_attendu

    resultat = await XlsxSkill(tmp_path).execute(parametres)
    classeur = load_workbook(resultat.file_path)
    try:
        valeurs = valeurs_des_formules(classeur)
        assert valeurs[(classeur.active.title, 6, 5)] == 3420
        if total_attendu[2] == "=SUM(C4:C5)":
            assert valeurs[(classeur.active.title, 6, 3)] == 2850
            assert valeurs[(classeur.active.title, 6, 4)] == 570
    finally:
        classeur.close()


@pytest.mark.asyncio
async def test_le_recapitulatif_facturation_reprend_les_totaux_des_lignes(tmp_path: Path) -> None:
    resultat = await XlsxSkill(tmp_path).execute(_parametres(LIGNES + RECAPITULATIF))
    classeur = load_workbook(resultat.file_path)
    assert classeur.sheetnames == ["Lignes de facturation", "Récapitulatif"]
    valeurs = valeurs_des_formules(classeur)
    assert [valeurs[("Récapitulatif", ligne, 2)] for ligne in range(4, 7)] == [2850, 570, 3420]
    assert [classeur["Récapitulatif"][f"B{ligne}"].value for ligne in range(4, 7)] == [
        "='Lignes de facturation'!C6",
        "='Lignes de facturation'!D6",
        "='Lignes de facturation'!E6",
    ]
    assert verifier_classeur(resultat.file_path) == []


@pytest.mark.parametrize("taux_demande", [20, 10])
@pytest.mark.asyncio
async def test_facturation_recale_un_bloc_de_formules_decalees(tmp_path: Path, taux_demande: int) -> None:
    contenu = """| Description mission | HT (€) | TVA (20 %) | TTC (€) | Date de facturation | Échéance (30 jours) |
| --- | --- | --- | --- | --- | --- |
| Mission A (2 décembre 2026) | =D2 | =E2*0.2 | =D2+E2 | 02/12/2026 | =EDATE(G2, 1) |
| Mission B (4 décembre 2026) | =D3 | =E3*0.2 | =D3+E3 | 04/12/2026 | =EDATE(G3, 1) |
| **Total TTC** | =SUM(D2:D3) | =SUM(E2:E3) | =SUM(F2:F3) | | |
"""
    demande = (
        "Crée un classeur Excel de facturation. Mission A le 2 décembre 2026 pour 950 € HT, "
        f"mission B le 4 décembre pour 1 900 € HT. TVA {taux_demande} %, TTC et échéance à 30 jours avec formules, "
        "plus un total TTC."
    )
    arguments = {"format": "xlsx", "title": "Facturation", "content": contenu, "_echeance_30_jours": True}
    poser_apercu_du_classeur(arguments, demande=demande)
    params = SkillParams(title="Facturation", content=contenu, metadata=arguments)
    skill = XlsxSkill(tmp_path)
    if taux_demande != 20:
        with pytest.raises(LivrableFaux, match="référence circulaire"):
            await skill.execute(params)
        assert not list(tmp_path.glob("*.xlsx"))
        return

    apercu = arguments["_apercu_classeur"]["feuilles"][0]["lignes"]
    assert apercu[2][1:] == ["950,00 €", "=B4*0.2", "=B4+C4", "02/12/2026", "=E4+30"]
    assert "Total TTC | =SUM(B4:B5) | =SUM(C4:C5) | =SUM(D4:D5)" in arguments["_apercu_ecran"]
    resultat = await skill.execute(params)
    classeur = load_workbook(resultat.file_path)
    try:
        valeurs = valeurs_des_formules(classeur)
        feuille = classeur.active
        assert [valeurs[(feuille.title, 6, c)] for c in (2, 3, 4)] == [2850, 570, 3420]
        assert [feuille[f"F{ligne}"].value for ligne in (4, 5)] == ["=E4+30", "=E5+30"]
        assert [feuille[f"{colonne}6"].value for colonne in "EF"] == [None, None]
    finally:
        classeur.close()


@pytest.mark.asyncio
async def test_le_ttc_circulaire_reprend_le_ht_et_la_tva_de_la_ligne(tmp_path: Path) -> None:
    contenu = """| Description | Date mission | Montant HT | TVA 20% | Montant TTC | Échéance (30 jours) |
| :--- | :--- | :--- | :--- | :--- | :--- |
| Mission A | 02/12/2026 | 950.00 | =C2*0.2 | =C2+E2 | =C2+30 |
| Mission B | 04/12/2026 | 1 900.00 | =C3*0.2 | =C3+E3 | =C3+30 |
| **Total TTC** | | | | =SUM(E2:E3) | |
"""
    resultat = await XlsxSkill(tmp_path).execute(_parametres(contenu))
    classeur = load_workbook(resultat.file_path)
    try:
        feuille = classeur.active
        assert [feuille[f"E{ligne}"].value for ligne in (4, 5, 6)] == ["=C4+D4", "=C5+D5", "=SUM(E4:E5)"]
        valeurs = valeurs_des_formules(classeur)
        assert [valeurs[(feuille.title, ligne, 5)] for ligne in (4, 5, 6)] == [1140, 2280, 3420]
    finally:
        classeur.close()


@pytest.mark.asyncio
async def test_un_taux_de_tva_ne_repare_pas_le_ttc_circulaire(tmp_path: Path) -> None:
    contenu = """| Mission | HT | TVA (%) | TTC |
|---|---|---|---|
| Mission A | 950 | 20 | =B2+D2 |
| Mission B | 1900 | 20 | =B3+D3 |
"""
    with pytest.raises(LivrableFaux, match="référence circulaire"):
        await XlsxSkill(tmp_path).execute(_parametres(contenu))
    assert not list(tmp_path.glob("*.xlsx"))


@pytest.mark.asyncio
async def test_un_montant_ht_ne_peut_pas_recopier_la_date_de_la_mission(tmp_path: Path) -> None:
    contenu = """| Mission | Date | Montant HT | TVA (20 %) | TTC | Échéance (30 jours) |
|---|---|---|---|---|---|
| Mission A | 02/12/2026 | =B2 | =C2*0.20 | =C2*1.20 | =B2+30 |
| Mission B | 04/12/2026 | =$B$3 | =C3*0.20 | =C3*1.20 | =B3+30 |
| Total | | =SUM(C2:C3) | =SUM(D2:D3) | =SUM(E2:E3) | |
"""
    with pytest.raises(LivrableFaux) as refus:
        await XlsxSkill(tmp_path).execute(_parametres(contenu))

    message = str(refus.value)
    assert "C4" in message and "C5" in message
    assert "recopie une date au lieu d’un montant HT" in message


@pytest.mark.asyncio
async def test_un_montant_ht_ne_peut_pas_convertir_une_date_en_nombre(tmp_path: Path) -> None:
    contenu = """| Description | Date de facture | Date d'échéance | Montant HT (€) | TVA 20 % (€) | Montant TTC (€) |
|---|---|---|---|---|---|
| Mission A | 02/12/2026 | 02/01/2027 | =B2*1 | =C2*0.20 | =B2*1.20 |
| Mission B | 04/12/2026 | 04/01/2027 | =1*$B$3 | =C3*0.20 | =B3*1.20 |
| **Total TTC** | | | =SUM(B2:B3) | =SUM(D2:D3) | =SUM(E2:E3) |
"""
    with pytest.raises(LivrableFaux, match="convertit une date en nombre au lieu d’un montant HT") as refus:
        await XlsxSkill(tmp_path).execute(_parametres(contenu))

    assert "D4" in str(refus.value) and "D5" in str(refus.value)
    assert not list(tmp_path.glob("*.xlsx"))


@pytest.mark.asyncio
async def test_un_montant_ht_garde_un_produit_qui_lit_un_nombre(tmp_path: Path) -> None:
    contenu = """| Mission | Prix unitaire (€) | Montant HT (€) |
|---|---|---|
| Mission A | 950 | =B2*1 |
"""
    resultat = await XlsxSkill(tmp_path).execute(_parametres(contenu))
    classeur = load_workbook(resultat.file_path)
    try:
        assert valeurs_des_formules(classeur)[(classeur.active.title, 4, 3)] == 950
    finally:
        classeur.close()


@pytest.mark.asyncio
async def test_un_montant_ht_ne_peut_pas_recopier_le_libelle_de_la_mission(tmp_path: Path) -> None:
    contenu = """Facture ID | Mission | Date de facture | Montant HT | TVA (20%) | Montant TTC | Échéance (30 jours)
--- | --- | --- | --- | --- | --- | ---
FA-001 | Mission A | 2/12/2026 | =B2 | =C2*0.2 | =C2+D2 | =DATE(ANNEE(E2);MOIS(E2)+30;JOUR(E2))
FA-002 | Mission B | 4/12/2026 | =B3 | =C3*0.2 | =C3+D3 | =DATE(ANNEE(E3);MOIS(E3)+30;JOUR(E3))
TOTAL | | | =SUM(C2:C3) | =SUM(D2:D3) | =SUM(F2:F3) |
"""
    with pytest.raises(LivrableFaux, match="recopie un libellé au lieu d’un montant HT"):
        await XlsxSkill(tmp_path).execute(_parametres(contenu))
    assert not list(tmp_path.glob("*.xlsx"))


@pytest.mark.asyncio
async def test_le_recapitulatif_horizontal_reprend_les_totaux_des_lignes(tmp_path: Path) -> None:
    resultat = await XlsxSkill(tmp_path).execute(_parametres(LIGNES + RECAPITULATIF_HORIZONTAL))
    classeur = load_workbook(resultat.file_path)
    feuille = classeur["Récapitulatif"]
    assert [feuille.cell(row=4, column=c).value for c in (1, 2, 3)] == [
        "='Lignes de facturation'!C6",
        "='Lignes de facturation'!D6",
        "='Lignes de facturation'!E6",
    ]
    valeurs = valeurs_des_formules(classeur)
    assert [valeurs[("Récapitulatif", 4, c)] for c in (1, 2, 3)] == [2850, 570, 3420]
    assert verifier_classeur(resultat.file_path) == []


@pytest.mark.asyncio
async def test_le_recapitulatif_horizontal_garde_une_reference_locale_a_zero(tmp_path: Path) -> None:
    resultat = await XlsxSkill(tmp_path).execute(_parametres(LIGNES + RECAPITULATIF_HORIZONTAL))
    classeur = load_workbook(resultat.file_path)
    recapitulatif = classeur["Récapitulatif"]
    recapitulatif["C4"] = "=E6"
    recapitulatif["E6"] = 0
    assert totaux_sans_onglet(classeur) == []
    assert valeurs_des_formules(classeur)[("Récapitulatif", 4, 3)] == 0


@pytest.mark.asyncio
async def test_le_recapitulatif_ne_choisit_pas_entre_deux_onglets_de_totaux(tmp_path: Path) -> None:
    autre = LIGNES.replace("Lignes de facturation", "Autres factures").replace("950", "600")
    with pytest.raises(LivrableFaux) as refus:
        await XlsxSkill(tmp_path).execute(_parametres(LIGNES + "\n" + autre + RECAPITULATIF))
    assert "« Autres factures » ou « Lignes de facturation »" in str(refus.value)


@pytest.mark.asyncio
async def test_le_recapitulatif_garde_les_references_locales_utiles(tmp_path: Path) -> None:
    recapitulatif = """
## Récapitulatif
| Poste | Montant (€) | Prévu (€) | TVA prévue (€) | Comparaison (€) |
|---|---|---|---|---|
| Total HT | =C4 | | | |
| Total TVA (20 %) | =D4 | | | |
| Total TTC | =E4 | 0 | | 2000 |
"""
    resultat = await XlsxSkill(tmp_path).execute(_parametres(LIGNES + recapitulatif))
    classeur = load_workbook(resultat.file_path)
    feuille = classeur["Récapitulatif"]
    assert feuille["B4"].value == "=C6"
    assert feuille["B6"].value == "=E6"
    assert valeurs_des_formules(classeur)[("Récapitulatif", 6, 2)] == 2000
