"""j-factures-024. Chaque onglet s'arrête à sa propre fin, même après une ligne vide."""

from app.services import comptage_fichier
from openpyxl import Workbook
from openpyxl.worksheet.worksheet import Worksheet


def test_la_lecture_ne_cree_pas_de_lignes_en_bas_de_chaque_feuille(tmp_path, monkeypatch):
    livre = Workbook()
    petite = livre.active
    petite.title = "Frais"
    petite.append(["Trajet", "Prix"])
    petite.append(["Aller", 3])
    grande = livre.create_sheet("Commandes")
    grande.append(["Carnet du trimestre"])
    grande.append(["N°", "Réglé", "Montant"])
    grande.append(["A", "Non", 30.25])
    grande.append(["B", "Oui", 11.30])
    grande.append([])
    grande.append(["C", "Non", "=C3*2"])
    grande.append(["Total", None, "=SUM(C3:C6)"])
    livre.create_sheet("Vide")
    chemin = tmp_path / "carnet.xlsx"
    livre.save(chemin)

    # Observation de la limite réellement demandée à la bibliothèque, sans seuil de temps.
    parcourues = {}
    iterer = Worksheet.iter_rows

    def observer(feuille, *args, **kwargs):
        if kwargs.get("values_only"):
            fin = kwargs.get("max_row") or feuille.max_row
            assert fin <= feuille.max_row
            parcourues[feuille.title] = fin
        return iterer(feuille, *args, **kwargs)

    monkeypatch.setattr(Worksheet, "iter_rows", observer)
    filtres = [{"colonne": "Réglé", "test": "egal", "valeur": "Non"}]
    compte, = comptage_fichier.compter(chemin, [{"filtres": filtres, "somme": "Montant"}])["comptes"]
    assert parcourues["Frais"] == 2 and parcourues["Commandes"] == 7
    assert (compte["feuille"], compte["sur"], compte["nombre"]) == ("Commandes", 3, 2)
    assert compte["somme"].startswith("90,75")


def test_le_plafond_reste_une_limite_et_non_un_objectif(tmp_path, monkeypatch):
    livre = Workbook()
    feuille = livre.active
    feuille.append(["Client", "Nombre"])
    for rang in range(1, 8):
        feuille.append([f"Client {rang}", rang])
    chemin = tmp_path / "plafond.xlsx"
    livre.save(chemin)
    monkeypatch.setattr(comptage_fichier, "_LIGNES_MAX", 5)
    compte, = comptage_fichier.compter(chemin, [{"somme": "Nombre"}])["comptes"]
    assert compte["nombre"] == 4 and compte["somme"].startswith("10")
