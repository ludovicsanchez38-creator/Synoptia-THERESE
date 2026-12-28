"""Trois autres façons de présenter deux groupes de lignes côte à côte."""

from types import SimpleNamespace

import pytest
from app.services.skills.habillage_classeur import retoucher_l_aspect
from openpyxl import Workbook


@pytest.mark.parametrize('separation,objet', [([], 'Coupon'), ([None], 'Atelier'), ([], 'Atelier')])
def test_voisinage(separation, objet):
    livre = Workbook()
    f = livre.active
    f.append(['Nom', 'Coupon', 'Payé', *separation, 'Nom', objet, 'Payé'])
    f.append(['Lise', 'Lin', 'non', *separation, 'Anatole', 'Soie', 'oui'])
    f.append(['Carole', 'Soie', 'oui', *separation, 'Louis', 'Lin', 'non'])
    poses = [SimpleNamespace(feuille=f.title, ligne=i, genre='entete' if i == 1 else 'donnee') for i in [1, 2, 3]]
    dits = []
    mot = {'texte': 'Payé : non', 'colonne': 'Payé', 'critere': 'non', 'couleur': 'C2282D'}
    retoucher_l_aspect(livre, poses, {'mots': [mot]}, dites=dits)
    rouges = {c.coordinate for ligne in f for c in ligne if c.font.color and c.font.color.rgb == '00C2282D'}
    attendues = {f.cell(2, c).coordinate for c in range(1, 4)} | {f.cell(3, c + len(separation)).coordinate for c in range(4, 7)}
    assert (dits, rouges) == (['Lise', 'Louis'], attendues)


@pytest.mark.parametrize("gauche,droite", [
    (["Nom", "Prix", "Payé"], ["Nom", "Article", "Quantité", "Payé"]),
    (["Nom", "Pièce", "Prix", "Payé"], ["Nom", "Payé"]),
    (["Adhérent", "Forfait", "Payé"], ["Invité", "Forfait", "Payé"]),
    (["Nom", "Payé", "Coût"], ["Nom", "Payé", "Forfait"]),
])
def test_deux_listes_sans_colonne_vide(gauche, droite):
    livre = Workbook()
    f = livre.active
    f.append(gauche + droite)
    for i, nom in enumerate(["Élodie", "Aya"]):
        f.append([nom, *["non" if t == "Payé" and i == 1 else "oui" for t in gauche[1:]],
                  ["Gil", "Inès"][i], *["non" if t == "Payé" and i == 0 else "oui" for t in droite[1:]]])
    poses = [SimpleNamespace(feuille=f.title, ligne=i, genre="entete" if i == 1 else "donnee") for i in [1, 2, 3]]
    dits = []
    mot = {"texte": "Payé : non", "colonne": "Payé", "critere": "non", "couleur": "C2282D"}
    retoucher_l_aspect(livre, poses, {"mots": [mot]}, dites=dits)
    rouges = {c.coordinate for ligne in f for c in ligne if c.font.color and c.font.color.rgb == "00C2282D"}
    assert dits == ["Aya", "Gil"]
    assert rouges == {f.cell(3 if c <= len(gauche) else 2, c).coordinate for c in range(1, f.max_column + 1)}


@pytest.mark.parametrize("declare", [True, False])
def test_deux_fins_de_tableau_avec_le_seul_etat_en_commun(declare):
    from openpyxl.worksheet.table import Table

    livre = Workbook()
    f = livre.active
    f.append(["Client", "Coupon", "Payé", "Invité", "Stage", "Payé", *(["Tarif"] if declare else [])])
    f.append(["Inès", "Lin", "non", "Louis", "Soie", "oui"])
    f.append(["Carole", "Soie", "oui", "Luc", "Lin", "non"])
    if declare:
        f.add_table(Table(displayName="Clients", ref="A1:C3"))
        f.add_table(Table(displayName="Stages", ref="D1:G3"))
    poses = [SimpleNamespace(feuille=f.title, ligne=i, genre="entete" if i == 1 else "donnee") for i in [1, 2, 3]]
    dits = []
    mot = {"texte": "Payé : non", "colonne": "Payé", "critere": "non", "couleur": "C2282D"}
    retoucher_l_aspect(livre, poses, {"mots": [mot]}, dites=dits)
    rouges = {c.coordinate for ligne in f for c in ligne if c.font.color and c.font.color.rgb == "00C2282D"}
    attendues = {"A2", "B2", "C2", "D3", "E3", "F3"}
    if declare:
        attendues.add("G3")
    assert (dits, rouges) == (["Inès", "Luc"], attendues)
