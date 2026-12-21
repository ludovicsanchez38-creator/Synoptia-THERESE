"""0.93 : un Word qu'on peut envoyer.

Banc du 21/12 : pages au format américain, tableaux en grille nue aux colonnes
égales, titres bleus quand « vert foncé » était demandé, courrier mis en page
comme un rapport avec la signature seule en page 2, saut de page impossible.
"""
from pathlib import Path

import pytest
from app.services.export_profile import ExportProfile, reset_export_profile, save_export_profile
from app.services.skills.base import SkillParams
from app.services.skills.demande_de_document import demande_lue
from app.services.skills.docx_generator import DocxSkill
from app.services.skills.lettre_docx import est_une_lettre
from app.services.skills.marques_document import est_un_saut_de_page
from app.services.skills.pdf_generator import PdfSkill
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Cm, Mm

PROPOSITION = """# Proposition commerciale

**Client :** M. et Mme Lefort
**Lieu :** Digne

## Détail

| Prestation | Quantité | Prix HT |
| --- | --- | --- |
| Douche à l'italienne 90 x 120, fournie et posée | 1 | 2 450,00 € |
| Carrelage | 14 m² | 910,00 € |
| **Total HT** | | **3 360,00 €** |

## Règlement

- Acompte de 30 % à la commande
"""

LETTRE = """# Courrier au propriétaire

Camille Arnaud
Atelier Arnaud
[Téléphone]

[Nom du propriétaire]
[Adresse du propriétaire]

Forcalquier, le 21 décembre 2026

Objet : réparation du rideau métallique

Madame, Monsieur,

Le rideau métallique est bloqué depuis le 3 décembre.

Je vous prie d'agréer, Madame, Monsieur, mes salutations distinguées.

Camille Arnaud
Atelier Arnaud
"""


async def _word(tmp_path: Path, contenu: str, demande: str = "", titre: str = "Document"):
    resultat = await DocxSkill(output_dir=tmp_path).execute(
        SkillParams(title=titre, content=contenu, metadata=demande_lue([demande], "docx")))
    return Document(str(resultat.file_path))


@pytest.mark.asyncio
async def test_la_page_est_au_format_a4(tmp_path):
    section = (await _word(tmp_path, PROPOSITION)).sections[0]
    assert (round(section.page_width / Mm(1)), round(section.page_height / Mm(1))) == (210, 297)


@pytest.mark.asyncio
async def test_les_titres_prennent_la_couleur_demandee(tmp_path):
    doc = await _word(tmp_path, PROPOSITION, "je veux des titres en vert foncé")
    for nom in ("Title", "Heading 1", "Heading 2"):
        assert str(doc.styles[nom].font.color.rgb) == "1D5033"
    titre = next(p for p in doc.paragraphs if p.style.name == "Title")
    assert {str(r.font.color.rgb) for r in titre.runs} == {"1D5033"}


@pytest.mark.asyncio
async def test_la_charte_enregistree_pilote_le_word_du_chat(tmp_path):
    save_export_profile(ExportProfile(title_color="#7A1E2C", heading_color="#7A1E2C", h2_color="#A9643A", body_font="Georgia"))
    try:
        doc = await _word(tmp_path, PROPOSITION)
        assert str(doc.styles["Title"].font.color.rgb) == "7A1E2C" and doc.styles["Normal"].font.name == "Georgia"
        demande = await _word(tmp_path, PROPOSITION, "titres en vert foncé")
        assert str(demande.styles["Title"].font.color.rgb) == "1D5033", "la demande passe avant la charte"
    finally:
        reset_export_profile()


