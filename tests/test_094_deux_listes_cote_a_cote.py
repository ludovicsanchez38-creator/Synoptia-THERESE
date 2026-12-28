"""« Ce qu'on me doit », une colonne vide, « Ce que je dois » : une ligne ajoutée à l'une s'écrivait par-dessus l'autre, et la surface d'une fiche de
débit passait de 11,5 à 17 m². La carte accusait la réponse : « c'est le fichier qui fait foi ». Données inventées."""
from pathlib import Path
from zipfile import ZipFile

import pytest
from app.services.file_parser import extract_text
from app.services.retouche.geste import retoucher
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

EUR = '#,##0.00\\ "€"'
FOND = PatternFill("solid", fgColor="E3EFE8")


def _ecrire(f, ligne: int, colonne: int, valeurs) -> None:
    for c, v in enumerate(valeurs, colonne):
        case = f.cell(ligne, c, v)
        if isinstance(v, int | float) or (isinstance(v, str) and v.startswith("=")):
            case.number_format = EUR


@pytest.fixture
def comptes(tmp_path: Path) -> Path:
    """Cinq factures à gauche, trois achats à droite, chaque total sous sa liste."""
    w = Workbook()
    f = w.active
    f.title = "Mars"
    _ecrire(f, 1, 1, ["N°", "Client", "Montant", "Réglé", None, "Fournisseur", "Montant", "Réglé"])
    for r, x in enumerate((["A-1", "Mme Roux", 120, "oui"], ["A-2", "M. Sorel", 340, "non"], ["A-3", "Café Fictif", 95, "non"], ["A-4", "Mme Tanguy", 410, "oui"], ["A-5", "M. Ubald", 60, "non"]), 2):
        _ecrire(f, r, 1, x)
    for r, x in enumerate((["Grossiste Fictif", 210, "oui"], ["Transport Nord", 48, "non"], ["Papeterie", 22, "non"]), 2):
        _ecrire(f, r, 6, x)
    _ecrire(f, 7, 1, ["Total", None, "=SUM(C2:C6)"])
    _ecrire(f, 8, 1, ["Reste dû", None, '=SUMIF(D2:D6,"non",C2:C6)'])
    _ecrire(f, 5, 6, ["Total", "=SUM(G2:G4)"])
    _ecrire(f, 6, 6, ["Reste à payer", '=SUMIF(H2:H4,"non",G2:G4)'])
    for case in (f["A7"], f["C7"], f["F5"], f["G5"]):
        case.font, case.fill = Font(bold=True), FOND
    liste = DataValidation(type="list", formula1='"oui,non"')
    liste.add("D2:D6")
    liste.add("H2:H4")
    f.add_data_validation(liste)
    w.save(tmp_path / "comptes.xlsx")
    return tmp_path / "comptes.xlsx"


def _colonnes(chemin: Path, premiere: str, derniere: str) -> list[list]:
    f = load_workbook(chemin).active
    return [[c.value for c in rang] for rang in f[f"{premiere}1:{derniere}{f.max_row}"]]


def _grille(source: Path) -> list[list[str]]:
    return [x.split(" | ") for x in extract_text(source).split("\n") if " | " in x]


def _texte(grille: list[list[str]]) -> str:
    return "\n".join(["| " + " | ".join(grille[0]) + " |", "|" + " --- |" * len(grille[0]), *("| " + " | ".join(x) + " |" for x in grille[1:])])


def test_un_achat_de_plus_a_droite(tmp_path, comptes):
    g = _grille(comptes)
    droite = [x[5:] for x in g]
    droite[4:4] = [["Quincaillerie", "35,50 €", "non"]]
    g = [x[:5] + y for x, y in zip(g, droite, strict=False)]
    gauche = _colonnes(comptes, "A", "D")
    bilan = retoucher("xlsx", comptes, _texte(g), tmp_path / "c.xlsx", message="Ajoute la quincaillerie, 35,50 €, pas réglée.", comprise={"reprise": "corriger"})
    assert _colonnes(tmp_path / "c.xlsx", "A", "D") == gauche, "la liste d'à côté n'a pas bougé d'une case"
    assert [x for x in _colonnes(tmp_path / "c.xlsx", "F", "H") if x[0]][4:] == [
        ["Quincaillerie", 35.5, "non"], ["Total", "=SUM(G2:G5)", None], ["Reste à payer", '=SUMIF(H2:H5,"non",G2:G5)', None]]
    f = load_workbook(tmp_path / "c.xlsx").active
    assert f["F6"].font.b and f["F6"].fill.fgColor.rgb[-6:] == "E3EFE8" and not f["F5"].font.b
    assert sorted(str(f.data_validations.dataValidation[0].sqref).split()) == ["D2:D6", "H2:H5"] and not bilan.ecarts
    assert len(bilan.ajoutes) == 1 and "Quincaillerie" in bilan.ajoutes[0]


