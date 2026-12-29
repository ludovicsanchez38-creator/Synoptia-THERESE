"""Le nouveau prix coïncide avec l'ancien total, recopié sans le recalculer."""

import pytest
from app.services.file_parser import extract_text
from app.services.retouche.geste import retoucher
from openpyxl import Workbook, load_workbook


@pytest.mark.parametrize(("nom", "message"), [
    ("Feutre", "Le feutre passe à 81 €."),
    ("Bol", "Corrige le prix du bol, mets 81 €."),
    ("Tresse", "La tresse vaut maintenant 81 euros, adapte le total."),
])
def test_la_somme_reste_une_somme(tmp_path, nom, message):
    w = Workbook()
    f = w.active
    f.append(["Article", "Tarif"])
    f.append([nom, 38])
    f.append(["Port", 43])
    f.append(["Sous-total", "=SUM(B2:B3)"])
    src, dst = tmp_path / "caisse.xlsx", tmp_path / "copie.xlsx"
    w.save(src)
    proposition = extract_text(src).replace("38", "81")
    bilan = retoucher("xlsx", src, proposition, dst, message=message, comprise={"reprise": "corriger"})
    assert load_workbook(dst).active["B4"].value == "=SUM(B2:B3)"
    assert load_workbook(dst, data_only=True).active["B4"].value == 124
    assert len(bilan.modifies) == 1 and "124" in bilan.suivis_en_clair()
