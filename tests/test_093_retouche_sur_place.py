"""0.93, Plateau (passe 3) : retoucher le fichier de la personne, sans le refaire.

« Mets la caution à 300 €, le reste ne bouge pas » rendait un Word au gabarit
de THÉRÈSE, bleu, sans en-tête ni pied de page, titre en double, pendant que la
réponse annonçait le reste conservé. Données inventées.
"""
import json
from datetime import datetime
from pathlib import Path

import openpyxl
import pytest
from app.models.entities import Conversation, Message
from app.services.retouche import CLE_RETOUCHE, NonRetouchable, poser_la_retouche
from app.services.retouche.classeur import lire_un_nombre, retoucher_classeur
from app.services.retouche.commun import apparier, cle, mots_changes, permis, ressemblance
from app.services.retouche.formules import transformer
from app.services.retouche.presentation import retoucher_presentation
from app.services.retouche.word import retoucher_word
from docx import Document
from docx.shared import Pt, RGBColor
from openpyxl.chart import BarChart, Reference
from openpyxl.formatting.rule import CellIsRule
from openpyxl.styles import Font, PatternFill
from pptx import Presentation
from pptx.dml.color import RGBColor as CouleurPptx
from pptx.util import Inches
from pptx.util import Pt as PtPptx

BORDEAUX = "7A1E2C"

# --- Word --------------------------------------------------------------------------


@pytest.fixture
def contrat(tmp_path: Path) -> Path:
    d = Document()
    d.styles["Normal"].font.name = "Garamond"
    d.sections[0].header.paragraphs[0].text = "Atelier Fictif - 3 rue des Lilas"
    d.sections[0].footer.paragraphs[0].text = "Contrat, version mars"
    d.add_heading("Contrat de location", 0)
    for titre, texte in (("Article 1. Objet", "Le contrat porte sur la location d’un vélo en bon état."),
                         ("Article 2. Caution", None),
                         ("Article 3. Assurance", "Le vol n’est pas couvert par le loueur.")):
        h = d.add_heading(titre, 1)
        h.runs[0].font.color.rgb = RGBColor.from_string(BORDEAUX)
        p = d.add_paragraph(texte or "")
        if texte is None:
            p.add_run("Une caution de ")
            gras = p.add_run("200 €")
            gras.bold, gras.font.size = True, Pt(14)
            p.add_run(" est demandée au départ.")
    t = d.add_table(1, 2)
    t.style = "Light Grid Accent 2"
    t.rows[0].cells[0].text, t.rows[0].cells[1].text = "Vélo", "État"
    for v, e in (("Calavon", "Rayure"), ("Ville 7", "Bon")):
        cases = t.add_row().cells
        cases[0].text, cases[1].text = v, e
    d.add_paragraph("Fait le ______________        Signature")
    chemin = tmp_path / "contrat.docx"
    d.save(str(chemin))
    return chemin


TEXTE = """Atelier Fictif - 3 rue des Lilas

# Contrat de location

## Article 1. Objet

Le contrat porte sur la location d'un vélo en bon état.

## Article 2. Caution

Une caution de 200 € est demandée au départ.

## Article 3. Assurance

Le vol n'est pas couvert par le loueur.

| Vélo | État |
| --- | --- |
| Calavon | Rayure |
| Ville 7 | Bon |

Fait le ________ Signature

Contrat, version mars"""


def _lignes(d) -> list[str]:
    return [p.text for p in d.paragraphs if p.text.strip()]


def test_un_montant_change_et_rien_d_autre(contrat, tmp_path):
    avant = Document(str(contrat))
    bilan = retoucher_word(contrat, TEXTE.replace("200 €", "300 €"), tmp_path / "s.docx", titre="Contrat de location")
    d = Document(str(tmp_path / "s.docx"))
    assert _lignes(d) == [x.replace("200 €", "300 €") for x in _lignes(avant)]
    assert bilan.en_clair() == "1 passage modifié"
    caution = next(p for p in d.paragraphs if "caution" in p.text)
    assert [(r.text, r.bold) for r in caution.runs] == [("Une caution de ", None), ("300 €", True), (" est demandée au départ.", None)]
    assert caution.runs[1].font.size == Pt(14)
    assert d.sections[0].header.paragraphs[0].text == "Atelier Fictif - 3 rue des Lilas"
    assert d.sections[0].footer.paragraphs[0].text == "Contrat, version mars"
    assert d.styles["Normal"].font.name == "Garamond" and d.tables[0].style.name == avant.tables[0].style.name
    assert Document(str(contrat)).paragraphs[4].text == avant.paragraphs[4].text, "l'original ne bouge pas"


