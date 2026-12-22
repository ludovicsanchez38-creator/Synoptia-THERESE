"""0.93, chasse « retouche » : la présentation d'une entreprise, retouchée sans rien y imprimer de trop.

Note du présentateur sur deux lignes, case de tableau sur deux paragraphes, retour à la ligne
dans une forme, barres et courbe sur le même graphique, pied de page posé sur chaque
diapositive : chacun sortait faux. Données inventées.
"""
import copy
import re
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import openpyxl
import pytest
from app.services.file_parser import extract_text
from app.services.retouche.commun import permis
from app.services.retouche.presentation import retoucher_presentation
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.opc.package import Part
from pptx.opc.packuri import PackURI
from pptx.oxml import parse_xml
from pptx.oxml.ns import qn
from pptx.util import Inches

_C = 'xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart"'


def _pied(diapo, numero):
    for place in diapo.slide_layout.placeholders:
        if place.placeholder_format.idx in (11, 12):
            forme = copy.deepcopy(place.element)
            corps = forme.find(qn("p:txBody"))
            for p in corps.findall(qn("a:p")):
                corps.remove(p)
            texte = "Menuiserie Fictive" if place.placeholder_format.idx == 11 else str(numero)
            corps.append(parse_xml(f'<a:p xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><a:r><a:t>{texte}</a:t></a:r></a:p>'))
            diapo.shapes._spTree.append(forme)


@pytest.fixture
def presentation(tmp_path: Path) -> Path:
    p = Presentation()
    s = p.slides.add_slide(p.slide_layouts[1])
    s.shapes.title.text, s.placeholders[1].text_frame.text = "Notre offre", "Six semaines de travaux"
    s.placeholders[1].text_frame.add_paragraph().text = "Garantie de dix ans"
    s.notes_slide.notes_text_frame.text = "Insister sur le délai.\nNe pas parler du retard de Volx."
    _pied(s, 1)
    s = p.slides.add_slide(p.slide_layouts[1])
    s.shapes.title.text, s.placeholders[1].text_frame.text = "Horaires", "Du lundi au jeudi"
    _pied(s, 2)
    s = p.slides.add_slide(p.slide_layouts[5])
    s.shapes.title.text = "Ce que nous changeons"
    t = s.shapes.add_table(2, 2, Inches(1), Inches(2), Inches(7), Inches(1)).table
    for (r, c), x in {(0, 0): "Constat", (0, 1): "Décision", (1, 0): "Huit semaines\nObjectif : six", (1, 1): "Embaucher un poseur\nCommander en janvier"}.items():
        t.cell(r, c).text = x
    _pied(s, 3)
    s = p.slides.add_slide(p.slide_layouts[5])
    s.shapes.title.text = "Étapes"
    b = s.shapes.add_textbox(Inches(1), Inches(2), Inches(3), Inches(1))
    b.text_frame.paragraphs[0].text = "11 janvier\vRelevé de cotes"
    s = p.slides.add_slide(p.slide_layouts[5])
    s.shapes.title.text = "Marge"
    d = CategoryChartData(number_format="0%")
    d.categories = ["T1", "T2"]
    d.add_series("Ventes", (86000, 104500), "#,##0")
    d.add_series("Marge", (0.31, 0.34))
    espace = s.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(1), Inches(2), Inches(7), Inches(4), d).chart._chartSpace
    barres = espace.find(".//" + qn("c:barChart"))
    serie = barres.findall(qn("c:ser"))[1]
    for x in serie.findall(qn("c:invertIfNegative")):
        serie.remove(x)
    courbe = parse_xml(f'<c:lineChart {_C}><c:grouping val="standard"/><c:varyColors val="0"/><c:marker val="1"/><c:axId val="51"/><c:axId val="52"/></c:lineChart>')
    courbe.insert(2, serie)
    barres.addnext(courbe)
    p.save(tmp_path / "bilan.pptx")
    return tmp_path / "bilan.pptx"


def _markdown(texte: str) -> str:
    """Ce qu'un modèle récrit : un titre par diapositive, et chaque ligne de l'original."""
    return re.sub(r"--- Diapositive \d ---\n", "---\n## ", texte).replace("\t", " | ")


