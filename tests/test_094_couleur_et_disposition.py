"""Conserver la présentation d'un document ne réserve aucune partie en particulier."""
import pytest
from app.services.retouche.recoloriage import demande_de_couleur


@pytest.mark.parametrize("demande", [
    "Garde la présentation. Mets tout en bleu.",
    "Conserve la présentation et passe tout en rouge.",
    "Mets tout en vert sans toucher à la présentation.",
])
def test_garder_la_disposition_ne_refuse_pas_la_couleur(demande):
    geste = demande_de_couleur(demande)
    assert geste is not None and not geste.exceptes


def test_la_couverture_reste_une_exception():
    assert demande_de_couleur("Mets tout en bleu sauf la couverture").exceptes
