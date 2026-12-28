"""« Le même devis pour M. Calvet » : dans un classeur, l'adresse du premier client restait sous celle du second. Données inventées."""
from datetime import date

import pytest
from app.services.file_parser import extract_text
from app.services.retouche.geste import retoucher
from openpyxl import Workbook, load_workbook


@pytest.fixture
def devis(tmp_path):
    w = Workbook()
    f = w.active
    for rang in (["Serrurerie Fictive", None, "Client"], ["2 rue des Forges, 18000 Bourges", None, "Mme Nora Jallet"], [None, None, "14 allée des Ormes, 18230 Saint-Doulchard"], [],
                 ["Devis n°", "2027-31", None, date(2027, 1, 11)], [], ["Ouvrage", "Qté", "PU HT", "Total HT"], ["Porte blindée", 1, 1450, "=B8*C8"], ["Pose", 6, 52, "=B9*C9"],
                 ["Total", None, None, "=SUM(D8:D9)"]):
        f.append(rang)
    w.save(tmp_path / "devis.xlsx")
    return tmp_path / "devis.xlsx"


@pytest.mark.parametrize("reprise", ["autre_destinataire", "corriger"])
def test_rien_ne_reste_du_premier_client(tmp_path, devis, reprise):
    neuf = extract_text(devis).replace("Mme Nora Jallet", "M. Yvan Calvet").replace("14 allée des Ormes, 18230 Saint-Doulchard", "7 impasse du Lavoir, 18100 Vierzon").replace("2027-31", "2027-32")
    bilan = retoucher("xlsx", devis, neuf, tmp_path / "c.xlsx", message="Le même devis pour Yvan Calvet, 7 impasse du Lavoir à Vierzon, numéro 32.", comprise={"reprise": reprise})
    f = load_workbook(tmp_path / "c.xlsx").active
    assert [f["C2"].value, f["C3"].value, f["B5"].value] == ["M. Yvan Calvet", "7 impasse du Lavoir, 18100 Vierzon", "2027-32"]
    assert f.max_row == 10 and f["D10"].value == "=SUM(D8:D9)" and "Ormes" not in extract_text(tmp_path / "c.xlsx") and not bilan.gardes


def test_une_ligne_oubliee_ne_se_fait_pas_ecraser(tmp_path, devis):
    """Le modèle oublie « Pose » en ajoutant « Serrure » au même endroit : ce n'est pas la même ligne."""
    neuf = extract_text(devis).replace("Pose | 6 | 52 | 312", "Serrure | 2 | 95 | 190")
    bilan = retoucher("xlsx", devis, neuf, tmp_path / "c.xlsx", message="Ajoute deux serrures à 95 €.", comprise={"reprise": "corriger"})
    noms = [load_workbook(tmp_path / "c.xlsx").active.cell(r, 1).value for r in range(8, 12)]
    assert "Pose" in noms and "Serrure" in noms and bilan.gardes
