"""0.92, réglage 5 de Ludo du 16/12 à 20 h 08 (carte val-2026-12-16-12) :
« Seulement les deux phrases d'échec » relevées le 14/12.

1. L'échec d'un connecteur dit sa cause par une phrase fixe ; « Vérifie son
   accès » ne reste que pour les erreurs d'accès reconnues, et le texte brut
   du serveur ne va jamais au fil.
2. L'échec d'une action confirmée est relu par le modèle comme « confirmée,
   tentée, échouée », jamais comme un refus.
"""
import json

import app.routers.chat as chat
import pytest
from app.models.entities import Message

FIL = "fil-echec"


@pytest.mark.parametrize(("erreur", "attendue"), [
    ("HTTP 401 Unauthorized", "Le connecteur a refusé l’accès : l’action n’a pas été faite. "
                              "Vérifie son accès avant de réessayer."),
    ("Request timed out after 30s", "Le connecteur n’a pas répondu à temps : l’action n’a pas été faite."),
    ("Invalid argument: path must be absolute", "Le connecteur a refusé les informations envoyées : "
                                                "l’action n’a pas été faite."),
    ("boom", "Le connecteur a répondu par une erreur : l’action n’a pas été faite."),
    (None, "Le connecteur a répondu par une erreur : l’action n’a pas été faite."),
])
def test_l_echec_d_un_connecteur_dit_sa_cause_sans_accuser_l_acces(erreur, attendue):
    phrase = chat.phrase_d_echec_du_connecteur(erreur)
    assert phrase == attendue
    assert erreur is None or erreur not in phrase  # jamais le texte brut du serveur


def test_l_echec_apres_un_oui_est_relu_comme_tel():
    message = Message(conversation_id=FIL, role="assistant", model=chat.MODELE_RECU_CONFIRME,
                      content=chat.ECHEC_DE_CONNECTEUR, extra_data=json.dumps({"echec_apres_accord": True}))
    relu = chat._contenu_rejoue(message)
    assert "l'utilisateur a confirmé la carte ; l'action a été tentée et a échoué" in relu
    assert chat.ECHEC_DE_CONNECTEUR in relu
    assert "refusé" not in relu