@pytest.mark.parametrize("diese", ["## ", ""])
def test_un_article_ajoute_imite_ses_voisins(contrat, tmp_path, diese):
    neuf = f"{diese}Article 4. Annulation\n\n**Gratuite** jusqu'à 48 h avant.\n\n| Vélo"
    bilan = retoucher_word(contrat, TEXTE.replace("| Vélo", neuf, 1), tmp_path / "s.docx")
    d = Document(str(tmp_path / "s.docx"))
    titre = next(p for p in d.paragraphs if "Annulation" in p.text)
    assert titre.style.name == "Heading 1" and str(titre.runs[0].font.color.rgb) == BORDEAUX
    corps = next(p for p in d.paragraphs if "48 h" in p.text)
    assert corps.style.name == "Normal" and [r.bold for r in corps.runs if r.text.strip()] == [True, None]
    assert _lignes(d).index(titre.text) == _lignes(d).index("Le vol n’est pas couvert par le loueur.") + 1
    assert (len(bilan.ajoutes), bilan.modifies, bilan.gardes) == (2, [], [])


def test_ligne_et_colonne_d_un_tableau_word(contrat, tmp_path):
    texte = TEXTE.replace("| Vélo | État |\n| --- | --- |\n| Calavon | Rayure |\n| Ville 7 | Bon |",
                          "| Vélo | État | Km |\n| --- | --- | --- |\n| Calavon | Rayure | 1200 |\n| Ville 7 | Bon | 300 |\n| Cargo | Neuf | 0 |")
    retoucher_word(contrat, texte, tmp_path / "s.docx")
    t = Document(str(tmp_path / "s.docx")).tables[0]
    assert [[c.text for c in r.cells] for r in t.rows] == [
        ["Vélo", "État", "Km"], ["Calavon", "Rayure", "1200"], ["Ville 7", "Bon", "300"], ["Cargo", "Neuf", "0"]]


def test_un_oubli_du_modele_ne_retire_rien(contrat, tmp_path):
    sans = TEXTE.replace("## Article 3. Assurance\n\nLe vol n'est pas couvert par le loueur.\n\n", "")
    bilan = retoucher_word(contrat, sans, tmp_path / "s.docx", permis=permis("Corrige la caution"))
    assert "Article 3. Assurance" in _lignes(Document(str(tmp_path / "s.docx")))
    assert len(bilan.gardes) == 2 and bilan.retires == []
    bilan = retoucher_word(contrat, sans, tmp_path / "t.docx", permis=permis("Enlève l'article 3"))
    assert "Article 3. Assurance" not in _lignes(Document(str(tmp_path / "t.docx")))
    assert len(bilan.retires) == 2


def test_un_autre_document_ne_se_retouche_pas(contrat, tmp_path):
    with pytest.raises(NonRetouchable) as refus:
        retoucher_word(contrat, "# Menu de Noël\n\nHuîtres, chapon, bûche.\n\nVin compris.", tmp_path / "s.docx")
    assert refus.value.part < 0.3


# --- PowerPoint ----------------------------------------------------------------------


@pytest.fixture
def presentation(tmp_path: Path) -> Path:
    p = Presentation()
    for titre, lignes in (("Atelier Fictif", ["Vente et location"]), ("Services", ["Réparation sous 48 h", "Location à la semaine"]),
                          ("Tarifs", ["Classique : 25 €", "Électrique : 45 €"]), ("Contact", ["3 rue des Lilas"])):
        d = p.slides.add_slide(p.slide_layouts[6])
        t = d.shapes.add_textbox(Inches(1), Inches(0.5), Inches(8), Inches(1)).text_frame.paragraphs[0].add_run()
        t.text, t.font.size, t.font.color.rgb = titre, PtPptx(36), CouleurPptx.from_string(BORDEAUX)
        cadre = d.shapes.add_textbox(Inches(1), Inches(2), Inches(8), Inches(4)).text_frame
        for r, ligne in enumerate(lignes):
            q = cadre.paragraphs[0] if not r else cadre.add_paragraph()
            x = q.add_run()
            x.text, x.font.name = f"• {ligne}", "Georgia"
    chemin = tmp_path / "atelier.pptx"
    p.save(str(chemin))
    return chemin