def _tout(chemin: Path) -> list[str]:
    lus = []
    for d in Presentation(str(chemin)).slides:
        lus += [p.text for f in d.shapes if f.has_text_frame for p in f.text_frame.paragraphs]
        lus += [p.text for f in d.shapes if f.has_table for r in f.table.rows for c in r.cells for p in c.text_frame.paragraphs]
        lus += [f"{x.name} {v}" for f in d.shapes if f.has_chart for t in f.chart.plots for x in t.series for v in x.values]
        lus += [f"note {p.text}" for p in d.notes_slide.notes_text_frame.paragraphs] if d.has_notes_slide else []
    return lus


@pytest.mark.parametrize("ecrire", [str, _markdown])
def test_relue_telle_quelle_elle_ne_bouge_pas(presentation, tmp_path, ecrire):
    bilan = retoucher_presentation(presentation, ecrire(extract_text(presentation) or ""), tmp_path / "s.pptx")
    assert not bilan.change() and not bilan.gardes, bilan
    assert _tout(tmp_path / "s.pptx") == _tout(presentation)


@pytest.mark.parametrize("ecrire", [str, _markdown])
@pytest.mark.parametrize(("avant", "apres", "ecrit"), [
    ("Six semaines", "Sept semaines", None),
    ("retard de Volx", "retard de Peipin", None),  # la seconde ligne d'une note
    ("Commander en janvier", "Commander en février", None),  # le second paragraphe d'une case
    ("Objectif : six", "Objectif : sept", None),
    ("Relevé de cotes", "Prise de cotes", None),  # après un retour dans le même paragraphe
    ("34 %", "36 %", ("Marge 0.34", "Marge 0.36")),  # la courbe d'un graphique combiné
    ("104500", "110000", ("Ventes 104500.0", "Ventes 110000.0")),
])
def test_un_mot_change_ou_qu_il_soit(presentation, tmp_path, ecrire, avant, apres, ecrit):
    texte = extract_text(presentation) or ""
    assert avant in texte
    bilan = retoucher_presentation(presentation, ecrire(texte.replace(avant, apres)), tmp_path / "s.pptx", permis=permis("change ce mot"))
    x, y = ecrit or (avant, apres)
    assert _tout(tmp_path / "s.pptx") == [t.replace(x, y) for t in _tout(presentation)]
    assert len(bilan.modifies) == 1 and not bilan.ajoutes and not bilan.gardes, bilan


def test_un_pourcentage_du_graphique_garde_son_format(presentation, tmp_path):
    texte = (extract_text(presentation) or "").replace("34 %", "36 %")
    retoucher_presentation(presentation, texte, tmp_path / "s.pptx")
    graphique = next(f.chart for d in Presentation(str(tmp_path / "s.pptx")).slides for f in d.shapes if f.has_chart)
    formats = [x.text for x in graphique._chartSpace.iter(qn("c:formatCode"))]
    assert formats.count("0%") == 1 and formats.count("#,##0") == 1
    donnees = openpyxl.load_workbook(BytesIO(graphique.part.chart_workbook.xlsx_part.blob)).active
    assert donnees["C3"].value == 0.36  # « Modifier les données » dans PowerPoint montre la même valeur


def test_le_pied_oublie_par_le_modele_reste_sur_chaque_diapositive(presentation, tmp_path):
    texte = _markdown(extract_text(presentation) or "").replace("Garantie de dix ans\n", "").replace("Menuiserie Fictive\n", "").replace("Menuiserie Fictive", "")
    bilan = retoucher_presentation(presentation, texte, tmp_path / "s.pptx", permis=permis("Enlève la garantie"))
    assert bilan.retires == ["Garantie de dix ans"] and not bilan.gardes
    assert _tout(tmp_path / "s.pptx").count("Menuiserie Fictive") == 3


