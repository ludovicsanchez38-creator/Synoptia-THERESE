"""Sur une copie du classeur, seuls les en-têtes reçoivent un nouveau style."""

from zipfile import ZipFile

import openpyxl
import pytest
from app.services.retouche import NonRetouchable
from app.services.retouche.geste import retoucher
from app.services.retouche.recoloriage import demande_de_couleur, ecrire, en_clair
from app.services.style_document import contraste
from openpyxl.styles import Font, PatternFill
from openpyxl.worksheet.table import Table

VERT = "2E7D4F"


def _tarifs(chemin, *, couleur=False):
    livre = openpyxl.Workbook()
    for nom in ("Pose", "Finitions"):
        feuille = livre.active if nom == "Pose" else livre.create_sheet()
        feuille.title = nom
        feuille.append(["Atelier des couleurs"])
        feuille.merge_cells("A1:C1")
        feuille.append(["Poste", "Durée", "Coût"])
        feuille.append(["Atelier", 3, "=B3*25"])
        feuille.append(["Chantier", 8, "=B4*25"])
        feuille["C4"].number_format = feuille["C2"].number_format = '#,##0.00" €"'
        if couleur:
            for case in (*feuille[2], feuille["A3"]):
                case.fill = PatternFill("solid", fgColor="204265")
                case.font = Font(name="Georgia", size=13, bold=True, color="FFFFFF")
    livre.save(chemin)


@pytest.mark.parametrize("message", [
    "Mets les en-têtes en vert", "Seulement les titres en vert", "Passe en vert uniquement les en-têtes",
    "Mets juste les en têtes du classeur en vert", "Mets seulement les en-têtes en vert",
    "Mets les seuls en-têtes en vert", "Mets uniquement les en-têtes du tableau en vert",
])
@pytest.mark.parametrize("couleur", [True, False])
def test_entetes_sans_changer_le_style_partage(tmp_path, message, couleur):
    source, sortie = tmp_path / "temps.xlsx", tmp_path / "copie.xlsx"
    _tarifs(source, couleur=couleur)
    donnees = source.read_bytes()
    demande = demande_de_couleur(message)
    assert demande and demande.titres and demande.seule
    rendu, _ = ecrire("xlsx", source, sortie, demande, retoucher)
    assert source.read_bytes() == donnees
    assert "2 en-têtes en vert" in en_clair(demande, rendu, None, "xlsx")
    with ZipFile(source) as avant, ZipFile(sortie) as apres:
        assert avant.namelist() == apres.namelist()
        assert {n for n in avant.namelist() if avant.read(n) != apres.read(n)} == {
            "xl/styles.xml", "xl/worksheets/sheet1.xml", "xl/worksheets/sheet2.xml"}
    for feuille in openpyxl.load_workbook(sortie):
        assert feuille["C4"].value == "=B4*25"
        assert feuille["C2"].number_format == feuille["C4"].number_format == '#,##0.00" €"'
        assert feuille["A1"].fill.patternType is None
        assert feuille["A3"].fill.fgColor.rgb[-6:] == ("204265" if couleur else "000000")
        for case in feuille[2]:
            assert case.fill.fgColor.rgb[-6:] == VERT
            assert contraste(case.font.color.rgb[-6:], VERT) >= 4.5
            if couleur:
                assert case.font.name == "Georgia" and case.font.sz == 13 and case.font.bold


def test_classeur_sans_couleur(tmp_path):
    source, sortie = tmp_path / "temps.xlsx", tmp_path / "copie.xlsx"
    _tarifs(source)
    rendu, _ = ecrire("xlsx", source, sortie, demande_de_couleur("Tout en vert"), retoucher)
    assert rendu.titres == 2
    assert openpyxl.load_workbook(sortie).active["A2"].fill.fgColor.rgb[-6:] == VERT


def test_les_vrais_tableaux_passent_avant_les_notes(tmp_path):
    source, sortie = tmp_path / "temps.xlsx", tmp_path / "copie.xlsx"
    livre = openpyxl.Workbook()
    feuille = livre.active
    feuille.append(["Document interne", "Hiver"])
    feuille.append(["Confidentiel", "Équipe"])
    feuille.append(["Libre", "Poste", "Taux", "Commentaire"])
    feuille.append([None, "Atelier", 25])
    feuille.add_table(Table(displayName="Tarifs", ref="B3:C4"))
    feuille.append(["Durée", "Coût"])
    feuille.append([5, "=A6*C4"])
    feuille.add_table(Table(displayName="Calcul", ref="A5:B6"))
    livre.save(source)
    ecrire("xlsx", source, sortie, demande_de_couleur("Les en-têtes en vert"), retoucher)
    copie = openpyxl.load_workbook(sortie).active
    assert {c.coordinate for ligne in copie for c in ligne if c.fill.patternType} == {"B3", "C3", "A5", "B5"}
    assert copie["B6"].value == "=A6*C4"


def test_recolorier_une_seconde_fois_le_dit(tmp_path):
    source, sortie = tmp_path / "temps.xlsx", tmp_path / "copie.xlsx"
    _tarifs(source)
    demande = demande_de_couleur("Les en-têtes en vert")
    ecrire("xlsx", source, sortie, demande, retoucher)
    with pytest.raises(NonRetouchable, match="déjà"):
        ecrire("xlsx", sortie, tmp_path / "bis.xlsx", demande, retoucher)
