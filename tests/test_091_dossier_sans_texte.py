"""Donner le dossier accessible même en cas de réponse vide du modèle."""

from types import SimpleNamespace

import pytest
from app.services.providers.base import StreamEvent, ToolCall

from tests.test_091_chemin_connecteur import cartes, fichiers, moteur
from tests.test_t4_7_rfc import evenements


@pytest.mark.parametrize("fin", ["Voici le dossier.", ""])
async def test_resultat_sur_reponse_vide(client, tmp_path, monkeypatch, fin):
    appel = fichiers(monkeypatch, tmp_path)
    suites = []

    async def lire(systeme, messages, outils):
        yield StreamEvent(
            type="tool_call",
            tool_call=ToolCall(
                id="dossier", name="fichiers__list_allowed_directories", arguments={}
            ),
        )
        yield StreamEvent(type="done", stop_reason="tool_calls")

    async def suite(systeme, messages, texte, appels, resultats, *args, **kwargs):
        suites.append(not resultats[0].is_error)
        if fin:
            yield StreamEvent(type="text", content=fin)
        yield StreamEvent(type="done", stop_reason="end_turn")

    moteur(monkeypatch, SimpleNamespace(stream=lire, continue_with_tool_results=suite))
    flux = await client.post(
        "/api/chat/send",
        json={
            "message": "Quel dossier est accessible avec le connecteur Fichiers ?",
            "include_memory": False,
        },
    )
    assert not cartes(flux)
    appel.assert_not_awaited()
    assert suites == [True]
    even = evenements(flux)
    assert any(
        e.get("content", "").strip() for e in even if e["type"] in ("text", "notice", "error")
    ), [e["type"] for e in even]
    if not fin:
        assert any(str(tmp_path) in (e.get("content") or "") for e in even if e["type"] == "text")
