"""Valider aussi les sources du classeur préparé depuis le texte."""

from types import SimpleNamespace

import pytest
from app.services import dossier_projet
from app.services.providers.base import StreamEvent

from tests import test_chat_dossier_projet as projet
from tests.test_091_chemin_connecteur import cartes, moteur
from tests.test_091_lecture_unique import analyse
from tests.test_chat_dossier_projet import RAPPORT_BUREAU
from tests.test_t4_7_rfc import evenements

racine = projet.racine
conversation = projet.conversation


@pytest.mark.parametrize("note", ["rapport.txt", "rapprot.txt"])
async def test_source_du_tableau_verifiee(client, conversation, monkeypatch, note):
    contenu = f"| Mesure | Source |\n|---|---|\n| Diamètre | bureau/{note} |\n"
    refus = dossier_projet.refus_de_citation(contenu, ("bureau/rapport.txt", "terrain/rapport.txt"))
    assert bool(refus) == (note != "rapport.txt")
    vus = []

    async def lire(systeme, messages, outils):
        vus.append(RAPPORT_BUREAU in systeme)
        yield StreamEvent(type="text", content=contenu)
        yield StreamEvent(type="done", stop_reason="end_turn")

    moteur(monkeypatch, SimpleNamespace(stream=lire))
    flux = await analyse(
        client,
        conversation,
        "Crée un classeur Excel avec une colonne Mesure et une colonne Source.",
    )
    propositions = cartes(flux)
    assert vus == [True]
    assert [c["tool_name"] for c in propositions] == ([] if refus else ["generate_document"])
    if refus:
        assert any("Aucun classeur" in (e.get("content") or "") for e in evenements(flux))