@pytest.mark.parametrize("corps", ["- Un devis\n- Un planning", "| Travaux | Semaines |\n| --- | --- |\n| Volets | 4 |"])
def test_une_diapositive_de_plus_malgre_le_pied(presentation, tmp_path, corps):
    texte = _markdown(extract_text(presentation) or "") + f"\n\n---\n## La suite\n{corps}"
    bilan = retoucher_presentation(presentation, texte, tmp_path / "s.pptx", permis=permis("Ajoute une diapositive à la fin"))
    diapos = list(Presentation(str(tmp_path / "s.pptx")).slides)
    lus = [f.text_frame.text for f in diapos[-1].shapes if f.has_text_frame]
    assert len(diapos) == 6 and bilan.ajoutes == ["diapositive « La suite »"] and lus[0] == "La suite" and "Menuiserie Fictive" in lus
    tableaux = [f.table for f in diapos[-1].shapes if f.has_table]
    assert ("Un devis\nUn planning" in lus) if corps.startswith("-") else (tableaux and tableaux[0].cell(1, 0).text == "Volets")


def test_un_grand_chiffre_et_son_libelle_recrits_sur_une_ligne(tmp_path):
    """« 42 » en grand, « portes posées » dessous : la diapositive affichait « 42 45 portes posées »."""
    p = Presentation()
    s = p.slides.add_slide(p.slide_layouts[6])
    for r, texte in enumerate(("42", "portes posées", "98 %", "de clients satisfaits")):
        s.shapes.add_textbox(Inches(1), Inches(1 + r), Inches(4), Inches(0.8)).text_frame.text = texte
    p.save(tmp_path / "chiffres.pptx")
    bilan = retoucher_presentation(tmp_path / "chiffres.pptx", "45 portes posées\n98 % de clients satisfaits", tmp_path / "s.pptx",
                                   permis=permis("On en est à 45 portes"))
    assert _tout(tmp_path / "s.pptx") == ["45", "portes posées", "98 %", "de clients satisfaits"] and bilan.modifies == [("42", "45")]


def test_un_numero_de_diapositive_recalcule_par_le_modele_ne_gene_pas(tmp_path):
    p = Presentation()
    for titre, numero in (("Offre", 1), ("Suite", 2)):
        s = p.slides.add_slide(p.slide_layouts[1])
        s.shapes.title.text, s.placeholders[1].text_frame.text = titre, "Un point"
        _pied(s, numero)
        champ = next(f for f in s.shapes if f.has_text_frame and f.text_frame.text == str(numero))._element.find(".//" + qn("a:p"))
        champ.append(parse_xml('<a:fld xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" id="{B6F15528-21DE-4FAA-801E-634DDDAF4B2B}" '
                               f'type="slidenum"><a:t>{numero}</a:t></a:fld>'))
        champ.remove(champ.find(qn("a:r")))
    p.save(tmp_path / "offre.pptx")
    texte = "## Offre\nUn point\nMenuiserie Fictive\n1\n\n---\n## Garanties\n- Dix ans\n\n---\n## Suite\nUn point\nMenuiserie Fictive\n3"
    bilan = retoucher_presentation(tmp_path / "offre.pptx", texte, tmp_path / "s.pptx", permis=permis("Ajoute les garanties"))
    assert bilan.ajoutes == ["diapositive « Garanties »"] and not bilan.modifies


def test_deux_colonnes_de_texte_recrites_en_tableau(tmp_path):
    """« Avant » et « Après » côte à côte : toute la présentation était refaite."""
    p = Presentation()
    s = p.slides.add_slide(p.slide_layouts[3])
    s.shapes.title.text = "Avant, après"
    for place, lignes in ((1, ("Avant", "Simple vitrage", "Bruit de la route")), (2, ("Après", "Double vitrage", "Silence"))):
        s.placeholders[place].text_frame.text = "\n".join(lignes)
    p.save(tmp_path / "avant.pptx")
    texte = "## Avant, après\n| Avant | Après |\n| --- | --- |\n| Simple vitrage | Triple vitrage |\n| Bruit de la route | Silence |"
    bilan = retoucher_presentation(tmp_path / "avant.pptx", texte, tmp_path / "s.pptx", permis=permis("En triple vitrage"))
    assert _tout(tmp_path / "s.pptx") == [x.replace("Double", "Triple") for x in _tout(tmp_path / "avant.pptx")] and len(bilan.modifies) == 1


