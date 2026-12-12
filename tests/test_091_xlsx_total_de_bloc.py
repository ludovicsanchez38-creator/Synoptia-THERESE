"""0.91, quatrième vague de personas (08/12) : Camille, notes de frais, Synthetic.

Après « Ajoute une colonne « Justificatif fourni » (oui/non) au tableau. », le
classeur régénéré est sorti « créé » avec « TOTAL » `=SUM(B13:B16)` sous un
bloc « Total par collaborateur » posé en 14-17 : l'en-tête au lieu de Karim,
229,50 au lieu de 327,50. Le modèle a compté une seule ligne entre ses deux
tableaux (`=SUM(B11:B14)`), la feuille en pose deux (ligne vide, intertitre
de la section `##`). Le filet des totaux par groupe ne le voyait pas : il ne
comparait qu'un `=SUM` dont la plage couvre exactement le bloc.

Le Markdown ci-dessous est reconstruit depuis le classeur créé (l'argument
`content` n'est conservé nulle part) : rejoué sur la base 09e28e21, il redonne
les mêmes formules et le même score de recalage que `moteur.log`
({2: 74.0, 0: 36.33…}) ; avec `=SUM(B12:B15)` le score serait 75.0.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from app.services.skills.base import SkillParams
from app.services.skills.code_executor import LivrableFaux
from app.services.skills.formules_tableur import (
    _Evaluateur,
    _nombre,
    incoherences_des_totaux,
    verifier_classeur,
)
from app.services.skills.xlsx_generator import XlsxSkill
from openpyxl import Workbook, load_workbook

ENTREE_CAMILLE = """# Notes de frais - novembre 2026

| Date | Collaborateur | Motif | Montant HT | TVA | TTC | Justificatif fourni |
|---|---|---|---|---|---|---|
| 03/11/2026 | Camille Roux | Déplacement client Manosque - Marseille (train) | 42.00 | =D2*0.2 | =D2+E2 | oui |
| 05/11/2026 | Julien Mercier | Déjeuner client | 65.00 | =D3*0.2 | =D3+E3 | oui |
| 10/11/2026 | Sophie Blanc | Fournitures de bureau | 28.50 | =D4*0.2 | =D4+E4 | non |
| 14/11/2026 | Camille Roux | Carburant véhicule de service | 55.00 | =D5*0.2 | =D5+E5 | non |
| 18/11/2026 | Karim Haddad | Hébergement hôtel (1 nuit) | 98.00 | =D6*0.2 | =D6+E6 | oui |
| 24/11/2026 | Sophie Blanc | Abonnement logiciel | 39.00 | =D7*0.2 | =D7+E7 | oui |
| TOTAL GÉNÉRAL | | | =SUM(D2:D7) | =SUM(E2:E7) | =SUM(F2:F7) | |

## Total par collaborateur