@pytest.mark.asyncio
async def test_le_tableau_est_compose(tmp_path):
    doc = await _word(tmp_path, PROPOSITION, "titres en vert foncé")
    table = doc.tables[0]
    entete = table.rows[0]
    assert entete._tr.trPr.find(qn("w:tblHeader")) is not None, "l'en-tête se répète"
    assert entete.cells[0]._tc.tcPr.find(qn("w:shd")).get(qn("w:fill")) == "1D5033"
    assert all(r._tr.trPr.find(qn("w:cantSplit")) is not None for r in table.rows)
    assert table.cell(1, 2).paragraphs[0].alignment == WD_ALIGN_PARAGRAPH.RIGHT
    assert table.cell(1, 0).paragraphs[0].alignment != WD_ALIGN_PARAGRAPH.RIGHT
    assert table.cell(3, 0)._tc.tcPr.find(qn("w:shd")) is not None, "le total se voit"
    largeurs = [c.width for c in table.columns]
    assert largeurs[0] > 1.8 * largeurs[1], "la désignation a la place de son texte"
    section = doc.sections[0]
    assert sum(largeurs) <= section.page_width - section.left_margin - section.right_margin + 10
    # Ordre exigé par le schéma Word : bordures, fond, alignement vertical.
    enfants = [e.tag.split("}")[1] for e in entete.cells[0]._tc.tcPr]
    assert enfants == ["tcW", "tcBorders", "shd", "vAlign"]


@pytest.mark.asyncio
async def test_un_courrier_a_la_forme_d_une_lettre(tmp_path):
    doc = await _word(tmp_path, LETTRE, titre="Courrier au propriétaire")
    textes = [p.text for p in doc.paragraphs]
    assert not any(p.style.name in ("Title", "Heading 1") for p in doc.paragraphs), textes
    par_texte = {p.text: p for p in doc.paragraphs}
    a_droite = {t for t, p in par_texte.items() if (p.paragraph_format.left_indent or 0) >= Cm(8)}
    assert {"[Nom du propriétaire]", "[Adresse du propriétaire]", "Forcalquier, le 21 décembre 2026"} <= a_droite
    assert "[Téléphone]" not in a_droite
    objet = par_texte["Objet : réparation du rideau métallique"]
    assert objet.runs[0].bold
    # Signature à droite, jamais seule sur la page suivante.
    signature = doc.paragraphs[-1]
    assert signature.text == "Atelier Arnaud" and signature.paragraph_format.left_indent >= Cm(8)
    assert doc.paragraphs[-3].paragraph_format.keep_with_next is True
    attendus = [ligne for ligne in LETTRE.split("\n") if ligne and not ligne.startswith("# ")]
    assert sorted(textes) == sorted(attendus), "tout le texte y est, une fois"


@pytest.mark.parametrize("contenu", [
    PROPOSITION,
    "# Compte rendu\n\n## Objet\nLa réunion\n\n## Suite\n- a\n- b\n- c",
    "Bonjour,\n\nVoici le document.\n\nCordialement,\nCamille",
])
def test_ce_qui_n_est_pas_une_lettre_garde_sa_mise_en_page(contenu):
    assert not est_une_lettre(contenu)


@pytest.mark.parametrize("ligne", [
    "[saut de page]", "[Saut de page]", "**[saut de page]**", "--- saut de page ---", "\\newpage", "<!-- pagebreak -->",
    '<div style="page-break-before: always;"></div>', '<div style="page-break-after: always">',
])
def test_les_formes_du_saut_de_page(ligne):
    assert est_un_saut_de_page(ligne)


def test_une_phrase_qui_parle_de_saut_de_page_reste_du_texte():
    assert not est_un_saut_de_page("Insérer un saut de page avant le corrigé")


QUESTIONNAIRE = "# Quiz\n\n1. Question une\n2. Question deux\n\n[saut de page]\n\n## Corrigé\n\nRéponse une\n\n[saut de page]\n"


@pytest.mark.asyncio
async def test_le_word_pose_le_saut_de_page_et_n_imprime_pas_la_marque(tmp_path):
    doc = await _word(tmp_path, QUESTIONNAIRE)
    sauts = doc.element.body.xpath('.//w:br[@w:type="page"]')
    assert len(sauts) == 1, "ni page blanche en fin, ni marque oubliée"
    assert not any("saut de page" in p.text.lower() for p in doc.paragraphs)
    corps = [p.text for p in doc.paragraphs]
    rang = next(i for i, p in enumerate(doc.paragraphs) if p._p.xpath('.//w:br[@w:type="page"]'))
    assert "Question deux" in corps[:rang][-1] and "Corrigé" in corps[rang + 1]


