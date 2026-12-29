"""Des listes qui reprennent après un blanc, parfois avec des colonnes permutées."""

from collections import Counter

import pytest
from app.services.file_parser import extract_text
from app.services.retouche.geste import retoucher
from app.services.style_document import mots_a_colorer
from openpyxl import Workbook, load_workbook


@pytest.mark.parametrize(("metier", "message"), [
    ("Lutherie", "Surligne les clients qui doivent encore payer."),
    ("Gravure", "Mets en rouge tous les impayés de mes ventes."),
    ("Vannerie", "Fais ressortir les retards de paiement dans les listes."),
])
@pytest.mark.parametrize("largeur", [1, 2])
@pytest.mark.parametrize("blanc", [True, False])
def test_chaque_nom_et_son_etat_sur_la_meme_ligne(tmp_path, metier, message, largeur, blanc):
    w = Workbook()
    f = w.active
    f.append([metier])
    voulus = []
    cases = set()
    for i in range(6):
        r = 2 + i * (4 + blanc)
        for k in range(largeur):
            c = 1 + 4 * k
            f.cell(r, c, f"Lot {i} série {k}")
            f.merge_cells(start_row=r, end_row=r, start_column=c, end_column=c + 2)
            f.cell(r + 1, c, "Nom")
            f.cell(r + 1, c + 1 + i % 2, "Prix")
            f.cell(r + 1, c + 2 - i % 2, "Acquitté")
            for j in range(2):
                nom = f"Personne {i}{k}{j}"
                f.cell(r + 2 + j, c, nom)
                f.cell(r + 2 + j, c + 1 + i % 2, 20 + i)
                du = j == k
                f.cell(r + 2 + j, c + 2 - i % 2, "non" if du else "oui")
                if du:
                    voulus.append(nom)
                    cases.update((r + 2 + j, c + b) for b in range(3))
    source, copie = tmp_path / "carnet.xlsx", tmp_path / "copie.xlsx"
    w.save(source)
    original = source.read_bytes()
    texte = extract_text(source)
    mot = {"colonne": "Acquitté", "valeur": "non", "couleur": "rouge", "surligner": True}
    bilan = retoucher("xlsx", source, texte, copie, message=message, passages=mots_a_colorer([mot], "xlsx"), comprise={"reprise": "corriger"})
    assert extract_text(copie) == texte
    assert Counter(bilan.aspects) == Counter(voulus)
    assert {(c.row, c.column) for ligne in load_workbook(copie).active for c in ligne if c.fill.fgColor.rgb == "00C2282D"} == cases
    assert source.read_bytes() == original
