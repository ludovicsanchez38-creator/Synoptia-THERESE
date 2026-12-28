"""Un mois sans vente ne fait pas du mois actif un récapitulatif."""

from app.services.comptage_fichier import compter
from openpyxl import Workbook

from tests.test_094_compter_toutes_les_feuilles import classeur, nombre


def test_trois_mois_distincts_meme_si_mars_vaut_janvier_plus_fevrier(tmp_path):
    chemin = classeur(tmp_path / "ventes.xlsx", [
        (mois, [["Client", "Montant"], [qui, montant]])
        for mois, qui, montant in [("Janvier", "Ali", 100), ("Février", "Lou", 200), ("Mars", "Zoé", 300)]])
    [total] = compter(chemin, [{"somme": "Montant"}])["comptes"]
    assert total["nombre"] == 3 and nombre(total["somme"]) == 600
    assert "non_ajoutees" not in total


def test_la_meme_somme_sur_le_bilan_et_un_seul_mois(tmp_path):
    chemin = tmp_path / "ventes.xlsx"
    livre = Workbook()
    for nom, client, montant in (("Bilan", "Zoé", 320), ("Janvier", "Zoé", 320), ("Février", "Paul", 80)):
        feuille = livre.active if nom == "Bilan" else livre.create_sheet()
        feuille.title = nom
        feuille.append(["Client", "Montant"])
        feuille.append([client, montant])
    livre.save(chemin)
    [lu] = compter(chemin, [{"somme": "Montant", "filtres": [{"colonne": "Client", "test": "egal", "valeur": "Zoé"}]}])["comptes"]
    assert lu["nombre"] == 1 and float(str(lu["somme"]).replace(",", ".")) == 320, lu
