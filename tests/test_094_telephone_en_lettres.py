"""Distinguer une suite dictée des autres nombres de la conversation."""
import pytest
from app.services.venu_d_ailleurs import _numeros


@pytest.mark.parametrize(("demande", "attendu"), [
    ("Pour la reliure, note zéro sept vingt et un quarante-deux soixante et onze quatre-vingts.", "07 21 42 71 80"),
    ("L’orfèvre est au zero un deux trois quatre cinq six sept huit neuf", "01 23 45 67 89"),
    ("Joindre le sérigraphe au zéro quatre, quatre-vingt-douze, dix-huit, zéro deux, cinquante.", "04 92 18 02 50"),
])
def test_un_numero_complet_uniquement(demande, attendu):
    assert _numeros(demande) == _numeros(attendu) == {attendu.replace(" ", "")[1:]}
    assert not _numeros(demande + " et un autre contact") - _numeros(attendu)


@pytest.mark.parametrize("texte", [
    "zéro sept vingt et un quarante-deux soixante et onze",
    "zéro un deux trois quatre cinq six sept huit neuf un",
    "zéro six trois pages, douze livres et trente et un reçus",
    "zéro un deux trois quatre\ncinq six sept huit neuf",
    "six douze quatorze vingt trente",
])
def test_pas_de_numero_reconstitue_par_fragments(texte):
    assert not _numeros(texte)


@pytest.mark.parametrize(("dernier", "alerte"), [("34", False), ("35", True)])
async def test_la_carte_compare_jusqu_au_dernier_chiffre(client, dernier, alerte):
    from tests.test_094_a_verifier_sur_la_carte import cadre, fiche

    avis = await cadre("Remplace son portable par zéro sept douze treize quinze trente-quatre", fiche("phone", "07 12 13 15 " + dernier))
    assert ("ce numéro" in str(avis)) is alerte