DIAPOS = ["## Atelier Fictif\nVente et location", "## Services\n- Réparation sous 48 h\n- Location à la semaine",
          "## Tarifs\n- Classique : 25 €\n- Électrique : 45 €", "## Contact\n3 rue des Lilas"]


def _contenu(chemin: Path) -> list[list[str]]:
    return [[f.text_frame.text for f in d.shapes if f.has_text_frame] for d in Presentation(str(chemin)).slides]


def test_un_prix_et_une_diapositive_de_plus(presentation, tmp_path):
    diapos = [*DIAPOS[:2], DIAPOS[2].replace("45", "48"), "## Vélos cargo\n- **60 €** la journée\n- Casque fourni\n- Sur réservation", DIAPOS[3]]
    bilan = retoucher_presentation(presentation, "\n---\n".join(diapos), tmp_path / "s.pptx")
    lues = _contenu(tmp_path / "s.pptx")
    assert lues[2] == ["Tarifs", "• Classique : 25 €\n• Électrique : 48 €"]
    assert lues[3] == ["Vélos cargo", "• 60 € la journée\n• Casque fourni\n• Sur réservation"]
    assert [x[0] for x in lues] == ["Atelier Fictif", "Services", "Tarifs", "Vélos cargo", "Contact"]
    neuve = Presentation(str(tmp_path / "s.pptx")).slides[3]
    runs = [r for f in neuve.shapes for p in f.text_frame.paragraphs for r in p.runs if r.text.strip()]
    assert str(runs[0].font.color.rgb) == BORDEAUX and {r.font.name for r in runs[1:]} == {"Georgia"}
    assert bilan.en_clair() == "1 passage modifié, 1 ajout"


def test_une_diapositive_change_de_place_et_une_autre_part(presentation, tmp_path):
    ordre = "\n---\n".join([DIAPOS[0], DIAPOS[2], DIAPOS[1]])
    bilan = retoucher_presentation(presentation, ordre, tmp_path / "s.pptx", permis=permis("Mets les tarifs en deuxième"))
    assert [x[0] for x in _contenu(tmp_path / "s.pptx")] == ["Atelier Fictif", "Tarifs", "Services", "Contact"]
    assert bilan.deplaces == 1 and len(bilan.gardes) == 1
    retoucher_presentation(presentation, ordre, tmp_path / "t.pptx", permis=permis("Tarifs en deuxième et enlève la dernière"))
    assert [x[0] for x in _contenu(tmp_path / "t.pptx")] == ["Atelier Fictif", "Tarifs", "Services"]


# --- Excel -----------------------------------------------------------------------------


@pytest.fixture
def stock(tmp_path: Path) -> Path:
    w = openpyxl.Workbook()
    f = w.active
    f.title = "Stock"
    f["A1"] = "Stock, décembre"
    f.merge_cells("A1:E1")
    f.append([])
    f.append(["Modèle", "Quantité", "Prix d’achat HT", "Prix de vente TTC", "Valeur"])
    for r, (nom, q, a, v) in enumerate((("Ville", 6, 310, 549), ("VTT", 4, 620, 1090), ("Gravel", 2, 980, 1690)), 4):
        f.append([nom, q, a, v, f"=B{r}*C{r}"])
        f[f"C{r}"].number_format = f[f"E{r}"].number_format = "#,##0.00 €"
    f.append(["Total", "=SUM(B4:B6)", None, None, "=SUM(E4:E6)"])
    f["A7"].font = Font(bold=True)
    f.conditional_formatting.add("B4:B6", CellIsRule(operator="lessThan", formula=["3"], fill=PatternFill("solid", bgColor="F6C7C7")))
    f.column_dimensions["A"].width = 24
    g = w.create_sheet("Résumé")
    g["A1"], g["B1"] = "Valeur totale", "=Stock!E7"
    barres = BarChart()
    barres.add_data(Reference(f, min_col=5, min_row=3, max_row=6), titles_from_data=True)
    f.add_chart(barres, "H2")
    w.save(tmp_path / "stock.xlsx")
    return tmp_path / "stock.xlsx"


