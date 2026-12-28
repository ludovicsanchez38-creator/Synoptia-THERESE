"""L’absence de réglage de mémoire laisse la carte disponible et le carnet fermé."""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from app.routers import chat
from app.services.providers.base import StreamEvent, ToolCall
from app.services.workspace_tools import GENERATE_DOCUMENT_TOOL


@pytest.mark.parametrize(("demande", "reglage", "autorise"), [
    ("Refais le bon pour la Maison du Canal.", {}, False),
    ("Le bon est pour la Maison du Canal.", {"memory_cards_enabled": False}, False),
    ("Mets le bon au nom de la Maison du Canal.", {"memory_cards_enabled": True}, True),
    ("La Maison du Canal me demande un bon.", {"memory_cards_enabled": None}, False),
])
async def test_le_reglage_du_fil_est_transmis_a_la_carte(monkeypatch, demande, reglage, autorise):
    poser = AsyncMock(return_value="")
    monkeypatch.setattr("app.services.retouche.poser_la_retouche", poser)
    monkeypatch.setattr(chat, "register_pending", lambda *args, **kwargs: "bon")
    contexte = SimpleNamespace(config_effective=None, system_prompt="", messages=[SimpleNamespace(role="user", content=demande)], **reglage)
    async def terminer(*args, **kwargs):
        yield StreamEvent(type="done", stop_reason="end_turn")

    service = SimpleNamespace(config=SimpleNamespace(provider=SimpleNamespace(value="synthetic"), model="faux"),
                              continue_with_tool_results=terminer)
    appel = ToolCall(id="fiche", name="generate_document", arguments={
        "format": "docx", "title": "Bon de visite", "content": "# Bon de visite\n\nClient : Maison du Canal",
    })
    flux = chat._execute_tools_and_continue(service, None, contexte, "", [appel], [GENERATE_DOCUMENT_TOOL], "fil", 3)
    evenements = [e async for e in flux]
    assert any("confirmation_required" in e for e in evenements)
    poser.assert_awaited_once()
    assert poser.await_args.kwargs["carnet_autorise"] is autorise
