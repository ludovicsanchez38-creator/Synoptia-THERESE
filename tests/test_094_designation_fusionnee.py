"""Des intitulés élargis sous un en-tête fusionné. Les coordonnées du client sont aussi sur ces colonnes."""

import pytest
from app.services.file_parser import extract_text
from app.services.retouche.geste import retoucher
from openpyxl import Workbook, load_workbook


@pytest.mark.parametrize(("article", "message"), [
    ("Sillet", "Ajoute un sillet avant la dernière ligne."),
    ("Cahier", "Il manque le cahier à 15 € entre les deux."),
    ("Béret", "Mets aussi le béret à 15 € après la première ligne."),
])
def test_la_designation_garde_la_place_de_son_titre(tmp_path, article, message):
    w = Workbook()
    f = w.active
    f.append(["Client", "Nadia"])
    f.append([])
    f.append(["Désignation", None, "Quantité", "Prix", "Montant"])
    f.append(["Première ligne", None, 2, 30, "=C4*D4"])
    f.append(["Dernière ligne", None, 1, 21, "=C5*D5"])
    f.append(["Total", None, None, None, "=SUM(E4:E5)"])
    for r in (3, 4, 5):
        f.merge_cells(f"A{r}:B{r}")
    source, copie = tmp_path / "bon.xlsx", tmp_path / "copie.xlsx"
    w.save(source)
    texte = extract_text(source).replace("Dernière ligne", f"{article} |  | 1 | 15 | 15\nDernière ligne", 1)
    retoucher("xlsx", source, texte, copie, message=message, comprise={"reprise": "corriger"})
    f = load_workbook(copie).active
    assert (f["A5"].value, f["E5"].value, f["E7"].value) == (article, "=C5*D5", "=SUM(E4:E6)")
    assert {str(m) for m in f.merged_cells.ranges} == {"A3:B3", "A4:B4", "A5:B5", "A6:B6"}
    assert load_workbook(copie, data_only=True).active["E7"].value == 96