ENTETE = "| Modèle | Quantité | Prix d'achat HT (€) | Prix de vente TTC (€) | Valeur (€) |\n| --- | --- | --- | --- | --- |\n"
RANGS = ["| Ville | 6 | 310 | 549 | =B2*C2 |", "| VTT | 4 | 620 | 1090 | =B3*C3 |", "| Gravel | 2 | 980 | 1690 | =B4*C4 |"]


def test_un_prix_et_une_ligne_de_plus(stock, tmp_path):
    texte = ENTETE + "\n".join([RANGS[0], RANGS[1].replace("620", "650"), RANGS[2], "| Cargo | 2 | 1 900,00 € | 3290 | =B5*C5 |",
                                "| **Total** | =SUM(B2:B5) | | | =SUM(E2:E5) |"])
    bilan = retoucher_classeur(stock, texte, tmp_path / "s.xlsx")
    w = openpyxl.load_workbook(tmp_path / "s.xlsx")
    f = w["Stock"]
    assert f["A1"].value == "Stock, décembre" and [str(m) for m in f.merged_cells.ranges] == ["A1:E1"]
    assert [c.value for c in f[5]] == ["VTT", 4, 650, 1090, "=B5*C5"]
    assert [c.value for c in f[7]] == ["Cargo", 2, 1900, 3290, "=B7*C7"] and f["C7"].number_format == "#,##0.00 €"
    assert [c.value for c in f[8]] == ["Total", "=SUM(B4:B7)", None, None, "=SUM(E4:E7)"] and f["A8"].font.b
    assert w["Résumé"]["B1"].value == "=Stock!E8", "la feuille voisine suit"
    assert [str(x.sqref) for x in f.conditional_formatting] == ["B4:B7"]
    assert f._charts[0].series[0].val.numRef.f.replace("'", "") == "Stock!$E$4:$E$7"
    assert f.column_dimensions["A"].width == 24 and bilan.en_clair() == "1 passage modifié, 1 ajout"


def test_des_colonnes_de_marge(stock, tmp_path):
    texte = (ENTETE.replace(" Valeur (€) |\n", " Marge (€) | Marge (%) | Valeur HT (€) |\n").replace("--- |\n", "--- | --- | --- |\n")
             + "\n".join(f"| {n} | {q} | {a} | {v} | =D{r}/1.2-C{r} | =E{r}/(D{r}/1.2) | =B{r}*C{r} |"
                         for r, (n, q, a, v) in enumerate((("Ville", 6, 310, 549), ("VTT", 4, 620, 1090), ("Gravel", 2, 980, 1690)), 2)))
    retoucher_classeur(stock, texte, tmp_path / "s.xlsx", permis=permis("Ajoute la marge en euros et en %"))
    f = openpyxl.load_workbook(tmp_path / "s.xlsx")["Stock"]
    assert [c.value for c in f[3]] == ["Modèle", "Quantité", "Prix d’achat HT", "Prix de vente TTC", "Marge (€)", "Marge (%)", "Valeur"]
    assert [c.value for c in f[4]] == ["Ville", 6, 310, 549, "=D4/1.2-C4", "=E4/(D4/1.2)", "=B4*C4"]
    assert f["F4"].number_format == "0.0%" and f["E4"].number_format == "#,##0.00 €"
    assert f["G7"].value == "=SUM(G4:G6)", "le total oublié par le modèle reste, et suit sa colonne"
    assert f.parent["Résumé"]["B1"].value == "=Stock!G7"


MARGES = "| Modèle | Quantité | Prix d'achat HT | Prix de vente TTC | Valeur | Marge (€) |\n| --- | --- | --- | --- | --- | --- |\n"


def _avec_marge(ecart: int, total: str) -> str:
    return MARGES + "\n".join(
        f"| {n} | {q} | {a} | {v} | =B{r + ecart}*C{r + ecart} | =(D{r + ecart}/1.2-C{r + ecart})*B{r + ecart} |"
        for r, (n, q, a, v) in enumerate((("Ville", 4, 310, 549), ("VTT", 4, 620, 1090), ("Gravel", 2, 980, 1690)), 2)) + f"\n{total}"


