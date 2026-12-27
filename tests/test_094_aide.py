"""L’aide donne le chemin réellement disponible, sans détourner les questions de métier."""

import pytest
from app.services.mode_d_emploi import note_du_mode_d_emploi


@pytest.mark.parametrize("question", [
    "Comment programmer un deuxième point ?",
    "Comment régler plusieurs points ?",
    "Où est-ce que je règle mon point du matin ?",
    "Comment arrêter mon point du vendredi ?",
])
def test_ajouter_un_horaire_ou_changer_un_point_precis(question):
    aide = note_du_mode_d_emploi([question])
    for bouton in ("Recevoir le point du matin", "Régler", "Ajouter un point", "Changer l’heure ou les jours", "Arrêter"):
        assert f"« {bouton} »" in aide


@pytest.mark.parametrize("question", ["Où je retrouve mes paiements ?", "Comment enregistrer un paiement partiel ?"])
def test_noter_et_retrouver_un_versement(question):
    aide = note_du_mode_d_emploi([question])
    for libelle in ("Devis et factures", "Montant reçu", "Payée le", "Partiellement payée", "Paiements reçus", "Reste dû"):
        assert f"« {libelle} »" in aide


@pytest.mark.parametrize("question", [
    "Comment ajouter un deuxième point de vente ?",
    "Comment modifier le point de rendez-vous ?",
    "Comment régler plusieurs points de désaccord ?",
    "Comment calculer le délai de paiement ?",
])
def test_la_question_ne_porte_pas_sur_les_reglages(question):
    assert not note_du_mode_d_emploi([question])
