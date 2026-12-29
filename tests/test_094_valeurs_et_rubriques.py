"""Des intitulés déplacés ne doivent pas échanger leurs valeurs."""
import csv

import pytest
from app.services.retouche import word
from app.services.retouche.commun import Bloc, Permis
from app.services.retouche.geste import retoucher
from docx import Document
from openpyxl import Workbook, load_workbook


@pytest.mark.parametrize(("activite", "rubrique", "autre"), [
    ("Reliure", "Dos", "Couvrure"),
    ("Orfèvrerie", "Alliage", "Poinçon"),
    ("Sérigraphie", "Support", "Encre"),
])
def test_un_passage_retrouve_ailleurs_interdit_le_rang(tmp_path, activite, rubrique, autre):
    doc = Document()
    for texte in (activite, rubrique, "Spécimen initial", autre, "Échantillon précédent", "Visa"):
        doc.add_paragraph(texte)
    source = tmp_path / "registre.docx"
    doc.save(source)
    copie = word._Copie(source, Permis())
    anciens = list(word._unites(copie.corps))
    nouveaux = [Bloc("texte", t) for t in (activite, autre, "Indigo", rubrique, "Carmin", "Visa")]
    assert not copie._meme_plan(anciens, nouveaux, [(0, 0), (3, 1), (5, 5)])
    nouveaux[1], nouveaux[3] = nouveaux[3], nouveaux[1]
    assert copie._meme_plan(anciens, nouveaux, [(0, 0), (1, 1), (3, 3), (5, 5)])


@pytest.mark.parametrize("extension", ["csv", "xlsx"])
def test_les_quantites_suivent_les_intitules_inverses(tmp_path, extension):
    source, copie = (tmp_path / f"{nom}.{extension}" for nom in ("tirages", "copie"))
    lignes = [["Série", "Affiches", "Cartons"], ["Azur", 11, 54], ["Corail", 24, 76]]
    if extension == "csv":
        source.write_text("".join(";".join(map(str, ligne)) + "\n" for ligne in lignes), encoding="utf-8")
    else:
        livre = Workbook()
        for ligne in lignes:
            livre.active.append(ligne)
        livre.save(source)
    avant = source.read_bytes()
    contenu = "| Série | Cartons | Affiches |\n|---|---|---|\n| Azur | 54 | 18 |\n| Corail | 76 | 24 |"
    retoucher("xlsx", source, contenu, copie, message="Passe le tirage Azur à 18 affiches.")
    if extension == "csv":
        lus = list(csv.reader(copie.read_text(encoding="utf-8").splitlines(), delimiter=";"))
    else:
        lus = [list(map(str, r)) for r in load_workbook(copie).active.values]
    assert lus == [lignes[0], ["Azur", "18", "54"], ["Corail", "24", "76"]]
    assert source.read_bytes() == avant


@pytest.mark.parametrize("extension", ["docx", "pptx"])
def test_la_traduction_ne_permute_pas_des_reperes_fixes(tmp_path, extension):
    from app.services.retouche.commun import NonRetouchable
    from pptx import Presentation
    from pptx.util import Cm

    source, copie = (tmp_path / f"{nom}.{extension}" for nom in ("catalogue", "copie"))
    textes = ["Catalogue", "Pièce A", "Une bague", "Pièce B", "Un collier"]
    if extension == "docx":
        doc = Document()
        for texte in textes:
            doc.add_paragraph(texte)
    else:
        doc = Presentation()
        page = doc.slides.add_slide(doc.slide_layouts[6])
        for i, texte in enumerate(textes):
            page.shapes.add_textbox(Cm(1), Cm(i + 1), Cm(5), Cm(1)).text = texte
    doc.save(source)
    with pytest.raises(NonRetouchable):
        retoucher(extension, source, "# Catalogue\n\nPièce B\n\nA necklace\n\nPièce A\n\nA ring", copie,
                  message="Traduis les descriptions en anglais.", comprise={"reprise": "traduire"})


def test_chaque_serie_du_graphique_garde_son_nom():
    from app.services.retouche.commun import Bilan
    from app.services.retouche.graphique import corriger_un_graphique, grille_du_graphique
    from pptx import Presentation
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE
    from pptx.util import Cm

    doc = Presentation()
    page = doc.slides.add_slide(doc.slide_layouts[6])
    valeurs = CategoryChartData()
    valeurs.categories = ["Brochés", "Cousus"]
    valeurs.add_series("Prêts", (30, 40))
    valeurs.add_series("Retirés", (2, 6))
    graphique = page.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Cm(1), Cm(1), Cm(10), Cm(7), valeurs).chart
    grille = [["Catégorie", "Retirés", "Prêts"], ["Brochés", "3", "30"], ["Cousus", "6", "40"]]
    corriger_un_graphique(graphique, grille, Permis(), Bilan())
    assert grille_du_graphique(graphique) == [["Catégorie", "Prêts", "Retirés"], ["Brochés", 30, 3], ["Cousus", 40, 6]]
