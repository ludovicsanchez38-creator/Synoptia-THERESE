"""0.91 : une réponse coupée au plafond de sortie se dit à l'écran.

Campagne des testeurs du 06/12/2026 (plan 0.91, point 17 duodecies, défaut 6) :
sur Synthetic, les longues réponses s'arrêtaient net à 4 096 jetons sans
aucune mention. Deux causes, testées ici : le motif ``length`` des API de
style OpenAI était oublié (OpenAI et ses héritiers dont Synthetic, DeepSeek,
Infomaniak) ou réécrit en fin normale (Mistral, Gemini, Ollama), et
``length`` n'était pas une coupure pour ``_phrase_arret``.
"""

from __future__ import annotations

import json

import pytest
from app.services.providers.base import LLMConfig, LLMProvider

from tests.test_c18_arrets_visibles import _evenements, _Service, _texte_affiche
from tests.test_provider_usage import _collect, _done_event, _FakeClient


class TestNormaliserLeMotif:
    @pytest.mark.parametrize(
        ("brut", "attendu"),
        [
            ("length", "length"),
            ("max_tokens", "length"),
            ("MAX_TOKENS", "length"),
            ("STOP", "stop"),
            ("end", "stop"),
            ("function_call", "tool_calls"),
            ("tool_calls", "tool_calls"),
            ("content_filter", "content_filter"),
            (None, None),
            ("", ""),
        ],
    )
    def test_vocabulaire_openai(self, brut, attendu):
        from app.services.providers.base import normalize_finish_reason

        assert normalize_finish_reason(brut) == attendu


def _flux_openai_coupe(*morceaux: dict) -> list[str]:
    usage = {"choices": [], "usage": {"prompt_tokens": 10, "completion_tokens": 4096}}
    return [f"data: {json.dumps(m)}" for m in morceaux] + [
        f"data: {json.dumps(usage)}",
        "data: [DONE]",
    ]


def _fournisseurs_compatibles_openai():
    from app.services.providers.deepseek import DeepSeekProvider
    from app.services.providers.infomaniak import InfomaniakProvider
    from app.services.providers.mistral import MistralProvider
    from app.services.providers.openai import OpenAIProvider
    from app.services.providers.openrouter import OpenRouterProvider
    from app.services.providers.perplexity import PerplexityProvider
    from app.services.providers.synthetic import SyntheticProvider

    return {
        "openai": (OpenAIProvider, LLMProvider.OPENAI, "gpt-5.2"),
        "synthetic": (SyntheticProvider, LLMProvider.SYNTHETIC, "syn:large:text"),
        "deepseek": (DeepSeekProvider, LLMProvider.DEEPSEEK, "deepseek-v4-pro"),
        "infomaniak": (InfomaniakProvider, LLMProvider.INFOMANIAK, "mix"),
        "mistral": (MistralProvider, LLMProvider.MISTRAL, "mistral-large-4-0"),
        "openrouter": (OpenRouterProvider, LLMProvider.OPENROUTER, "stepfun/step-5"),
        "perplexity": (PerplexityProvider, LLMProvider.PERPLEXITY, "sonar-pro"),
    }


