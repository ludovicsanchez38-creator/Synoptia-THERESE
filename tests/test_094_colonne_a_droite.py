"""Une nouvelle catégorie entre dans les calculs et reprend les unités ligne par ligne."""

import pytest
from app.services.retouche.geste import retoucher
from openpyxl import Workbook, load_workbook


@pytest.mark.parametrize("somme", ["", "14", "=SUM($B$6:$D$6)"])
@pytest.mark.parametrize("taux", ['=ROUND(D4/D3*100,0)&" %"', "60 %", "=D4/D3"])
def test_colonne_entre_un_tarif_et_le_total(tmp_path, somme, taux):
    _colonne(tmp_path, "Rajoute les tentes, 8 de revient, 20 à la vente, cinq en stock.", somme, taux)


def _colonne(tmp_path, message, somme, taux):
    source, sortie = tmp_path / "plein_air.xlsx", tmp_path / "copie.xlsx"
    livre = Workbook()
    f = livre.active
    f.title = "Stock"
    f.append(["Matériel", "Lampes", "Duvets", "Ensemble"])
    f.append(["Coût", 6, 12])
    f.append(["Tarif", 12, 30])
    f.append(["Bénéfice", "=B3-B2", "=C3-C2"])
    f.append(["Taux", "=B4/B3", "=C4/C3"])
    f.append(["Quantité", 2, 7, "=SUM($B$6:$C$6)"])
    for colonne in "BC":
        for r in [2, 3, 4]:
            f[f"{colonne}{r}"].number_format = '0.00" €"'
        f[f"{colonne}5"].number_format = "0.0%"
        f[f"{colonne}6"].number_format = "0"
    bilan = livre.create_sheet("Bilan")
    bilan["A1"] = "=SUM(Stock!B6:C6)"
    bilan["A2"] = "=SUM(Stock!C2:C3)"
    bilan["A3"] = "=SUM(B6:C6)"
    livre.save(source)
    texte = f"""## Stock

| Matériel | Lampes | Duvets | Tentes | Ensemble |
| --- | --- | --- | --- | --- |
| Coût | 6 | 12 | 8 | |
| Tarif | 12 | 30 | 20 | |
| Bénéfice | 6 | 18 | 12 | |
| Taux | 50 % | 60 % | {taux} | |
| Quantité | 2 | 7 | 5 | {somme} |"""
    retour = retoucher("xlsx", source, texte, sortie, message=message, comprise={"reprise": "corriger"})
    copie = load_workbook(sortie)
    feuille = copie["Stock"]
    assert feuille["E6"].value == "=SUM($B$6:$D$6)"
    assert feuille["D6"].value == 5 and feuille["D4"].value == "=D3-D2"
    assert feuille["D5"].value == "=D4/D3"
    for r in range(2, 7):
        assert feuille[f"D{r}"].number_format == feuille[f"C{r}"].number_format
    assert [c.value for c in copie["Bilan"]["A"]] == ["=SUM(Stock!B6:D6)", "=SUM(Stock!C2:C3)", "=SUM(B6:C6)"]
    assert not retour.ecarts


@pytest.mark.parametrize("demande", [
    "Les cinq tentes aussi, 8 et 20. Fais-leur une place près des duvets.",
    "Nouveau lot au camping, cinq tentes à huit euros, vingt pour les vacanciers.",
    "Y manque les tentes au tableau, jen ai 5, prix 20, cout 8.",
])
def test_les_unites_viennent_du_tableau(tmp_path, demande):
    _colonne(tmp_path, demande, "", "60 %")