@pytest.mark.parametrize("ecart", [0, 1, 2])
def test_un_modele_qui_se_trompe_de_ligne_ne_fausse_rien(stock, tmp_path, ecart):
    """Mistral Large comptait un titre absent : la marge de chaque vélo lisait la ligne d'en dessous."""
    total = f"| Total | =SUM(B{2 + ecart}:B{4 + ecart}) | | | =SUM(E{2 + ecart}:E{4 + ecart}) | =SUM(F{2 + ecart}:F{4 + ecart}) |"
    retoucher_classeur(stock, _avec_marge(ecart, total), tmp_path / "s.xlsx")
    f = openpyxl.load_workbook(tmp_path / "s.xlsx")["Stock"]
    assert [f[f"F{r}"].value for r in (4, 5, 6, 7)] == [
        "=(D4/1.2-C4)*B4", "=(D5/1.2-C5)*B5", "=(D6/1.2-C6)*B6", "=SUM(F4:F6)"]
    assert f["B4"].value == 4


def test_des_formules_incoherentes_ne_s_ecrivent_pas(stock, tmp_path):
    texte = _avec_marge(0, "| Total | =SUM(B2:B4) | | | =SUM(E2:E4) | =SUM(F2:F4) |")
    with pytest.raises(NonRetouchable, match="autre ligne"):
        retoucher_classeur(stock, texte.replace("(D3/1.2-C3)*B3", "(D2/1.2-C2)*B4"), tmp_path / "s.xlsx")
    with pytest.raises(NonRetouchable, match="elle-même"):
        retoucher_classeur(stock, texte.replace("=SUM(F2:F4)", "=SUM(F2:F5)"), tmp_path / "s.xlsx")


def test_une_feuille_recopiee_avec_son_titre(stock, tmp_path):
    texte = ("| Stock, décembre | | | | |\n| --- | --- | --- | --- | --- |\n| | | | | |\n"
             "| Modèle | Quantité | Prix d’achat HT | Prix de vente TTC | Valeur |\n| Ville | 6 | 310,00 € | 549 | =B4*C4 |\n"
             "| VTT | 5 | 620,00 € | 1090 | =B5*C5 |\n| Gravel | 2 | 980,00 € | 1690 | =B6*C6 |\n| Total | =SUM(B4:B6) | | | =SUM(E4:E6) |")
    bilan = retoucher_classeur(stock, texte, tmp_path / "s.xlsx")
    assert openpyxl.load_workbook(tmp_path / "s.xlsx")["Stock"]["B5"].value == 5
    assert bilan.modifies == [("VTT : 4", "5")]


def test_relire_un_classeur_ne_change_rien(tmp_path):
    """Dates, téléphones, première case vide, notes et second tableau : le texte lu, recopié tel quel, ne modifie rien."""
    from app.services.file_parser import extract_text

    w = openpyxl.Workbook()
    f = w.active
    for rangee in (["Société", "Téléphone", "Depuis", "Montant"], ["Ferrier", "04 90 11 22 33", datetime(2026, 1, 5), 1240.5],
                   [None, "06 11 22 33 44", datetime(2026, 12, 21), 85], [], ["Note", None, None, None], [],
                   ["Taux", "Part"], ["TVA", 0.2], ["Remise", 0.055]):
        f.append(rangee)
    f["B8"].number_format = f["B9"].number_format = "0.0%"
    source = tmp_path / "suivi.xlsx"
    w.save(source)
    texte = extract_text(source)
    bilan = retoucher_classeur(source, texte, tmp_path / "s.xlsx")
    assert not bilan.change() and bilan.gardes == []
    bilan = retoucher_classeur(source, texte.replace("85", "95").replace("Remise", "Rabais"), tmp_path / "s.xlsx")
    assert [apres for _, apres in bilan.modifies] == ["95", "Rabais"]
    assert openpyxl.load_workbook(tmp_path / "s.xlsx").active["D3"].value == 95


