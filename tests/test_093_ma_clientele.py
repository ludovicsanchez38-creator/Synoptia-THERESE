"""0.93 (Plateau, passe 9) : « garde-les avec ma clientèle », « met c gens dan mes client » : trois fiches sans étape, oubliées par le mail à tous les clients."""
import pytest
from app.services.civilite_contact import noter_l_etape
from app.services.memory_tools import CREATE_CONTACT_TOOL

FICHE = {"last_name": "Lorin"}


@pytest.mark.parametrize("demande", ["Ce sont des gens qui m'ont acheté du vin au salon. Je voudrais les garder avec ma clientèle", "met c gens dan mes client"])
def test_le_champ_porte_ce_que_le_modele_a_compris(demande):
    assert noter_l_etape({**FICHE, "deja_client": True}, demande) == {**FICHE, "etape": "client actif"}
    assert noter_l_etape({**FICHE, "deja_client": "true"}, demande)["etape"] == "client actif"


@pytest.mark.parametrize("valeur", [False, None, "", "non", 0])
def test_sans_lui_rien_ne_change(valeur):
    assert noter_l_etape({**FICHE, "deja_client": valeur}, "Ajoute Mme Lorin") == FICHE


def test_un_futur_client_n_en_est_pas_un():
    assert "etape" not in noter_l_etape({**FICHE, "deja_client": True}, "C'est un client potentiel, note-le")


def test_l_outil_le_propose():
    assert CREATE_CONTACT_TOOL["function"]["parameters"]["properties"]["deja_client"]["type"] == "boolean"
