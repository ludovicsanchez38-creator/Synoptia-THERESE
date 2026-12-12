"""Borner le deuxième appel tout en conservant la carte du PDF."""

from types import SimpleNamespace

import pytest
from app.services import consentements
from app.services.providers.base import StreamEvent, ToolCall

from tests import test_chat_dossier_projet as projet
from tests.test_091_chemin_connecteur import cartes, moteur
from tests.test_091_lecture_unique import analyse
from tests.test_t4_7_rfc import evenements

racine = projet.racine
conversation = projet.conversation


@pytest.mark.parametrize("longueur", [5, 110])
async def test_suite_du_dossier_bornee(client, conversation, monkeypatch, longueur):
    from app.services.memory_card_context import compter_payload

    consentements.enregistrer_accord("llm", "synthetic", True, "3", ["messages"])
    consentements.enregistrer_accord("documents", "synthetic", True, "3", ["documents"])
    contenu = "## Décidé\n" + "- Diamètre nominal de 50 mm (bureau/rapport.txt).\n" * longueur
    mesures = []

    async def lire(systeme, messages, outils):
        if not outils:
            yield StreamEvent(type="text", content="Synthèse.")
            yield StreamEvent(type="done", stop_reason="end_turn")
            return
        yield StreamEvent(
            type="tool_call",
            tool_call=ToolCall(
                id="document",
                name="generate_document",
                arguments={"format": "pdf", "title": "Synthèse", "content": contenu},
            ),
        )
        yield StreamEvent(type="done", stop_reason="tool_calls")

    async def suite(*args, **kwargs):
        yield StreamEvent(type="text", content="Vérifie la carte.")
        yield StreamEvent(type="done", stop_reason="end_turn")

    service = moteur(
        monkeypatch, SimpleNamespace(stream=lire, continue_with_tool_results=suite), distant=True
    )
    service.config.context_window = service.config.max_tokens + 16000
    transporter = service._transmettre

    async def observer(fournisseur, config, contexte, methode, *args, **kwargs):
        if getattr(contexte, "config_dossier", None):
            ajout = None
            if methode == "continue_with_tool_results":
                ajout = dict(assistant=args[2], calls=args[3], results=args[4], **kwargs)
            mesures.append(
                (
                    methode,
                    compter_payload(contexte, config, args[-1], ajout),
                    config.context_window - config.max_tokens,
                    contexte.memory_request is None,
                )
            )
        async for reponse in transporter(fournisseur, config, contexte, methode, *args, **kwargs):
            yield reponse

    monkeypatch.setattr(service, "_transmettre", observer)
    flux = await analyse(
        client, conversation, "Crée un PDF des décisions, avec la note d’où vient chaque ligne."
    )
    offres = cartes(flux)
    assert len(offres) == 1, (mesures, [e["type"] for e in evenements(flux)])
    assert mesures and mesures[0][0] == "stream", mesures
    if longueur == 5:
        assert len(mesures) == 2, mesures
    assert all(taille <= budget for _, taille, budget, _ in mesures), mesures
    if longueur == 110:
        assert len(mesures) == 1
        assert any("capacité du modèle" in (e.get("content") or "") for e in evenements(flux))
