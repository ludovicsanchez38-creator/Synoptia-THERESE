"""0.93 (Plateau, passe 8) : « La 3 ne sert à rien, vire-la » : quatre diapositives annoncées, cinq rendues, l'une coupée en deux."""
import pytest
from app.services.skills.demande_de_document import nombre_de_diapositives

DEMANDE = "Prépare-moi 5 diapos pour présenter le domaine à un restaurateur"


@pytest.mark.parametrize("suite", ["La 3 ne sert à rien, vire-la", "on peut se passer de la dernière", "la 2 est en trop", "Ajoute nos tarifs à la fin", "supprime la page 4"])
def test_le_premier_compte_ne_vaut_plus(suite):
    assert nombre_de_diapositives([suite, DEMANDE]) is None


@pytest.mark.parametrize(("suite", "compte"), [("Change le bleu en vert", 5), ("Fais-en plutôt 7 diapos", 7), ("Enlève la diapo 3, il m'en faut 6 slides", 6)])
def test_un_compte_dit_reste(suite, compte):
    assert nombre_de_diapositives([suite, DEMANDE]) == compte


def test_dans_la_meme_phrase_le_compte_tient():
    assert nombre_de_diapositives(["Fais-moi 5 slides sur nos vins et ajoute les tarifs"]) == 5
