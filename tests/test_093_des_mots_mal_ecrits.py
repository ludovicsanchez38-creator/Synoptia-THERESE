"""0.93 (Plateau, passe 9) : « konbien de comande son pa payé », « exel », « en bordo » : le modèle lit les fautes, le moteur passait à côté."""
import pytest
from app.services.calcul_exact import outils_de_calcul
from app.services.comptage_fichier import _MOTS_DE_COMPTE, _QUESTION_DE_COMPTE_RE
from app.services.oreille import bien_ecrit, cle_sonore, entendu
from app.services.skills.guides_de_format import GUIDE_EXCEL, GUIDE_POWERPOINT, guide_pour
from app.services.style_document import style_demande


@pytest.mark.parametrize(("a", "b"), [
    ("tonnelier", "tonelier"), ("étiquettes", "etikette"), ("bouchons", "bouchon"), ("facture", "factur"), ("château", "chato"), ("pharmacie", "farmacie"),
    ("combien", "konbien"), ("bordeaux", "bordo"), ("rouge", "rouje"), ("excel", "exel"), ("devis", "devi")])
def test_deux_ecritures_d_un_mot_s_entendent_pareil(a, b):
    assert cle_sonore(a) == cle_sonore(b)


@pytest.mark.parametrize(("a", "b"), [("facture", "fracture"), ("devis", "devant"), ("rouge", "rosé"), ("total", "tonneau"), ("marge", "marché")])
def test_deux_mots_voisins_restent_deux_mots(a, b):
    assert cle_sonore(a) != cle_sonore(b)


def test_seul_le_vocabulaire_donne_se_corrige():
    assert bien_ecrit("konbien de comande son pa payé", ["combien", "nombre"]) == "combien de comande son pa payé"


def test_les_outils_et_les_guides_s_offrent_malgre_les_fautes():
    assert entendu(_QUESTION_DE_COMPTE_RE, "konbien de comande son pa payé", _MOTS_DE_COMPTE) and not entendu(_QUESTION_DE_COMPTE_RE, "met le en ver", _MOTS_DE_COMPTE)
    assert outils_de_calcul(["un devi pour theo"], None) and not outils_de_calcul(["bonjour"], None)
    assert GUIDE_EXCEL in guide_pour(["fé moi un exel des heures"]) and GUIDE_POWERPOINT in guide_pour(["5 diapo sur le domaine"])


@pytest.mark.parametrize("ecrit", ["en bordo", "en bordo (bordô, rouge foncé)", "en bordeaux"])
def test_les_noms_des_vins_en_bordo(ecrit):
    """Le modèle avait recopié la faute, et « Rosé », cité, passait pour la couleur : toute la feuille de tarifs devenait rose."""
    lu = style_demande(["met les nom des vin en bordo", "rosé 8,64 blanc 12 rouge 11,40"], f"Les noms de vins « Rosé », « Blanc » et « Rouge » {ecrit}")
    assert {m["texte"]: m["couleur"] for m in lu["mots"]} == {"Rosé": "6E1B2E", "Blanc": "6E1B2E", "Rouge": "6E1B2E"} and "accents" not in lu


def test_un_vin_cite_sans_couleur_lisible_ne_colore_rien():
    assert style_demande(["met les nom des vin en couleur", "rosé 8,64"], "« Rosé » et « Blanc » dans une teinte chaude") is None
