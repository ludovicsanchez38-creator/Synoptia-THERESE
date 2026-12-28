"""Ne transmettre le contenu intégral du dossier qu’au premier appel."""

from types import SimpleNamespace

import pytest
from app.services import consentements
from app.services.providers.base import StreamEvent, ToolCall

from tests import test_chat_dossier_projet as projet
from tests.test_091_chemin_connecteur import cartes, moteur
from tests.test_091_lecture_unique import analyse
from tests.test_chat_dossier_projet import RAPPORT_BUREAU, RAPPORT_TERRAIN

racine = projet.racine
conversation = projet.conversation


@pytest.mark.parametrize("sortie", ["texte", "outil"])
async def test_suite_sans_les_rapports(client, conversation, monkeypatch, sortie):
    appels = []
    consentements.enregistrer_accord("llm", "synthetic", True, "3", ["messages"])
    consentements.enregistrer_accord("documents", "synthetic", True, "3", ["documents"])
    contenu = "| Mesure | Source |\n|---|---|\n| Diamètre | bureau/rapport.txt |\n"

    async def lire(systeme, messages, outils):
        appels.append((RAPPORT_BUREAU in systeme, RAPPORT_TERRAIN in systeme))
        if sortie == "texte":
            yield StreamEvent(type="text", content=contenu)
            yield StreamEvent(type="done", stop_reason="end_turn")
            return
        yield StreamEvent(
            type="tool_call",
            tool_call=ToolCall(
                id="releves", name="generate_document",
                arguments={"format": "xlsx", "title": "Relevés", "content": contenu},
            ),
        )
        yield StreamEvent(type="done", stop_reason="tool_calls")

    async def suite(systeme, *args, **kwargs):
        appels.append((RAPPORT_BUREAU in systeme, RAPPORT_TERRAIN in systeme))
        assert "bureau/rapport.txt" in systeme and "terrain/rapport.txt" in systeme
        yield StreamEvent(type="text", content="Vérifie la carte.")
        yield StreamEvent(type="done", stop_reason="end_turn")

    service = moteur(monkeypatch, SimpleNamespace(stream=lire, continue_with_tool_results=suite), distant=True)
    # Cet essai porte sur les rapports, pas sur la place : 49 152 jetons réservés à la réponse n'en laissaient que 48 de marge.
    service.config.context_window = 80_000
    flux = await analyse(
        client, conversation, "Crée un classeur Excel des relevés des deux rapports du dossier."
    )
    offre, = cartes(flux)
    assert offre["tool_name"] == "generate_document"
    assert appels == [(True, True)] + ([(False, False)] if sortie == "outil" else [])