def test_une_ligne_part_seulement_si_on_le_demande(stock, tmp_path):
    texte = ENTETE + "\n".join([*RANGS[:2], "| Total | =SUM(B2:B3) | | | =SUM(E2:E3) |"])
    assert len(retoucher_classeur(stock, texte, tmp_path / "s.xlsx").gardes) == 1
    retoucher_classeur(stock, texte, tmp_path / "t.xlsx", permis=permis("Enlève le Gravel"))
    w = openpyxl.load_workbook(tmp_path / "t.xlsx")
    assert [c.value for c in w["Stock"][6]] == ["Total", "=SUM(B4:B5)", None, None, "=SUM(E4:E5)"]
    assert w["Résumé"]["B1"].value == "=Stock!E6"


# --- Les outils communs -------------------------------------------------------------------


def test_la_lecture_des_nombres_et_des_mots():
    assert [lire_un_nombre(x) for x in ("1 240,50 €", "1,240.50", "12 %", "EC-03", "-5", "06 11 22", "3 kg", "12 34")] == [
        1240.5, 1240.5, 12, None, -5, None, None, None]
    assert cle("**L’hôtel**  à _____ : 3 €") == cle("L'hôtel à ________: 3 €")
    assert mots_changes("de 200 € au départ", "de 300 € au départ") == [(3, 6, "300")]
    assert ressemblance("Une caution de 200 €", "Une caution de 300 €") > 0.7 > ressemblance("Assurance", "Annulation")
    assert apparier(["a b c", "d e f"], ["d e g"], ressemblance) == [(1, 0)]
    assert transformer('=SUM($B$4:B6)&"B4"+Autre!B6', lambda f, c, r, _: (c, r + 1 if f is None else r)) == '=SUM($B$5:B7)&"B4"+Autre!B6'


@pytest.mark.parametrize("phrase,retrait,traduction", [
    ("Enlève l'article 4", True, False), ("raccourcis-le", True, False), ("mets la caution à 300 €", False, False),
    ("la même en anglais", False, True), ("Ajoute un article", False, False), ("Remplace 200 par 300", False, False),
    ("Mets les prix sans la TVA", False, False), ("Passe la coupe homme à 25 €", False, False), ("Coupe le dernier paragraphe", True, False)])
def test_ce_que_la_phrase_permet(phrase, retrait, traduction):
    assert (permis(phrase).retrait, permis(phrase).traduction) == (retrait, traduction)


# --- Quel fichier, et ce qui en est dit ---------------------------------------------------------


async def _fil(session, *messages):
    session.add(Conversation(id="fil-retouche", title="Contrat"))
    await session.commit()
    for rang, (role, donnees) in enumerate(messages):
        session.add(Message(conversation_id="fil-retouche", role=role, content="…", extra_data=json.dumps(donnees),
                            created_at=datetime(2027, 1, 5, 9, rang)))
    await session.commit()


async def test_la_carte_dit_ce_qui_change(db_session, contrat):
    await _fil(db_session, ("user", {"attachments": [{"path": str(contrat), "name": "contrat.docx"}]}))
    arguments = {"format": "docx", "title": "Contrat", "content": TEXTE.replace("200 €", "300 €")}
    note = await poser_la_retouche(arguments, db_session, "fil-retouche", "Mets la caution à 300 €")
    assert "repris tel quel, avec : 1 passage modifié" in note
    assert arguments[CLE_RETOUCHE]["nom"] == "contrat.docx"
    assert arguments["_retouche_ecran"]["changements"] == [
        ["Une caution de 200 € est demandée au départ.", "Une caution de 300 € est demandée au départ."]]
    assert "chemin" not in arguments["_retouche_ecran"]


async def test_un_contenu_identique_est_signale_au_modele(db_session, contrat):
    await _fil(db_session, ("user", {"attachments": [{"path": str(contrat), "name": "contrat.docx"}]}))
    note = await poser_la_retouche({"format": "docx", "content": TEXTE}, db_session, "fil-retouche", "Mets la caution à 300 €")
    assert "le fichier ne changera pas" in note


async def test_un_autre_aspect_passe_par_le_gabarit_et_le_dit(db_session, contrat):
    """« Écris plus gros » : la copie ne sait pas le faire, le reçu dit que l'original n'est pas repris.
    « Tout en vert » garde le fichier depuis la décision de Ludo du 22/12 : `test_093_couleurs_d_un_fichier_joint`."""
    await _fil(db_session, ("user", {"attachments": [{"path": str(contrat), "name": "contrat.docx"}]}))
    arguments = {"format": "docx", "content": TEXTE, "_style_demande": {"grand": True}}
    note = await poser_la_retouche(arguments, db_session, "fil-retouche", "Écris plus gros")
    assert CLE_RETOUCHE not in arguments and "est refait avec la mise en page de THÉRÈSE" in note
    assert "« contrat.docx » est refait" in arguments["_aspect_inchange"]