@pytest.fixture
def formules(tmp_path: Path) -> Path:
    p = Presentation()
    p.slide_width, p.slide_height = Inches(13.333), Inches(7.5)
    s = p.slides.add_slide(p.slide_layouts[6])
    s.shapes.add_textbox(Inches(1), Inches(0.5), Inches(8), Inches(1)).text_frame.text = "Trois formules"
    for r, lignes in enumerate((("Découverte", "12 € par semaine"), ("Famille", "19 € par semaine"), ("Bureau", "45 € par semaine"))):
        carte = s.shapes.add_shape(5, Inches(0.8 + 4.1 * r), Inches(2), Inches(3.7), Inches(3))
        carte.text_frame.text = "\n".join(lignes)
    s.shapes.add_textbox(Inches(1), Inches(6), Inches(8), Inches(1)).text_frame.text = "Sans engagement"
    p.save(tmp_path / "formules.pptx")
    return tmp_path / "formules.pptx"


@pytest.mark.parametrize("texte", [
    "Quatre formules\nSolo\n8 € par semaine\nDécouverte\n12 € par semaine\nFamille\n19 € par semaine\nBureau\n45 € par semaine\nSans engagement",
    "## Quatre formules\n- **Solo** : 8 € par semaine\n- **Découverte** : 12 € par semaine\n- **Famille** : 19 € par semaine\n- **Bureau** : 45 € par semaine\n\nSans engagement"])
def test_une_carte_de_plus_a_cote_des_autres(formules, tmp_path, texte):
    """« Ajoute une formule Solo » : son texte s'empilait dans la carte voisine."""
    bilan = retoucher_presentation(formules, texte, tmp_path / "s.pptx", permis=permis("Ajoute une formule Solo à 8 €"))
    formes = list(Presentation(str(tmp_path / "s.pptx")).slides[0].shapes)
    cartes = formes[1:5]
    assert [f.text_frame.text for f in cartes] == [
        "Solo\n8 € par semaine", "Découverte\n12 € par semaine", "Famille\n19 € par semaine", "Bureau\n45 € par semaine"]
    assert formes[0].text_frame.text == "Quatre formules" and len(bilan.ajoutes) == 1 and len({f.shape_id for f in formes}) == 6
    # Même bord à gauche et à droite, cartes égales, aucune sur sa voisine.
    assert cartes[0].left == Inches(0.8) and abs(cartes[-1].left + cartes[-1].width - Inches(0.8 + 8.2 + 3.7)) < Inches(0.01)
    assert all(a.left + a.width < b.left and a.width == b.width for a, b in zip(cartes, cartes[1:], strict=False))


def test_une_ligne_de_plus_sans_cartes_reste_dans_sa_zone(presentation, tmp_path):
    texte = _markdown(extract_text(presentation) or "").replace("Garantie de dix ans", "Garantie de dix ans\nPose comprise")
    bilan = retoucher_presentation(presentation, texte, tmp_path / "s.pptx", permis=permis("Ajoute que la pose est comprise"))
    assert bilan.ajoutes == ["Pose comprise"] and len(list(Presentation(str(tmp_path / "s.pptx")).slides[0].shapes)) == 4


def test_une_traduction_qui_joint_le_chiffre_et_sa_legende_garde_la_presentation(tmp_path):
    """« ## 42 doors installed » pour « 42 », en grand, et « portes posées » : tout était refait au gabarit de THÉRÈSE."""
    p = Presentation()
    s = p.slides.add_slide(p.slide_layouts[5])
    s.shapes.title.text = "Notre atelier"
    s = p.slides.add_slide(p.slide_layouts[6])
    for rang, (haut, bas) in enumerate((("42", "portes posées"), ("98 %", "de clients satisfaits"), ("15 ans", "d’expérience"))):
        for k, texte in enumerate((haut, bas)):
            s.shapes.add_textbox(Inches(1 + 3 * rang), Inches(2 + k), Inches(2.5), Inches(1)).text_frame.text = texte
    p.save(tmp_path / "chiffres.pptx")
    texte = "## Our workshop\n\n---\n## 42 doors installed\n98 %\nof satisfied customers\n15 years\nof experience"
    bilan = retoucher_presentation(tmp_path / "chiffres.pptx", texte, tmp_path / "s.pptx", permis=permis("Traduis cette présentation en anglais"))
    lus = [f.text_frame.text for f in Presentation(str(tmp_path / "s.pptx")).slides[1].shapes]
    assert lus == ["42", "doors installed", "98 %", "of satisfied customers", "15 years", "of experience"] and not bilan.ajoutes and not bilan.gardes


