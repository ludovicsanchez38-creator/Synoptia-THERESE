"""0.91, troisième vague de personas (08/12) : Camille, notes de frais, Synthetic.

Synthetic sépare ses six lignes de dépenses de son bloc de totaux par une
ligne de tableau vide (`| | | | | | |`) et la compte dans ses formules. Le
repli la sautait : tout ce qui suit remontait d'une ligne, et le recalage
de +2 faisait lire à chaque SUMIF le critère de la ligne voisine (Camille
144,00 € de dépenses de Léa, Karim 0 €) ou faisait inclure un total en
lui-même (deux refus « référence circulaire »).

Les trois Markdown ci-dessous sont reconstruits depuis le classeur créé et
les deux messages de refus (`/data/campagne-personas-091c/camille/`) : rejoués
sur l'ancien repli, ils redonnent exactement les mêmes formules, les mêmes
refus et le même score de recalage que `moteur.log` ({2: 63.0, 0: 31.99…}).
"""

from __future__ import annotations

from pathlib import Path

import pytest
from app.services.skills.base import SkillParams
from app.services.skills.formules_tableur import incoherences_des_totaux, verifier_classeur
from app.services.skills.xlsx_generator import XlsxSkill
from openpyxl import Workbook, load_workbook

REDEMANDE = """| Date | Collaborateur | Motif | Montant HT | TVA | TTC |
|---|---|---|---|---|---|
| 03/11/2026 | Camille Roux | Déjeuner client | 68.00 | =ROUND(D2*0.1,2) | =D2+E2 |
| 05/11/2026 | Léa Fontaine | Abonnement logiciel de facturation | 29.00 | =ROUND(D3*0.2,2) | =D3+E3 |
| 07/11/2026 | Karim Benali | Billet de train Paris-Lyon | 89.00 | =ROUND(D4*0.1,2) | =D4+E4 |
| 12/11/2026 | Camille Roux | Fournitures de bureau | 42.50 | =ROUND(D5*0.2,2) | =D5+E5 |
| 18/11/2026 | Léa Fontaine | Hôtel 1 nuit - déplacement Nantes | 115.00 | =ROUND(D6*0.1,2) | =D6+E6 |
| 24/11/2026 | Karim Benali | Carburant véhicule de service | 54.30 | =ROUND(D7*0.2,2) | =D7+E7 |
| | | | | | |
| Total par collaborateur | | | | | |
| | Camille Roux | | =SUMIF($B$2:$B$7,B10,$D$2:$D$7) | =SUMIF($B$2:$B$7,B10,$E$2:$E$7) | =SUMIF($B$2:$B$7,B10,$F$2:$F$7) |
| | Léa Fontaine | | =SUMIF($B$2:$B$7,B11,$D$2:$D$7) | =SUMIF($B$2:$B$7,B11,$E$2:$E$7) | =SUMIF($B$2:$B$7,B11,$F$2:$F$7) |
| | Karim Benali | | =SUMIF($B$2:$B$7,B12,$D$2:$D$7) | =SUMIF($B$2:$B$7,B12,$E$2:$E$7) | =SUMIF($B$2:$B$7,B12,$F$2:$F$7) |
| Total général | | | =SUM(D2:D7) | =SUM(E2:E7) | =SUM(F2:F7) |
"""

REFUS_1 = """| Date | Collaborateur | Motif | Montant HT | TVA | TTC |
|---|---|---|---|---|---|
| 03/11/2026 | Camille Roux | Déjeuner client - dossier Martin | 68.50 | =ROUND(D2*0.1,2) | =D2+E2 |
| 07/11/2026 | Camille Roux | Train Paris-Lyon (aller-retour) | 142.00 | =ROUND(D3*0.1,2) | =D3+E3 |
| 12/11/2026 | Léa Martin | Fournitures de bureau | 36.90 | =ROUND(D4*0.2,2) | =D4+E4 |
| 18/11/2026 | Léa Martin | Hôtel Lyon 1 nuit | 95.00 | =ROUND(D5*0.1,2) | =D5+E5 |
| 21/11/2026 | Karim Benali | Carburant véhicule de service | 61.20 | =ROUND(D6*0.2,2) | =D6+E6 |
| 26/11/2026 | Karim Benali | Abonnement logiciel | 24.00 | =ROUND(D7*0.2,2) | =D7+E7 |
| | | | | | |
| Total par collaborateur | | | | | |
| | Collaborateur | | Total HT | Total TVA | Total TTC |
| | Camille Roux | | =SUMIF($B$2:$B$7,B11,$D$2:$D$7) | =SUMIF($B$2:$B$7,B11,$E$2:$E$7) | =SUMIF($B$2:$B$7,B11,$F$2:$F$7) |
| | Léa Martin | | =SUMIF($B$2:$B$7,B12,$D$2:$D$7) | =SUMIF($B$2:$B$7,B12,$E$2:$E$7) | =SUMIF($B$2:$B$7,B12,$F$2:$F$7) |
| | Karim Benali | | =SUMIF($B$2:$B$7,B13,$D$2:$D$7) | =SUMIF($B$2:$B$7,B13,$E$2:$E$7) | =SUMIF($B$2:$B$7,B13,$F$2:$F$7) |
| Total général | | | =SUM(D11:D13) | =SUM(E11:E13) | =SUM(F11:F13) |
"""

