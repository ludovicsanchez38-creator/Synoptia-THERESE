"""Un total sur deux cases, un prix barré en titre, une signature, un mot de métier pris pour une couleur. Données inventées."""
import zipfile

import pytest
from app.services.skills.base import SkillParams
from app.services.skills.demande_de_document import ASPECT_INCHANGE, note_sur_l_aspect
from app.services.skills.docx_generator import DocxSkill
from app.services.skills.markdown_table import rang_complet
from app.services.skills.pdf_generator import PdfSkill
from app.services.skills.pptx_generator import PptxSkill
from app.services.skills.xlsx_generator import XlsxSkill
from docx import Document
from openpyxl import load_workbook
from pptx import Presentation
from pypdf import PdfReader

DEVIS = (
    "| Prestation | Quantité | Prix unitaire HT | Total HT |\n|---|---|---|---|\n| Camion | 1 | 380,00 € | 380,00 € |\n| Déménageurs | 24 h | 28,00 € | 672,00 € |\n"
    "| **Total HT** | **1 052,00 €** |\n| TVA 20 % | 210,40 € |\n| **Total TTC** | **1 262,40 €** |")


async def _docx(tmp_path, contenu, **plus):
    resultat = await DocxSkill(tmp_path).execute(SkillParams(title="Devis", content=contenu, **plus))
    return Document(resultat.file_path)


def _texte_pdf(chemin):
    return "\n".join(p.extract_text() for p in PdfReader(chemin).pages).replace("\u00a0", " ")


async def test_un_total_de_deux_cases_va_sous_la_derniere_colonne_en_word(tmp_path):
    """« | Total TTC | 1 262,40 € | » mettait le total sous « Quantité »."""
    table = (await _docx(tmp_path, f"# Devis\n\n{DEVIS}")).tables[0]
    assert [c.text.replace("\u00a0", " ") for c in table.rows[-1].cells] == ["Total TTC", "", "", "1 262,40 €"]


async def test_en_powerpoint_aussi(tmp_path):
    fichier = await PptxSkill(tmp_path).execute(SkillParams(title="Devis", content=f"## Déménagement\nLe Goff\n\n---\n\n## Devis\n\n{DEVIS}"))
    tables = [f.table for d in Presentation(fichier.file_path).slides for f in d.shapes if f.has_table]
    assert [c.text.replace("\u00a0", " ") for c in tables[0].rows[len(tables[0].rows) - 1].cells] == ["Total TTC", "", "", "1 262,40 €"]


@pytest.mark.parametrize("contenu", [DEVIS, DEVIS.replace("|---|---|---|---|", "|---|---|---|")])
async def test_le_pdf_n_imprime_plus_les_barres_du_total(tmp_path, contenu):
    """Le rang plus court coupait le tableau : « | Total TTC | 1 262,40 € | » s'imprimait avec ses barres."""
    resultat = await PdfSkill(tmp_path).execute(SkillParams(title="Devis", content=f"# Devis\n\n{contenu}\n\nValable un mois."))
    texte = _texte_pdf(resultat.file_path)
    assert "|" not in texte and "---" not in texte and "1 262,40 €" in texte and "Valable un mois." in texte


async def test_deux_tableaux_colles_ne_perdent_rien_en_pdf(tmp_path):
    """Le second trait, comme celui qu'un modèle pose avant le total, s'imprimait « --- » dans les cases."""
    resultat = await PdfSkill(tmp_path).execute(SkillParams(title="Suivi", content="| A | B |\n|---|---|\n| 1 | 2 |\n| C | D |\n|---|---|\n| 3 | 4 |"))
    texte = _texte_pdf(resultat.file_path)
    assert "---" not in texte and all(lettre in texte for lettre in "ABCD1234")


@pytest.mark.parametrize(("rang", "attendu"), [
    (["Total TTC", "12 €"], ["Total TTC", "", "", "12 €"]), (["**TVA 20 %**", "2 €"], ["**TVA 20 %**", "", "", "2 €"]), (["Reste à payer", "3 €"], ["Reste à payer", "", "", "3 €"]),
    (["Net à payer", "30 %", "3 €"], ["Net à payer", "", "30 %", "3 €"]), (["Camion", "1"], ["Camion", "1", "", ""]), (["Total"], ["Total", "", "", ""]), (["Netto", "1"], ["Netto", "1", "", ""])])
