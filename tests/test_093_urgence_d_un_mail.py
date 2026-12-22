"""0.93 : « Votre attestation n° 26-04-88123 est disponible » s'affichait « Urgent » (le numéro passait pour
une date), et « Avis d'échéance » de noreply@urssaf.fr tout en bas, avec les lettres d'information."""
import pytest
from app.services.email_classifier_v2 import EmailClassifierV2


@pytest.mark.parametrize("sujet,adresse,extrait,attendu", [
    ("Votre attestation est disponible", "ne-pas-repondre@consuel.test", "Votre attestation n° 26-04-88123 est disponible.", {"low"}),
    ("Avis d'échéance", "noreply@urssaf.fr", "Votre échéance du 05/01/2027 est disponible.", {"high"}),
    ("Votre facture", "no-reply@stripe.com", "Votre facture est disponible.", {"high", "medium"}),
    ("Notre lettre du mois", "noreply@marque.test", "Notre newsletter : les actualités du mois.", {"low"}),
    ("Chantier", "client@exemple.test", "Pouvez-vous passer le 12/01/2027 ?", {"high"}),
    ("Référence", "client@exemple.test", "Mon dossier porte le n° 45-13-2026.", {"medium"}),
])
def test_le_classement_suit_ce_que_dit_le_mail(sujet, adresse, extrait, attendu):
    assert EmailClassifierV2.classify(sujet, adresse, "", extrait, []).priority in attendu
