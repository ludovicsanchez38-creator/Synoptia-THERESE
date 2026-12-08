"""0.90.2 (paquet installable du 08/12, Mistral Large 4.0, bloquant 2) : la
somme d'une colonne se range sous cette colonne.

Notes de frais : en-têtes en ligne 3 (Date | Libellé | Montant HT | TVA (%) |
Montant TTC), données lignes 4 à 8, ligne « Total » à quatre cellules :
`B9 = =SUM(C4:C8)`, `D9 = =SUM(E4:E8)`. Totaux justes, rangés une colonne
trop à gauche (HT sous « Libellé », TTC sous « TVA (%) »), classeur annoncé
prêt. Les deux chemins (code et arguments structurés) rangent maintenant la
somme sous sa colonne ; une cellule cible occupée fait refuser le classeur ;
les sommes légitimes ailleurs ne bougent pas.
"""

from __future__ import annotations

import datetime
from pathlib import Path

from app.services.skills.apercu_classeur import apercu_du_classeur
from app.services.skills.base import SkillParams
from app.services.skills.formules_tableur import verifier_classeur
from app.services.skills.xlsx_generator import XlsxSkill
from openpyxl import Workbook, load_workbook

EURO = '#,##0.00 "€"'
PHRASE = "sous sa propre colonne"

MARKDOWN = """## Notes de frais - novembre 2026

| Date | Libellé | Montant HT | TVA (%) | Montant TTC |
|---|---|---|---|---|
| 03/11/2026 | Carburant - déplacement chantier Saint-Étienne | 85 | 20 | =C2*(1+D2/100) |
| 10/11/2026 | Repas client - Le Bistrot du Marché | 62.5 | 10 | =C3*(1+D3/100) |
| 17/11/2026 | Fournitures de chantier - Leroy Merlin | 210 | 20 | =C4*(1+D4/100) |
| 24/11/2026 | Hébergement déplacement - Hôtel Ibis | 95 | 10 | =C5*(1+D5/100) |
| 27/11/2026 | Petit outillage - perceuse-visseuse | 132 | 5.5 | =C6*(1+D6/100) |
| Total | =SUM(C2:C6) | | =SUM(E2:E6) |
"""