| Collaborateur | Total HT | Total TVA | Total TTC | Justificatifs manquants |
|---|---|---|---|---|
| Camille Roux | =SUMIF($B$2:$B$7,"Camille Roux",$D$2:$D$7) | =SUMIF($B$2:$B$7,"Camille Roux",$E$2:$E$7) | =SUMIF($B$2:$B$7,"Camille Roux",$F$2:$F$7) | =COUNTIFS($B$2:$B$7,"Camille Roux",$G$2:$G$7,"non") |
| Julien Mercier | =SUMIF($B$2:$B$7,"Julien Mercier",$D$2:$D$7) | =SUMIF($B$2:$B$7,"Julien Mercier",$E$2:$E$7) | =SUMIF($B$2:$B$7,"Julien Mercier",$F$2:$F$7) | =COUNTIFS($B$2:$B$7,"Julien Mercier",$G$2:$G$7,"non") |
| Sophie Blanc | =SUMIF($B$2:$B$7,"Sophie Blanc",$D$2:$D$7) | =SUMIF($B$2:$B$7,"Sophie Blanc",$E$2:$E$7) | =SUMIF($B$2:$B$7,"Sophie Blanc",$F$2:$F$7) | =COUNTIFS($B$2:$B$7,"Sophie Blanc",$G$2:$G$7,"non") |
| Karim Haddad | =SUMIF($B$2:$B$7,"Karim Haddad",$D$2:$D$7) | =SUMIF($B$2:$B$7,"Karim Haddad",$E$2:$E$7) | =SUMIF($B$2:$B$7,"Karim Haddad",$F$2:$F$7) | =COUNTIFS($B$2:$B$7,"Karim Haddad",$G$2:$G$7,"non") |
| TOTAL | =SUM(B11:B14) | =SUM(C11:C14) | =SUM(D11:D14) | =SUM(E11:E14) |
"""


async def _classeur(tmp_path: Path, contenu: str) -> Path:
    resultat = await XlsxSkill(tmp_path).execute(SkillParams(title="Essai", content=contenu))
    return Path(resultat.file_path)


def _valeur(classeur, adresse: str) -> float:
    ws = classeur.active
    cellule = ws[adresse]
    return _nombre(_Evaluateur(classeur).cellule(ws, cellule.row, cellule.column))


@pytest.mark.asyncio
async def test_le_total_par_collaborateur_couvre_les_quatre_lignes(tmp_path: Path):
    chemin = await _classeur(tmp_path, ENTREE_CAMILLE)
    assert verifier_classeur(chemin) == []
    classeur = load_workbook(chemin)
    ws = classeur.active
    assert ws["A17"].value == "Karim Haddad"
    assert ws["A18"].value == "TOTAL"
    assert [ws[f"{c}18"].value for c in "BCDE"] == [
        "=SUM(B14:B17)", "=SUM(C14:C17)", "=SUM(D14:D17)", "=SUM(E14:E17)"
    ]
    assert _valeur(classeur, "B18") == pytest.approx(327.5)
    assert _valeur(classeur, "B18") == pytest.approx(_valeur(classeur, "D10"))


def _classeur_de_camille_tel_que_livre(chemin: Path) -> Path:
    """Le classeur livré à Camille, reproduit cellule par cellule (feuille Données)."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Données"
    ws.append(["Données"])
    ws.append([])
    ws.append(["Date", "Collaborateur", "Motif", "Montant HT", "TVA", "TTC", "Justificatif fourni"])
    depenses = [
        ("Camille Roux", 42, "oui"), ("Julien Mercier", 65, "oui"), ("Sophie Blanc", 28.5, "non"),
        ("Camille Roux", 55, "non"), ("Karim Haddad", 98, "oui"), ("Sophie Blanc", 39, "oui"),
    ]
    for ligne, (nom, ht, justif) in enumerate(depenses, start=4):
        ws.append(["03/11/2026", nom, "Motif", ht, f"=D{ligne}*0.2", f"=D{ligne}+E{ligne}", justif])
    ws.append(["TOTAL GÉNÉRAL", None, None, "=SUM(D4:D9)", "=SUM(E4:E9)", "=SUM(F4:F9)"])
    ws.append([])
    ws.append(["Total par collaborateur"])
    ws.append(["Collaborateur", "Total HT", "Total TVA", "Total TTC", "Justificatifs manquants"])
    for nom in ("Camille Roux", "Julien Mercier", "Sophie Blanc", "Karim Haddad"):
        ws.append([
            nom,
            f'=SUMIF($B$4:$B$9,"{nom}",$D$4:$D$9)',
            f'=SUMIF($B$4:$B$9,"{nom}",$E$4:$E$9)',
            f'=SUMIF($B$4:$B$9,"{nom}",$F$4:$F$9)',
            f'=COUNTIFS($B$4:$B$9,"{nom}",$G$4:$G$9,"non")',
        ])
    ws.append(["TOTAL", "=SUM(B13:B16)", "=SUM(C13:C16)", "=SUM(D13:D16)", "=SUM(E13:E16)"])
    wb.save(chemin)
    return chemin


def test_le_classeur_livre_a_camille_est_refuse_avec_une_phrase(tmp_path: Path):
    chemin = _classeur_de_camille_tel_que_livre(tmp_path / "camille.xlsx")
    erreurs = verifier_classeur(chemin)
    assert len(erreurs) == 1
    phrase = erreurs[0]
    assert phrase.startswith("Données!B18 =SUM(B13:B16)")
    assert "il prend la ligne d'en-tête 13" in phrase
    assert "oublie la ligne 17 (« Karim Haddad »)" in phrase
    assert "229,50 au lieu de 327,50" in phrase


