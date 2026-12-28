"""Sans modèle, l'heure du rendez-vous reste dans le texte du rappel."""

from datetime import datetime

from app.services.demandes_programmees import lire_un_rappel
from app.services.premiers_gestes import demande_de_rappel_horaire


def test_me_prevenir_une_heure_avant_le_rendez_vous():
    demande = "Rappelle-moi demain à 9 h que j'ai rendez-vous à 10 h"
    assert demande_de_rappel_horaire(demande)
    assert lire_un_rappel(demande, datetime(2026, 12, 28, 8)) == {
        "type": "rappel", "le": "2026-12-29", "heure": "09:00", "texte": "J'ai rendez-vous à 10 h",
    }
    assert not demande_de_rappel_horaire(demande + " et à 15 h de rappeler Paul")
