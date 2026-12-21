"""0.93 : le style demandé passe avant la charte, la charte avant le défaut.

Banc du 19/12 puis du 21/12 : « fond blanc, une seule couleur d'accent
terracotta » donnait un fond marine et du cyan avec tous les modèles, et la
charte des Paramètres ne pilotait que les exports Word de l'Atelier.
"""
import pytest
from app.services import style_document as style
from app.services.export_profile import ExportProfile, reset_export_profile, save_export_profile


@pytest.fixture
def charte():
    save_export_profile(ExportProfile(
        title_color="#7A1E2C", heading_color="#7A1E2C", h2_color="#A9643A", body_font="Georgia", heading_font="Georgia",
    ))
    yield
    reset_export_profile()


@pytest.mark.parametrize(("message", "attendu"), [
    ("Style sobre : fond blanc, une seule couleur d'accent terracotta", {"fond": "FFFFFF", "accents": ["B8532F"]}),
    ("5 slides, couleurs du salon : bleu nuit et doré. Principe : 1 point", {"accents": ["0F1B3D", "C9A24A"]}),
    ("je veux un tableau et des titres en vert foncé", {"titres": "1D5033"}),
    ("un ppt en rouge et noir", {"accents": ["C2282D", "111111"]}),
    ("pas de fond noir, plutôt un fond crème avec des touches de bleu canard", {"fond": "FBF5EA", "accents": ["0F6674"]}),
    ("aux couleurs de l'asso : #1A7F5A et jaune", {"accents": ["1A7F5A", "E3B019"]}),
    ("un document, police Garamond", {"police": "Garamond"}),
    ("dans un style élégant", {"theme": "elegant"}),
    ("fond bleu marine et texte blanc", {"fond": "14284B"}),
    ("nos couleurs sont le bordeaux et le gris", {"accents": ["6E1B2E", "6B7280"]}),
])
def test_le_style_se_lit_dans_les_mots_de_la_personne(message, attendu):
    assert style.style_dans(message) == attendu


@pytest.mark.parametrize("message", [
    "poubelles jaunes le mardi soir, piscine de 9h à 20h",
    "Mme Aubert hésite entre ton pierre et blanc cassé pour les façades",
    "un devis pour repeindre la façade en blanc et les volets en bleu",
    "un tableau des ventes : fruits rouges, vins blancs, thé vert",
    "une présentation sur le marché de l'or",
    "une présentation sur la protection de la nature",
    "la gamme de peinture : blanc cassé, vert sauge",
    "les couleurs de la voiture : rouge ou grise",
    "le style de la maison est provençal, volets bleus",
    "une carte bleue, une carte verte, les chiffres en grand",
    "",
])
def test_le_sujet_ne_colore_pas_le_document(message):
    assert style.style_dans(message) is None


def test_une_couleur_refusee_n_est_pas_prise():
    assert style.style_dans("surtout pas de fond noir") is None
    assert style.style_dans("sans touches de rose") is None


def test_le_message_le_plus_recent_decide_et_la_charte_reprend_la_main():
    assert style.style_demande(["vas-y", "fond blanc, accent rouge"])["accents"] == ["C2282D"]
    assert style.style_demande(["fond noir", "fond blanc"])["fond"] == "111111"
    assert style.style_demande(["reprends ma charte", "fond blanc, accent rouge"]) is None


def test_le_modele_traduit_mais_ne_choisit_pas():
    proposition = "fond blanc, accent terracotta"
    assert style.style_demande(["un powerpoint pour ma banque"], proposition) is None
    assert style.style_demande(["dans des couleurs qui rappellent la Toscane"], proposition)["fond"] == "FFFFFF"


def test_la_demande_passe_avant_la_charte(charte):
    palette = style.palette_des_diapositives(style.style_dans("fond blanc, accent terracotta"))
    assert (palette.origine, palette.fond, palette.accent) == ("demande", "FFFFFF", "B8532F")
    assert palette.police_corps == "Georgia", "la police de la charte reste, rien d'autre n'est demandé"
    pages = style.palette_des_pages(style.style_dans("des titres en vert foncé"))
    assert pages.titre == "1D5033"


def test_la_charte_enregistree_pilote_aussi_le_powerpoint(charte):
    palette = style.palette_des_diapositives(None)
    assert (palette.origine, palette.fond, palette.titre, palette.accent) == ("charte", "FFFFFF", "7A1E2C", "A9643A")
    assert palette.police_titre == "Georgia"
    # « Sobre » n'est pas une couleur : la charte y répond déjà.
    assert style.palette_des_diapositives(style.style_dans("un style sobre")).origine == "charte"
    assert style.palette_des_pages(None).titre == "7A1E2C"


def test_sans_demande_ni_charte_le_defaut():
    reset_export_profile()
    assert style.palette_des_diapositives(None).origine == "defaut"
    assert style.palette_des_pages(None).fond == "FFFFFF"


@pytest.mark.parametrize("message", [
    "fond blanc, accent jaune", "fond blanc, accent blanc", "fond noir, accent noir", "fond jaune",
    "couleurs du salon : bleu nuit et doré", "un ppt en rouge et noir", "thème sombre", "fond bleu ciel, accent orange",
    "style chaleureux", "ambiance nature", "aux couleurs du club : jaune et vert pomme",
])
def test_le_texte_reste_lisible_quelle_que_soit_la_demande(message):
    for palette in (style.palette_des_diapositives(style.style_dans(message)),
                    style.palette_des_pages(style.style_dans(message))):
        assert style.contraste(palette.texte, palette.fond) >= 7
        assert style.contraste(palette.titre, palette.fond) >= 4.5
        assert style.contraste(palette.accent_texte, palette.fond) >= 4.5
        assert style.contraste(palette.doux, palette.fond) >= 4.5


@pytest.mark.parametrize("message,attendu", [
    ("Une fiche à afficher en cuisine. Gros caractères, bordeaux, qu'on la lise de loin.", {"accents": ["6E1B2E"], "grand": True}),
    ("écrit en gros, à lire de loin", {"grand": True}),
    ("en bleu marine et gros caractères", {"accents": ["14284B"], "grand": True}),
])
def test_une_affiche_se_lit_de_loin(message, attendu):
    assert style.style_dans(message) == attendu


def test_en_gros_ne_parle_pas_de_taille():
    assert style.style_dans("En gros, je veux un compte rendu de la réunion avec les gros chantiers.") is None


def test_plus_gros_garde_les_couleurs_deja_demandees():
    assert style.style_demande(["En gros caractères s'il te plaît", "Une fiche Word, titres en vert foncé"]) == {
        "titres": style.style_dans("titres en vert foncé")["titres"], "grand": True}
