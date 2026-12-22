"""0.93 (Plateau, passe 8), avec Mistral Large : « Passe le rosé à 7,60 € » rendait une marge de « 5 920,0 % » sous des voisines à 63,5 %."""
import pytest
from app.services.retouche.geste import retoucher
from app.services.skills.formules_tableur import en_fraction
from openpyxl import Workbook, load_workbook


@pytest.mark.parametrize(("ecrite", "rendue"), [
    ("=ROUND(E2/D2*100,1)", "=ROUND(E2/D2,3)"), ("=E2/D2*100", "=E2/D2"), ("=(D2-C2)/D2*100", "=(D2-C2)/D2"), ("=ROUND((D2-C2)/D2 * 100, 0)", "=ROUND((D2-C2)/D2,2)"),
    ("=A1+B1*100", "=A1+B1*100"), ("=E2/D2", "=E2/D2"), ("=IF(D2=0,0,E2/D2*100)", "=IF(D2=0,0,E2/D2*100)"), ("=SUM(A1:A5)*100", "=SUM(A1:A5)")])
def test_le_cent_de_trop_s_en_va(ecrite, rendue):
    assert en_fraction(ecrite) == rendue


def test_la_marge_reste_lisible_dans_la_copie(tmp_path):
    w = Workbook()
    f = w.active
    for ligne in (["Cuvée", "Coût", "Prix HT", "Marge", "Marge %"], ["Rosé", 3.1, 7.2, 4.1, 0.5694], ["Blanc", 3.65, 10, 6.35, 0.635]):
        f.append(ligne)
    for r in (2, 3):
        f.cell(r, 5).number_format = "0.0%"
    w.save(tmp_path / "t.xlsx")
    propose = ("| Cuvée | Coût | Prix HT | Marge | Marge % |\n| --- | --- | --- | --- | --- |\n| Rosé | 3,10 | 7,60 | =C2-B2 | =ROUND(D2/C2*100,1) |\n"
               "| Blanc | 3,65 | 10 | 6,35 | 63,5 % |")
    retoucher("xlsx", tmp_path / "t.xlsx", propose, tmp_path / "s.xlsx", message="Passe le rosé à 7,60 € HT")
    copie = load_workbook(tmp_path / "s.xlsx").active
    assert copie["E2"].value == "=ROUND(D2/C2,3)" and copie["E2"].number_format == "0.0%" and copie["E3"].value == 0.635