_DGM = "http://schemas.openxmlformats.org/drawingml/2006/diagram"
_DSP = "http://schemas.microsoft.com/office/drawing/2008/diagram"
_A = "http://schemas.openxmlformats.org/drawingml/2006/main"
_LIEN = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


@pytest.fixture
def organigramme(tmp_path: Path) -> Path:
    """Un SmartArt : ses données et son dessin tout prêt, chacun dans sa pièce."""
    p = Presentation()
    s = p.slides.add_slide(p.slide_layouts[5])
    s.shapes.title.text = "Notre organisation"
    cases = ("Luc Inventé, gérant", "Tom, atelier")
    texte = '<{0}><a:bodyPr/><a:p><a:r><a:t>{1}</a:t></a:r></a:p></{0}>'
    dessin = f'<dsp:drawing xmlns:dsp="{_DSP}" xmlns:a="{_A}"><dsp:spTree>' + "".join(f"<dsp:sp>{texte.format('dsp:txBody', x)}</dsp:sp>" for x in cases) + "</dsp:spTree></dsp:drawing>"
    lien = s.part.relate_to(Part(PackURI("/ppt/diagrams/drawing1.xml"), "application/vnd.ms-office.drawingml.diagramDrawing+xml", p.part.package, dessin.encode()),
                            "http://schemas.microsoft.com/office/2007/relationships/diagramDrawing")
    donnees = (f'<dgm:dataModel xmlns:dgm="{_DGM}" xmlns:a="{_A}"><dgm:ptLst><dgm:pt modelId="0" type="doc"><dgm:t><a:bodyPr/><a:p/></dgm:t></dgm:pt>'
               + "".join(f'<dgm:pt modelId="{r}">{texte.format("dgm:t", x)}</dgm:pt>' for r, x in enumerate(cases, 1))
               + f'</dgm:ptLst><dgm:cxnLst/><dgm:bg/><dgm:whole/><dgm:extLst><a:ext uri="x"><dsp:dataModelExt xmlns:dsp="{_DSP}" relId="{lien}"/></a:ext></dgm:extLst></dgm:dataModel>')
    lien = s.part.relate_to(Part(PackURI("/ppt/diagrams/data1.xml"), "application/vnd.openxmlformats-officedocument.drawingml.diagramData+xml", p.part.package, donnees.encode()), f"{_LIEN}/diagramData")
    s.shapes._spTree.append(parse_xml(
        f'<p:graphicFrame xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" xmlns:a="{_A}"><p:nvGraphicFramePr><p:cNvPr id="9" name="Schéma"/><p:cNvGraphicFramePr/><p:nvPr/>'
        f'</p:nvGraphicFramePr><p:xfrm><a:off x="0" y="0"/><a:ext cx="9000" cy="9000"/></p:xfrm><a:graphic><a:graphicData uri="{_DGM}"><dgm:relIds xmlns:dgm="{_DGM}" xmlns:r="{_LIEN}" r:dm="{lien}"/>'
        '</a:graphicData></a:graphic></p:graphicFrame>'))
    s = p.slides.add_slide(p.slide_layouts[1])
    s.shapes.title.text, s.placeholders[1].text_frame.text = "Horaires", "Du lundi au jeudi, de 8 h à 17 h"
    p.save(tmp_path / "organisation.pptx")
    return tmp_path / "organisation.pptx"


def _schema(chemin: Path) -> dict[str, str]:
    with ZipFile(chemin) as z:
        return {n.rpartition("/")[2]: z.read(n).decode() for n in z.namelist() if "diagrams" in n}


