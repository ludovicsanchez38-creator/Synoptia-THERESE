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


@pytest.mark.parametrize("question", ["Comment ajouter mon IBAN ?", "Où je change mon IBAN ?"])
def test_coordonnees_des_prochaines_factures(question):
    aide = note_du_mode_d_emploi([question])
    for libelle in ("Profil", "IBAN pour les virements (facultatif)", "Enregistrer"):
        assert f"« {libelle} »" in aide
    assert "factures déjà émises" in aide
    assert "devis" in aide and "avoirs" in aide


def test_la_lecture_d_un_releve_ne_demande_pas_de_reglage():
    assert not note_du_mode_d_emploi(["Quel IBAN figure sur ce relevé ?"])


def test_distinguer_l_agenda_du_fil_de_l_agenda_affiche():
    aide = note_du_mode_d_emploi(["Comment je change mon agenda par défaut ?"])
    assert "« Par défaut pour les rendez-vous du fil »" in aide
    assert "nommer l’autre agenda" in aide and "destination sur la carte" in aide


def test_retrouver_le_solde_sur_le_devis():
    aide = note_du_mode_d_emploi(["Où je peux facturer le solde de mon devis ?"])
    assert "ouvrir le devis puis « Facturer le solde »" in aide
    assert "Le montant facturé est déduit" in aide and "reste à encaisser sur l’acompte" in aide


@pytest.mark.parametrize(("question", "indication"), [
    ("Comment déplacer un rendez-vous qui se répète ?", "Ce jour seulement"),
    ("Comment je décale une série de rendez-vous ?", "dates passées"),
    ("Comment rouvrir une tâche terminée ?", "La tâche garde son échéance"),
    ("Comment choisir mon premier numéro de facture ?", "Confirmer ce numéro"),
])
def test_expliquer_le_geste(question, indication):
    assert indication in note_du_mode_d_emploi([question])


@pytest.mark.parametrize("demande", [
    "Décale la réunion du lundi à 11 h.",
    "Remets la tâche Appeler la scierie à faire.",
    "Commence mes factures au numéro 42.",
    "Comment choisir entre deux fournisseurs ?",
    "Comment déplacer un meuble fragile ?",
    "Comment déplacer une armoire chez mon client ?",
    "Comment rouvrir mon atelier aux clients après les travaux ?",
    "Comment choisir entre deux factures à relancer ?",
])
def test_laisser_travailler(demande):
    assert note_du_mode_d_emploi([demande]) == ""
