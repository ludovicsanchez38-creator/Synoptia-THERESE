"""Le transport conserve le refus d'un appel sans gêner son voisin valide."""

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from app.routers import chat
from app.services.context import ContextWindow
from app.services.providers.base import (
    LLMConfig,
    LLMProvider,
    Message,
    StreamEvent,
    ToolCall,
    ToolResult,
)
from app.services.providers.mistral import MistralProvider
from app.services.providers.openai import OpenAIProvider

from tests.test_provider_tools import _FakeClient, _FakeStreamResponse

OUTILS = [{
    "type": "function", "function": {"name": "list_tasks", "parameters": {"type": "object"}},
}]
APPELS = [("malforme", '{"status":'), ("valide", "{}")]


def flux_chat():
    appels = [
        {"index": i, "id": identifiant, "function": {"name": "list_tasks", "arguments": arguments}}
        for i, (identifiant, arguments) in enumerate(APPELS)
    ]
    return [
        {"choices": [{"delta": {"tool_calls": appels}}]},
        {"choices": [{"delta": {}, "finish_reason": "tool_calls"}]},
    ]


def flux_responses():
    return [
        {"type": "response.output_item.done", "output_index": i, "item": {
            "type": "function_call", "id": f"fc_{i}", "call_id": identifiant,
            "name": "list_tasks", "arguments": arguments,
        }}
        for i, (identifiant, arguments) in enumerate(APPELS)
    ] + [{"type": "response.completed", "response": {}}]


@pytest.mark.asyncio
@pytest.mark.parametrize("transport", ["openai-chat", "openai-responses", "mistral"])
async def test_appel_aux_arguments_incomplets_refuse_et_copie_rejouee(transport, monkeypatch):
    responses = transport == "openai-responses"
    fournisseur = LLMProvider.MISTRAL if transport == "mistral" else LLMProvider.OPENAI
    classe = MistralProvider if transport == "mistral" else OpenAIProvider
    modele = {"openai-chat": "gpt-4.1", "openai-responses": "gpt-6.2-sol", "mistral": "mistral-large-4-0"}[transport]
    flux_initial = flux_responses() if responses else flux_chat()
    client = _FakeClient(responses=[
        _FakeStreamResponse([*(f"data: {json.dumps(e)}" for e in flux_initial), "data: [DONE]"]),
        _FakeStreamResponse(["data: [DONE]"]),
    ])
    reglage = LLMConfig(fournisseur, modele, api_key="x")
    fournisseur_factice = classe(reglage, client=client)
    messages = [{"role": "user", "content": "Quelles sont mes tâches ?"}]
    contexte = ContextWindow(messages=[Message(**messages[0])])
    evenements = [e async for e in fournisseur_factice.stream(None, messages, OUTILS)]
    appels = [e.tool_call for e in evenements if e.tool_call]
    brut = next((e.assistant_content_brut for e in reversed(evenements) if e.assistant_content_brut), None)
    resultats_recus = []

    async def suite(_contexte, texte, appels_du_tour, resultats, outils, **kwargs):
        resultats_recus.extend(resultats)
        async for evenement in fournisseur_factice.continue_with_tool_results(
            None, messages, texte, appels_du_tour, resultats, outils, **kwargs,
        ):
            yield evenement

    execution = AsyncMock(return_value='{"tasks": []}')
    monkeypatch.setattr(chat, "execute_workspace_tool", execution)
    service = SimpleNamespace(continue_with_tool_results=suite, config=reglage)
    _ = [e async for e in chat._execute_tools_and_continue(
        service, None, contexte, "", appels, OUTILS, "fil-fictif", 1,
        session=AsyncMock(), assistant_content_brut=brut,
    )]
    execution.assert_awaited_once()
    recus = {resultat.tool_call_id: resultat for resultat in resultats_recus}
    assert recus["malforme"].is_error
    assert "objet JSON valide" in recus["malforme"].result
    assert not recus["valide"].is_error
    corps = client.last_request["json"]
    if responses:
        copie = next(item for item in corps["input"] if item.get("call_id") == "malforme")
        assert copie["arguments"] == "{}"
        assert next(item for item in brut if item.get("call_id") == "malforme")["arguments"] == APPELS[0][1]
    else:
        copie = next(message for message in corps["messages"] if message.get("tool_calls"))
        assert copie["tool_calls"][0]["function"]["arguments"] == "{}"


@pytest.mark.asyncio
async def test_mistral_rejoue_un_appel_deja_decode_sans_indicateur():
    appel = SimpleNamespace(id="appel", name="list_tasks", arguments={"status": "todo"})
    resultat = ToolResult(tool_call_id=appel.id, result='{"tasks": []}', is_error=False)
    client = _FakeClient(responses=[_FakeStreamResponse(["data: [DONE]"])])
    fournisseur = MistralProvider(LLMConfig(LLMProvider.MISTRAL, "mistral-large-4-0", api_key="x"), client=client)

    _ = [e async for e in fournisseur.continue_with_tool_results(None, [], "", [appel], [resultat], OUTILS)]

    assistant, outil = client.last_request["json"]["messages"]
    [appel_rejoue] = assistant["tool_calls"]
    assert json.loads(appel_rejoue["function"]["arguments"]) == appel.arguments
    assert outil["tool_call_id"] == appel_rejoue["id"] == appel.id


@pytest.mark.parametrize("brut", ["", "[]", "null", '{"valeur": NaN}'])
def test_un_json_non_objet_ou_non_conforme_ne_devient_pas_un_appel_sans_arguments(brut):
    assert ToolCall.depuis_arguments_json("appel", "list_tasks", brut).arguments_invalides
    assert not ToolCall.depuis_arguments_json("appel", "list_tasks", "{}").arguments_invalides


@pytest.mark.asyncio
async def test_l_atelier_signale_un_appel_incomplet_sans_executer(monkeypatch):
    from app.services.agents import runtime
    from app.services.agents.config import AgentConfig

    contexte_repris = []

    async def flux(contexte, tools):
        if len(contexte.messages) == 1:
            yield StreamEvent(type="tool_call", tool_call=ToolCall.depuis_arguments_json("incomplet", "clarify", "{"))
            yield StreamEvent(type="done", stop_reason="tool_calls")
        else:
            contexte_repris.extend(contexte.messages)
            yield StreamEvent(type="text", content="Réponse après le refus.")
            yield StreamEvent(type="done", stop_reason="end_turn")

    service = SimpleNamespace(
        config=LLMConfig(LLMProvider.MISTRAL, "modele-factice"),
        prepare_context=lambda messages, **kwargs: ContextWindow(messages=messages),
        stream_response_with_tools=flux,
    )
    monkeypatch.setattr(runtime, "_get_llm_for_model", lambda _: service)
    agent = runtime.AgentRuntime(
        AgentConfig(id="test", name="Test", description="Test", system_prompt="Aide.",
                    default_model="modele-factice", max_iterations=2),
        tool_executor=None, tools_schema=[{"type": "function", "function": {"name": "clarify"}}],
    )
    execution = AsyncMock()
    monkeypatch.setattr(agent, "_execute_tool", execution)

    evenements = [e async for e in agent.run("Peux-tu préciser la question ?")]

    execution.assert_not_awaited()
    [erreur] = [e.tool_result for e in evenements if e.type == "tool_result"]
    assert "objet JSON valide" in erreur
    assert erreur in contexte_repris[-1].content
    assert evenements[-1].content == "Réponse après le refus."
