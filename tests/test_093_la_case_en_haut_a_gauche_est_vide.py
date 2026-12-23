"""THÉRÈSE 0.93 : un tableau croisé (« [vide] | Janvier | Février ») garde ses colonnes. La case vide en haut
à gauche était lue comme le bord du tableau, et chaque montant descendait d'une colonne."""

import os
from pathlib import Path

import pytest

os.environ.setdefault("THERESE_ENV", "test")

from app.services.file_parser import extract_text
from app.services.retouche.commun import blocs
from app.services.retouche.geste import retoucher
from docx import Document
from openpyxl import Workbook, load_workbook
from pptx import Presentation
from pptx.util import Cm

GRILLE = [["", "Janvier", "Février"], ["Atelier", "6000", "5500"], ["Cours", "9000", "8000"], ["Marché", "1500", "1100"]]


def _classeur(chemin: Path) -> None:
    classeur = Workbook()
    for rang in GRILLE:
        classeur.active.append([int(x) if x.isdigit() else x or None for x in rang])
    classeur.save(chemin)


def _word(chemin: Path) -> None:
    document = Document()
    document.add_paragraph("Prévision du premier trimestre")
    tableau = document.add_table(rows=len(GRILLE), cols=3)
    for r, rang in enumerate(GRILLE):
        for c, texte in enumerate(rang):
            tableau.cell(r, c).text = texte
    document.save(str(chemin))


def _presentation(chemin: Path) -> None:
    diaporama = Presentation()
    page = diaporama.slides.add_slide(diaporama.slide_layouts[5])
    page.shapes.title.text = "Prévision"
    tableau = page.shapes.add_table(len(GRILLE), 3, Cm(2), Cm(5), Cm(20), Cm(8)).table
    for r, rang in enumerate(GRILLE):
        for c, texte in enumerate(rang):
            tableau.cell(r, c).text = texte
    diaporama.save(str(chemin))


def _lire(chemin: Path) -> list[list[str]]:
    if chemin.suffix == ".xlsx":
        return [["" if x is None else str(x) for x in rang] for rang in load_workbook(chemin).active.iter_rows(values_only=True)]
    if chemin.suffix == ".docx":
        return [[c.text for c in rang.cells] for rang in Document(str(chemin)).tables[0].rows]
    formes = [x for page in Presentation(str(chemin)).slides for x in page.shapes if x.has_table]
    return [[c.text for c in rang.cells] for rang in formes[0].table.rows]


def _telle_que_lue(texte: str) -> str:
    return texte


def _sans_espace_devant(texte: str) -> str:
    return "\n".join(x.lstrip() for x in texte.split("\n"))


def _avec_des_tirets(texte: str) -> str:
    """« | Janvier | Février », une ligne de tirets, puis des rangs sans bord."""
    lignes = texte.split("\n")
    rang = next(r for r, x in enumerate(lignes) if "Janvier" in x)
    return "\n".join([*lignes[:rang + 1], "---|---|---", *(x for x in lignes[rang + 1:] if x.strip())]).replace("\t", " | ")


def _markdown(texte: str) -> str:
    lignes = ["| " + " | ".join(rang) + " |" for rang in GRILLE]
    debut = [x for x in texte.split("\n")[:next(r for r, x in enumerate(texte.split("\n")) if "Janvier" in x)]]
    return "\n".join([*debut, lignes[0], "|---|---|---|", *lignes[1:]])


@pytest.mark.parametrize("ecriture", [_telle_que_lue, _sans_espace_devant, _avec_des_tirets, _markdown])
@pytest.mark.parametrize(("genre", "poser"), [("xlsx", _classeur), ("docx", _word), ("pptx", _presentation)])
def test_un_seul_montant_change_et_rien_ne_glisse(tmp_path: Path, genre: str, poser, ecriture) -> None:
    source, sortie = tmp_path / f"prevision.{genre}", tmp_path / f"sortie.{genre}"
    poser(source)
    propose = ecriture(extract_text(source) or "").replace("8000", "8200")
    assert "8200" in propose
    bilan = retoucher(genre, source, propose, sortie, message="passe les cours de février à 8200")
    attendu = [[x.replace("8000", "8200") for x in rang] for rang in GRILLE]
    assert _lire(sortie) == attendu
    assert len(bilan.modifies) == 1 and not bilan.ajoutes and not bilan.retires


@pytest.mark.parametrize("texte", [
    "| Poste | Prix |\n|---|---|\n| Atelier | 60 |\n| Cours | 90 |",
    "| Poste | Prix |\n| Atelier | 60 |\n| Cours | 90 |",
    "Poste | Prix\nAtelier | 60\nCours | 90",
    "| Poste | Prix |\n|---|---|\nAtelier | 60\nCours | 90",
])
def test_un_tableau_borde_se_lit_comme_avant(texte: str) -> None:
    assert [x.lignes for x in blocs(texte)] == [[["Poste", "Prix"], ["Atelier", "60"], ["Cours", "90"]]]


def test_une_ligne_de_total_sans_nom_garde_sa_colonne() -> None:
    lu = blocs("Poste | Durée | Prix\n---|---|---\nAtelier | 2 h | 60\n | Total | 150")
    assert lu[0].lignes[-1] == ["", "Total", "150"]
