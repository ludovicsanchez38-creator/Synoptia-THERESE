"""L’accord d’Avis rapide et celui d’un autre débat ne couvrent pas cet envoi."""

from types import SimpleNamespace

import pytest
from app.services import consentements as accords

CATEGORIES = [
    "question",
    "contexte utile",
    "profil local utile",
    "résultats web",
    "avis des autres conseillers",
    "interventions du dirigeant",
]


def verifier(debat: str, fournisseur: str = "mistral") -> None:
    config = SimpleNamespace(provider=SimpleNamespace(value=fournisseur))
    contexte = SimpleNamespace(accord_board=True, accord_debat=debat)
    accords.verifier_envoi_llm(config, contexte)


def test_quatre_categories_du_board_ne_couvrent_pas_le_debat(client):
    accords.enregistrer_accord("llm", "board", True, "3", CATEGORIES[:4])
    with pytest.raises(accords.AccordEnvoiRequis):
        verifier("premier")
    accords.enregistrer_accord("llm", "board-debat", True, "4", CATEGORIES[:4], "premier")
    with pytest.raises(accords.AccordEnvoiRequis):
        verifier("premier")
    accords.exiger_accord("llm", "board")


def test_accord_unique_retrait_et_perimetre(client):
    accords.ouvrir_accord_debat("premier")
    verifier("premier")
    with pytest.raises(accords.AccordEnvoiRequis):
        verifier("second")
    with pytest.raises(accords.AccordEnvoiRequis):
        accords.exiger_accord("llm", "board")
    accords.enregistrer_accord("llm", "board-debat", False, "3", [])
    with pytest.raises(accords.AccordEnvoiRequis):
        verifier("premier")
    accords.ouvrir_accord_debat("second")
    accords.clore_accord_debat("premier")
    verifier("second")
    accords.clore_accord_debat("second")
    with pytest.raises(accords.AccordEnvoiRequis):
        verifier("second")
    assert not accords.accords_courants()


def test_local_sans_accord_cloud(client):
    verifier("local", "ollama")
    assert not accords.historique()


def test_un_ancien_accord_de_debat_restaure_ne_redevient_pas_actif(client):
    accords.enregistrer_accord("llm", "board-debat", True, "4", CATEGORIES, "ancien")
    with pytest.raises(accords.AccordEnvoiRequis):
        verifier("ancien")
    assert not accords.accords_courants()
    accords.clore_accord_debat("ancien")
    assert not accords.historique()[-1]["granted"]