def _piece(chemin: Path, total: dict[str, object] | None = None) -> Path:
    """La pièce du 08/12, cellule pour cellule (A1 titre, en-têtes ligne 3)."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Données"
    ws["A1"] = "Notes de frais - novembre 2026"
    for col, titre in zip("ABCDE", ["Date", "Libellé", "Montant HT", "TVA (%)", "Montant TTC"], strict=True):
        ws[f"{col}3"] = titre
    lignes = [
        (3, "Carburant - déplacement chantier Saint-Étienne", 85, 0.2, "0%"),
        (10, "Repas client - Le Bistrot du Marché", 62.5, 0.1, "0%"),
        (17, "Fournitures de chantier - Leroy Merlin", 210, 0.2, "0%"),
        (24, "Hébergement déplacement - Hôtel Ibis", 95, 0.1, "0%"),
        (27, "Petit outillage - perceuse-visseuse", 132, 0.055, "0.0 %"),
    ]
    for i, (jour, libelle, ht, tva, fmt) in enumerate(lignes, start=4):
        ws[f"A{i}"] = datetime.datetime(2026, 11, jour)
        ws[f"A{i}"].number_format = "DD/MM/YYYY"
        ws[f"B{i}"] = libelle
        ws[f"C{i}"] = ht
        ws[f"C{i}"].number_format = EURO
        ws[f"D{i}"] = tva
        ws[f"D{i}"].number_format = fmt
        ws[f"E{i}"] = f"=C{i}*(1+D{i})"
        ws[f"E{i}"].number_format = EURO
    cellules = total if total is not None else {"A9": "Total", "B9": "=SUM(C4:C8)", "D9": "=SUM(E4:E8)"}
    for coord, valeur in cellules.items():
        ws[coord] = valeur
    ws["D9"].number_format = "0%"  # le format de la colonne quittée
    ws["A12"] = "Rédigé avec l’IA de THÉRÈSE"
    wb.save(chemin)
    return chemin


def _controle_code(tmp_path: Path, chemin: Path) -> list[str]:
    return XlsxSkill(tmp_path).controler_livrable(chemin, du_code=True)


# ---------------------------------------------------------------- la pièce


def test_la_piece_brute_n_est_plus_annoncee_prete(tmp_path):
    erreurs = verifier_classeur(_piece(tmp_path / "piece.xlsx"))
    assert any("B9" in e and PHRASE in e and "« Libellé »" in e for e in erreurs), erreurs
    assert any("D9" in e and PHRASE in e and "« TVA (%) »" in e for e in erreurs), erreurs


def test_chemin_code_la_somme_va_sous_sa_colonne(tmp_path):
    chemin = _piece(tmp_path / "piece.xlsx")
    assert _controle_code(tmp_path, chemin) == []
    ws = load_workbook(chemin)["Données"]
    assert ws["B9"].value is None and ws["D9"].value is None
    assert ws["C9"].value == "=SUM(C4:C8)"
    assert ws["E9"].value == "=SUM(E4:E8)"
    assert ws["C9"].number_format == EURO
    assert ws["E9"].number_format == EURO  # pas le « 0% » de la colonne quittée
    assert ws["A9"].value == "Total"


def test_chemin_code_somme_ecrite_en_francais(tmp_path):
    chemin = _piece(
        tmp_path / "piece.xlsx",
        {"A9": "Total", "B9": "=SOMME(C4:C8)", "D9": "=SOMME(E4:E8)"},
    )
    assert _controle_code(tmp_path, chemin) == []
    ws = load_workbook(chemin)["Données"]
    assert ws["C9"].value == "=SUM(C4:C8)" and ws["E9"].value == "=SUM(E4:E8)"
    assert ws["B9"].value is None and ws["D9"].value is None


def test_chemin_structure_la_somme_va_sous_sa_colonne(tmp_path):
    wb = XlsxSkill(tmp_path).construire_classeur(
        SkillParams(title="Notes de frais", content=MARKDOWN)
    )
    ws = wb.worksheets[0]
    assert ws["A9"].value == "Total"
    assert ws["B9"].value is None and ws["D9"].value is None
    assert ws["C9"].value == "=SUM(C4:C8)"
    assert ws["E9"].value == "=SUM(E4:E8)"
    assert ws["C9"].number_format == ws["C4"].number_format
    assert ws["E9"].number_format == ws["E4"].number_format
    assert "%" not in ws["E9"].number_format
    chemin = tmp_path / "structure.xlsx"
    wb.save(chemin)
    assert verifier_classeur(chemin) == []


def test_l_apercu_de_la_carte_montre_le_total_a_sa_place():
    apercu = apercu_du_classeur(MARKDOWN, "Notes de frais")
    assert apercu
    total = next(ligne for ligne in apercu.splitlines() if ligne.startswith("Total"))
    cases = total.split(" | ")
    assert cases[1] == "" and cases[3] == "", total
    assert cases[2] == "=SUM(C4:C8)" and cases[4] == "=SUM(E4:E8)", total


# ---------------------------------------------------------------- cible prise


def test_cible_occupee_le_classeur_est_refuse(tmp_path):
    chemin = _piece(
        tmp_path / "piece.xlsx",
        {"A9": "Total", "B9": "=SUM(C4:C8)", "C9": "voir annexe", "D9": "=SUM(E4:E8)"},
    )
    erreurs = _controle_code(tmp_path, chemin)
    assert any("B9" in e and PHRASE in e and "déjà prise" in e for e in erreurs), erreurs
    ws = load_workbook(chemin)["Données"]
    assert ws["B9"].value == "=SUM(C4:C8)"  # rien de deviné
    assert ws["C9"].value == "voir annexe"
    assert ws["E9"].value == "=SUM(E4:E8)"  # la cible libre, elle, est rangée


def test_cible_occupee_chemin_structure_refuse(tmp_path):
    contenu = MARKDOWN.replace(
        "| Total | =SUM(C2:C6) | | =SUM(E2:E6) |", "| Total | =SUM(C2:C6) | 584,50 | =SUM(E2:E6) |"
    )
    wb = XlsxSkill(tmp_path).construire_classeur(SkillParams(title="Notes", content=contenu))
    chemin = tmp_path / "structure.xlsx"
    wb.save(chemin)
    erreurs = verifier_classeur(chemin)
    assert any("B9" in e and PHRASE in e for e in erreurs), erreurs


# ---------------------------------------------------------------- cas légitimes


def _ne_bouge_pas(tmp_path: Path, cellules: dict[str, object], feuille_en_plus=None) -> None:
    chemin = _piece(tmp_path / "piece.xlsx", {"A9": "Total", "C9": "=SUM(C4:C8)", "E9": "=SUM(E4:E8)", **cellules})
    if feuille_en_plus:
        wb = load_workbook(chemin)
        feuille_en_plus(wb)
        wb.save(chemin)
    avant = {
        (ws.title, c.coordinate): c.value
        for ws in load_workbook(chemin).worksheets
        for rangee in ws.iter_rows()
        for c in rangee
    }
    erreurs = _controle_code(tmp_path, chemin)
    apres = {
        (ws.title, c.coordinate): c.value
        for ws in load_workbook(chemin).worksheets
        for rangee in ws.iter_rows()
        for c in rangee
    }
    assert apres == avant
    assert not any(PHRASE in e for e in erreurs), erreurs


def test_total_bien_range_ne_bouge_pas(tmp_path):
    _ne_bouge_pas(tmp_path, {})


def test_somme_de_plusieurs_colonnes_ne_bouge_pas(tmp_path):
    _ne_bouge_pas(tmp_path, {"B9": "=SUM(C4:E8)"})


def test_somme_d_un_rectangle_ne_bouge_pas(tmp_path):
    _ne_bouge_pas(tmp_path, {"D9": "=SUM($C$4:$E$8)"})


def test_formule_qui_fait_plus_que_la_somme_ne_bouge_pas(tmp_path):
    _ne_bouge_pas(tmp_path, {"B9": "=SUM(C4:C8)*1.2"})


def test_total_en_bout_de_ligne_ne_bouge_pas(tmp_path):
    cellules = {"F3": "Total ligne"}
    cellules.update({f"F{i}": f"=SUM(C{i}:E{i})" for i in range(4, 9)})
    _ne_bouge_pas(tmp_path, cellules)


def test_recapitulatif_plus_bas_ne_bouge_pas(tmp_path):
    # Bloc séparé du tableau par des lignes vides, avec ses propres en-têtes.
    _ne_bouge_pas(
        tmp_path,
        {
            "A14": "Poste",
            "B14": "Montant",
            "A15": "Total HT",
            "B15": "=SUM(C4:C8)",
            "A16": "Total TTC",
            "B16": "=SUM(E4:E8)",
        },
    )


def test_recapitulatif_sur_un_autre_onglet_ne_bouge_pas(tmp_path):
    def recap(wb):
        ws = wb.create_sheet("Récap")
        ws["A1"], ws["B1"] = "Poste", "Montant"
        ws["A2"], ws["B2"] = "Total HT", "=SUM(Données!C4:C8)"
        ws["A3"], ws["B3"] = "Total TTC", "=SUM('Données'!$E$4:$E$8)"

    _ne_bouge_pas(tmp_path, {}, recap)


def test_total_par_collaborateur_en_colonne_de_synthese_ne_bouge_pas(tmp_path):
    # Tableau de synthèse : une ligne par collaborateur, sa colonne « Total »
    # additionne ses mois ; le total général est sous chaque colonne.
    def synthese(wb):
        ws = wb.create_sheet("Par collaborateur")
        for col, titre in zip("ABCD", ["Collaborateur", "Octobre", "Novembre", "Total"], strict=True):
            ws[f"{col}1"] = titre
        for i, (nom, a, b) in enumerate([("Camille", 120, 80), ("Karim", 98, 229.5), ("Léa", 40, 60)], 2):
            ws[f"A{i}"], ws[f"B{i}"], ws[f"C{i}"] = nom, a, b
            ws[f"D{i}"] = f"=SUM(B{i}:C{i})"
        ws["A5"] = "Total"
        ws["B5"], ws["C5"], ws["D5"] = "=SUM(B2:B4)", "=SUM(C2:C4)", "=SUM(D2:D4)"

    _ne_bouge_pas(tmp_path, {}, synthese)


def test_somme_d_une_partie_de_la_colonne_ne_bouge_pas(tmp_path):
    # Sous-total d'une partie des lignes posé ailleurs : pas « la colonne du
    # tableau au-dessus », on ne devine pas.
    _ne_bouge_pas(tmp_path, {"B9": "=SUM(C6:C8)"})