def test_seul_un_pied_de_tableau_se_cale_a_droite(rang, attendu):
    assert rang_complet(rang, 4) == attendu


async def test_un_titre_garde_son_prix_barre(tmp_path):
    """L'affiche imprimait « Couleur : ~~45 €~~ 35 € » en grand."""
    doc = await _docx(tmp_path, "# Couleur : ~~45 €~~ 35 €\n\nJusqu'au 31 janvier\n\nSur rendez-vous au 04 92 00 00 00", metadata={"_affiche": True})
    titre = next(p for p in doc.paragraphs if "Couleur" in p.text)
    assert "~" not in titre.text and "".join(r.text for r in titre.runs if r.font.strike).replace("\u00a0", " ") == "45 €"
    assert "04\u00a092\u00a000\u00a000\u00a000" in "\n".join(p.text for p in doc.paragraphs)


async def test_bon_pour_accord_laisse_la_place_de_signer(tmp_path):
    table = (await _docx(tmp_path, "# Devis\n\n| Le déménageur | Le client (bon pour accord) |\n|---|---|\n| | |")).tables[0]
    assert len(table.rows) == 1 and table.rows[0].height.cm >= 1.9
    assert abs(table.rows[0].cells[0].width - table.rows[0].cells[1].width) < 9525


async def test_le_surplus_de_largeur_va_au_libelle(tmp_path):
    """Donné à « Prix unitaire HT », il coupait « Déménageurs » avant son « s »."""
    cellules = (await _docx(tmp_path, f"# Devis\n\n{DEVIS}")).tables[0].rows[0].cells
    assert cellules[0].width == max(c.width for c in cellules)


async def test_un_reste_calcule_se_colore(tmp_path):
    """« Les restes de 180 € en rouge » : annoncés en couleur, ils restaient noirs, la case porte une formule."""
    mots = {"mots": [{"texte": "Reste (€) : 180", "couleur": "C00000", "colonne": "Reste (€)", "critere": "180"}]}
    resultat = await XlsxSkill(tmp_path).execute(SkillParams(
        title="Commandes", content="| Cliente | Prix (€) | Acompte (€) | Reste (€) |\n|---|---|---|---|\n| Bon | 280 | 100 | =B2-C2 |\n| Roche | 24 | 24 | =B3-C3 |",
        metadata={"_style_demande": mots}))
    ws = load_workbook(resultat.file_path).active
    couleurs = [str(ws.cell(ligne, 4).font.color.rgb)[-6:] if ws.cell(ligne, 4).font.color else "" for ligne in (4, 5)]
    assert couleurs[0] == "C00000" and couleurs[1] != "C00000"


@pytest.mark.parametrize("message", ["fais un pdf de mes tarifs : la couleur 35 €, la coupe 20 €", "un PDF pour la bibliothèque : 2 côtés 200x30, 1 fond 200x80", "un pdf du stage : trois styles de danse"])
def test_un_mot_du_metier_n_est_pas_un_aspect_refuse(message):
    """Le reçu disait à la coiffeuse « ce PDF garde la mise en page standard, sans l'aspect demandé »."""
    arguments = {"format": "pdf", "content": "Tarifs"}
    note = note_sur_l_aspect(arguments, message)
    assert ASPECT_INCHANGE not in arguments and "sans la couleur" not in note


@pytest.mark.parametrize("message", ["un pdf avec le titre en rouge", "fais un PDF, fond crème, écrit gros"])
def test_un_aspect_vraiment_demande_en_pdf_se_dit(message):
    arguments = {"format": "pdf", "content": "Tarifs"}
    assert "Un Word" in note_sur_l_aspect(arguments, message) or "propose un Word" in note_sur_l_aspect(arguments, message)
    assert "sans l'aspect demandé" in arguments[ASPECT_INCHANGE]


def test_centree_apres_un_point_se_lit():
    from app.services.style_document import style_dans

    assert (style_dans("Rosé 9,90. centrée, titres en lie de vin") or {}).get("centre")


async def test_un_word_se_relit(tmp_path):
    resultat = await DocxSkill(tmp_path).execute(SkillParams(title="Devis", content=f"# Devis\n\n{DEVIS}"))
    with zipfile.ZipFile(resultat.file_path) as z:
        assert z.testzip() is None
