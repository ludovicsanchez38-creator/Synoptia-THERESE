"""Une date, une référence ou un téléphone ne font pas varier le taux lu."""

import pytest
from app.routers import chat


@pytest.mark.parametrize("demande", [
    "Combien de montres à 10 % de remise le 2027-01-15 ?",
    "Quelle selle de la série S-84 a une marge de 8 pour cent ?",
    "Le client au +33 1 00 00 00 00 a-t-il réglé 30 % de la carte ?",
])
def test_un_numero_a_cote_du_taux_ne_propose_pas_de_modifier_le_fichier(demande):
    assert not chat.proposer_le_tableau(demande, "Une ligne sur 12.", ["recap.csv"])


@pytest.mark.parametrize("demande", [
    "Ressorts+2,5%, combien par montre ?",
    "Si le cuir fait - 3 pour cent, quelle marge sur une selle ?",
    "Papier −1.5 %, combien par carte ?",
])
def test_un_taux_signe_reste_une_hypothese(demande):
    assert chat.proposer_le_tableau(demande, "On obtient 27 €.", ["recap.xlsx"])

