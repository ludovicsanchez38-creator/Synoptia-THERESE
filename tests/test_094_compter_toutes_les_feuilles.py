"""0.94, relecture du 28/12. « Combien j'ai vendu en tout ? » sur un classeur à une feuille par mois.

Le moteur s'arrêtait à la première feuille qui portait la colonne et annonçait « Nombres exacts, sur toutes les lignes du
fichier » : janvier passait pour l'année. Données inventées."""

import random
from decimal import Decimal

import pytest
from app.services.comptage_fichier import compter
from openpyxl import Workbook

MOIS = ["Janvier", "Février", "Mars", "Avril", "Mai", "Juin", "Juillet", "Août"]


def classeur(chemin, feuilles):
    classeur = Workbook()
    classeur.remove(classeur.active)
    for nom, lignes in feuilles:
        feuille = classeur.create_sheet(nom)
        for ligne in lignes:
            feuille.append(ligne)
    classeur.save(chemin)
    return chemin


def nombre(texte):
    return Decimal(str(texte).replace("\u202f", "").replace("\xa0", "").replace(" ", "").replace(",", "."))


@pytest.fixture
def ventes(tmp_path):
    alea = random.Random(94)
    feuilles, attendu = [], {}
    for rang, mois in enumerate(MOIS):
        lignes = [[f"Client {alea.randint(1, 30)}", alea.randint(1, 900), alea.choice(["payé", "dû"])] for _ in range(alea.randint(3, 40))]
        titres = ["Client", "Montant", "État"]
        if rang == 5:  # Le classeur a vécu : en juin, les colonnes ont changé de place.
            lignes, titres = [[e, c, m] for c, m, e in lignes], ["État", "Client", "Montant"]
            attendu[mois] = [(c, m, e) for e, c, m in lignes]
        else:
            attendu[mois] = [tuple(x) for x in lignes]
        feuilles.append((mois, [titres, *lignes]))
    return tmp_path, feuilles, attendu


def test_une_feuille_par_mois_se_compte_en_entier(ventes):
    dossier, feuilles, attendu = ventes
    rendu = compter(classeur(dossier / "ventes.xlsx", feuilles), [
        {"libelle": "tout", "somme": "Montant"},
        {"libelle": "dû", "somme": "Montant", "filtres": [{"colonne": "État", "test": "egal", "valeur": "dû"}]},
        {"libelle": "par client", "par": "Client", "somme": "Montant"},
        {"libelle": "mars", "somme": "Montant", "feuille": "Mars"},
        {"libelle": "décembre", "somme": "Montant", "feuille": "Décembre"}])
    tout, du, par_client, mars, decembre = rendu["comptes"]
    lignes = [x for mois in MOIS for x in attendu[mois]]
    assert (tout["nombre"], nombre(tout["somme"])) == (len(lignes), sum(m for _, m, _ in lignes))
    assert [f["feuille"] for f in tout["feuilles"]] == MOIS and tout["sur"] == len(lignes)
    assert [(f["nombre"], nombre(f["somme"])) for f in tout["feuilles"]] == [(len(attendu[m]), sum(x[1] for x in attendu[m])) for m in MOIS]
    assert (du["nombre"], nombre(du["somme"])) == (sum(e == "dû" for _, _, e in lignes), sum(m for _, m, e in lignes if e == "dû"))
    assert sum(g["nombre"] for g in par_client["par"]) == len(lignes)
    assert (mars["feuille"], mars["nombre"], nombre(mars["somme"])) == ("Mars", len(attendu["Mars"]), sum(x[1] for x in attendu["Mars"]))
    assert "aucune feuille « Décembre »" in decembre["error"] and "nombre" not in decembre
    assert "« feuilles »" in rendu["consigne"]


@pytest.mark.parametrize("nom", ["Récap", "Feuil9"], ids=["par son nom", "par son total"])
def test_le_recapitulatif_ne_compte_pas_double(ventes, nom):
    dossier, feuilles, attendu = ventes
    recap = [["Client", "Montant"], *[[m, sum(x[1] for x in attendu[m])] for m in MOIS]]
    rendu = compter(classeur(dossier / "ventes.xlsx", [*feuilles, (nom, recap)]), [{"libelle": "tout", "somme": "Montant"}])
    [tout] = rendu["comptes"]
    assert nombre(tout["somme"]) == sum(x[1] for m in MOIS for x in attendu[m])
    assert [f["feuille"] for f in tout["non_ajoutees"]] == [nom] and "non_ajoutees" in rendu["consigne"]


def test_une_seule_feuille_ne_change_pas(ventes):
    dossier, feuilles, attendu = ventes
    [seul] = compter(classeur(dossier / "ventes.xlsx", feuilles[:1]), [{"libelle": "tout", "somme": "Montant"}])["comptes"]
    assert (seul["feuille"], seul["sur"]) == ("Janvier", len(attendu["Janvier"])) and "feuilles" not in seul


@pytest.mark.parametrize("dite", ["d'Hauteville", "d’Hauteville", "D'HAUTEVILLE"])
def test_une_apostrophe_courbe_ne_change_pas_de_cliente(tmp_path, dite):
    (tmp_path / "ventes.csv").write_bytes("Client;L’acompte\r\nd’Hauteville;120 €\r\nd'Hauteville;80 €\r\nRoche;50 €\r\n".encode("cp1252"))
    [compte] = compter(tmp_path / "ventes.csv", [{"libelle": "x", "somme": "L'acompte", "filtres": [{"colonne": "Client", "test": "egal", "valeur": dite}]}])["comptes"]
    assert (compte["nombre"], nombre(compte["somme"])) == (2, 200)


def test_deux_annees_s_ajoutent(tmp_path):
    chemin = classeur(tmp_path / "an.xlsx", [(f"Année {an}", [["Client", "Montant"], ["Zoé", an]]) for an in (2025, 2026)])
    [tout] = compter(chemin, [{"libelle": "tout", "somme": "Montant"}])["comptes"]
    assert nombre(tout["somme"]) == 4051 and "non_ajoutees" not in tout