REFUS_2 = """| Date | Collaborateur | Motif | Montant HT | TVA | TTC |
|---|---|---|---|---|---|
| 03/11/2026 | Camille Roux | Repas client | 68.50 | =ROUND(D2*0.1,2) | =D2+E2 |
| 06/11/2026 | Léa Martin | Train Paris-Lyon | 112.00 | =ROUND(D3*0.1,2) | =D3+E3 |
| 10/11/2026 | Karim Benali | Fournitures | 45.90 | =ROUND(D4*0.2,2) | =D4+E4 |
| 14/11/2026 | Camille Roux | Hôtel 1 nuit | 95.00 | =ROUND(D5*0.1,2) | =D5+E5 |
| 19/11/2026 | Léa Martin | Logiciel | 29.00 | =ROUND(D6*0.2,2) | =D6+E6 |
| 25/11/2026 | Karim Benali | Carburant | 61.20 | =ROUND(D7*0.2,2) | =D7+E7 |
| | | | | | |
| Collaborateur | Total HT | Total TVA | Total TTC |
|---|---|---|---|
| Camille Roux | =SUMIF($B$2:$B$7,A10,$D$2:$D$7) | =SUMIF($B$2:$B$7,A10,$E$2:$E$7) | =B10+C10 |
| Léa Martin | =SUMIF($B$2:$B$7,A11,$D$2:$D$7) | =SUMIF($B$2:$B$7,A11,$E$2:$E$7) | =B11+C11 |
| Karim Benali | =SUMIF($B$2:$B$7,A12,$D$2:$D$7) | =SUMIF($B$2:$B$7,A12,$E$2:$E$7) | =B12+C12 |
| Total général | =SUM(B10:B12) | =SUM(C10:C12) | =SUM(D10:D12) |
"""

# Essai réel du 08/12 à 00:28 (Synthetic, demande de Camille mot pour mot),
# argument `content` de generate_document tel quel : la synthèse est sous un
# `## Total par collaborateur`, ses formules numérotent un seul onglet.
ESSAI_SYNTHETIC_SECTION = """# Suivi des notes de frais — Novembre 2026

## Détail des notes

| Date | Collaborateur | Motif | Montant HT | TVA | TTC |
|---|---|---|---|---|---|
| 03/11/2026 | Camille Durand | Train Paris-Lyon (déplacement client) | 84.00 | 8.40 | =D2+E2 |
| 05/11/2026 | Camille Durand | Déjeuner client | 46.00 | 4.60 | =D3+E3 |
| 12/11/2026 | Camille Durand | Nuitée hôtel Lyon | 118.00 | 11.80 | =D4+E4 |
| 07/11/2026 | Karim Benali | Carburant véhicule de service | 62.50 | 12.50 | =D5+E5 |
| 14/11/2026 | Karim Benali | Fournitures de bureau | 39.90 | 7.98 | =D6+E6 |
| 21/11/2026 | Léa Moreau | Abonnement logiciel (usage professionnel) | 29.00 | 5.80 | =D7+E7 |

## Total par collaborateur

| Collaborateur | Montant HT | TVA | TTC |
|---|---|---|---|
| Camille Durand | =SUMIF($B$2:$B$7,A11,$D$2:$D$7) | =SUMIF($B$2:$B$7,A11,$E$2:$E$7) | =SUMIF($B$2:$B$7,A11,$F$2:$F$7) |
| Karim Benali | =SUMIF($B$2:$B$7,A12,$D$2:$D$7) | =SUMIF($B$2:$B$7,A12,$E$2:$E$7) | =SUMIF($B$2:$B$7,A12,$F$2:$F$7) |
| Léa Moreau | =SUMIF($B$2:$B$7,A13,$D$2:$D$7) | =SUMIF($B$2:$B$7,A13,$E$2:$E$7) | =SUMIF($B$2:$B$7,A13,$F$2:$F$7) |
| Total général | =SUM(B11:B13) | =SUM(C11:C13) | =SUM(D11:D13) |

## Mode d'emploi

- Les 6 lignes du détail sont des exemples : remplace-les par tes notes réelles, la colonne TTC se recalcule automatiquement (=HT + TVA).
- La TVA est saisie en montant. Pense à vérifier le taux appliqué à chaque justificatif (20 % courant, 10 % restauration et transport, etc.).
- Les totaux par collaborateur utilisent des formules SUMIF sur la colonne Collaborateur : si tu changes un nom, pense à le changer aussi dans le tableau de synthèse.
- Le total général additionne les trois collaborateurs ; il ne se met pas à jour tout seul si tu ajoutes une personne, ajoute alors une ligne dans la synthèse.
"""

