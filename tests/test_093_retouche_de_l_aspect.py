"""0.93 (Plateau, passe 1) : « écris plus gros et mets « Volpi Plomberie » en vert ».

Le fichier revenait identique, et la réponse affirmait « texte agrandi, nom
affiché en vert ». Une retouche compare ou nomme un passage ; seules les
tournures d'une première demande étaient lues.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from app.services import style_document as style
from app.services.skills.base import SkillParams
from app.services.skills.demande_de_document import demande_lue, note_sur_l_aspect, poser_la_demande
from app.services.skills.docx_generator import DocxSkill
from app.services.skills.pptx_generator import PptxSkill
from app.services.skills.xlsx_generator import XlsxSkill
from docx import Document
from openpyxl import load_workbook
from pptx import Presentation

VERT, BLEU, ROUGE = style.COULEURS["vert"], style.COULEURS["bleu"], style.COULEURS["rouge"]
RETOUCHE = "Écris plus gros, c’est pour des clients âgés, et mets « Volpi Plomberie » en vert."
LETTRE = (
    "Sonia Volpi\nVolpi Plomberie\n04200 Sisteron\n\n[Nom du client]\n[Adresse du client]\n\n"
    "Sisteron, le 22 décembre 2026\n\nObjet : évolution de nos tarifs\n\nMadame, Monsieur,\n\n"
    "Les tarifs de Volpi Plomberie augmentent de 3 %.\n\n"
    "Veuillez agréer, Madame, Monsieur, nos salutations distinguées.\n\nSonia Volpi\nVolpi Plomberie"
)


@pytest.mark.parametrize("message", [
    RETOUCHE, "Mets le texte plus gros", "agrandis le texte", "écris en plus grand", "Le texte est trop petit",
    "Écriture plus grande s'il te plaît", "augmente la taille du texte", "les caractères sont trop petits",
    "C'est trop petit", "C'est écrit trop petit, agrandis",
])
def test_plus_gros_se_comprend_en_retouche(message):
    assert style.style_dans(message)["grand"] is True


@pytest.mark.parametrize("message", [
    "Fais un tableau de mes plus gros clients", "En gros, il me faut une page", "Le plus grand chantier d'abord",
    "Un devis pour un ballon plus grand que l'ancien",
    "Écris au propriétaire que le local est trop petit", "Une lettre : c'est trop petit pour mes quatre salariés",
])
def test_le_sujet_ne_change_pas_la_taille(message):
    assert not (style.style_dans(message) or {}).get("grand")


def test_revenir_a_la_taille_normale():
    messages = ["Finalement c'est trop gros", "Écris plus gros", "Un Word aux titres verts"]
    assert style.style_demande(messages)["grand"] is False


@pytest.mark.parametrize(("message", "accents"), [
    ("Mets-le en vert", [VERT]), ("La même chose en bleu", [BLEU]), ("Remplace le bleu par du vert", [VERT]),
    ("Change la couleur, mets du rouge", [ROUGE]), ("Plutôt en vert", [VERT]), ("Mets la lettre en bleu", [BLEU]),
])
def test_une_couleur_de_retouche_colore_le_document(message, accents):
    assert style.style_dans(message)["accents"] == accents


@pytest.mark.parametrize("message", [
    "Mets en rouge les montants négatifs", "Un devis pour mettre la cuisine en blanc", "Je veux mettre mes camions en bleu",
    "Remplace le robinet par du neuf",
])
def test_une_couleur_du_sujet_ne_colore_rien(message):
    assert style.style_dans(message) is None


def test_enlever_le_fond_noir_donne_un_fond_clair():
    lu = style.style_demande(["Enlève la diapo 3 et le fond noir"])
    assert not style.palette_des_diapositives(lu).sombre


def test_mon_nom_en_bleu_attend_les_mots_du_modele():
    assert style.style_dans("Mets mon nom en bleu") is None
    lu = style.style_demande(["Mets mon nom en bleu"], "« Sonia Volpi » en bleu")
    assert lu["mots"] == [{"texte": "Sonia Volpi", "couleur": BLEU}] and "accents" not in lu


def test_la_date_en_gras_et_mon_nom_en_bleu():
    message = "Mets la date en gras et mon nom en bleu."
    lu = style.style_demande([message], "« 22 décembre 2026 » en gras ; « Sonia Volpi » en bleu, aux deux occurrences.")
    assert lu == {"mots": [{"texte": "22 décembre 2026", "gras": True}, {"texte": "Sonia Volpi", "couleur": BLEU}]}
    carte = {"format": "docx", "content": LETTRE, "style": "« 22 décembre 2026 » en gras ; « Sonia Volpi » en bleu"}
    poser_la_demande(carte, [message])
    note = note_sur_l_aspect(carte, message)
    assert "« 22 décembre 2026 » en gras" in note and "« Sonia Volpi » en couleur" in note and "pas écrit ainsi" not in note


@pytest.mark.parametrize(("message", "mots"), [
    ("Mets « Objet » en gras", [{"texte": "Objet", "gras": True}]),
    ("Mets « Objet » en gras et en bleu", [{"texte": "Objet", "couleur": BLEU, "gras": True}]),
    ("Mets le total en gras", [{"texte": "total", "gras": True}]),
])
def test_le_gras_se_lit_comme_la_couleur(message, mots):
    assert style.style_dans(message)["mots"] == mots


def test_le_gras_n_ouvre_pas_les_couleurs_au_modele():
    assert style.style_demande(["Mets la date en gras"], "titres bleus, accent terracotta") is None


@pytest.mark.asyncio
async def test_la_date_de_la_lettre_passe_en_gras(tmp_path: Path):
    doc = Document(await _produire(DocxSkill(output_dir=tmp_path), LETTRE, ["Mets « 22 décembre 2026 » en gras"], "docx"))
    assert [r.text for p in doc.paragraphs for r in p.runs if r.bold] == ["22 décembre 2026", "Objet :"]


def test_deux_retouches_de_suite_se_gardent():
    lu = style.style_demande(["Mets « Objet » en rouge", RETOUCHE])
    assert [m["texte"] for m in lu["mots"]] == ["Objet", "Volpi Plomberie"] and lu["grand"] is True


async def _produire(skill, contenu: str, messages: list[str], fmt: str):
    resultat = await skill.execute(SkillParams(title="Document", content=contenu, metadata=demande_lue(messages, fmt)))
    return str(resultat.file_path)


@pytest.mark.asyncio
async def test_la_lettre_grandit_et_le_nom_est_vert(tmp_path: Path):
    doc = Document(await _produire(DocxSkill(output_dir=tmp_path), LETTRE, [RETOUCHE], "docx"))
    assert doc.styles["Normal"].font.size.pt >= 14
    verts = [r.text for p in doc.paragraphs for r in p.runs if r.font.color.type and str(r.font.color.rgb) == VERT]
    assert verts == ["Volpi Plomberie"] * 3
    assert "Les tarifs de Volpi Plomberie augmentent de 3 %." in [
        p.text.replace("\u00a0", " ") for p in doc.paragraphs], "le texte reste entier"


@pytest.mark.asyncio
async def test_une_lettre_en_vert_montre_du_vert(tmp_path: Path):
    doc = Document(await _produire(DocxSkill(output_dir=tmp_path), LETTRE, ["Mets-la en vert"], "docx"))
    colores = [r.text for p in doc.paragraphs for r in p.runs if r.font.color.type]
    assert colores[:2] == ["Sonia Volpi", "Objet :"]


@pytest.mark.asyncio
async def test_le_total_en_rouge_colore_le_montant(tmp_path: Path):
    contenu = "## Chantiers\n| Client | Montant (€) | Statut |\n| --- | --- | --- |\n| Durand | 4800 | fini |\n| Martin | 7250 | en cours |\n| Total | =SUM(B2:B3) | |\n"
    chemin = await _produire(XlsxSkill(output_dir=tmp_path), contenu, ["Mets le total en rouge et la colonne Statut en vert, écris plus gros"], "xlsx")
    ws = load_workbook(chemin).active
    lignes = {str(r[0].value): r for r in ws.iter_rows() if r[0].value}
    assert lignes["Total"][1].font.color.rgb.endswith(ROUGE) and lignes["Total"][1].value.startswith("=SUM(")
    assert lignes["Durand"][2].font.color.rgb.endswith(VERT) and not lignes["Durand"][1].font.color.rgb.endswith(ROUGE)
    assert lignes["Durand"][0].font.sz >= 14


@pytest.mark.asyncio
async def test_le_total_en_rouge_ne_rougit_pas_le_classeur(tmp_path: Path):
    """Relevé chez Mistral : l'argument `style` citait deux passages ; tout le classeur virait au rouge,
    et l'en-tête « Total (h) », rouge sur rouge, disparaissait."""
    contenu = "## Heures\n| Salarié | Lundi (h) | Mardi (h) | Total (h) |\n| --- | --- | --- | --- |\n| Karim | 8 | 8 | =SUM(B2:C2) |\n| Joël | 7 | 7 | =SUM(B3:C3) |\n| Total | =SUM(B2:B3) | =SUM(C2:C3) | =SUM(D2:D3) |\n"
    proposition = "Les passages « Total (h) » et « Total » en rouge, ainsi que les valeurs de la colonne « Total (h) » et de la ligne « Total »."
    metadata = demande_lue(["Mets le total en rouge et enlève Franck."], "xlsx", proposition)
    assert "accents" not in metadata["_style_demande"]
    resultat = await XlsxSkill(output_dir=tmp_path).execute(SkillParams(title="Heures", content=contenu, metadata=metadata))
    lignes = {str(r[0].value): r for r in load_workbook(str(resultat.file_path)).active.iter_rows() if r[0].value}
    assert lignes["Total"][1].font.color.rgb.endswith(ROUGE) and lignes["Karim"][3].font.color.rgb.endswith(ROUGE)
    assert not lignes["Karim"][1].font.color.rgb.endswith(ROUGE)
    entete = lignes["Salarié"][3]
    assert entete.value == "Total (h)" and style.contraste(entete.font.color.rgb[-6:], entete.fill.fgColor.rgb[-6:]) >= 4.5


