"""0.93 (Plateau, passe 2) : « Centre tout et mets les plats en rouge foncé ».

Le modèle avait bien cité les quatre plats, après leur couleur ; seule la
tournure « X en rouge » était lue et le centrage n'existait pas. Le fichier
revenait identique, la réponse annonçait le contraire.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from app.services import style_document as style
from app.services.skills.base import SkillParams
from app.services.skills.demande_de_document import demande_lue, note_sur_l_aspect, poser_la_demande
from app.services.skills.docx_generator import DocxSkill
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH

DEMANDE = "Centre tout et mets les plats en rouge foncé"
ROUGE, VERT = style._couleur_lue("rouge fonce"), style.COULEURS["vert"]
MENU = "# Menu du réveillon\n\n## Entrée\n\nFoie gras maison\n\n## Dessert\n\nBûche au chocolat\n\n| Tarif | 65 € |\n| --- | --- |\n| Enfant | 30 € |"
PROPOSITION = "Centrer tout le contenu. Mettre les plats en rouge foncé : « Foie gras maison » et « Bûche au chocolat »."


def _mots(lu):
    return {m["texte"]: {k: v for k, v in m.items() if k != "texte"} for m in (lu or {}).get("mots", [])}


@pytest.mark.parametrize("dit", [
    PROPOSITION,
    "En rouge foncé : « Foie gras maison », « Bûche au chocolat »",
    "« Foie gras maison » et « Bûche au chocolat » en rouge foncé",
    "Les plats (« Foie gras maison », « Bûche au chocolat ») en rouge foncé",
    "rouge foncé pour « Foie gras maison » et « Bûche au chocolat »",
])
def test_une_liste_citee_prend_sa_couleur_des_deux_cotes(dit):
    mots = _mots(style.style_demande([DEMANDE], dit))
    assert mots["Foie gras maison"] == mots["Bûche au chocolat"] == {"couleur": ROUGE}


def test_deux_couleurs_ne_se_melangent_pas():
    mots = _mots(style.style_dans("Mets en rouge foncé « Foie gras maison », puis en vert « Bûche au chocolat »."))
    assert mots["Foie gras maison"] == {"couleur": ROUGE} and mots["Bûche au chocolat"] == {"couleur": VERT}


@pytest.mark.parametrize(("message", "aspect"), [
    ("Mets « Objet » en italique", {"italique": True}), ("« Objet » souligné s'il te plaît", {"souligne": True}),
    ("Mets « Objet » en gras et souligné", {"gras": True, "souligne": True}),
])
def test_italique_et_souligne_se_lisent(message, aspect):
    assert _mots(style.style_dans(message)) == {"Objet": aspect}


@pytest.mark.parametrize(("message", "centre"), [
    (DEMANDE, "tout"), ("Le texte centré, c'est mieux", "tout"), ("Centre le titre", "titre"), ("Mets le titre centré", "titre"),
    ("Mets ça au milieu de la page", "tout"), ("Remets tout à gauche", ""),
])
def test_le_centrage_se_comprend(message, centre):
    assert style.style_dans(message)["centre"] == centre


@pytest.mark.parametrize("message", [
    "Une lettre au centre de formation de Manosque", "Rendez-vous en centre-ville", "Centre la présentation sur les prix",
    "Un document centré sur la sécurité", "Le centre de tout, c'est le client", "Écris au centre commercial",
])
def test_un_centre_du_sujet_ne_centre_rien(message):
    assert "centre" not in (style.style_dans(message) or {})


@pytest.mark.asyncio
async def test_le_menu_sort_centre_avec_ses_plats_en_rouge(tmp_path: Path):
    metadata = demande_lue([DEMANDE], "docx", PROPOSITION)
    resultat = await DocxSkill(output_dir=tmp_path).execute(SkillParams(title="Menu", content=MENU, metadata=metadata))
    doc = Document(str(resultat.file_path))
    textes = [p for p in doc.paragraphs if p.text.strip()]
    assert all(p.alignment == WD_ALIGN_PARAGRAPH.CENTER for p in textes)
    assert all(p.alignment == WD_ALIGN_PARAGRAPH.CENTER for t in doc.tables for c in t._cells for p in c.paragraphs)
    rouges = [r.text for p in textes for r in p.runs if r.font.color.type and str(r.font.color.rgb) == ROUGE]
    assert rouges == ["Foie gras maison", "Bûche au chocolat"]


@pytest.mark.asyncio
async def test_centrer_le_titre_laisse_le_texte_a_gauche(tmp_path: Path):
    metadata = demande_lue(["Centre le titre"], "docx")
    resultat = await DocxSkill(output_dir=tmp_path).execute(SkillParams(title="Menu", content=MENU, metadata=metadata))
    centres = [p.text for p in Document(str(resultat.file_path)).paragraphs if p.alignment == WD_ALIGN_PARAGRAPH.CENTER]
    assert centres[0] == "Menu du réveillon" and "Foie gras maison" not in centres


@pytest.mark.parametrize(("fmt", "message", "sur_le_recu"), [
    ("docx", "Mets les plats en rouge foncé", "« plats » n'est pas écrit ainsi"),
    ("docx", "Ajoute mon logo en haut et passe en paysage", "aucun logo enregistré"),
    ("pptx", "Centre tout", "centrage ne change pas dans un PowerPoint"),
    ("docx", "Souligne les dates", "n'a pas été comprise"),
    ("pdf", "Mets les titres en vert", "mise en page standard"),
])
def test_ce_que_le_fichier_n_aura_pas_se_lit_sur_le_recu(fmt, message, sur_le_recu):
    carte = {"format": fmt, "content": MENU}
    poser_la_demande(carte, [message])
    note_sur_l_aspect(carte, message)
    assert sur_le_recu in carte["_aspect_inchange"]


@pytest.mark.parametrize("message", [
    DEMANDE, "Un Word sur les couleurs de l'automne", "Ajoute une photo de marque dans la liste du matériel et écris 12 lettres",
    "Remplace le chapon par un filet de bœuf",
])
def test_rien_a_signaler_quand_l_aspect_est_la(message):
    carte = {"format": "docx", "content": MENU, "style": PROPOSITION if message == DEMANDE else None}
    poser_la_demande(carte, [message])
    note_sur_l_aspect(carte, message)
    assert "_aspect_inchange" not in carte


AFFICHE = "# Les Tables de Karima\n\n## Tajine : 13,50 €\n\nCouscous : 14 €\n\n| Plat | Prix |\n| --- | --- |\n| Lasagnes | 9,50 € |\n\n12 parts par plat"
EN_PASSANT = "Fais une affiche Word pour mon stand. Écris gros, centré, souligne les prix et ajoute mon logo"


@pytest.mark.asyncio
async def test_l_affiche_du_marche_a_tout_ce_qui_se_dit_en_passant(tmp_path: Path):
    """Chez Mistral Large, la carte est partie sans centrage ni souligné, et rien ne le disait."""
    carte = {"format": "docx", "content": AFFICHE, "style": "fond blanc, titres en terracotta foncé, les prix 13,50 €, 14 € et 9,50 € en rouge vif"}
    poser_la_demande(carte, [EN_PASSANT])
    note = note_sur_l_aspect(carte, EN_PASSANT)
    assert "« les prix » souligné" in note and "centré" in note
    assert carte["_aspect_inchange"] == "aucun logo enregistré. Dans Paramètres, Profil, clique sur « Choisir un logo », puis sur « Enregistrer »."
    resultat = await DocxSkill(output_dir=tmp_path).execute(
        SkillParams(title="Affiche", content=AFFICHE, metadata={cle: carte[cle] for cle in ("_style_demande", "_demande_lue")}))
    doc = Document(str(resultat.file_path))
    tous = [*doc.paragraphs, *(p for t in doc.tables for c in t._cells for p in c.paragraphs)]
    assert [r.text.replace("\u00a0", " ") for p in tous for r in p.runs if r.font.underline] == ["13,50 €", "14 €", "9,50 €"]
    assert all(p.alignment == WD_ALIGN_PARAGRAPH.CENTER for p in tous if p.text.strip())
    assert doc.styles["Normal"].font.size.pt > 14


@pytest.mark.parametrize(("message", "aspect"), [
    ("Mets les prix en rouge foncé", {"couleur": ROUGE}), ("Mets tous les prix en gras", {"gras": True}),
    ("souligne les tarifs", {"souligne": True}), ("Une affiche bleue, avec les prix en vert", {"couleur": VERT}),
])
def test_les_prix_sont_tous_les_montants(message, aspect):
    assert _mots(style.style_dans(message))["les prix"] == aspect


@pytest.mark.parametrize("message", [
    "Mets les prix négatifs en rouge", "Une lettre qui souligne les prix cassés du concurrent", "Augmente les prix de 3 %",
])
def test_un_prix_du_sujet_ne_souligne_rien(message):
    assert "les prix" not in _mots(style.style_dans(message))