class TestLeFournisseurRemonteLaCoupure:
    @pytest.mark.asyncio
    @pytest.mark.parametrize("nom", list(_fournisseurs_compatibles_openai()))
    async def test_finish_reason_length_devient_le_motif_length(self, nom):
        classe, fournisseur, modele = _fournisseurs_compatibles_openai()[nom]
        client = _FakeClient(_flux_openai_coupe(
            {"choices": [{"delta": {"content": "Voici le début"}, "finish_reason": None}]},
            {"choices": [{"delta": {}, "finish_reason": "length"}]},
        ))
        fournisseur_ia = classe(
            LLMConfig(provider=fournisseur, model=modele, api_key="x"), client=client,
        )

        evenements = await _collect(
            fournisseur_ia.stream(None, [{"role": "user", "content": "Écris long."}])
        )

        assert _done_event(evenements).stop_reason == "length"

    @pytest.mark.asyncio
    @pytest.mark.parametrize("nom", ["openai", "synthetic", "deepseek", "infomaniak", "mistral"])
    async def test_un_appel_d_outil_coupe_n_est_pas_execute(self, nom):
        """Des arguments coupés au milieu du JSON deviennent {} : l'outil
        partirait sans ses paramètres. La coupure se dit, l'appel ne part pas."""
        classe, fournisseur, modele = _fournisseurs_compatibles_openai()[nom]
        client = _FakeClient(_flux_openai_coupe(
            {"choices": [{"delta": {"tool_calls": [{
                "index": 0, "id": "c1", "type": "function",
                "function": {"name": "generate_document", "arguments": '{"contenu": "Diapo'},
            }]}, "finish_reason": None}]},
            {"choices": [{"delta": {}, "finish_reason": "length"}]},
        ))
        fournisseur_ia = classe(
            LLMConfig(provider=fournisseur, model=modele, api_key="x"), client=client,
        )

        evenements = await _collect(fournisseur_ia.stream(
            None,
            [{"role": "user", "content": "Fais le PowerPoint."}],
            [{"type": "function", "function": {"name": "generate_document", "parameters": {}}}],
        ))

        assert not [e for e in evenements if e.type == "tool_call"]
        assert _done_event(evenements).stop_reason == "length"

    @pytest.mark.asyncio
    async def test_gemini_max_tokens_devient_length(self):
        from app.services.providers.gemini import GeminiProvider

        client = _FakeClient([
            "data: " + json.dumps({"candidates": [{"content": {"parts": [{"text": "Voici"}]}}]}),
            "data: " + json.dumps({"candidates": [{
                "content": {"parts": [{"text": " le début"}]},
                "finishReason": "MAX_TOKENS",
            }]}),
        ])
        fournisseur_ia = GeminiProvider(
            LLMConfig(provider=LLMProvider.GEMINI, model="gemini-2.5-flash", api_key="x"),
            client=client,
        )

        evenements = await _collect(
            fournisseur_ia.stream(None, [{"role": "user", "parts": [{"text": "Écris long."}]}])
        )

        assert _done_event(evenements).stop_reason == "length"

    @pytest.mark.asyncio
    async def test_gemini_fin_normale_reste_end_turn(self):
        from app.services.providers.gemini import GeminiProvider

        client = _FakeClient([
            "data: " + json.dumps({"candidates": [{
                "content": {"parts": [{"text": "Bonjour"}]}, "finishReason": "STOP",
            }]}),
        ])
        fournisseur_ia = GeminiProvider(
            LLMConfig(provider=LLMProvider.GEMINI, model="gemini-2.5-flash", api_key="x"),
            client=client,
        )

        evenements = await _collect(
            fournisseur_ia.stream(None, [{"role": "user", "parts": [{"text": "Salut"}]}])
        )

        assert _done_event(evenements).stop_reason == "end_turn"

    @pytest.mark.asyncio
    async def test_ollama_done_reason_length(self):
        from app.services.providers.ollama import OllamaProvider

        client = _FakeClient([
            json.dumps({"message": {"role": "assistant", "content": "Voici le début"}, "done": False}),
            json.dumps({
                "message": {"role": "assistant", "content": ""},
                "done": True, "done_reason": "length",
            }),
        ])
        fournisseur_ia = OllamaProvider(
            LLMConfig(provider=LLMProvider.OLLAMA, model="qwen3:8b"), client=client,
        )

        evenements = await _collect(
            fournisseur_ia.stream(None, [{"role": "user", "content": "Écris long."}])
        )

        assert _done_event(evenements).stop_reason == "length"


class TestLaCoupureSeVoit:
    def test_length_est_une_coupure(self):
        from app.routers.chat import _phrase_arret

        assert "Réponse coupée" in (_phrase_arret("length") or "")

    @pytest.mark.asyncio
    async def test_length_est_dans_le_flux_et_dans_l_historique(self, client, monkeypatch):
        monkeypatch.setattr(
            "app.routers.chat.get_llm_service", lambda: _Service("length"),
        )
        reponse = await client.post(
            "/api/chat/send",
            json={"message": "Écris long.", "stream": True, "disable_tools": True},
        )
        assert reponse.status_code == 200, reponse.text[:300]
        affiche = _texte_affiche(reponse.text)
        assert "Voici le début." in affiche
        assert "Réponse coupée" in affiche
        conversation = next(
            e["conversation_id"] for e in _evenements(reponse.text) if e.get("conversation_id")
        )
        historique = await client.get(f"/api/chat/conversations/{conversation}/messages")
        contenus = [m["content"] for m in historique.json() if m["role"] == "assistant"]
        assert any("Réponse coupée" in (c or "") for c in contenus), contenus
