"""Une famille de lignes est désignée par sa première case commune."""

import pytest
from app.services.retouche.calcul import Calcul
from app.services.retouche.geste import retoucher
from openpyxl import Workbook, load_workbook


def _stock(chemin):
    livre = Workbook()
    f = livre.active
    f.append(["Rayon", "Produit", "Entrés", "Vendus", "Part"])
    for i, valeurs in enumerate([("Fruits", "Pommes", 10, 4), (None, "Poires", 20, 12),
                                 ("Légumes", "Poireaux", 5, 2), (None, "Navets", 8, 6)], 2):
        f.append([*valeurs, f"=D{i}/C{i}"])
        f[f"E{i}"].number_format = "0%"
    f.merge_cells("A2:A3")
    f.merge_cells("A4:A5")
    f.append(["Total", None, "=SUM(C2:C5)", "=SUM(D2:D5)"])
    livre.save(chemin)


def _ajout(tmp_path, ligne, message="Insère les bananes avec les autres fruits."):
    source, sortie = tmp_path / "stock.xlsx", tmp_path / "copie.xlsx"
    _stock(source)
    ancien = source.read_bytes()
    contenu = f"""| Rayon | Produit | Entrés | Vendus | Part |
|---|---|---|---|---|
| Fruits | Pommes | 10 | 4 | 40 % |
| | Poires | 20 | 12 | 60 % |
{ligne}
| Légumes | Poireaux | 5 | 2 | 40 % |
| | Navets | 8 | 6 | 75 % |
| Total | | =SUM(C2:C6) | =SUM(D2:D6) | |"""
    retoucher("xlsx", source, contenu, sortie, message=message, comprise={"reprise": "corriger"})
    assert source.read_bytes() == ancien
    return load_workbook(sortie).active


@pytest.mark.parametrize("taux", ['=ROUND(D4/C4*100,0)&" %"', "67 %", "=D4/C4"])
def test_la_famille_gagne_une_ligne_sans_deplacer_le_total_hors_du_calcul(tmp_path, taux):
    f = _ajout(tmp_path, f"| | Bananes | 9 | 6 | {taux} |")
    assert set(map(str, f.merged_cells.ranges)) == {"A2:A4", "A5:A6"}
    assert f["A5"].value == "Légumes" and f["B4"].value == "Bananes"
    assert f["E4"].value == "=D4/C4" and f["E4"].number_format == "0%"
    calcul = Calcul(f.parent)
    assert calcul.valeur(f, 4, 5) == pytest.approx(2 / 3)
    assert calcul.valeur(f, 7, 3) == 52 and calcul.valeur(f, 7, 4) == 30


def test_un_nouveau_rayon_n_est_pas_absorbe(tmp_path):
    f = _ajout(tmp_path, "| Herbes | Thym | 8 | 2 | 25 % |", "Ajoute le rayon Herbes entre les deux autres.")
    assert set(map(str, f.merged_cells.ranges)) == {"A2:A3", "A5:A6"}
    assert f["A4"].value == "Herbes"


def test_reprendre_le_calcul_si_seul_le_type_change(tmp_path):
    f = _ajout(tmp_path, '| | Bananes | 9 | 6 | =ROUND(D4/C4*100,0)&" %" |')
    assert f["E4"].value == "=D4/C4"
    f["D4"].value = 3
    assert Calcul(f.parent).valeur(f, 4, 5) == pytest.approx(1 / 3)


@pytest.mark.parametrize("demande", [
    "Les fruits ont une référence en plus, neuf bananes dont six vendues.",
    "Fais figurer les bananes sous les poires, il en reste trois sur les neuf reçues.",
    "Il manque la ligne des bananes dans le premier rayon, 6 vendues sur 9.",
])
def test_deux_ajouts_dans_la_meme_famille(tmp_path, demande):
    f = _ajout(tmp_path, '| | Bananes | 9 | 6 | 67 % |\n| | Mangues | 12 | 3 | 25 % |', demande + " Aussi les mangues, 3 sur 12.")
    assert set(map(str, f.merged_cells.ranges)) == {"A2:A5", "A6:A7"}
    assert f["B4"].value == "Bananes" and f["B5"].value == "Mangues"
    assert f["E4"].value == "=D4/C4" and f["E5"].value == "=D5/C5"
    assert Calcul(f.parent).valeur(f, 8, 3) == 64


def test_la_valeur_differente_ne_disparait_pas(tmp_path):
    f = _ajout(tmp_path, '| | Bananes | 9 | 6 | =ROUND(D4/C4*50,0)&" %" |')
    assert f["E4"].value == '=ROUND(D4/C4*50,0)&" %"'