def test_une_facture_de_moins_a_gauche(tmp_path, comptes):
    g = _grille(comptes)
    gauche = [x[:5] for x in g if x[0] != "A-2"] + [[""] * 5]
    droite = _colonnes(comptes, "F", "H")
    retoucher("xlsx", comptes, _texte([x + y[5:] for x, y in zip(gauche, g, strict=True)]), tmp_path / "c.xlsx", message="Sorel a annulé.",
              comprise={"reprise": "corriger", "a_retirer": ["A-2 M. Sorel"]})
    assert _colonnes(tmp_path / "c.xlsx", "F", "H")[:6] == droite[:6]
    restes = [x for x in _colonnes(tmp_path / "c.xlsx", "A", "D") if x[0]]
    assert [x[0] for x in restes] == ["N°", "A-1", "A-3", "A-4", "A-5", "Total", "Reste dû"] and restes[-1][2] == '=SUMIF(D2:D5,"non",C2:C5)'


def test_les_resultats_ecrits_dans_le_fichier_sont_justes(tmp_path, comptes):
    g = _grille(comptes)
    g.insert(6, ["A-6", "Lycée Fictif", "500,00 €", "non", "", "", "", ""])
    retoucher("xlsx", comptes, _texte(g), tmp_path / "c.xlsx", message="Ajoute le lycée, 500 €.", comprise={"reprise": "corriger"})
    f = load_workbook(tmp_path / "c.xlsx", data_only=True).active
    assert (f["C8"].value, f["C9"].value, f["G5"].value, f["G6"].value) == (1525, 995, 280, 70)
    with ZipFile(tmp_path / "c.xlsx") as archive:
        cases = archive.read("xl/worksheets/sheet1.xml").decode().split('<c r="')[1:]
    adresses = [x.split('"')[0] for x in cases]
    assert len(adresses) == len(set(adresses)), "aucune case écrite deux fois"


@pytest.fixture
def adherents(tmp_path: Path) -> Path:
    """Un seul tableau, aéré par une colonne vide : chaque ligne est la même personne des deux côtés."""
    w = Workbook()
    f = w.active
    _ecrire(f, 1, 1, ["Nom", "Téléphone", None, "Cours", "Payé"])
    for r, x in enumerate((["Mme Barbe", "0600000021", None, "Lundi", 120], ["M. Coste", "0600000022", None, "Jeudi", 240], ["Mme Dorat", "0600000023", None, "Samedi", 80]), 2):
        _ecrire(f, r, 1, x)
    _ecrire(f, 5, 1, ["Total", None, None, None, "=SUM(E2:E4)"])
    w.save(tmp_path / "club.xlsx")
    return tmp_path / "club.xlsx"


def test_une_personne_part_avec_toute_sa_ligne(tmp_path, adherents):
    g = [x for x in _grille(adherents) if x[0] != "M. Coste"]
    retoucher("xlsx", adherents, _texte(g), tmp_path / "c.xlsx", message="M. Coste arrête.", comprise={"reprise": "corriger", "a_retirer": ["M. Coste"]})
    assert _colonnes(tmp_path / "c.xlsx", "A", "E")[1:4] == [["Mme Barbe", "0600000021", None, "Lundi", 120], ["Mme Dorat", "0600000023", None, "Samedi", 80], ["Total", None, None, None, "=SUM(E2:E3)"]]


def test_une_personne_sans_telephone_ne_decale_personne(tmp_path, adherents):
    g = _grille(adherents)
    g.insert(2, ["M. Brun", "", "", "Mardi", "60,00 €"])
    retoucher("xlsx", adherents, _texte(g), tmp_path / "c.xlsx", message="Ajoute M. Brun, le mardi, 60 €.", comprise={"reprise": "corriger"})
    assert _colonnes(tmp_path / "c.xlsx", "A", "E")[2:4] == [["M. Brun", None, None, "Mardi", 60], ["M. Coste", "0600000022", None, "Jeudi", 240]]


