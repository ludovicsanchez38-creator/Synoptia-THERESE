"""Le gabarit d'un PDF ne change pas de couleurs, même au retour en arrière."""
import pytest
from app.services.skills.demande_de_document import note_sur_l_aspect, poser_la_demande


@pytest.mark.parametrize(("demande", "couleur"), [
    ("Remets les couleurs d'origine sur mon programme.", "origine"),
    ("Reprends la palette d'avant sur la grille.", "avant"),
    ("Les tons du début pour ce menu, finalement.", "origine"),
])
def test_la_carte_pdf_evite_d_annoncer_un_retour_inexistant(demande, couleur):
    a = {"format": "pdf", "content": "Tarif de la séance", "couleur_generale": couleur, "reprise": "corriger"}
    poser_la_demande(a, [demande], deja_rendu=True, contenu_precedent=a["content"])
    note = note_sur_l_aspect(a, demande)
    assert "couleurs" in a["a_savoir"] and "standard" in a["a_savoir"]
    assert a["a_savoir"] in note and a["_aspect_inchange"] == a["a_savoir"]


@pytest.mark.parametrize("demande", ["Sur la feuille des ateliers, plus lisible", "Revois le tarif du panier", "Comme avant"])
def test_le_pdf_sans_retour_de_couleur_n_a_pas_cet_avis(demande):
    a = {"format": "pdf", "content": "Portes ouvertes de l'atelier"}
    poser_la_demande(a, [demande])
    note_sur_l_aspect(a, demande)
    assert "couleurs précédentes" not in a.get("a_savoir", "")
