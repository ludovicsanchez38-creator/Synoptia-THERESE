"""0.93 (Plateau, passe 7) : « Ajoute une colonne marge et passe les prix d'achat à +3,5 % », avec Mistral Large, rendait une copie
« sans aucun changement ». Il écrit l'en-tête d'abord, le titre de la feuille dessous, et la seconde feuille dans le même tableau.
Puis la marge, écrite en nombres, ne suivait pas le prix de vente que le classeur recalcule. Données inventées."""
import openpyxl
import pytest
from app.services.retouche.geste import retoucher
from app.services.retouche.tableau_rassemble import remettre_en_feuilles

LARGE = """| Pièce | Prix d'achat HT | Prix de vente HT | Stock | Marge (€) |
| --- | --- | --- | --- | --- |
| Pièces en stock |  |  |  |  |
| Coefficient de 1,6 |  |  |  |  |
|  |  |  |  |  |
| Kit de freins | 91.86 | 142.00 | 4 | 50.14 |
| Batterie | 76.33 | 118.00 | 2 | 41.67 |
| Filtre | 7.14 | 11.04 | 18 | 3.90 |
|  |  |  |  |  |
| Marge totale |  |  |  | =SUMPRODUCT(D5:D7,E5:E7) |
|  |  |  |  |  |
| Heures |  |  |  |  |
| Mécanicien | Semaine 49 | Total |  |  |
| Ada | 35 | =B14 |  |  |
| Léo | 37 | =B15 |  |  |"""


@pytest.fixture
def pieces(tmp_path):
    w = openpyxl.Workbook()
    f = w.active
    f.title = "Pièces"
    for ligne in (["Pièces en stock"], ["Coefficient de 1,6"], [], ["Pièce", "Prix d'achat HT", "Prix de vente HT", "Stock"],
                  ["Kit de freins", 88.75, "=ROUND(B5*1.6,2)", 4], ["Batterie", 73.75, "=ROUND(B6*1.6,2)", 2], ["Filtre", 6.9, "=ROUND(B7*1.6,2)", 18]):
        f.append(ligne)
    g = w.create_sheet("Heures")
    for ligne in (["Mécanicien", "Semaine 49", "Total"], ["Ada", 35, "=B2"], ["Léo", 37, "=B3"]):
        g.append(ligne)
    w.save(tmp_path / "pieces.xlsx")
    return tmp_path / "pieces.xlsx"


def test_les_changements_se_retrouvent_dans_la_bonne_feuille(pieces, tmp_path):
    bilan = retoucher("xlsx", pieces, LARGE, tmp_path / "s.xlsx", message="ajoute une colonne marge et la marge totale, passe les prix d'achat à +3,5 %")
    w = openpyxl.load_workbook(tmp_path / "s.xlsx")
    f = w["Pièces"]
    assert [f.cell(r, 2).value for r in (5, 6, 7)] == [91.86, 76.33, 7.14] and f["A1"].value == "Pièces en stock"
    assert f["E4"].value == "Marge (€)" and any("Marge totale" in x for x in bilan.ajoutes)
    assert [[c.value for c in r] for r in w["Heures"].iter_rows()][1] == ["Ada", 35, "=B2"]


def test_une_marge_ecrite_en_nombres_devient_un_calcul(pieces, tmp_path):
    retoucher("xlsx", pieces, LARGE, tmp_path / "s.xlsx", message="ajoute une colonne marge et la marge totale, passe les prix d'achat à +3,5 %")
    f = openpyxl.load_workbook(tmp_path / "s.xlsx")["Pièces"]
    assert [f.cell(r, 5).value for r in (5, 6, 7)] == ["=C5-B5", "=C6-B6", "=C7-B7"]


def test_un_texte_deja_en_ordre_ne_bouge_pas(pieces):
    w = openpyxl.load_workbook(pieces)
    juste = "## Pièces\n| Pièces en stock |  |  |\n| --- | --- | --- |\n| Pièce | Prix d'achat HT | Stock |\n| Batterie | 73.75 | 2 |\n\nNote."
    assert remettre_en_feuilles(juste, w) == juste
    assert remettre_en_feuilles("Pas de tableau ici.", w) == "Pas de tableau ici."


def test_une_colonne_sans_lien_reste_des_nombres(pieces, tmp_path):
    contenu = LARGE.replace("| 50.14 |", "| 12 |").replace("| 41.67 |", "| 40 |").replace("| 3.90 |", "| 7 |")
    retoucher("xlsx", pieces, contenu, tmp_path / "s.xlsx", message="ajoute une colonne marge : 12, 40, 7")
    f = openpyxl.load_workbook(tmp_path / "s.xlsx")["Pièces"]
    assert [f.cell(r, 5).value for r in (5, 6, 7)] == [12, 40, 7]
