"""Un filtre abîmé ne doit pas devenir la lecture de toutes les tâches."""
import json

import pytest
from app.services.providers.anthropic import AnthropicProvider
from app.services.providers.base import LLMConfig, LLMProvider
from app.services.providers.deepseek import DeepSeekProvider
from app.services.providers.gemini import GeminiProvider
from app.services.providers.infomaniak import InfomaniakProvider
from app.services.providers.ollama import OllamaProvider
from app.services.providers.openrouter import OpenRouterProvider
from app.services.providers.perplexity import PerplexityProvider

from tests.test_091_arguments_outils import OUTILS
from tests.test_provider_tools import _FakeClient


def lignes(fournisseur, brut):
    fonction = {"name": "list_tasks", "arguments": brut}
    if fournisseur == LLMProvider.OLLAMA:
        return [json.dumps({"message": {"content": "", "tool_calls": [{"function": fonction}]}, "done": False}),
                json.dumps({"message": {"content": ""}, "done": True})]
    if fournisseur == LLMProvider.ANTHROPIC:
        evenements = [
            {"type": "content_block_start", "index": 0, "content_block": {"type": "tool_use", "name": "list_tasks", "id": "a", "input": {}}},
            {"type": "content_block_delta", "index": 0, "delta": {"type": "input_json_delta", "partial_json": brut}},
            {"type": "content_block_stop", "index": 0}, {"type": "message_stop"}]
    elif fournisseur == LLMProvider.GEMINI:
        appel = {"name": "list_tasks", "args": brut if brut.endswith(":") else json.loads(brut)}
        evenements = [{"candidates": [{"content": {"parts": [{"functionCall": appel, "thoughtSignature": "temoin"}]}, "finishReason": "STOP"}]}]
    else:
        appels = [{"index": 0, "id": "a", "function": fonction}]
        evenements = [{"choices": [{"delta": {"tool_calls": appels}}]}, {"choices": [{"delta": {}, "finish_reason": "tool_calls"}]}]
    return ["data: " + json.dumps(e) for e in evenements]


@pytest.mark.parametrize("nom,classe", [
    (LLMProvider.ANTHROPIC, AnthropicProvider), (LLMProvider.OPENROUTER, OpenRouterProvider), (LLMProvider.OLLAMA, OllamaProvider),
    (LLMProvider.INFOMANIAK, InfomaniakProvider), (LLMProvider.PERPLEXITY, PerplexityProvider), (LLMProvider.DEEPSEEK, DeepSeekProvider),
    (LLMProvider.GEMINI, GeminiProvider),
])
@pytest.mark.parametrize("brut", ['{"status":', '["todo"]', '{}', '{"status": "todo"}'])
async def test_un_filtre_coupe_ne_devient_pas_une_lecture_sans_filtre(nom, classe, brut):
    client = _FakeClient(lignes(nom, brut))
    fournisseur = classe(LLMConfig(nom, "essai", api_key="x"), client=client)
    messages = [{"role": "user", "content": "Quelles tâches restent à faire ?"}]
    if nom == LLMProvider.GEMINI:
        messages = [{"role": "user", "parts": [{"text": "Quelles tâches restent à faire ?"}]}]
    [appel] = [e.tool_call async for e in fournisseur.stream(None, messages, OUTILS) if e.tool_call]
    invalide = not brut.endswith("}")
    assert appel.arguments_invalides == invalide
    assert appel.arguments == ({} if invalide else json.loads(brut))
    if nom == LLMProvider.GEMINI:
        assert appel.signature_raisonnement == "temoin"
