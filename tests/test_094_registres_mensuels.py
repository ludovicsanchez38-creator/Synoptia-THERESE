"""Des mois en bandes sur le même onglet. Les titres et les sous-totaux ne sont pas des ventes."""

import pytest
from app.services.comptage_fichier import compter
from openpyxl import Workbook


@pytest.mark.parametrize(("activite", "montant", "condition", "valeur"), [
    ("Lutherie", "Prix", "Réglé", "non"),
    ("Vannerie", "Vente", "État", "en cours"),
    ("Interprétariat", "Heures", "Validé", "à faire"),
])
@pytest.mark.parametrize("largeur", [1, 2, 3])
@pytest.mark.parametrize("vide", [0, 1])
def test_chaque_liste_sous_son_mois(tmp_path, activite, montant, condition, valeur, largeur, vide):
    w = Workbook()
    f = w.active
    f.append([activite])
    for n, mois in enumerate(["Janvier", "Fév.", "Mars", "Avril", "Mai", "Juin"]):
        r, c = 2 + (n // largeur) * 6, 1 + (n % largeur) * (3 + vide)
        f.cell(r, c, mois)
        f.merge_cells(start_row=r, end_row=r, start_column=c, end_column=c + 2)
        for k, colonne in enumerate([["Nom", "Ada", "Malo"], [montant, n + 1, 50], [condition, valeur, "oui"]]):
            for j, texte in enumerate(colonne):
                f.cell(r + 1 + j, c + (3 - k if k and n % 2 else k), texte)
        f.cell(r + 4, c, "Sous-total")
        f.cell(r + 4, c + 1 + n % 2, n + 51)
    source = tmp_path / "carnet.xlsx"
    w.save(source)
    depart = source.read_bytes()
    filtre = {"colonne": condition, "test": "egal", "valeur": valeur}
    dus, tous, par_mois = compter(source, [
        {"libelle": "en attente", "filtres": [filtre], "somme": montant, "par": "Nom"},
        {"libelle": "tout", "somme": montant},
        {"libelle": "par période", "par": "Mois", "filtres": [filtre], "somme": montant},
    ])["comptes"]
    assert (dus["sur"], dus["nombre"], dus["somme"]) == (12, 6, "21")
    assert dus["par"] == [{"valeur": "Ada", "nombre": 6, "somme": "21"}]
    assert (tous["nombre"], tous["somme"]) == (12, "321")
    assert [g["somme"] for g in par_mois["par"]] == ["1", "2", "3", "4", "5", "6"]
    assert source.read_bytes() == depart


def test_un_mois_dans_une_colonne_reste_une_donnee(tmp_path):
    w = Workbook()
    for ligne in [["Période", "Nombre"], ["Janvier", 11], ["Février", 23], ["Mars", 4]]:
        w.active.append(ligne)
    w.save(tmp_path / "suivi.xlsx")
    compte, = compter(tmp_path / "suivi.xlsx", [{"somme": "Nombre"}])["comptes"]
    assert (compte["nombre"], compte["somme"]) == (3, "38")
