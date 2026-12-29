"""Sur une même feuille, la colonne vide de chaque liste occupe la même place."""

import pytest
from app.services.file_parser import extract_text
from app.services.retouche.geste import retoucher
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font


@pytest.mark.parametrize(("objet", "titre", "message"), [
    ("Estampe", "Dépôt", "Prévois une colonne Dépôt à droite pour les deux listes."),
    ("Basson", "Accord", "Il manque Accord à la fin de chaque tableau, à laisser vide."),
    ("Pagaie", "Retour", "Ajoute Retour comme dernière colonne, je la remplirai."),
])
@pytest.mark.parametrize("courtes", [False, True])
def test_une_seule_colonne_pour_les_deux_listes(tmp_path, objet, titre, message, courtes):
    livre = Workbook()
    f = livre.active
    f.title = "Suivi"
    for r in (1, 7):
        f.cell(r, 1, f"Lot {r}")
        f.merge_cells(start_row=r, end_row=r, start_column=1, end_column=4)
        for k, entete in enumerate(["Objet", "Nombre", "Tarif", "Montant"], 1):
            f.cell(r + 1, k, entete).font = Font(bold=True)
        for j in (r + 2, r + 3):
            f.append([objet + str(j), j, 2, f"=B{j}*C{j}"])
        f.append(["Total", None, None, f"=SUM(D{r + 2}:D{r + 3})"])
    f["D13"] = "=D5+D11"
    f["A13"] = "Total général"
    origine, sortie = tmp_path / "listes.xlsx", tmp_path / "copie.xlsx"
    livre.save(origine)
    avant = origine.read_bytes()
    lignes = extract_text(origine).splitlines()
    for i, ligne in enumerate(lignes):
        if ligne.startswith("Objet |"):
            lignes[i] += " | " + titre
        elif not courtes and "|" in ligne:
            lignes[i] += " | "
    bilan = retoucher("xlsx", origine, "\n".join(lignes), sortie, message=message, comprise={"reprise": "corriger"})
    copie = load_workbook(sortie).active
    assert copie.max_column == 5
    assert [c.value for c in copie["E"]] == [None, titre, *[None] * 5, titre, *[None] * 5]
    assert copie["E2"].font.bold and copie["E8"].font.bold
    assert set(map(str, copie.merged_cells.ranges)) == {"A1:E1", "A7:E7"}
    assert all(copie[c.coordinate].value == c.value for ligne in f for c in ligne)
    assert load_workbook(sortie, data_only=True).active["D13"].value == 52
    assert bilan.ajoutes == [f"colonne « {titre} »"]
    assert origine.read_bytes() == avant
