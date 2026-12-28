"""« Mon prévisionnel sur douze mois » : quatorze colonnes en Word, PDF et PowerPoint ; et « 3*4 m », qui n'est pas un italique. Données inventées."""
import pytest
from app.services.skills.base import SkillParams
from app.services.skills.docx_generator import DocxSkill
from app.services.skills.pdf_generator import PdfSkill
from app.services.skills.pptx_generator import PptxSkill
from docx import Document
from docx.enum.section import WD_ORIENT
from pptx import Presentation
from pypdf import PdfReader

MOIS = ["Janvier", "Février", "Mars", "Avril", "Mai", "Juin", "Juillet", "Août", "Septembre", "Octobre", "Novembre", "Décembre"]


def _ligne(cases):
    return "| " + " | ".join(str(c) for c in cases) + " |"


ANNEE = "\n".join([_ligne(["Poste", *MOIS, "Total"]), _ligne(["---"] * 14), _ligne(["Ventes", *[f"{1200 + 50 * n} €" for n in range(12)], "17 700 €"]),
                   _ligne(["Matières premières", *[f"{310 + n} €" for n in range(12)], "3 786 €"])])
SEMAINE = "\n".join([_ligne(["Créneau", "Lundi", "Mardi", "Mercredi", "Jeudi", "Vendredi", "Samedi", "Dimanche"]), _ligne(["---"] * 8),
                     _ligne(["10 h - 12 h", "Bernadette", "", "Bernadette", "", "Bernadette", "Maximilien", "Fermé"])])


async def _fait(skill, tmp_path, contenu, titre="Prévisionnel"):
    return (await skill(tmp_path).execute(SkillParams(title=titre, content=contenu))).file_path


async def test_un_pdf_sur_douze_mois_a_un_tableau_et_une_page_couchee(tmp_path):
    """Au-delà de douze colonnes, le tableau s'imprimait avec ses barres : « | Ventes | 1200 € | »."""
    lecteur = PdfReader(await _fait(PdfSkill, tmp_path, f"# Prévisionnel\n\n{ANNEE}"))
    page = lecteur.pages[0]
    texte = page.extract_text().replace("\u00a0", " ")
    assert "|" not in texte and "---" not in texte
    assert all(mois in texte for mois in MOIS) and "17 700 €" in texte
    assert page.mediabox.width > page.mediabox.height


async def test_le_pied_de_page_ne_decale_pas_la_page_couchee(tmp_path):
    page = PdfReader(await _fait(PdfSkill, tmp_path, f"# Prévisionnel\n\n{ANNEE}")).pages[0]
    places = []
    page.extract_text(visitor_text=lambda t, cm, tm, police, taille: places.append((t.strip(), cm[4] + tm[4])) if t.strip() else None)
    assert min(x for t, x in places if t.startswith("Prévisionnel")) < 80


async def test_un_word_sur_douze_mois_se_couche_et_se_resserre(tmp_path):
    doc = Document(await _fait(DocxSkill, tmp_path, f"# Prévisionnel\n\n{ANNEE}"))
    assert doc.sections[0].orientation == WD_ORIENT.LANDSCAPE
    table = doc.tables[0]
    utile = doc.sections[0].page_width - doc.sections[0].left_margin - doc.sections[0].right_margin
    assert sum(c.width for c in table.rows[0].cells) <= utile + 9525
    taille = table.rows[0].cells[9].paragraphs[0].runs[0].font.size.pt
    assert 6 <= taille < 11 and table.rows[0].cells[9].width >= len("Septembre") * taille * 0.58 * 12700


async def test_un_word_de_quatre_colonnes_reste_debout(tmp_path):
    doc = Document(await _fait(DocxSkill, tmp_path, "# Devis\n\n| Article | Quantité | Prix | Total |\n|---|---|---|---|\n| Pose | 1 | 20 € | 20 € |"))
    assert doc.sections[0].page_width < doc.sections[0].page_height and doc.tables[0].rows[0].cells[0].paragraphs[0].runs[0].font.size is None


async def test_un_long_contrat_ne_se_couche_pas_pour_un_tableau_de_dix_colonnes(tmp_path):
    articles = "\n\n".join(f"## Article {n}\n\n{'Les parties conviennent de ce qui suit pour cette partie du contrat. ' * 6}" for n in range(1, 11))
    tableau = "\n".join([_ligne([f"Lot {n}" for n in range(10)]), _ligne(["---"] * 10), _ligne([f"{n * 100} €" for n in range(10)])])
    doc = Document(await _fait(DocxSkill, tmp_path, f"# Contrat\n\n{articles}\n\n{tableau}"))
    section = doc.sections[0]
    assert section.page_width < section.page_height
    assert sum(c.width for c in doc.tables[0].rows[0].cells) <= section.page_width - section.left_margin - section.right_margin + 9525


@pytest.mark.parametrize(("tableau", "mot", "colonne"), [(ANNEE, "Septembre", 9), (SEMAINE, "Bernadette", 1), (SEMAINE, "Dimanche", 7)])
async def test_une_diapositive_garde_le_tableau_et_ses_mots_entiers(tmp_path, tableau, mot, colonne):
    """Au-delà de douze colonnes : « Ventes · 1200 € · 1250 € · … » en puces. À huit : « Bernadett/e »."""
    presentation = Presentation(await _fait(PptxSkill, tmp_path, f"## Atelier\n2027\n\n---\n\n## Suivi\n\n{tableau}"))
    table = next(f.table for d in presentation.slides for f in d.shapes if f.has_table)
    cellule = next(r.cells[colonne] for r in table.rows if r.cells[colonne].text == mot)
    taille = cellule.text_frame.paragraphs[0].font.size.pt
    place = table.columns[colonne].width / 12700 - (cellule.margin_left + cellule.margin_right) / 12700
    assert taille >= 9 and place >= len(mot) * taille * 0.6
    assert sum(c.width for c in table.columns) <= presentation.slide_width


@pytest.mark.parametrize("phrase", ["Surface : 3*4 m, soit 2*6 m²", "Surface : 3 * 4 m, prix : 2 * 40 €"])
@pytest.mark.parametrize("skill", [DocxSkill, PptxSkill, PdfSkill])
async def test_une_multiplication_garde_ses_etoiles(tmp_path, skill, phrase):
    """« 3*4 m, soit 2*6 m² » s'écrivait « 34 m, soit 26 m² » dans un Word et une présentation."""
    fini = await _fait(skill, tmp_path, f"## Atelier\nTravaux\n\n---\n\n## Chambre\n- {phrase}\n- Pose *comprise*" if skill is PptxSkill else f"# Chambre\n\n**Mesures.** {phrase}\n\nPose *comprise*.", "Chambre")
    if skill is DocxSkill:
        texte = "\n".join(p.text for p in Document(fini).paragraphs)
    elif skill is PptxSkill:
        texte = "\n".join(f.text_frame.text for d in Presentation(fini).slides for f in d.shapes if f.has_text_frame)
    else:
        texte = "\n".join(p.extract_text() for p in PdfReader(fini).pages)
    texte = texte.replace("\u00a0", " ")
    assert phrase in texte and "*comprise*" not in texte and "**" not in texte