@pytest.mark.parametrize("message,reprise", [
    ("Remets-moi ce contrat en forme", False), ("Fais-le plus joli", False), ("Améliore la mise en page", False),
    ("Mets la caution à 300 € en gardant ma mise en page", True), ("Refais-le avec la même présentation, caution à 300 €", True)])
async def test_une_autre_presentation_passe_par_le_gabarit(db_session, contrat, message, reprise):
    """Un document mal présenté se remet en forme : rendre sa copie serait ne rien faire."""
    await _fil(db_session, ("user", {"attachments": [{"path": str(contrat), "name": "contrat.docx"}]}))
    arguments = {"format": "docx", "content": TEXTE.replace("200 €", "300 €")}
    await poser_la_retouche(arguments, db_session, "fil-retouche", message)
    assert (CLE_RETOUCHE in arguments) is reprise


async def test_un_courrier_neuf_apres_un_contrat_joint_ne_dit_rien(db_session, contrat):
    await _fil(db_session, ("user", {"attachments": [{"path": str(contrat), "name": "contrat.docx"}]}))
    arguments = {"format": "docx", "content": "Madame,\n\nVoici le contrat signé.\n\nCordialement"}
    assert await poser_la_retouche(arguments, db_session, "fil-retouche", "Écris une lettre d'accompagnement") == ""
    assert set(arguments) == {"format", "content"}


async def test_sans_fichier_du_meme_format_rien_ne_change(db_session, contrat):
    await _fil(db_session, ("user", {"attachments": [{"path": str(contrat), "name": "contrat.docx"}]}))
    assert await poser_la_retouche({"format": "pptx", "content": "## Contrat"}, db_session, "fil-retouche", "") == ""


async def test_le_fichier_se_range_et_se_retouche_encore(db_session, contrat, tmp_path):
    """La seconde demande part de la copie déjà retouchée, pas de l'original."""
    from app.services.skills import get_skills_registry, init_skills
    from app.services.workspace_tools import (
        _generate_document,
        drain_generated_files,
        start_generated_files_collection,
    )

    await init_skills()
    await _fil(db_session, ("user", {"attachments": [{"path": str(contrat), "name": "contrat.docx"}]}))
    arguments = {"format": "docx", "title": "Contrat", "content": TEXTE.replace("200 €", "300 €")}
    await poser_la_retouche(arguments, db_session, "fil-retouche", "Mets la caution à 300 €")
    start_generated_files_collection()
    recu = await _generate_document(arguments, db_session)
    [carte] = drain_generated_files()
    assert "c'est ton fichier « contrat.docx », avec 1 passage modifié" in recu
    assert carte["file_name"].startswith("contrat_") and carte["retouche_de"] == "contrat.docx" and not carte["gabarit_standard"]
    produit = Path(get_skills_registry().output_dir) / carte["file_name"]
    assert "300 €" in "\n".join(_lignes(Document(str(produit))))
    db_session.add(Message(conversation_id="fil-retouche", role="assistant", content="…",
                           extra_data=json.dumps({"skill_files": [carte]}), created_at=datetime(2027, 1, 5, 10)))
    await db_session.commit()
    suite = {"format": "docx", "content": TEXTE.replace("200 €", "300 €").replace("bon état", "très bon état")}
    await poser_la_retouche(suite, db_session, "fil-retouche", "Écris très bon état")
    assert suite[CLE_RETOUCHE]["chemin"] == str(produit) and suite[CLE_RETOUCHE]["nom"] == "contrat.docx"
    assert suite["_retouche_ecran"]["bilan"] == "1 passage modifié"


