"""0.93 (Plateau, passe 6), bloquant : « augmente les prix d'achat de 4 % » écrivait 7 € au lieu de 8,22 €.

Mistral Large rend `=ROUND(7,9*1,04,2)`, avec les virgules du français. La réponse annonçait 8,22 €, le fichier montrait 7 €."""
from pathlib import Path

import openpyxl
import pytest
from app.services.retouche import NonRetouchable
from app.services.retouche.geste import retoucher
from app.services.skills.formules_tableur import traduire_formule, valeurs_des_formules


@pytest.mark.parametrize(("ecrite", "lue"), [
    ("=ROUND(7,9*1,04,2)", "=ROUND(7.9*1.04,2)"), ("=ROUND(7,9*1.04,2)", "=ROUND(7.9*1.04,2)"), ("=ROUND(12,5,1)", "=ROUND(12.5,1)"),
    ("=ROUND(SUM(B2:B4)*1,055,2)", "=ROUND(SUM(B2:B4)*1.055,2)"), ("=B5/(1-0,16)+2,1", "=B5/(1-0.16)+2.1"), ("=ROUND(D5/(1-0,55),1)", "=ROUND(D5/(1-0.55),1)"),
    ("=ROUND(('Feuille, 2'!B4)*1,2,2)", "=ROUND(('Feuille, 2'!B4)*1.2,2)"),
    # Le doute reste entier : ces virgules peuvent séparer.
    ("=SUM(A1,A2,2)", "=SUM(A1,A2,2)"), ("=IF(A1>0,5,1,2)", "=IF(A1>0,5,1,2)"), ("=MAX(1,5)", "=MAX(1,5)"), ("=ROUND(A1,2)", "=ROUND(A1,2)"), ("=ROUND(1,2)", "=ROUND(1,2)"), ("=ROUND(A1,2,2)", "=ROUND(A1,2,2)"), ("=(A1,2)", "=(A1,2)"),
    ("=ROUND(MAX(1,5),2)", "=ROUND(MAX(1,5),2)"), ("=SUM((A1:A3,B1:B3))", "=SUM((A1:A3,B1:B3))"),
])
def test_les_virgules_du_francais(ecrite, lue):
    assert traduire_formule(ecrite) == lue


def _tarifs(tmp_path: Path) -> Path:
    w = openpyxl.Workbook()
    for ligne in (["Café", "Prix du vert", "Perte", "Prix de revient"], ["Sidamo", 7.9, 0.16, "=B2/(1-C2)+2.1"], ["Huila", 7.2, 0.15, "=B3/(1-C3)+2.1"]):
        w.active.append(ligne)
    w.save(tmp_path / "tarifs.xlsx")
    return tmp_path / "tarifs.xlsx"


def test_les_prix_augmentes_sont_ceux_annonces(tmp_path):
    contenu = ("| Café | Prix du vert | Perte | Prix de revient |\n| --- | --- | --- | --- |\n| Sidamo | =ROUND(7,9*1,04,2) | 16 % | =B2/(1-0,16)+2,1 |\n"
               "| Huila | =ROUND(7,2*1,04,2) | 15 % | =B3/(1-0,15)+2,1 |")
    retoucher("xlsx", _tarifs(tmp_path), contenu, tmp_path / "a.xlsx", message="augmente les prix d'achat de 4 %")
    classeur = openpyxl.load_workbook(tmp_path / "a.xlsx")
    calculees, feuille = valeurs_des_formules(classeur), classeur.active
    prix = [calculees.get((feuille.title, r, 2), feuille.cell(r, 2).value) for r in (2, 3)]
    assert prix == [8.22, 7.49] and feuille["D2"].value == "=B2/(1-C2)+2.1"


def test_une_formule_qu_excel_refuserait_ne_s_ecrit_pas(tmp_path):
    contenu = ("| Café | Prix du vert | Perte | Prix de revient |\n| --- | --- | --- | --- |\n| Sidamo | =ROUND(B3,A1,C2,2) | 16 % | =B2/(1-C2)+2.1 |\n"
               "| Huila | 7,20 | 15 % | =B3/(1-C3)+2.1 |")
    with pytest.raises(NonRetouchable):
        retoucher("xlsx", _tarifs(tmp_path), contenu, tmp_path / "a.xlsx", message="change le prix du Sidamo")