def test_une_colonne_de_plus_sous_un_bandeau_fusionne(tmp_path):
    """« Eau chaude », fusionné sur toute la largeur, se lit autant de fois que de colonnes : il passait pour l'en-tête dès qu'une colonne s'ajoutait."""
    w = Workbook()
    f = w.active
    _ecrire(f, 1, 1, ["Poste", "Qté", "PU HT"])
    _ecrire(f, 2, 1, ["Gros œuvre"])
    f.merge_cells("A2:C2")
    _ecrire(f, 3, 1, ["Dalle", 12, 45])
    _ecrire(f, 4, 1, ["Mur", 8, 90])
    w.save(tmp_path / "s.xlsx")
    g = [x + [y] for x, y in zip(_grille(tmp_path / "s.xlsx"), ["Total HT", "", "=B3*C3", "=B4*C4"], strict=True)]
    retoucher("xlsx", tmp_path / "s.xlsx", _texte(g), tmp_path / "c.xlsx", message="Ajoute le total.", comprise={"reprise": "corriger"})
    f = load_workbook(tmp_path / "c.xlsx").active
    assert [f.cell(r, 4).value for r in range(1, 5)] == ["Total HT", None, "=B3*C3", "=B4*C4"] and f.max_row == 4


@pytest.mark.parametrize("droite", [("Soir", "Heures"), ("État", "Date")], ids=["mêmes titres", "un mot de total"])
def test_un_planning_aere_garde_ses_deux_moities_ensemble(tmp_path, droite):
    """« Heures » le matin et le soir, « Acompte versé » dans une colonne : rien ne dit que ce sont deux listes. Dimanche s'en va en entier."""
    w = Workbook()
    f = w.active
    _ecrire(f, 1, 1, ["Jour", "Matin", "Heures", None, *droite])
    lignes = [["Lundi", "Zoé", 4, None, "Acompte versé", 3], ["Mardi", "Paul", 4, None, "Solde reçu", 4], ["Dimanche", "Ida", 3, None, "Acompte versé", 2], ["Samedi", "Luc", 5, None, None, None]]
    for r, x in enumerate(lignes, 2):
        _ecrire(f, r, 1, x)
    _ecrire(f, 6, 1, ["Total", None, "=SUM(C2:C5)", None, None, "=SUM(F2:F5)"])
    w.save(tmp_path / "s.xlsx")
    g = [x for x in _grille(tmp_path / "s.xlsx") if x[0] != "Dimanche"]
    retoucher("xlsx", tmp_path / "s.xlsx", _texte(g), tmp_path / "c.xlsx", message="Fermé le dimanche.", comprise={"reprise": "corriger", "a_retirer": ["Dimanche Ida"]})
    assert _colonnes(tmp_path / "c.xlsx", "A", "F")[1:5] == [lignes[0], lignes[1], lignes[3], ["Total", None, "=SUM(C2:C4)", None, None, "=SUM(F2:F4)"]]


def test_un_total_ne_perd_pas_son_intitule(tmp_path):
    """Quand rien ne permet de placer la ligne, la retouche s'arrête : « Traverse » écrit sur « Sous-total » gardait la somme dessous."""
    from app.services.retouche import NonRetouchable

    w = Workbook()
    f = w.active
    _ecrire(f, 1, 1, ["Pièce", "Surface"])
    for r, x in enumerate((["Montant", 2.8], ["Tablette", 2.7], ["Sous-total", "=SUM(B2:B3)"]), 2):
        _ecrire(f, r, 1, x)
    w.save(tmp_path / "s.xlsx")
    with pytest.raises(NonRetouchable, match="intitulé"):
        retoucher("xlsx", tmp_path / "s.xlsx", "| Pièce | Surface |\n| --- | --- |\n| Montant | 2,8 |\n| Tablette | 2,7 |\n| Traverse | 5,5 |", tmp_path / "c.xlsx",
                  message="Ajoute une traverse.", comprise={"reprise": "corriger"})
    bilan = retoucher("xlsx", tmp_path / "s.xlsx", "| Pièce | Surface |\n| --- | --- |\n| Montant | 2,8 |\n| Tablette | 2,7 |\n| Ensemble | 5,5 |", tmp_path / "c.xlsx",
                      message="Écris Ensemble à la place de Sous-total.", comprise={"reprise": "corriger"})
    assert load_workbook(tmp_path / "c.xlsx").active["A4"].value == "Ensemble" and len(bilan.modifies) == 1
