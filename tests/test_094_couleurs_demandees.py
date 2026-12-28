"""Les couleurs dites sont dans le fichier, et rien d'autre n'est annoncé. Données inventées."""
import pytest
from app.services import style_document as style
from app.services.skills.base import SkillParams
from app.services.skills.demande_de_document import note_sur_l_aspect, poser_la_demande
from app.services.skills.docx_generator import DocxSkill
from docx.oxml.ns import qn


@pytest.mark.parametrize(("message", "proposition", "attendu"), [
    ("Un powerpoint pour mes abonnements, fond blanc et vert sauge", "fond blanc, accent vert sauge", {"fond": "FFFFFF", "accents": ["7D9179"]}),
    ("fond blanc et vert sauge", None, {"fond": "FFFFFF", "accents": ["7D9179"]}),
    ("fond blanc avec du vert sauge par endroits", "fond blanc, accent vert sauge", {"fond": "FFFFFF", "accents": ["7D9179"]}),
    ("fond clair et du vert", "fond clair, accent vert", {"theme": "clair", "accents": ["2E7D4F"]}),
    ("fond noir et blanc", None, {"fond": "111111", "accents": ["FFFFFF"]}),
    # Le modèle n'ajoute pas une couleur que la personne n'a pas écrite.
    ("fond blanc", "fond blanc, accent turquoise", {"fond": "FFFFFF"}),
    ("fond blanc et ivoire", None, {"fond": "FFFFFF"}),
])
def test_ce_qui_suit_le_fond_est_l_accent(message, proposition, attendu):
    """« Vert sauge » sortait en bleu, et la réponse annonçait « les couleurs demandées »."""
    assert style.style_demande([message], proposition) == attendu


def _word(tmp_path, message, style_du_modele=None):
    arguments = {"format": "docx", "title": "Tarifs", "content": "# Nos tarifs\n\n## Coupes\n\n| Coupe | Prix |\n|---|---|\n| Femme | 38 € |", **({"style": style_du_modele} if style_du_modele else {})}
    poser_la_demande(arguments, [message])
    note = note_sur_l_aspect(arguments, message)
    doc, _ = DocxSkill(tmp_path).composer(SkillParams(title="Tarifs", content=arguments["content"], metadata=arguments))
    return arguments, note, doc


def test_un_fond_creme_est_dans_le_word(tmp_path):
    arguments, note, doc = _word(tmp_path, "Ma carte des tarifs en word, fond crème, titres en bordeaux", "fond crème, titres bordeaux")
    page = doc.element.find(qn("w:background"))
    assert page is not None and page.get(qn("w:color")) == "FBF5EA" and doc.element[0] is page
    assert doc.settings.element.find(qn("w:displayBackgroundShape")) is not None
    assert "Word ne l'imprime que si" in note and "Word ne l'imprime que si" in arguments["_aspect_inchange"]


@pytest.mark.parametrize(("fmt", "message", "dit"), [
    ("docx", "un word fond bleu nuit", "la page reste blanche, la couleur du fond va aux titres"), ("xlsx", "un excel fond crème", "la feuille reste blanche")])
def test_un_fond_qui_ne_se_pose_pas_se_dit(fmt, message, dit):
    arguments = {"format": fmt, "title": "T", "content": "| A | B |\n|---|---|\n| 1 | 2 |"}
    poser_la_demande(arguments, [message])
    assert dit in note_sur_l_aspect(arguments, message)


def test_deux_couleurs_se_voient(tmp_path):
    _, _, doc = _word(tmp_path, "ma carte des tarifs en rose poudré et doré", "rose poudré et doré")
    encres = {str(doc.styles[n].font.color.rgb) for n in ("Title", "Heading 2")}
    assert len(encres) == 2
    assert next(iter(doc.styles["Title"].element.iter(qn("w:bottom")))).get(qn("w:color")) == "C9A24A"


@pytest.mark.parametrize(("message", "attendu"), [
    ("Compte rendu word : logo validé en bleu, il manque le slogan. Mets qui fait quoi dans un tableau", False),
    ("Mets les prix en rouge", True), ("mettre le total en gras", True), ("souligne le total", True), ("En rouge, mets les retards", True)])
def test_une_couleur_du_sujet_n_est_pas_une_retouche(message, attendu):
    """« La mise en valeur demandée n'a pas été comprise », lu sous un compte rendu où personne n'avait rien demandé."""
    assert style.mise_en_valeur_demandee(message) is attendu
