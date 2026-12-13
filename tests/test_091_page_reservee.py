"""Une nouvelle page ne peut pas remplacer celle créée pendant la confirmation."""

from types import SimpleNamespace

import pytest
from app.services.providers.base import StreamEvent, ToolCall

from tests import test_chat_dossier_projet as dossier_projet
from tests.test_091_chemin_connecteur import cartes, fichiers, moteur
from tests.test_chat_dossier_projet import (
    demande,
)

racine = dossier_projet.racine
conversation = dossier_projet.conversation


@pytest.mark.parametrize("forme", ["relative", "complète"])
async def test_creation_conserve_la_version_de_l_autrice(
    client, racine, conversation, monkeypatch, forme
):
    dossier = racine / "notes"
    dossier.mkdir()
    page = dossier / "bilan.md"
    appel = fichiers(monkeypatch, racine)

    async def lire(systeme, messages, outils):
        nom = "fichiers__write_file"
        assert nom in [o["function"]["name"] for o in outils]
        yield StreamEvent(
            type="tool_call",
            tool_call=ToolCall(
                id="bilan",
                name=nom,
                arguments={
                    "path": str(page) if forme == "complète" else "notes/bilan.md",
                    "content": "# Synthèse fictive",
                },
            ),
        )
        yield StreamEvent(type="done", stop_reason="tool_calls")

    async def suite(*args, **kwargs):
        yield StreamEvent(type="done", stop_reason="end_turn")

    moteur(monkeypatch, SimpleNamespace(stream=lire, continue_with_tool_results=suite))
    flux = await client.post(
        "/api/chat/send",
        json=demande(
            conversation,
            True,
            message="Crée une nouvelle page notes/bilan.md pour ce projet.",
            disable_tools=False,
        ),
    )
    offre = cartes(flux)
    appel.assert_not_awaited()
    assert not page.exists()
    (carte,) = offre
    assert carte["tool_name"] == "fichiers__write_file"
    assert carte["arguments"]["_chemin_page_projet"] == "notes/bilan.md"
    assert carte["arguments"]["path"] == str(page)
    # Création exclusive, jamais de remplacement, même en cas d'erreur de l'application.
    with page.open("x", encoding="utf-8") as fichier:
        fichier.write("Version fictive de Lina")
    retour = await client.post(
        "/api/chat/confirm-tool",
        json={
            "confirmation_id": carte["confirmation_id"],
            "conversation_id": conversation,
            "approved": True,
        },
    )
    assert page.read_text(encoding="utf-8") == "Version fictive de Lina"
    assert (retour.json().get("status"), appel.await_count) == ("refused", 0)