@pytest.mark.asyncio
async def test_un_passage_de_diapositive_se_colore(tmp_path: Path):
    contenu = "# Réunion\nVolpi Plomberie\n\n---\n\n## Sécurité\n- Casque obligatoire sur le chantier\n- Harnais en hauteur\n"
    prs = Presentation(await _produire(PptxSkill(output_dir=tmp_path), contenu, ["Mets « Casque obligatoire » en rouge, fond blanc"], "pptx"))
    rouges = [r.text for s in prs.slides for f in s.shapes if f.has_text_frame for p in f.text_frame.paragraphs for r in p.runs
              if r.font.color and r.font.color.type and str(r.font.color.rgb) == ROUGE]
    assert rouges == ["Casque obligatoire"]


@pytest.mark.parametrize(("fmt", "message", "contenu", "attendu"), [
    ("docx", RETOUCHE, LETTRE, ["un texte plus gros", "« Volpi Plomberie » en couleur"]),
    ("docx", "Mets « Marie Durand » en vert", LETTRE, ["n'est pas écrit ainsi"]),
    ("docx", "Mets en rouge les montants négatifs, couleur vive", LETTRE, ["aucune des retouches"]),
    ("pdf", "Mets les titres en vert", LETTRE, ["mise en page standard"]),
    ("pptx", "Écris plus gros", LETTRE, ["ne change pas dans un PowerPoint"]),
])
def test_le_modele_sait_ce_que_le_fichier_aura(fmt, message, contenu, attendu):
    carte = {"format": fmt, "content": contenu}
    poser_la_demande(carte, [message])
    note = note_sur_l_aspect(carte, message)
    assert all(phrase in note for phrase in attendu), note


def test_sans_aspect_demande_aucune_note():
    assert note_sur_l_aspect({"format": "docx", "content": LETTRE}, "Ajoute que les devis signés gardent l'ancien prix") == ""
