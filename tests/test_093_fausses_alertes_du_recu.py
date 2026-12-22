"""0.93 (Plateau, passe 7) : sous un classeur juste, « la réponse annonce 65 €, que le fichier ne contient pas » (la case dit « 65 € HT de
l'heure ») et « Yanis, 107,5 et non 0 », pour une ligne que le modèle avait seulement comptée trois rangs plus bas."""
import openpyxl
import pytest
from app.services.file_parser import extract_text
from app.services.retouche.annonce import montants_absents
from app.services.retouche.classeur import _meme_calcul_decale
from app.services.retouche.geste import retoucher


@pytest.fixture
def heures(tmp_path):
    w = openpyxl.Workbook()
    f = w.active
    f.title = "Pièces"
    for ligne in (["Main d'œuvre : 65 € HT de l'heure.", None, None], [None] * 3, ["Pièce", "Prix HT", "Stock"], ["Batterie", 118, 2], ["Filtre", 15.18, 18]):
        f.append(ligne)
    g = w.create_sheet("Heures")
    for ligne in (["Mécanicien", "S49", "S50", "Total"], ["Yanis", 35, 37.5, "=SUM(B2:C2)"], ["Coralie", 35, 39, "=SUM(B3:C3)"]):
        g.append(ligne)
    w.save(tmp_path / "pieces.xlsx")
    return tmp_path / "pieces.xlsx"


def test_un_montant_ecrit_dans_une_phrase_est_bien_dans_le_fichier(heures, tmp_path):
    contenu = extract_text(heures).rstrip().replace("Filtre | 15.18 | 18", "Filtre | 15.18 | 18\nBalais | 18.8 | 12")
    assert "Balais" in contenu
    bilan = retoucher("xlsx", heures, contenu, tmp_path / "s.xlsx", message="ajoute une ligne : balais, 18,80 €, 12 en stock")
    assert montants_absents("La main d'œuvre reste à 65 € HT. Je vise 99,00 € de marge.", "", bilan) == ["99,00 €"]


def test_une_formule_comptee_trois_lignes_plus_bas_ne_dit_rien_d_autre():
    assert _meme_calcul_decale("=SUM(B5:D5)", "=SUM(B2:D2)") and _meme_calcul_decale("=C7*$D$9", "=C5*$D$7")
    assert not _meme_calcul_decale("=SUM(B2:D9)", "=SUM(B2:D7)") and not _meme_calcul_decale("=C5*1.1", "=C5*1.2")
