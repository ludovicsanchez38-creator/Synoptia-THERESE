"""0.93, Plateau (passe 4) : le graphique et le tableau d'une présentation existante se corrigent sur place.

« Mets 200 heures au printemps » finissait par « colle-moi les données du graphique » ;
« ajoute une colonne » refaisait tout au gabarit, la note de l'orateur imprimée sur la
couverture, sans le dire. Données inventées.
"""
from pathlib import Path

import pytest
from app.services.file_parser import extract_text
from app.services.retouche import NonRetouchable
from app.services.retouche.commun import permis
from app.services.retouche.presentation import retoucher_presentation
from app.services.skills import get_skills_registry, init_skills
from app.services.skills.base import SkillExecuteRequest
from app.services.skills.pptx_generator import _separer_les_notes
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.util import Inches

VERT = "2F6B3A"


@pytest.fixture
def presentation(tmp_path: Path) -> Path:
    from pptx.dml.color import RGBColor

    p = Presentation()
    d = p.slides.add_slide(p.slide_layouts[5])
    d.shapes.title.text = "Entretien du parc inventé"
    d.notes_slide.notes_text_frame.text = "Remercier la mairie fictive."
    d = p.slides.add_slide(p.slide_layouts[5])
    d.shapes.title.text = "Nos prix"
    t = d.shapes.add_table(3, 3, Inches(1), Inches(2), Inches(8), Inches(2)).table
    for r, ligne in enumerate((("Site", "Passages", "Prix HT"), ("École", "18", "4 300 €"), ("Stade", "26", "7 900 €"))):
        for c, x in enumerate(ligne):
            t.cell(r, c).text = x
    d = p.slides.add_slide(p.slide_layouts[5])
    d.shapes.title.text = "Le temps passé"
    donnees = CategoryChartData()
    donnees.categories = ["Hiver", "Printemps", "Été"]
    donnees.add_series("Heures", (60, 180, 150.5))
    g = d.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(1), Inches(2), Inches(8), Inches(4), donnees).chart
    serie = g.plots[0].series[0].format.fill
    serie.solid()
    serie.fore_color.rgb = RGBColor.from_string(VERT)
    p.save(str(tmp_path / "parc.pptx"))
    return tmp_path / "parc.pptx"


TEXTE = """## Entretien du parc inventé

---

## Nos prix

| Site | Passages | Prix HT |
| --- | --- | --- |
| École | 18 | 4 300 € |
| Stade | 26 | 7 900 € |

---

## Le temps passé

| Catégorie | Heures |
| --- | --- |
| Hiver | 60 |
| Printemps | 180 |
| Été | 150,5 |

Graphique : barres ; X = Catégorie ; Y = Heures"""


def _graphique(chemin: Path):
    return next(f.chart for d in Presentation(str(chemin)).slides for f in d.shapes if f.has_chart)


def test_les_valeurs_du_graphique_se_lisent(presentation):
    lu = extract_text(presentation) or ""
    assert "Catégorie\tHeures\nHiver\t60\nPrintemps\t180\nÉté\t150,5\nGraphique : barres ; X = Catégorie ; Y = Heures" in lu
    assert "[Notes] Remercier la mairie fictive." in lu


def test_recopie_rien_ne_bouge(presentation, tmp_path):
    for texte in (TEXTE, extract_text(presentation) or ""):
        bilan = retoucher_presentation(presentation, texte, tmp_path / "s.pptx")
        assert not bilan.change() and not bilan.gardes, bilan


def test_une_valeur_du_graphique_change(presentation, tmp_path):
    bilan = retoucher_presentation(presentation, TEXTE.replace("| 180 |", "| 200 |"), tmp_path / "s.pptx", permis=permis("Mets 200 heures au printemps"))
    g = _graphique(tmp_path / "s.pptx")
    assert list(g.plots[0].series[0].values) == [60, 200, 150.5] and bilan.modifies == [("Printemps : 180", "200")]
    assert str(g.plots[0].series[0].format.fill.fore_color.rgb) == VERT, "la couleur du graphique ne bouge pas"