def test_un_organigramme_se_lit_et_se_retouche(organigramme, tmp_path):
    """« Je ne vois pas de responsable d'atelier » : THÉRÈSE ne lisait pas les schémas de PowerPoint."""
    texte = extract_text(organigramme)
    assert "Luc Inventé, gérant\nTom, atelier" in texte
    bilan = retoucher_presentation(organigramme, texte, tmp_path / "s.pptx", permis=permis("Relis"))
    assert not bilan.change() and _schema(tmp_path / "s.pptx") == _schema(organigramme)
    bilan = retoucher_presentation(organigramme, texte.replace("Tom", "Nadia"), tmp_path / "s.pptx", permis=permis("Nadia remplace Tom à l'atelier"))
    pieces = _schema(tmp_path / "s.pptx")
    assert bilan.modifies == [("Tom, atelier", "Nadia, atelier")] and all("Nadia, atelier" in x and "Tom" not in x for x in pieces.values()) and len(pieces) == 2
    assert "dataModel" not in (Presentation(str(tmp_path / "s.pptx")).slides[0].shapes._spTree.xml)


def test_une_personne_de_plus_dans_l_organigramme_fait_refaire_le_dessin(organigramme, tmp_path):
    texte = extract_text(organigramme).replace("Tom, atelier", "Tom, atelier\nZoé, bureau")
    bilan = retoucher_presentation(organigramme, texte, tmp_path / "s.pptx", permis=permis("Ajoute Zoé au bureau"))
    pieces = _schema(tmp_path / "s.pptx")
    assert bilan.ajoutes == ["Zoé, bureau"] and list(pieces) == ["data1.xml"] and "dataModelExt" not in pieces["data1.xml"] and "Zoé, bureau" in extract_text(tmp_path / "s.pptx")


@pytest.mark.parametrize("demande", ["Passe les portes posées à 45", "Ajoute une étape à la frise"])
def test_un_titre_invente_ne_s_imprime_pas_sur_une_diapositive_sans_titre(tmp_path, demande):
    """« ## Chiffres clés » au-dessus de trois grands chiffres : le titre s'imprimait par-dessus le premier."""
    p = Presentation()
    s = p.slides.add_slide(p.slide_layouts[6])
    for rang, (haut, bas) in enumerate((("42", "portes posées"), ("98 %", "de clients satisfaits"), ("15 ans", "d’expérience"))):
        for k, texte in enumerate((haut, bas)):
            s.shapes.add_textbox(Inches(1 + 3 * rang), Inches(2 + k), Inches(2.5), Inches(1)).text_frame.text = texte
    p.save(tmp_path / "chiffres.pptx")
    voulu = "45" if "45" in demande else "42"
    texte = f"## Chiffres clés\n{voulu}\nportes posées\n98 %\nde clients satisfaits\n15 ans\nd’expérience"
    bilan = retoucher_presentation(tmp_path / "chiffres.pptx", texte, tmp_path / "s.pptx", permis=permis(demande))
    lus = [f.text_frame.text for f in Presentation(str(tmp_path / "s.pptx")).slides[0].shapes]
    assert lus == [voulu, "portes posées", "98 %", "de clients satisfaits", "15 ans", "d’expérience"] and not bilan.ajoutes


@pytest.mark.parametrize("valeurs", ["", "\n\n| Année | Factures |\n| --- | --- |\n| 2025 | 9800 |\n| 2026 | 10400 |"])
def test_enlever_le_graphique(tmp_path, valeurs):
    """« Enlève le graphique » : il restait, et la réponse devait le dire."""
    p = Presentation()
    for titre in ("Notre offre", "Vos économies"):
        s = p.slides.add_slide(p.slide_layouts[1])
        s.shapes.title.text, s.placeholders[1].text_frame.text = titre, f"{titre}, en détail"
    donnees = CategoryChartData()
    donnees.categories = ["2025", "2026"]
    donnees.add_series("Factures", (9800, 10400))
    s.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, 0, 0, Inches(4), Inches(3), donnees)
    p.save(tmp_path / "offre.pptx")
    texte = f"## Notre offre\nNotre offre, en détail\n\n---\n\n## Vos économies\nVos économies, en détail{valeurs}"
    for demande, restent in (("Enlève le graphique", 0), ("Relis-la", 1)):
        bilan = retoucher_presentation(tmp_path / "offre.pptx", texte, tmp_path / "s.pptx", permis=permis(demande))
        formes = Presentation(str(tmp_path / "s.pptx")).slides[1].shapes
        assert sum(f.has_chart for f in formes) == restent and not any(f.has_table for f in formes) and bilan.retires == ["graphique"] * (1 - restent)