def test_un_bloc_qui_ne_retombe_pas_sur_le_total_general_est_refuse(tmp_path: Path):
    """Plage exacte, mais un critère mal écrit : le total du bloc (en B) ne
    retombe plus sur le total général HT (en D)."""
    chemin = _classeur_de_camille_tel_que_livre(tmp_path / "camille.xlsx")
    wb = load_workbook(chemin)
    ws = wb.active
    for c in "BCDE":
        ws[f"{c}18"] = f"=SUM({c}14:{c}17)"
    ws["B17"] = '=SUMIF($B$4:$B$9,"Karim Hadad",$D$4:$D$9)'
    wb.save(chemin)
    erreurs = incoherences_des_totaux(load_workbook(chemin))
    assert any("327,50" in e and "229,50" in e for e in erreurs), erreurs


def test_le_classeur_juste_passe(tmp_path: Path):
    chemin = _classeur_de_camille_tel_que_livre(tmp_path / "camille.xlsx")
    wb = load_workbook(chemin)
    ws = wb.active
    for c in "BCDE":
        ws[f"{c}18"] = f"=SUM({c}14:{c}17)"
    wb.save(chemin)
    assert verifier_classeur(chemin) == []


def test_des_sous_totaux_dans_les_donnees_passent(tmp_path: Path):
    wb = Workbook()
    ws = wb.active
    ws.append(["Poste", "Montant"])
    ws.append(["A", 10])
    ws.append(["B", 20])
    ws.append(["Sous-total 1", "=SUM(B2:B3)"])
    ws.append(["C", 30])
    ws.append(["D", 40])
    ws.append(["Sous-total 2", "=SUM(B5:B6)"])
    ws.append(["Total", "=B4+B7"])
    chemin = tmp_path / "sous-totaux.xlsx"
    wb.save(chemin)
    assert verifier_classeur(chemin) == []


def test_un_total_qui_prend_l_en_tete_et_tout_le_bloc_passe(tmp_path: Path):
    """`=SUM(B1:B4)` sous un en-tête texte et trois montants : juste, pas refusé."""
    wb = Workbook()
    ws = wb.active
    ws.append(["Poste", "Montant"])
    for nom, montant in (("A", 10), ("B", 20), ("C", 30)):
        ws.append([nom, montant])
    ws.append(["Total", "=SUM(B1:B4)"])
    chemin = tmp_path / "large.xlsx"
    wb.save(chemin)
    assert verifier_classeur(chemin) == []


@pytest.mark.asyncio
async def test_une_seule_colonne_decalee_n_est_pas_corrigee_mais_refusee(tmp_path: Path):
    contenu = (
        "| Poste | Montant | Quantité |\n|---|---|---|\n"
        "| A | 10 | 1 |\n| B | 20 | 2 |\n| C | 30 | 3 |\n"
        "| Total | =SUM(B1:B3) | =SUM(C2:C4) |\n"
    )
    with pytest.raises(LivrableFaux) as refus:
        await _classeur(tmp_path, contenu)
    message = str(refus.value)
    assert "Données!B7 =SUM(B3:B5)" in message
    assert "oublie la ligne 6 (« C »)" in message
    assert "30,00 au lieu de 60,00" in message


@pytest.mark.asyncio
async def test_une_ligne_au_dessus_chiffree_n_est_pas_prise_pour_un_en_tete(tmp_path: Path):
    """Décalage vers le haut sur une ligne qui porte un nombre : pas de correction."""
    contenu = (
        "| Poste | Montant | TVA |\n|---|---|---|\n"
        "| Report | 5 | 1 |\n"
        "| | | |\n"
        "| A | 10 | 2 |\n| B | 20 | 4 |\n"
        "| Total | =SUM(B4:B5) | =SUM(C4:C5) |\n"
    )
    chemin = await _classeur(tmp_path, contenu)
    ws = load_workbook(chemin).active
    assert ws["B8"].value == "=SUM(B6:B7)"


# Karim, GLM 4.7 Flash. Chacun des deux arguments répète tout le tableau,
# jusqu’au total qui lit toujours les postes du premier exemplaire.
SUIVI_KARIM = """| Description | Heures | Formule total |
| --- | --- | --- |
| Cadrage | 5 | =SUM(B2:B3) |
| Audit | 12 | |
| Total général | =SUM(B2:B3) | |"""
FRAIS_KARIM = """| Description | Montant | Formule % du total |
| --- | --- | --- |
| Train | 95 | =B2/SUM($B$2:$B$4)*100 |
| Hôtel | 128 | =B3/SUM($B$2:$B$4)*100 |
| Repas | 42 | =B4/SUM($B$2:$B$4)*100 |
| Total général | =SUM(B2:B4) | |"""