def test_une_categorie_de_plus_et_une_oubliee(presentation, tmp_path):
    texte = TEXTE.replace("| Hiver | 60 |\n", "").replace("| Été | 150,5 |", "| Été | 150,5 |\n| Automne | 110 |")
    bilan = retoucher_presentation(presentation, texte, tmp_path / "s.pptx", permis=permis("Ajoute l'automne, 110 heures"))
    assert [str(c) for c in _graphique(tmp_path / "s.pptx").plots[0].categories] == ["Hiver", "Printemps", "Été", "Automne"]
    assert bilan.gardes == ["graphique, « Hiver »"] and bilan.ajoutes == ["graphique, « Automne »"]


def test_un_graphique_a_dessiner_passe_par_le_gabarit(presentation, tmp_path):
    texte = TEXTE.replace("| Stade | 26 | 7 900 € |", "| Stade | 26 | 7 900 € |\n\nGraphique : barres ; X = Site ; Y = Prix HT")
    with pytest.raises(NonRetouchable) as refus:
        retoucher_presentation(presentation, texte, tmp_path / "s.pptx")
    assert refus.value.part >= 0.3, "le reçu dira que l'original n'est pas repris"


def test_une_colonne_de_plus_puis_de_moins(presentation, tmp_path):
    texte = (TEXTE.replace("| Site | Passages | Prix HT |\n| --- | --- | --- |", "| Site | Passages | Prix HT | Par passage |\n| --- | --- | --- | --- |")
             .replace("4 300 € |", "4 300 € | 238,89 € |").replace("7 900 € |", "7 900 € | 303,85 € |"))
    bilan = retoucher_presentation(presentation, texte, tmp_path / "s.pptx", permis=permis("Ajoute une colonne avec le prix par passage"))
    t = next(f for d in Presentation(str(tmp_path / "s.pptx")).slides for f in d.shapes if f.has_table)
    assert [[c.text for c in r.cells] for r in t.table.rows] == [
        ["Site", "Passages", "Prix HT", "Par passage"], ["École", "18", "4 300 €", "238,89 €"], ["Stade", "26", "7 900 €", "303,85 €"]]
    assert abs(sum(c.width for c in t.table.columns) - Inches(8)) < 10 and bilan.en_clair() == "1 ajout"
    bilan = retoucher_presentation(tmp_path / "s.pptx", TEXTE, tmp_path / "t.pptx", permis=permis("Enlève la colonne par passage"))
    t = next(f.table for d in Presentation(str(tmp_path / "t.pptx")).slides for f in d.shapes if f.has_table)
    assert [c.text for c in t.rows[1].cells] == ["École", "18", "4 300 €"] and bilan.retires == ["colonne « Par passage »"]


def test_les_notes_de_l_orateur_se_separent():
    contenu, notes = _separer_les_notes("## Accueil\nBonjour\n[Notes] Sourire.\nPuis attendre.\n\n---\n\n## Suite\n**Note de l'orateur :** ralentir\n- Note : ceci s'affiche")
    assert "Sourire" not in contenu and "attendre" not in contenu and "- Note : ceci s'affiche" in contenu
    assert sorted(notes.values()) == ["Sourire.\nPuis attendre.", "ralentir"]


async def test_la_note_de_l_orateur_ne_se_projette_pas():
    await init_skills()
    registre = get_skills_registry()
    rendu = await registre.execute("pptx-pro", SkillExecuteRequest(prompt="Une présentation du parc", title="Parc inventé"),
                                   "## Parc inventé\nProposition fictive\n[Notes] Remercier la mairie.\n\n---\n\n## Nos sites\n- École\n- Stade\n\n[Notes] Montrer le plan.\n\n---\n\n## Suite\n- Visite en mars")
    fichier = Presentation(str(registre.get_file(rendu.file_id).file_path))
    visible = " ".join(f.text_frame.text for d in fichier.slides for f in d.shapes if f.has_text_frame)
    assert "Remercier" not in visible and "Notes" not in visible and "plan" not in visible
    dites = [d.notes_slide.notes_text_frame.text for d in fichier.slides if d.has_notes_slide]
    assert dites == ["Remercier la mairie.", "Montrer le plan."]
