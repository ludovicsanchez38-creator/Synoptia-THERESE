"""THÉRÈSE 0.93 : de vrais classeurs relus avec leur propre texte. Rien n'a été demandé pour ces cases,
rien n'y change : ni « 1 500 € » tapé en toutes lettres, ni une date avec son heure, ni un téléphone."""

import os
from datetime import datetime
from pathlib import Path

import pytest

os.environ.setdefault("THERESE_ENV", "test")

from app.services.file_parser import extract_text
from app.services.retouche.geste import retoucher
from openpyxl import Workbook, load_workbook


def _classeur(chemin: Path) -> Path:
    classeur = Workbook()
    feuille = classeur.active
    feuille.title = "Demandes"
    feuille.append(["Reçue le", "Nom", "Téléphone", "Budget", "Part"])
    for jour, nom, telephone, budget, part in (
        (datetime(2026, 11, 3, 20, 13, 4), "Atelier Pinchon", "+33600000001", "1 500 €", "100%"),
        (datetime(2026, 11, 5, 9, 31, 56), "Garage Morin", "+33600000002", "800 €", "0%"),
        (datetime(2026, 11, 9, 14, 2, 0), "Épicerie Sauvan", "+33600000003", "3 €", "12,5 %"),
    ):
        feuille.append([jour, nom, telephone, budget, part])
        feuille.cell(feuille.max_row, 1).number_format = "yyyy-mm-dd hh:mm"
        feuille.cell(feuille.max_row, 3).number_format = "@"
    classeur.save(chemin)
    return chemin


def _cases(chemin: Path) -> dict[str, object]:
    return {c.coordinate: c.value for ligne in load_workbook(chemin).active.iter_rows() for c in ligne}


@pytest.fixture
def source(tmp_path: Path) -> Path:
    return _classeur(tmp_path / "demandes.xlsx")


def _retouche(source: Path, tmp_path: Path, ancien: str = "", neuf: str = "", message: str = "relis ce tableau"):
    texte = extract_text(source) or ""
    assert ancien in texte
    bilan = retoucher("xlsx", source, texte.replace(ancien, neuf, 1) if ancien else texte, tmp_path / "sortie.xlsx", message=message)
    return bilan, _cases(tmp_path / "sortie.xlsx")


def test_un_classeur_rendu_tel_quel_ne_change_pas(source: Path, tmp_path: Path) -> None:
    bilan, apres = _retouche(source, tmp_path)
    assert not bilan.modifies
    assert apres == _cases(source)


def test_une_heure_corrigee_reste_une_date(source: Path, tmp_path: Path) -> None:
    bilan, apres = _retouche(source, tmp_path, "2026-11-05 09:31:56", "2026-11-05 10:45:00", "la demande du garage est arrivée à 10 h 45")
    assert apres["A3"] == datetime(2026, 11, 5, 10, 45)
    assert [z for _, z in bilan.modifies] == ["05/11/2026 10:45"]
    assert {c: v for c, v in apres.items() if c != "A3"} == {c: v for c, v in _cases(source).items() if c != "A3"}


def test_un_telephone_corrige_garde_son_plus(source: Path, tmp_path: Path) -> None:
    _, apres = _retouche(source, tmp_path, "+33600000002", "+33600000009", "le garage a changé de numéro, c'est le +33600000009")
    assert apres["C3"] == "+33600000009"


def test_un_budget_corrige_se_lit_toujours_en_euros(source: Path, tmp_path: Path) -> None:
    _, apres = _retouche(source, tmp_path, "800 €", "950 €", "le budget du garage passe à 950 €")
    assert apres["D3"] in (950, "950 €")
    assert apres["D2"] == "1 500 €"


def test_une_demande_ajoutee_garde_l_heure_et_le_telephone(source: Path, tmp_path: Path) -> None:
    texte = (extract_text(source) or "").rstrip()
    derniere = next(x for x in texte.splitlines() if "Sauvan" in x)
    neuve = (derniere.replace("2026-11-09 14:02:00", "2026-11-12 08:15:00").replace("Épicerie Sauvan", "Fleurs Bertin")
             .replace("+33600000003", "+33600000004").replace("3 €", "450 €"))
    retoucher("xlsx", source, texte.replace(derniere, f"{derniere}\n{neuve}"), tmp_path / "sortie.xlsx",
              message="ajoute la demande de Fleurs Bertin du 12 novembre à 8 h 15, +33600000004, 450 €")
    apres = _cases(tmp_path / "sortie.xlsx")
    assert (apres["A5"], apres["B5"], apres["C5"]) == (datetime(2026, 11, 12, 8, 15), "Fleurs Bertin", "+33600000004")
