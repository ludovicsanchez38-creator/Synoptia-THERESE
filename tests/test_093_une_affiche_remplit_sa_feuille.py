"""0.93 (Plateau, passe 9) : « trop petit » devant une affiche à moitié vide, ou sortie en PDF. Vu à la mesure d'arrivée, corrigé après. Données inventées."""

import pytest
from app.services.noms_ecorches import affiche_en_pdf
from app.services.skills.base import SkillParams
from app.services.skills.demande_de_document import poser_la_demande
from app.services.skills.docx_generator import DocxSkill
from app.services.skills.une_page import pages_estimees
from docx import Document


async def _affiche(tmp_path, contenu: str) -> Document:
    chemin = tmp_path / "a.docx"
    await DocxSkill(tmp_path)._fallback_execute(SkillParams(title="Fermeture pour les fêtes — Domaine des Tilleuls", content=contenu, metadata={"_affiche": True}), "a", chemin)
    return Document(str(chemin))


async def test_une_affiche_prend_toute_sa_feuille(tmp_path):
    """« Trop petit » : la page restait à moitié vide, et la version suivante était la même."""
    d = await _affiche(tmp_path, "DOMAINE DES TILLEULS\n\n# FERMÉ POUR LES FÊTES\n\n## Retour le lundi 4 janvier à 10 h\n\n**En cas d’urgence :**\n**contact@domaine-des-tilleuls.test**")
    assert 0.6 <= pages_estimees(d) <= 0.95
    textes = [p.text for p in d.paragraphs]
    assert not any("Fermeture pour les fêtes —" in t for t in textes), "le nom du fichier ne s'imprime pas sur l'affiche"
    assert any("10\u00a0h" in t for t in textes), "« h » ne reste pas seul sur sa ligne"


async def test_une_adresse_longue_ne_se_coupe_pas(tmp_path):
    from app.services.skills.une_page import _taille
    from reportlab.pdfbase.pdfmetrics import stringWidth

    d = await _affiche(tmp_path, "# FERMÉ\n\n**anne.vidal-montagnier@domaine-des-grands-tilleuls.test**")
    section = d.sections[0]
    largeur = (section.page_width - section.left_margin - section.right_margin) / 12700
    for p in d.paragraphs:
        for run in p.runs:
            assert all(stringWidth(mot, "Helvetica-Bold", _taille(run, p)) * 0.95 <= largeur for mot in run.text.split())


def test_une_affiche_choisie_en_pdf_par_le_modele_revient_en_word():
    appel = {"format": "pdf", "content": "# FERMÉ", "affiche": True}
    poser_la_demande(appel, ["Fais-moi quelque chose à accrocher au portail"])
    assert "format=docx" in affiche_en_pdf(appel, "Fais-moi quelque chose à accrocher au portail")
    assert affiche_en_pdf(appel, "Une affiche en PDF pour le portail") is None
    assert affiche_en_pdf({"format": "pdf", "content": "# Devis"}, "Un document pour la banque") is None


@pytest.mark.parametrize("contenu", [
    "Domaine des Tilleuls\n\n**FERMÉ POUR LES FÊTES**\n\nRéouverture le lundi 4 janvier à 10 h\n\nUrgence : anne@tilleuls.test",
    "**FERMÉ**\nRetour lundi 4 janvier\nanne@tilleuls.test"])
async def test_une_affiche_de_quatre_lignes_sans_diese_se_cree(tmp_path, contenu):
    """Vu à l'écran : « Le document n'a pas été créé : le contenu produit n'est pas exploitable », une fois la carte validée."""
    resultat = await DocxSkill(tmp_path).execute(SkillParams(title="Affiche portail", content=contenu, metadata={"_affiche": True, "_demande_lue": True}))
    textes = [p.text for p in Document(str(resultat.file_path)).paragraphs if p.text.strip()]
    assert textes[0] == contenu.split("\n")[0].strip("*") and "Affiche portail" not in textes and len(textes) >= 3


async def test_une_intro_orpheline_reste_refusee(tmp_path):
    from app.services.skills.code_executor import LivrableInexploitable

    with pytest.raises(LivrableInexploitable):
        await DocxSkill(tmp_path).execute(SkillParams(title="Document", content="Voici le document :", metadata={}))