@pytest.mark.asyncio
async def test_le_pdf_pose_le_meme_saut_de_page(tmp_path):
    from pypdf import PdfReader

    resultat = await PdfSkill(output_dir=tmp_path).execute(SkillParams(title="Quiz", content=QUESTIONNAIRE))
    pages = [page.extract_text() for page in PdfReader(str(resultat.file_path)).pages]
    assert len(pages) == 2
    assert "Question deux" in pages[0] and "Corrigé" not in pages[0] and "Corrigé" in pages[1]
    assert not any("saut de page" in p.lower() for p in pages)


@pytest.mark.asyncio
async def test_une_citation_devient_un_encadre(tmp_path):
    doc = await _word(tmp_path, "# Note\n\nUn paragraphe.\n\n> À retenir avant lundi.\n\nLa suite.")
    encadre = next(p for p in doc.paragraphs if p.text == "À retenir avant lundi.")
    ordre = [e.tag.split("}")[1] for e in encadre._p.pPr]
    assert ordre.index("pBdr") < ordre.index("shd") < ordre.index("ind")


def test_le_modele_connait_la_marque():
    from app.services.workspace_tools import GENERATE_DOCUMENT_TOOL

    contenu = GENERATE_DOCUMENT_TOOL["function"]["parameters"]["properties"]["content"]["description"]
    assert "[saut de page]" in contenu and "[saut de page]" in GENERATE_DOCUMENT_TOOL["function"]["description"]


@pytest.mark.asyncio
async def test_des_lignes_courtes_qui_se_suivent_forment_un_bloc(tmp_path):
    doc = await _word(tmp_path, "# Offre\n\nAtelier Arnaud\nForcalquier\n[téléphone]\n\nVoici notre proposition.")
    espaces = {p.text: p.paragraph_format.space_after for p in doc.paragraphs}
    assert espaces["Atelier Arnaud"] == espaces["Forcalquier"] and espaces["Atelier Arnaud"].pt == 1
    assert espaces["[téléphone]"] is None


@pytest.mark.asyncio
async def test_le_point_d_exclamation_ne_reste_pas_seul(tmp_path):
    doc = await _word(tmp_path, "# Bienvenue à Banon !\n\nBonjour à tous.\n\nÀ bientôt.")
    assert next(p for p in doc.paragraphs if p.style.name == "Title").text == "Bienvenue à Banon\u00a0!"


async def test_gros_caracteres_a_lire_de_loin(tmp_path):
    """Vu le 21/12 : une consigne de cuisine « gros caractères, bordeaux » sortait en 11 points bleus."""
    fiche = "# Nettoyage de la chambre froide\n\n## Tous les lundis\n\n1. Vider les étagères\n2. Laver\n3. Rincer\n"
    doc = await _word(tmp_path, fiche, "Une fiche à afficher en cuisine. Gros caractères, bordeaux, qu'on la lise de loin.")
    assert doc.styles["Normal"].font.size.pt >= 18 and doc.styles["Title"].font.size.pt > 40
    assert str(doc.styles["Heading 2"].font.color.rgb) == "6E1B2E"
    liste = doc.styles["List Number"].paragraph_format
    assert liste.left_indent.pt >= doc.styles["Normal"].font.size.pt * 1.5, "« 1. » ne colle pas au texte"
    ordinaire = await _word(tmp_path, fiche, "Une fiche Word")
    assert ordinaire.styles["Normal"].font.size.pt == 11


async def test_un_montant_ne_se_coupe_pas_dans_un_paragraphe(tmp_path):
    doc = await _word(tmp_path, "# Budget\n\nLe budget global est de 162 000,00 € pour toute la maison.\n\n| Poste | Prix |\n| --- | --- |\n| Roses | 12,50 € |\n")
    assert any("162\u00a0000,00\u00a0€" in p.text for p in doc.paragraphs)
    assert doc.tables[0].rows[1].cells[1].text == "12,50 €", "une case d'un seul montant reste telle quelle"


async def test_la_lettre_laisse_la_place_de_signer(tmp_path):
    doc = await _word(tmp_path, LETTRE)
    nom = [p for p in doc.paragraphs if p.text.startswith("Camille Arnaud")][-1]
    assert nom.paragraph_format.space_before.pt >= 40
