"""0.93 (Plateau, passe 8) : « un poil plus clair » rendait le même fichier ; « dans les verts » refaisait toute la présentation."""
import pytest
from app.services.retouche.recoloriage import demande_de_couleur
from app.services.style_document import nuance_relative, portions_colorees, retour_aux_couleurs


@pytest.mark.parametrize(("dite", "mots"), [
    ("un poil plus clair", "plus clair"), ("un chouïa plus foncé", "plus foncé"), ("un cran plus foncé", "plus foncé"), ("éclaircis un peu", "plus clair"),
    ("fonce-le un peu", "plus foncé"), ("assombris stp", "plus foncé"), ("tu peux adoucir ?", "plus doux"), ("trop foncé à mon goût", "plus clair")])
def test_une_nuance_se_lit(dite, mots):
    assert (lue := nuance_relative(dite)) is not None and lue.dite == mots


def test_un_poil_change_moins_que_plus():
    un_poil, plus = nuance_relative("un poil plus clair"), nuance_relative("plus clair")
    assert un_poil is not None and plus is not None and 0 < un_poil.clarte < plus.clarte


@pytest.mark.parametrize("autre", ["vas-y, fonce !", "fonce", "adoucis le ton de la lettre", "atténue la clause 4", "un poil plus court"])
def test_ce_qui_ne_parle_pas_de_couleur_n_y_touche_pas(autre):
    assert nuance_relative(autre) is None


@pytest.mark.parametrize(("dite", "seule"), [
    ("mets la présentation dans les verts", True), ("Passe la Découverte à 9 € et mets la présentation dans les verts", False), ("passe en vert et corrige la date au 12 janvier", False),
    ("je le verrais bien en vert", True), ("essaie en vert", True), ("on part sur du vert", True), ("montre-moi ce que ça donne en vert", True)])
def test_tout_le_fichier_en_vert(dite, seule):
    lue = demande_de_couleur(dite)
    assert lue is not None and lue.dites == "vert" and lue.seule is seule


def test_les_totaux_en_vert_ne_colorent_pas_tout():
    assert demande_de_couleur("mets en vert les totaux") is None


@pytest.mark.parametrize("dite", ["finalement je préfère mon bordeaux d'avant", "remets le bleu d'origine"])
def test_la_couleur_nommee_revient(dite):
    assert retour_aux_couleurs(dite) in ("avant", "origine")


def test_le_passage_le_plus_long_est_colore_en_entier():
    demande = {"mots": [{"texte": "Rouge", "couleur": "6E1B2E"}, {"texte": "Rouge, magnum", "couleur": "6E1B2E"}]}
    assert [(a, b) for a, b, _ in portions_colorees("Rouge, magnum", demande)] == [(0, 13)]