@pytest.mark.asyncio
@pytest.mark.parametrize(("bloc", "copie", "total", "attendu"), [
    (SUIVI_KARIM, SUIVI_KARIM, "B6", 17),
    # La seconde copie du suivi de Karim omet la cellule vide après la somme.
    (SUIVI_KARIM, SUIVI_KARIM.removesuffix(" |"), "B6", 17),
    (FRAIS_KARIM, FRAIS_KARIM, "B7", 265),
])
async def test_un_tableau_en_double_ne_parait_qu_une_fois_sur_carte_et_disque(
    tmp_path: Path, bloc: str, copie: str, total: str, attendu: int,
):
    from app.services.skills.apercu_classeur import apercu_du_classeur

    contenu = f"{bloc}\n\n{copie}"
    apercu = apercu_du_classeur(contenu, "Essai")
    assert not list(tmp_path.glob("*.xlsx"))
    classeur = load_workbook(await _classeur(tmp_path, contenu))
    assert [c.value for c in classeur.active["A"]].count("Total général") == 1
    assert apercu and apercu.count("Total général") == 1
    assert _valeur(classeur, total) == attendu


@pytest.mark.parametrize("contenu", [
    SUIVI_KARIM + "\n\n" + SUIVI_KARIM + " 18 |",
    SUIVI_KARIM + "\n\n" + SUIVI_KARIM.replace("12", "13"),
    SUIVI_KARIM + "\n\n" + SUIVI_KARIM.replace("B2:B3", "B7:B8"),
    f"## Avril\n{SUIVI_KARIM}\n\n## Mai\n{SUIVI_KARIM}",
    f"{SUIVI_KARIM}\n\n{SUIVI_KARIM}".replace("=SUM(B2:B3)", "17"),
    f"{SUIVI_KARIM}\n\n{SUIVI_KARIM}\n\n{FRAIS_KARIM}",
])
def test_garder_les_tableaux_distincts_ou_sans_total_calcule(tmp_path: Path, contenu: str):
    tableaux = XlsxSkill(tmp_path)._parse_markdown_tables(contenu)
    assert len(tableaux) == contenu.count("Total général")


SUIVI_TOTAL_REPETE = """| Tâche | Durée (heures) | Total (heures) |
| :--- | :---: | :---: |
| Cadrage | 5 | =SUM(B2:B3) |
| Audit | 12 | =SUM(B2:B3) |
| Total | =SUM(B2:B3) | =SUM(B2:B3) |"""


@pytest.mark.asyncio
async def test_un_seul_total_des_heures_sur_la_carte_et_dans_le_suivi(tmp_path: Path):
    from app.services.skills.apercu_classeur import apercu_du_classeur

    apercu = apercu_du_classeur(SUIVI_TOTAL_REPETE, "Suivi")
    assert not list(tmp_path.iterdir())
    chemin = await _classeur(tmp_path, SUIVI_TOTAL_REPETE)
    classeur = load_workbook(chemin)
    assert verifier_classeur(chemin) == []
    assert apercu and apercu.count("=SUM(B4:B5)") == 1
    assert classeur.active.max_column == 2
    assert [classeur.active[f"B{r}"].value for r in (4, 5, 6)] == [5, 12, "=SUM(B4:B5)"]
    assert _valeur(classeur, "B6") == 17


@pytest.mark.parametrize("contenu", [
    SUIVI_TOTAL_REPETE.replace("Total (heures)", "Objectif (heures)"),
    SUIVI_TOTAL_REPETE.replace("=SUM(B2:B3)", "=SUM(B2:B2)", 1),
    SUIVI_TOTAL_REPETE.replace("=SUM(B2:B3)", "8", 1),
    SUIVI_TOTAL_REPETE.replace("Durée (heures)", "Durée (minutes)"),
    SUIVI_TOTAL_REPETE + "\n\n## Rappel\n| Cible | Durée |\n|---|---|\n| Premier | ='Données'!C4 |",
])
def test_garder_une_colonne_de_suivi_distincte_ou_lue_ailleurs(tmp_path: Path, contenu: str):
    classeur = XlsxSkill(tmp_path).construire_classeur(SkillParams(title="Essai", content=contenu))
    assert classeur.active["C3"].value
    assert classeur.active["C4"].value
