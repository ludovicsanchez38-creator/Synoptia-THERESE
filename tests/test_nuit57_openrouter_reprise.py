"""Refus OpenRouter rejoués par la route du chat, sans appel sortant."""

import json
from unittest.mock import AsyncMock

import httpx
import pytest
from app.services.llm import LLMService
from app.services.providers.base import LLMConfig, LLMProvider
from app.services.providers.openrouter import OpenRouterProvider

QUESTION = "Prépare une relance pour la maquette fictive."


def _trames(reponse):
    assert reponse.status_code == 200, reponse.text
    return [json.loads(ligne[6:]) for ligne in reponse.text.splitlines() if ligne.startswith("data: ")]


@pytest.mark.asyncio
async def test_le_chat_reprend_apres_404_et_429_sans_doubler_le_fil(client, monkeypatch):
    appel = 0

    def repondre(requete):
        nonlocal appel
        messages = json.loads(requete.content)["messages"]
        assert [m["content"] for m in messages if m["role"] == "user"] == [QUESTION]
        appel += 1
        if appel == 1:
            return httpx.Response(404, json={"error": {"message": "No endpoints found"}})
        if appel == 2:
            return httpx.Response(429, headers={"Retry-After": "2"}, json={"error": {"message": "Rate limit"}})
        return httpx.Response(200, text=(
            'data: {"choices":[{"delta":{"content":"Relance prête."}}]}\n\n'
            'data: [DONE]\n\n'
        ))

    async with httpx.AsyncClient(transport=httpx.MockTransport(repondre)) as transport:
        config = LLMConfig(LLMProvider.OPENROUTER, "openai/gpt-oss-120b", api_key="factice")
        service = LLMService(config)
        service._provider = OpenRouterProvider(config, client=transport)
        monkeypatch.setattr(service, "_ensure_provider", AsyncMock())
        monkeypatch.setattr(service, "_resolve_with_circuit_breaker", lambda: config)
        monkeypatch.setattr("app.routers.chat.get_llm_service", lambda: service)
        monkeypatch.setattr("app.routers.chat._extract_entities_background", AsyncMock())
        monkeypatch.setattr(
            "app.services.consentements.accord_valide",
            lambda purpose, provider, categories=(): purpose == "llm" and provider == "openrouter",
        )
        question = {"message": QUESTION, "include_memory": False}
        premieres_trames = _trames(await client.post("/api/chat/send", json=question))
        introuvable = next(e for e in premieres_trames if e["type"] == "error")
        assert "Choisis un autre modèle" in introuvable["content"]
        assert introuvable["retry_after_seconds"] == 0
        reprise = {
            **question,
            "conversation_id": introuvable["conversation_id"],
            "resume_message_id": introuvable["message_id"],
        }
        assert reprise["resume_message_id"]
        limite = next(e for e in _trames(await client.post("/api/chat/send", json=reprise)) if e["type"] == "error")
        assert "Trop de requêtes" in limite["content"]
        assert limite["retry_after_seconds"] == 2
        assert limite["message_id"] == reprise["resume_message_id"]
        assert any(e["type"] == "done" for e in _trames(await client.post("/api/chat/send", json=reprise)))
        assert (await client.post("/api/chat/send", json=reprise)).status_code == 409

    historique = await client.get(f"/api/chat/conversations/{reprise['conversation_id']}/messages")
    assert [(m["role"], m["content"]) for m in historique.json()] == [
        ("user", QUESTION), ("assistant", "Relance prête."),
    ]
    assert appel == 3