async def test_un_original_disparu_se_refait_et_le_dit(db_session, contrat, tmp_path):
    from app.services.skills import init_skills
    from app.services.workspace_tools import _generate_document

    await init_skills()
    await _fil(db_session, ("user", {"attachments": [{"path": str(contrat), "name": "contrat.docx"}]}))
    arguments = {"format": "docx", "title": "Contrat", "content": TEXTE}
    await poser_la_retouche(arguments, db_session, "fil-retouche", "")
    contrat.rename(tmp_path / "ailleurs.docx")
    assert "est refait avec la mise en page de THÉRÈSE" in await _generate_document(arguments, db_session)


# --- Tournures voisines, vues avec un vrai modèle --------------------------------------------------


def test_un_tableau_recopie_avec_ses_tabulations_reste_un_tableau(contrat, tmp_path):
    """Le modèle recopie ce qu'il a lu : des tabulations, une ligne vide entre deux rangs."""
    texte = TEXTE.replace("| Vélo | État |\n| --- | --- |\n| Calavon | Rayure |\n| Ville 7 | Bon |",
                          "Vélo\tÉtat\n\nCalavon\tRayure\n\nVille 7\tRévisé")
    bilan = retoucher_word(contrat, texte, tmp_path / "s.docx", permis=permis("Enlève rien, Ville 7 est révisé"))
    assert bilan.modifies == [("Bon", "Révisé")] and not bilan.ajoutes and not bilan.retires


def test_mettre_en_gras_ou_en_rouge_dans_la_copie(contrat, presentation, stock, tmp_path):
    gras = TEXTE.replace("Une caution de 200 € est demandée au départ.", "**Une caution de 200 € est demandée au départ.**")
    bilan = retoucher_word(contrat, gras, tmp_path / "s.docx", permis=permis("Mets la caution en gras"))
    assert bilan.aspects == ["Une caution de 200 € est demandée au départ."] and "1 passage mis en valeur" in bilan.en_clair()
    assert all(r.bold for p in Document(str(tmp_path / "s.docx")).paragraphs if "caution de" in p.text for r in p.runs)
    assert not retoucher_word(contrat, gras, tmp_path / "t.docx", permis=permis("Corrige le contrat")).change()
    rouge = [{"texte": "Électrique : 45 €", "couleur": "C2282D"}]
    retoucher_presentation(presentation, "\n---\n".join(DIAPOS), tmp_path / "s.pptx", permis=permis("en rouge", rouge))
    runs = [r for f in Presentation(str(tmp_path / "s.pptx")).slides[2].shapes for p in f.text_frame.paragraphs for r in p.runs]
    assert [str(r.font.color.rgb) for r in runs if "45" in r.text] == ["C2282D"]
    texte = ENTETE + "\n".join(RANGS)
    retoucher_classeur(stock, texte, tmp_path / "s.xlsx", permis=permis("Le VTT en rouge", [{"texte": "VTT", "couleur": "C2282D"}]))
    f = openpyxl.load_workbook(tmp_path / "s.xlsx")["Stock"]
    assert f["A5"].font.color.rgb.endswith("C2282D") and f["E5"].font.color.rgb.endswith("C2282D")


def test_une_traduction_garde_la_mise_en_page(contrat, tmp_path):
    anglais = """Atelier Fictif - 3 rue des Lilas

# Rental agreement

## Article 1. Purpose

This agreement covers the rental of a bicycle in good condition.

## Article 2. Deposit

A deposit of €200 is required on departure.

## Article 3. Insurance

Theft is not covered by the owner.

| Bicycle | Condition |
| --- | --- |
| Calavon Electric | Scratch |
| City bike | Good |

Signed on ________ Signature

Agreement, March version"""
    retoucher_word(contrat, anglais, tmp_path / "s.docx", permis=permis("Traduis ce contrat en anglais"))
    d = Document(str(tmp_path / "s.docx"))
    assert [(p.style.name, p.text) for p in d.paragraphs if p.text][:3] == [
        ("Title", "Rental agreement"), ("Heading 1", "Article 1. Purpose"),
        ("Normal", "This agreement covers the rental of a bicycle in good condition.")]
    assert [[c.text for c in r.cells] for r in d.tables[0].rows] == [
        ["Bicycle", "Condition"], ["Calavon Electric", "Scratch"], ["City bike", "Good"]]
    assert d.sections[0].footer.paragraphs[0].text == "Agreement, March version"
    assert d.sections[0].header.paragraphs[0].text == "Atelier Fictif - 3 rue des Lilas"