DEPENSES = {
    "Camille Roux": (68.0, 42.5),
    "Léa Fontaine": (29.0, 115.0),
    "Karim Benali": (89.0, 54.3),
}


async def _classeur(tmp_path: Path, contenu: str):
    resultat = await XlsxSkill(tmp_path).execute(
        SkillParams(title="Suivi notes de frais - novembre 2026", content=contenu)
    )
    chemin = Path(resultat.file_path)
    assert verifier_classeur(chemin) == []
    return load_workbook(chemin).active


def _ligne_de(ws, nom: str, colonne: int) -> int:
    lignes = [
        ligne for ligne in range(10, ws.max_row + 1)
        if ws.cell(row=ligne, column=colonne).value == nom
    ]
    assert len(lignes) == 1, (nom, lignes)
    return lignes[0]


@pytest.mark.asyncio
async def test_la_ligne_vide_garde_sa_place_et_chaque_sumif_lit_sa_ligne(tmp_path: Path):
    ws = await _classeur(tmp_path, REDEMANDE)
    for nom in DEPENSES:
        ligne = _ligne_de(ws, nom, 2)
        assert ws.cell(row=ligne, column=4).value == f"=SUMIF($B$4:$B$9,B{ligne},$D$4:$D$9)"
        assert ws.cell(row=ligne, column=6).value == f"=SUMIF($B$4:$B$9,B{ligne},$F$4:$F$9)"
    assert ws["A15"].value == "Total général"
    assert ws["D15"].value == "=SUM(D4:D9)"


@pytest.mark.asyncio
async def test_premier_refus_le_total_ne_s_inclut_plus_lui_meme(tmp_path: Path):
    ws = await _classeur(tmp_path, REFUS_1)
    assert ws["A16"].value == "Total général"
    assert ws["D16"].value == "=SUM(D13:D15)"
    assert [ws.cell(row=r, column=2).value for r in (13, 14, 15)] == list(
        ("Camille Roux", "Léa Martin", "Karim Benali")
    )
    assert ws["D13"].value == "=SUMIF($B$4:$B$9,B13,$D$4:$D$9)"


@pytest.mark.asyncio
async def test_rejeu_refuse_bloc_separe_juste(tmp_path: Path):
    ws = await _classeur(tmp_path, REFUS_2)
    assert ws["A12"].value == "Camille Roux"
    assert ws["B12"].value == "=SUMIF($B$4:$B$9,A12,$D$4:$D$9)"
    assert ws["D12"].value == "=B12+C12"
    assert ws["A15"].value == "Total général"
    assert ws["B15"].value == "=SUM(B12:B14)"


def _classeur_faux_de_camille() -> Workbook:
    """Le classeur créé le 08/12 à 00:07, formules telles quelles."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Données"
    ws.append(["Données"])
    ws.append([])
    ws.append(["Date", "Collaborateur", "Motif", "Montant HT", "TVA", "TTC"])
    for ligne, (nom, ht, taux) in enumerate(
        (
            ("Camille Roux", 68, 0.1), ("Léa Fontaine", 29, 0.2), ("Karim Benali", 89, 0.1),
            ("Camille Roux", 42.5, 0.2), ("Léa Fontaine", 115, 0.1), ("Karim Benali", 54.3, 0.2),
        ),
        start=4,
    ):
        ws.append([None, nom, "frais", ht, f"=ROUND(D{ligne}*{taux},2)", f"=D{ligne}+E{ligne}"])
    ws.append(["Total par collaborateur"])
    for ligne, nom in ((11, "Camille Roux"), (12, "Léa Fontaine"), (13, "Karim Benali")):
        ws.append([None, nom, None] + [
            f"=SUMIF($B$4:$B$9,B{ligne + 1},${c}$4:${c}$9)" for c in "DEF"
        ])
    ws.append(["Total général", None, None, "=SUM(D4:D9)", "=SUM(E4:E9)", "=SUM(F4:F9)"])
    return wb


def test_filet_refuse_le_classeur_faux_de_camille():
    erreurs = incoherences_des_totaux(_classeur_faux_de_camille())
    assert len(erreurs) == 3  # une phrase par ligne, pas par colonne
    assert "« Camille Roux » lit la ligne 12 (« Léa Fontaine »)" in erreurs[0]
    assert "« Karim Benali » lit la ligne 14 (une cellule vide)" in erreurs[2]


def test_filet_dans_le_controle_du_moteur(tmp_path: Path):
    chemin = tmp_path / "faux.xlsx"
    _classeur_faux_de_camille().save(chemin)
    assert any("Camille Roux" in e for e in XlsxSkill(tmp_path).controler_livrable(
        chemin, du_code=False
    ))


def test_filet_ecart_au_total_general_avec_criteres_en_texte():
    """Forme de Mistral (critères en texte) : une faute de frappe dans un nom
    donne 0 ; la somme des groupes ne retombe plus sur le total général."""
    wb = Workbook()
    ws = wb.active
    ws.append(["Notes de frais"])
    ws.append([])
    ws.append(["Date", "Collaborateur", "Motif", "Montant HT"])
    for nom, (a, b) in DEPENSES.items():
        ws.append([None, nom, "frais", a])
        ws.append([None, nom, "frais", b])
    ws.append([])
    ws.append([None, "Camille Roux", None, '=SUMIF($B$4:$B$9,"Camille Roux",D$4:D$9)'])
    ws.append([None, "Léa Fontaine", None, '=SUMIF($B$4:$B$9,"Lea Fontaine",D$4:D$9)'])
    ws.append([None, "Karim Benali", None, '=SUMIF($B$4:$B$9,"Karim Benali",D$4:D$9)'])
    ws.append(["Total général", None, None, "=SUM(D4:D9)"])
    erreurs = incoherences_des_totaux(wb)
    assert len(erreurs) == 1
    assert "les totaux par groupe font 253,80 mais le total général" in erreurs[0]
    assert "397,80" in erreurs[0]
    ws["D12"] = '=SUMIF($B$4:$B$9,"Léa Fontaine",D$4:D$9)'
    assert incoherences_des_totaux(wb) == []


def test_filet_sans_faux_refus():
    """Critère bloqué par un `$` (cellule de paramètre), SUMIF posé dans les
    données, bloc qui ne liste pas tous les noms : rien n'est refusé."""
    wb = Workbook()
    ws = wb.active
    ws.append(["Collaborateur choisi", "Karim Benali"])
    ws.append([])
    ws.append(["Date", "Collaborateur", "Motif", "Montant HT", "Cumul du collaborateur"])
    for ligne, (nom, ht) in enumerate(
        (("Camille Roux", 68), ("Léa Fontaine", 29), ("Karim Benali", 89)), start=4
    ):
        ws.append([None, nom, "frais", ht, f"=SUMIF($B$4:$B$6,B{ligne},$D$4:$D$6)"])
    ws.append([])
    ws.append([None, "Camille Roux", None, "=SUMIF($B$4:$B$6,B8,$D$4:$D$6)"])
    ws.append([None, "Karim Benali", None, "=SUMIF($B$4:$B$6,$B$1,$D$4:$D$6)"])
    ws.append(["Total général", None, None, "=SUM(D4:D6)"])
    assert incoherences_des_totaux(wb) == []



@pytest.mark.asyncio
async def test_section_qui_lit_la_feuille_d_avant_reste_sur_son_onglet(tmp_path: Path):
    resultat = await XlsxSkill(tmp_path).execute(
        SkillParams(title="Suivi des notes de frais - Novembre 2026", content=ESSAI_SYNTHETIC_SECTION)
    )
    chemin = Path(resultat.file_path)
    assert verifier_classeur(chemin) == []
    classeur = load_workbook(chemin)
    assert classeur.sheetnames == ["Détail des notes"]
    ws = classeur.active
    assert ws["A11"].value == "Total par collaborateur"
    for ligne, nom in ((13, "Camille Durand"), (14, "Karim Benali"), (15, "Léa Moreau")):
        assert ws[f"A{ligne}"].value == nom
        assert ws[f"B{ligne}"].value == f"=SUMIF($B$4:$B$9,A{ligne},$D$4:$D$9)"
    assert ws["B16"].value == "=SUM(B13:B15)"


@pytest.mark.asyncio
async def test_section_autonome_garde_son_onglet(tmp_path: Path):
    contenu = (
        "## Dépenses\n| Poste | Montant |\n|---|---|\n| Train | 84 |\n| Hôtel | 118 |\n\n"
        "## Budget\n| Poste | Prévu | Écart |\n|---|---|---|\n| Train | 100 | =B2-90 |\n"
        "| Hôtel | 120 | =B3-110 |\n"
    )
    resultat = await XlsxSkill(tmp_path).execute(SkillParams(title="Essai", content=contenu))
    assert load_workbook(resultat.file_path).sheetnames == ["Dépenses", "Budget"]
