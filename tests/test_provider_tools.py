"""US-009 : honnêteté des outils par provider.

Avant : Grok, Ollama et Gemini acceptaient silencieusement les tools sans
jamais émettre de tool_call (stream) ni de continuation (stub) → « crée un
contact » répondait en texte sans rien créer, sans signal d'indisponibilité.

Ces tests vérifient la boucle d'outils réelle des 3 providers contre des flux
HTTP rejoués (formats officiels : OpenAI-compatible pour Grok, /api/chat tools
pour Ollama, functionDeclarations/functionCall/functionResponse pour Gemini).
"""
import json

import httpx
import pytest
from app.services.providers.base import LLMConfig, LLMProvider, ToolCall, ToolResult
from app.services.providers.gemini import GeminiProvider
from app.services.providers.grok import GrokProvider
from app.services.providers.ollama import OllamaProvider

OPENAI_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "create_contact",
            "description": "Crée un contact",
            "parameters": {
                "type": "object",
                "properties": {"name": {"type": "string"}},
                "required": ["name"],
            },
        },
    }
]


class _FakeStreamResponse:
    """Reproduit le contrat httpx d'une réponse STREAMING : le body d'erreur
    n'est pas pré-chargé, il faut le lire via aread() (revue adversariale :
    un fake au body pré-lu validait du code mort en prod)."""

    def __init__(self, lines: list[str], status: int = 200, body: bytes = b""):
        self.status_code = status
        self._lines = lines
        self._body = body

    def raise_for_status(self) -> None:
        # Contrat streaming honnête : la réponse levée n'a PAS de body lu
        # (e.response.json() échoue, comme en prod sur client.stream()).
        if self.status_code >= 400:
            import httpx

            request = httpx.Request("POST", "http://test")
            response = httpx.Response(self.status_code, request=request)
            raise httpx.HTTPStatusError("error", request=request, response=response)

    async def aiter_lines(self):
        for line in self._lines:
            yield line

    async def aread(self) -> bytes:
        return self._body


class _FakeClient:
    """Faux httpx.AsyncClient : capture les requêtes, rejoue des réponses.

    Accepte une réponse unique (lines) ou une séquence de réponses
    (responses=[...]) pour tester les retries.
    """

    def __init__(
        self,
        lines: list[str] | None = None,
        status: int = 200,
        responses: list[_FakeStreamResponse] | None = None,
    ):
        self._responses = responses or [_FakeStreamResponse(lines or [], status)]
        self._call_index = 0
        self.requests: list[dict] = []

    @property
    def last_request(self) -> dict | None:
        return self.requests[-1] if self.requests else None

    def stream(self, method, url, **kwargs):
        import copy

        # deepcopy : le provider peut muter request_body APRÈS l'envoi
        # (retry sans tools) ; on capture ce qui a été réellement envoyé.
        captured = {k: copy.deepcopy(v) if k == "json" else v for k, v in kwargs.items()}
        self.requests.append({"method": method, "url": url, **captured})
        idx = min(self._call_index, len(self._responses) - 1)
        self._call_index += 1
        resp = self._responses[idx]

        class _CM:
            async def __aenter__(_s):
                return resp

            async def __aexit__(_s, *a):
                return False

        return _CM()


async def _collect(gen):
    return [event async for event in gen]


# ---------------------------------------------------------------------------
# Grok (OpenAI-compatible, tool_calls livrés entiers dans un chunk)
# ---------------------------------------------------------------------------


def _grok(client) -> GrokProvider:
    return GrokProvider(
        LLMConfig(provider=LLMProvider.GROK, model="grok-4.3", api_key="x"),
        client=client,
    )


@pytest.mark.asyncio
async def test_grok_envoie_les_tools_dans_le_body():
    client = _FakeClient(["data: [DONE]"])
    await _collect(_grok(client).stream(None, [{"role": "user", "content": "hi"}], tools=OPENAI_TOOLS))
    body = client.last_request["json"]
    assert body["tools"] == OPENAI_TOOLS
    assert body["tool_choice"] == "auto"


@pytest.mark.asyncio
async def test_grok_parse_les_tool_calls_du_stream():
    # xAI livre le tool call ENTIER dans un seul chunk (doc officielle)
    chunk = {
        "choices": [
            {
                "delta": {
                    "tool_calls": [
                        {
                            "index": 0,
                            "id": "call_abc",
                            "function": {"name": "create_contact", "arguments": '{"name": "Marie"}'},
                        }
                    ]
                },
                "finish_reason": None,
            }
        ]
    }
    finish = {"choices": [{"delta": {}, "finish_reason": "tool_calls"}]}
    client = _FakeClient([f"data: {json.dumps(chunk)}", f"data: {json.dumps(finish)}", "data: [DONE]"])

    events = await _collect(_grok(client).stream(None, [{"role": "user", "content": "crée Marie"}], tools=OPENAI_TOOLS))

    tool_events = [e for e in events if e.type == "tool_call"]
    assert len(tool_events) == 1
    assert tool_events[0].tool_call.name == "create_contact"
    assert tool_events[0].tool_call.arguments == {"name": "Marie"}
    assert tool_events[0].tool_call.id == "call_abc"
    assert any(e.type == "done" and e.stop_reason == "tool_calls" for e in events)


@pytest.mark.asyncio
async def test_grok_continuation_construit_les_messages_outils():
    text_chunk = {"choices": [{"delta": {"content": "Contact créé."}, "finish_reason": None}]}
    client = _FakeClient([f"data: {json.dumps(text_chunk)}", "data: [DONE]"])

    events = await _collect(
        _grok(client).continue_with_tool_results(
            None,
            [{"role": "user", "content": "crée Marie"}],
            assistant_content="",
            tool_calls=[ToolCall(id="call_abc", name="create_contact", arguments={"name": "Marie"})],
            tool_results=[ToolResult(tool_call_id="call_abc", result={"ok": True})],
            tools=OPENAI_TOOLS,
        )
    )

    # La continuation NE doit PLUS être un stub : du texte revient
    assert any(e.type == "text" and e.content == "Contact créé." for e in events)
    sent = client.last_request["json"]["messages"]
    assistant_msg = next(m for m in sent if m["role"] == "assistant" and m.get("tool_calls"))
    assert assistant_msg["tool_calls"][0]["function"]["name"] == "create_contact"
    tool_msg = next(m for m in sent if m["role"] == "tool")
    assert tool_msg["tool_call_id"] == "call_abc"


# ---------------------------------------------------------------------------
# Ollama (/api/chat tools natif, arguments = objet JSON, pas de chaîne)
# ---------------------------------------------------------------------------


def _ollama(client) -> OllamaProvider:
    return OllamaProvider(
        LLMConfig(provider=LLMProvider.OLLAMA, model="qwen3:8b", base_url="http://localhost:11434"),
        client=client,
    )


@pytest.mark.asyncio
async def test_ollama_envoie_les_tools_dans_le_body():
    done = {"message": {"role": "assistant", "content": "ok"}, "done": True}
    client = _FakeClient([json.dumps(done)])
    await _collect(_ollama(client).stream(None, [{"role": "user", "content": "hi"}], tools=OPENAI_TOOLS))
    assert client.last_request["json"]["tools"] == OPENAI_TOOLS


@pytest.mark.asyncio
async def test_ollama_parse_les_tool_calls_du_stream():
    # Format officiel Ollama : arguments est un OBJET, tool_calls dans message
    tool_chunk = {
        "message": {
            "role": "assistant",
            "content": "",
            "tool_calls": [{"function": {"name": "create_contact", "arguments": {"name": "Marie"}}}],
        },
        "done": False,
    }
    done_chunk = {"message": {"role": "assistant", "content": ""}, "done": True}
    client = _FakeClient([json.dumps(tool_chunk), json.dumps(done_chunk)])

    events = await _collect(_ollama(client).stream(None, [{"role": "user", "content": "crée Marie"}], tools=OPENAI_TOOLS))

    tool_events = [e for e in events if e.type == "tool_call"]
    assert len(tool_events) == 1
    assert tool_events[0].tool_call.name == "create_contact"
    assert tool_events[0].tool_call.arguments == {"name": "Marie"}
    assert tool_events[0].tool_call.id  # id synthétisé non vide
    assert any(e.type == "done" and e.stop_reason == "tool_calls" for e in events)


@pytest.mark.asyncio
async def test_ollama_continuation_construit_les_messages_outils():
    done = {"message": {"role": "assistant", "content": "Contact créé."}, "done": True}
    client = _FakeClient([json.dumps(done)])

    events = await _collect(
        _ollama(client).continue_with_tool_results(
            None,
            [{"role": "user", "content": "crée Marie"}],
            assistant_content="",
            tool_calls=[ToolCall(id="ollama-call-0", name="create_contact", arguments={"name": "Marie"})],
            tool_results=[ToolResult(tool_call_id="ollama-call-0", result={"ok": True})],
            tools=OPENAI_TOOLS,
        )
    )

    assert any(e.type == "text" and e.content == "Contact créé." for e in events)
    sent = client.last_request["json"]["messages"]
    assistant_msg = next(m for m in sent if m["role"] == "assistant" and m.get("tool_calls"))
    assert assistant_msg["tool_calls"][0]["function"]["name"] == "create_contact"
    # Format officiel Ollama : role=tool + tool_name (pas de tool_call_id)
    tool_msg = next(m for m in sent if m["role"] == "tool")
    assert tool_msg["tool_name"] == "create_contact"


@pytest.fixture(autouse=True)
def _reset_ollama_capability_cache():
    """Le cache de capacité tools est process-local : l'isoler entre tests."""
    from app.services.providers import ollama as ollama_module

    ollama_module._MODELS_WITHOUT_TOOLS.clear()
    yield
    ollama_module._MODELS_WITHOUT_TOOLS.clear()


@pytest.mark.asyncio
@pytest.mark.parametrize("modele", ["gemma3:1b", "gemma3:1b-instruct-q4_0"])
async def test_ollama_gemma3_historique_repond_des_la_premiere_requete(modele):
    appels = []

    def ollama(requete):
        assert requete.url.path == "/api/chat"
        corps = json.loads(requete.content)
        appels.append(corps)
        if "tools" in corps:
            return httpx.Response(400, json={"error": f"{modele} does not support tools"})
        return httpx.Response(200, json={"message": {"content": "Bonjour !"}, "done": True})

    messages = [{"role": "user", "content": "Bonjour"}]
    async with httpx.AsyncClient(transport=httpx.MockTransport(ollama)) as client:
        provider = OllamaProvider(LLMConfig(LLMProvider.OLLAMA, modele), client)
        texte_seul = await _collect(provider.stream(None, messages))
        premier = await _collect(provider.stream(None, messages, tools=OPENAI_TOOLS))
        suivant = await _collect(provider.stream(None, messages, tools=OPENAI_TOOLS))

    assert ["tools" in appel for appel in appels] == [False, False, False]
    assert [appel["model"] for appel in appels] == [modele, modele, modele]
    assert [e.content for e in texte_seul if e.type == "text"] == ["Bonjour !"]
    premier_texte = [e.content for e in premier if e.type == "text"]
    assert len(premier_texte) == 2
    assert "ne gère pas les outils" in premier_texte[0]
    assert premier_texte[1] == "Bonjour !"
    assert [e.content for e in suivant if e.type == "text"] == ["Bonjour !"]
    assert all(e.type != "error" for e in texte_seul + premier + suivant)


@pytest.mark.asyncio
async def test_ollama_modele_sans_tools_degradation_gracieuse():
    """Revue adversariale US-009 : modèle sans tools -> le chat TEXTE doit
    continuer de fonctionner (avant : 400 à chaque message, chat inutilisable
    sur gemma3 & co). Attendu : avis honnête UNE fois + retry sans tools."""
    error_400 = _FakeStreamResponse(
        [],
        status=400,
        body=json.dumps(
            {"error": "registry.ollama.ai/library/qwen3:8b does not support tools"}
        ).encode(),
    )
    text_ok = _FakeStreamResponse(
        [json.dumps({"message": {"role": "assistant", "content": "Bonjour !"}, "done": True})]
    )
    client = _FakeClient(responses=[error_400, text_ok])

    events = await _collect(
        _ollama(client).stream(None, [{"role": "user", "content": "salut"}], tools=OPENAI_TOOLS)
    )

    # Pas d'événement error : dégradation gracieuse
    assert not [e for e in events if e.type == "error"], events
    texts = [e.content for e in events if e.type == "text"]
    # Avis honnête (outils indisponibles) PUIS la vraie réponse
    assert any("outil" in t.lower() for t in texts), texts
    assert any("Bonjour !" in t for t in texts), texts
    # Deux requêtes : la première avec tools, le retry SANS
    assert len(client.requests) == 2
    assert "tools" in client.requests[0]["json"]
    assert "tools" not in client.requests[1]["json"]


@pytest.mark.asyncio
async def test_ollama_capacite_memorisee_pas_de_400_au_message_suivant():
    """Une fois l'incapacité connue, plus d'aller-retour 400 : les tools ne
    sont plus envoyés pour ce modèle (et plus d'avis répété)."""
    error_400 = _FakeStreamResponse(
        [], status=400,
        body=json.dumps({"error": "model does not support tools"}).encode(),
    )
    text_ok = _FakeStreamResponse(
        [json.dumps({"message": {"role": "assistant", "content": "ok"}, "done": True})]
    )
    client = _FakeClient(responses=[error_400, text_ok, text_ok])
    provider = _ollama(client)

    await _collect(provider.stream(None, [{"role": "user", "content": "a"}], tools=OPENAI_TOOLS))
    events2 = await _collect(
        provider.stream(None, [{"role": "user", "content": "b"}], tools=OPENAI_TOOLS)
    )

    # 3e requête (2e message) : directement sans tools, une seule tentative
    assert len(client.requests) == 3
    assert "tools" not in client.requests[2]["json"]
    texts2 = [e.content for e in events2 if e.type == "text"]
    assert not any("outil" in t.lower() for t in texts2), "l'avis ne doit pas se répéter"


@pytest.mark.asyncio
async def test_ollama_404_modele_absent_message_clair():
    """Le body d'erreur est lu via aread() (streaming) : le 404 doit produire
    le message d'installation, pas un HTTP brut."""
    error_404 = _FakeStreamResponse(
        [], status=404,
        body=json.dumps({"error": 'model "qwen3:8b" not found'}).encode(),
    )
    client = _FakeClient(responses=[error_404])
    events = await _collect(
        _ollama(client).stream(None, [{"role": "user", "content": "salut"}], tools=None)
    )
    errors = [e for e in events if e.type == "error"]
    assert errors and "ollama pull" in errors[0].content.lower(), errors


@pytest.mark.asyncio
async def test_ollama_texte_et_tool_call_dans_le_meme_stream():
    """Cas réel fréquent : contenu texte ET tool_calls dans le même message."""
    mixed = {
        "message": {
            "role": "assistant",
            "content": "Je crée Marie.",
            "tool_calls": [{"function": {"name": "create_contact", "arguments": {"name": "Marie"}}}],
        },
        "done": False,
    }
    done = {"message": {"role": "assistant", "content": ""}, "done": True}
    client = _FakeClient([json.dumps(mixed), json.dumps(done)])

    events = await _collect(
        _ollama(client).stream(None, [{"role": "user", "content": "crée Marie"}], tools=OPENAI_TOOLS)
    )

    assert any(e.type == "text" and e.content == "Je crée Marie." for e in events)
    assert any(e.type == "tool_call" for e in events)
    assert any(e.type == "done" and e.stop_reason == "tool_calls" for e in events)


@pytest.mark.asyncio
async def test_ollama_plusieurs_tool_calls_ids_distincts():
    chunk = {
        "message": {
            "role": "assistant",
            "content": "",
            "tool_calls": [
                {"function": {"name": "create_contact", "arguments": {"name": "Marie"}}},
                {"function": {"name": "create_contact", "arguments": {"name": "Paul"}}},
            ],
        },
        "done": False,
    }
    done = {"message": {"role": "assistant", "content": ""}, "done": True}
    client = _FakeClient([json.dumps(chunk), json.dumps(done)])

    events = await _collect(
        _ollama(client).stream(None, [{"role": "user", "content": "x"}], tools=OPENAI_TOOLS)
    )
    tool_events = [e for e in events if e.type == "tool_call"]
    assert len(tool_events) == 2
    assert tool_events[0].tool_call.id != tool_events[1].tool_call.id


# ---------------------------------------------------------------------------
# Gemini (functionDeclarations / functionCall / functionResponse)
# ---------------------------------------------------------------------------


def _gemini(client, model: str = "gemini-2.5-flash") -> GeminiProvider:
    return GeminiProvider(
        LLMConfig(provider=LLMProvider.GEMINI, model=model, api_key="x"),
        client=client,
    )


@pytest.mark.asyncio
async def test_gemini_convertit_les_tools_en_function_declarations():
    client = _FakeClient(["data: " + json.dumps({"candidates": []})])
    await _collect(
        _gemini(client).stream(None, [{"role": "user", "parts": [{"text": "hi"}]}], tools=OPENAI_TOOLS)
    )
    body = client.last_request["json"]
    decls = None
    for tool_entry in body.get("tools", []):
        if "functionDeclarations" in tool_entry:
            decls = tool_entry["functionDeclarations"]
    assert decls, f"functionDeclarations absent du body: {body.get('tools')}"
    assert decls[0]["name"] == "create_contact"
    assert decls[0]["parameters"]["properties"]["name"]["type"] == "string"


@pytest.mark.asyncio
async def test_gemini_parse_les_function_calls_du_stream():
    chunk = {
        "candidates": [
            {
                "content": {
                    "parts": [
                        {"functionCall": {"name": "create_contact", "args": {"name": "Marie"}}}
                    ]
                }
            }
        ]
    }
    client = _FakeClient(["data: " + json.dumps(chunk)])

    events = await _collect(
        _gemini(client).stream(None, [{"role": "user", "parts": [{"text": "crée Marie"}]}], tools=OPENAI_TOOLS)
    )

    tool_events = [e for e in events if e.type == "tool_call"]
    assert len(tool_events) == 1
    assert tool_events[0].tool_call.name == "create_contact"
    assert tool_events[0].tool_call.arguments == {"name": "Marie"}
    assert any(e.type == "done" and e.stop_reason == "tool_calls" for e in events)


@pytest.mark.asyncio
async def test_gemini_continuation_construit_function_response():
    text_chunk = {"candidates": [{"content": {"parts": [{"text": "Contact créé."}]}}]}
    client = _FakeClient(["data: " + json.dumps(text_chunk)])

    events = await _collect(
        _gemini(client).continue_with_tool_results(
            None,
            [{"role": "user", "parts": [{"text": "crée Marie"}]}],
            assistant_content="",
            tool_calls=[ToolCall(id="gemini-call-0", name="create_contact", arguments={"name": "Marie"})],
            tool_results=[ToolResult(tool_call_id="gemini-call-0", result={"ok": True})],
            tools=OPENAI_TOOLS,
        )
    )

    assert any(e.type == "text" and e.content == "Contact créé." for e in events)
    contents = client.last_request["json"]["contents"]
    model_turn = next(c for c in contents if c["role"] == "model")
    assert any("functionCall" in p for p in model_turn["parts"])
    user_response_turn = contents[-1]
    fr_parts = [p for p in user_response_turn["parts"] if "functionResponse" in p]
    assert fr_parts, "functionResponse absent du dernier tour"
    assert fr_parts[0]["functionResponse"]["name"] == "create_contact"
    assert fr_parts[0]["functionResponse"]["response"] == {"result": {"ok": True}}


@pytest.mark.asyncio
async def test_gemini_2x_avec_tools_desactive_le_grounding():
    """Sur gemini-2.x, combiner google_search et functionDeclarations n'est pas
    garanti par l'API : avec des tools, le grounding est écarté."""
    client = _FakeClient(["data: " + json.dumps({"candidates": []})])
    await _collect(
        _gemini(client, model="gemini-2.5-flash").stream(
            None, [{"role": "user", "parts": [{"text": "hi"}]}], tools=OPENAI_TOOLS
        )
    )
    body = client.last_request["json"]
    assert not any("google_search" in t for t in body.get("tools", []))


@pytest.mark.asyncio
async def test_gemini_sans_tools_garde_le_grounding():
    client = _FakeClient(["data: " + json.dumps({"candidates": []})])
    await _collect(
        _gemini(client, model="gemini-2.5-flash").stream(
            None, [{"role": "user", "parts": [{"text": "hi"}]}], tools=None
        )
    )
    body = client.last_request["json"]
    assert any("google_search" in t for t in body.get("tools", []))


@pytest.mark.asyncio
async def test_gemini_3_combine_grounding_et_functions():
    """Gemini 3 : seule combinaison documentée tools intégrés + function calling."""
    client = _FakeClient(["data: " + json.dumps({"candidates": []})])
    await _collect(
        _gemini(client, model="gemini-3.1-pro-preview").stream(
            None, [{"role": "user", "parts": [{"text": "hi"}]}], tools=OPENAI_TOOLS
        )
    )
    tools_sent = client.last_request["json"]["tools"]
    combined = tools_sent[0]
    assert "google_search" in combined and "functionDeclarations" in combined
    # Rapport Syn 14/06 : combiner built-in + function calling exige toolConfig avec le flag
    # ET le mode VALIDATED (AUTO non supporte). Sans ca, l'API Gemini renvoie 400.
    tool_config = client.last_request["json"].get("toolConfig", {})
    assert tool_config.get("include_server_side_tool_invocations") is True, (
        "toolConfig.include_server_side_tool_invocations doit etre true (sinon 400 Gemini)"
    )
    assert tool_config.get("functionCallingConfig", {}).get("mode") == "VALIDATED", (
        "mode VALIDATED requis avec include_server_side_tool_invocations (AUTO non supporte)"
    )


@pytest.mark.asyncio
async def test_gemini_sanitise_les_schemas_mcp():
    """Revue adversariale : les inputSchema MCP ($schema, additionalProperties,
    anyOf, default...) provoquaient un 400 proto Schema sur TOUTE la requête."""
    mcp_tool = {
        "type": "function",
        "function": {
            "name": "mcp_search",
            "description": "Recherche",
            "parameters": {
                "$schema": "http://json-schema.org/draft-07/schema#",
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "query": {"type": "string", "default": "", "description": "Requête"},
                    "filters": {
                        "type": "array",
                        "items": {"type": "object", "anyOf": [{"type": "string"}], "properties": {"k": {"type": "string"}}},
                    },
                },
                "required": ["query"],
            },
        },
    }
    client = _FakeClient(["data: " + json.dumps({"candidates": []})])
    await _collect(
        _gemini(client).stream(None, [{"role": "user", "parts": [{"text": "hi"}]}], tools=[mcp_tool])
    )
    decls = next(
        t["functionDeclarations"] for t in client.last_request["json"]["tools"] if "functionDeclarations" in t
    )
    params = decls[0]["parameters"]
    flat = json.dumps(params)
    assert "$schema" not in flat and "additionalProperties" not in flat and "anyOf" not in flat
    assert "default" not in flat
    # Les clés légitimes survivent, récursivement
    assert params["properties"]["query"]["type"] == "string"
    assert params["properties"]["filters"]["items"]["properties"]["k"]["type"] == "string"
    assert params["required"] == ["query"]


# Régression bug Gemini #2 (11/06/2026) : les NOMS d'outils MCP (serveur__outil,
# parfois avec /, espaces, chiffre en tête...) partaient bruts dans
# functionDeclarations[].name → l'API Google rejette ("Invalid function name")
# avec un 400 sur TOUTE la requête → le chat Gemini ne répond plus rien.


@pytest.mark.asyncio
async def test_gemini_sanitise_les_noms_doutils_non_conformes():
    """Les noms partent conformes à la contrainte Gemini : commencer par
    lettre/underscore, puis [A-Za-z0-9_.:-], max 128."""
    import re

    long_name = "a" * 130
    tools = [
        {"function": {"name": "gmail/send message", "parameters": {"type": "object"}}},
        {"function": {"name": "123_outil", "parameters": {"type": "object"}}},
        {"function": {"name": "deja.valide:ok-2", "parameters": {"type": "object"}}},
        {"function": {"name": long_name, "parameters": {"type": "object"}}},
    ]
    client = _FakeClient(["data: " + json.dumps({"candidates": []})])
    await _collect(
        _gemini(client).stream(None, [{"role": "user", "parts": [{"text": "hi"}]}], tools=tools)
    )
    decls = next(
        t["functionDeclarations"]
        for t in client.last_request["json"]["tools"]
        if "functionDeclarations" in t
    )
    valid = re.compile(r"^[A-Za-z_][A-Za-z0-9_.:-]*$")
    for d in decls:
        assert valid.match(d["name"]), f"nom non conforme: {d['name']!r}"
        assert len(d["name"]) <= 128
    assert decls[0]["name"] == "gmail_send_message"
    assert decls[1]["name"] == "_123_outil"
    assert decls[2]["name"] == "deja.valide:ok-2"  # déjà conforme : inchangé


@pytest.mark.asyncio
async def test_gemini_function_call_remappe_vers_le_nom_original():
    """Gemini renvoie le nom SANITISÉ ; on doit ré-émettre le ToolCall avec le
    nom RÉEL de l'outil, sinon l'exécuteur d'outils ne le retrouve pas."""
    tools = [{"function": {"name": "gmail/send message", "parameters": {"type": "object"}}}]
    chunk = {
        "candidates": [
            {"content": {"parts": [{"functionCall": {"name": "gmail_send_message", "args": {"to": "x"}}}]}}
        ]
    }
    client = _FakeClient(["data: " + json.dumps(chunk)])
    events = await _collect(
        _gemini(client).stream(None, [{"role": "user", "parts": [{"text": "go"}]}], tools=tools)
    )
    tool_events = [e for e in events if e.type == "tool_call"]
    assert len(tool_events) == 1
    assert tool_events[0].tool_call.name == "gmail/send message"
    assert tool_events[0].tool_call.arguments == {"to": "x"}


@pytest.mark.asyncio
async def test_gemini_continuation_rejoue_le_nom_sanitise():
    """Le tour d'outils rejoué (functionCall/functionResponse) doit utiliser le
    nom SANITISÉ, cohérent avec les functionDeclarations redéclarées."""
    tools = [{"function": {"name": "gmail/send message", "parameters": {"type": "object"}}}]
    text_chunk = {"candidates": [{"content": {"parts": [{"text": "ok"}]}}]}
    client = _FakeClient(["data: " + json.dumps(text_chunk)])
    await _collect(
        _gemini(client).continue_with_tool_results(
            None,
            [{"role": "user", "parts": [{"text": "go"}]}],
            assistant_content="",
            tool_calls=[ToolCall(id="gemini-call-0", name="gmail/send message", arguments={"to": "x"})],
            tool_results=[ToolResult(tool_call_id="gemini-call-0", result={"ok": True})],
            tools=tools,
        )
    )
    contents = client.last_request["json"]["contents"]
    model_turn = next(c for c in contents if c["role"] == "model")
    fc = next(p["functionCall"] for p in model_turn["parts"] if "functionCall" in p)
    assert fc["name"] == "gmail_send_message"
    fr = next(p["functionResponse"] for p in contents[-1]["parts"] if "functionResponse" in p)
    assert fr["name"] == "gmail_send_message"


@pytest.mark.asyncio
async def test_gemini_function_responses_dans_l_ordre_des_calls():
    """Sans ids (Gemini < 3), la corrélation est positionnelle : les résultats
    doivent suivre l'ordre des functionCall même si l'exécution a réordonné."""
    text_chunk = {"candidates": [{"content": {"parts": [{"text": "ok"}]}}]}
    client = _FakeClient(["data: " + json.dumps(text_chunk)])
    calls = [
        ToolCall(id="gemini-call-0", name="create_contact", arguments={"name": "A"}),
        ToolCall(id="gemini-call-1", name="create_contact", arguments={"name": "B"}),
    ]
    # Résultats fournis dans l'ordre INVERSE (cas enforce_create_cap)
    results = [
        ToolResult(tool_call_id="gemini-call-1", result={"who": "B"}),
        ToolResult(tool_call_id="gemini-call-0", result={"who": "A"}),
    ]
    await _collect(
        _gemini(client).continue_with_tool_results(
            None, [{"role": "user", "parts": [{"text": "x"}]}],
            assistant_content="", tool_calls=calls, tool_results=results, tools=OPENAI_TOOLS,
        )
    )
    contents = client.last_request["json"]["contents"]
    frs = [p["functionResponse"]["response"]["result"]["who"] for p in contents[-1]["parts"]]
    assert frs == ["A", "B"]


@pytest.mark.asyncio
async def test_grok_plusieurs_tool_calls_accumules_par_index():
    """Accumulation par index (héritée d'openai.py) avec 2 appels entrelacés."""
    chunk1 = {
        "choices": [{"delta": {"tool_calls": [
            {"index": 0, "id": "call_a", "function": {"name": "create_contact", "arguments": '{"name":'}},
            {"index": 1, "id": "call_b", "function": {"name": "read_contact", "arguments": '{"id": 1}'}},
        ]}, "finish_reason": None}]
    }
    chunk2 = {
        "choices": [{"delta": {"tool_calls": [
            {"index": 0, "function": {"arguments": ' "Marie"}'}},
        ]}, "finish_reason": None}]
    }
    finish = {"choices": [{"delta": {}, "finish_reason": "tool_calls"}]}
    client = _FakeClient([
        f"data: {json.dumps(chunk1)}", f"data: {json.dumps(chunk2)}",
        f"data: {json.dumps(finish)}", "data: [DONE]",
    ])
    events = await _collect(_grok(client).stream(None, [{"role": "user", "content": "x"}], tools=OPENAI_TOOLS))
    tool_events = [e for e in events if e.type == "tool_call"]
    assert len(tool_events) == 2
    by_id = {e.tool_call.id: e.tool_call for e in tool_events}
    assert by_id["call_a"].arguments == {"name": "Marie"}
    assert by_id["call_b"].arguments == {"id": 1}


@pytest.mark.asyncio
async def test_grok_arguments_invalides_comportement_fige():
    """Comportement actuel FIGÉ (hérité d'openai.py, partagé par 6 providers) :
    des arguments JSON invalides retombent sur {} - l'outil est appelé sans
    arguments plutôt que de casser le stream. À reconsidérer si un cas réel
    montre que l'échec explicite serait préférable."""
    chunk = {
        "choices": [{"delta": {"tool_calls": [
            {"index": 0, "id": "call_x", "function": {"name": "create_contact", "arguments": '{"name": MALFORMED'}},
        ]}, "finish_reason": None}]
    }
    finish = {"choices": [{"delta": {}, "finish_reason": "tool_calls"}]}
    client = _FakeClient([f"data: {json.dumps(chunk)}", f"data: {json.dumps(finish)}", "data: [DONE]"])
    events = await _collect(_grok(client).stream(None, [{"role": "user", "content": "x"}], tools=OPENAI_TOOLS))
    tool_events = [e for e in events if e.type == "tool_call"]
    assert len(tool_events) == 1
    assert tool_events[0].tool_call.arguments == {}


# ---------------------------------------------------------------------------
# Multi-tours d'outils (bug lcjp 11/06/2026) : les tours PRÉCÉDENTS doivent
# être rejoués dans le contexte de continuation, sinon le modèle re-demande
# le même outil en boucle puis invente une explication d'échec.
# ---------------------------------------------------------------------------


def _turn(call_id: str, name: str, result: str):
    from app.services.providers.base import ToolTurn
    return ToolTurn(
        assistant_content="",
        tool_calls=[ToolCall(id=call_id, name=name, arguments={})],
        tool_results=[ToolResult(tool_call_id=call_id, result=result)],
    )


@pytest.mark.asyncio
async def test_grok_prior_turns_rejoues_dans_l_ordre():
    text_chunk = {"choices": [{"delta": {"content": "Voici tes emails."}, "finish_reason": None}]}
    client = _FakeClient([f"data: {json.dumps(text_chunk)}", "data: [DONE]"])

    events = await _collect(
        _grok(client).continue_with_tool_results(
            None,
            [{"role": "user", "content": "lis mes emails"}],
            assistant_content="",
            tool_calls=[ToolCall(id="call_2", name="read_emails", arguments={})],
            tool_results=[ToolResult(tool_call_id="call_2", result="3 emails")],
            tools=OPENAI_TOOLS,
            prior_turns=[_turn("call_1", "read_emails", "5 emails")],
        )
    )

    assert any(e.type == "text" for e in events)
    sent = client.last_request["json"]["messages"]
    tool_msgs = [m for m in sent if m.get("role") == "tool"]
    assistant_tc = [m for m in sent if m.get("role") == "assistant" and m.get("tool_calls")]
    # Les DEUX tours sont présents, dans l'ordre
    assert len(tool_msgs) == 2 and len(assistant_tc) == 2
    assert tool_msgs[0]["tool_call_id"] == "call_1"
    assert tool_msgs[1]["tool_call_id"] == "call_2"


@pytest.mark.asyncio
async def test_ollama_prior_turns_rejoues_dans_l_ordre():
    done_chunk = {"message": {"content": "Voici."}, "done": True}
    client = _FakeClient([json.dumps(done_chunk)])

    await _collect(
        _ollama(client).continue_with_tool_results(
            None,
            [{"role": "user", "content": "lis mes emails"}],
            assistant_content="",
            tool_calls=[ToolCall(id="call_2", name="read_emails", arguments={})],
            tool_results=[ToolResult(tool_call_id="call_2", result="3 emails")],
            tools=OPENAI_TOOLS,
            prior_turns=[_turn("call_1", "read_emails", "5 emails")],
        )
    )

    sent = client.last_request["json"]["messages"]
    tool_msgs = [m for m in sent if m.get("role") == "tool"]
    assert len(tool_msgs) == 2
    assert tool_msgs[0]["content"] == "5 emails"
    assert tool_msgs[1]["content"] == "3 emails"


@pytest.mark.asyncio
async def test_gemini_prior_turns_rejoues_dans_l_ordre():
    text_chunk = {"candidates": [{"content": {"parts": [{"text": "Voici."}]}}]}
    client = _FakeClient([f"data: {json.dumps(text_chunk)}"])

    await _collect(
        _gemini(client).continue_with_tool_results(
            None,
            [{"role": "user", "parts": [{"text": "lis mes emails"}]}],
            assistant_content="",
            tool_calls=[ToolCall(id="call_2", name="read_emails", arguments={})],
            tool_results=[ToolResult(tool_call_id="call_2", result="3 emails")],
            tools=OPENAI_TOOLS,
            prior_turns=[_turn("call_1", "read_emails", "5 emails")],
        )
    )

    sent = client.last_request["json"]["contents"]
    fn_responses = [
        c for c in sent
        if any("functionResponse" in p for p in c.get("parts", []))
    ]
    fn_calls = [
        c for c in sent
        if any("functionCall" in p for p in c.get("parts", []))
    ]
    assert len(fn_responses) == 2 and len(fn_calls) == 2


@pytest.mark.asyncio
async def test_anthropic_prior_turns_rejoues_dans_l_ordre():
    from app.services.providers.anthropic import AnthropicProvider

    text_chunk = {"type": "content_block_delta", "delta": {"type": "text_delta", "text": "Voici."}}
    client = _FakeClient([
        f"data: {json.dumps(text_chunk)}",
        'data: {"type": "message_stop"}',
    ])
    provider = AnthropicProvider(
        LLMConfig(provider=LLMProvider.ANTHROPIC, model="claude-sonnet-4-6", api_key="k"),
        client=client,
    )

    await _collect(
        provider.continue_with_tool_results(
            "system",
            [{"role": "user", "content": "lis mes emails"}],
            assistant_content="",
            tool_calls=[ToolCall(id="call_2", name="read_emails", arguments={})],
            tool_results=[ToolResult(tool_call_id="call_2", result="3 emails")],
            tools=None,
            prior_turns=[_turn("call_1", "read_emails", "5 emails")],
        )
    )

    sent = client.last_request["json"]["messages"]
    tool_uses = [
        m for m in sent
        if m["role"] == "assistant" and any(b.get("type") == "tool_use" for b in m["content"])
    ]
    tool_results_msgs = [
        m for m in sent
        if m["role"] == "user" and isinstance(m["content"], list)
        and any(b.get("type") == "tool_result" for b in m["content"])
    ]
    assert len(tool_uses) == 2 and len(tool_results_msgs) == 2
    assert tool_results_msgs[0]["content"][0]["tool_use_id"] == "call_1"
    assert tool_results_msgs[1]["content"][0]["tool_use_id"] == "call_2"


# ---------------------------------------------------------------------------
# Mistral (bug lcjp 12/06/2026, BUG-108) : Mistral refuse en 400 un message
# assistant ayant à la fois un `content` NON vide ET des `tool_calls`. Quand le
# modèle écrit du texte avant d'appeler l'outil, `_append_openai_tool_turn`
# posait ce texte dans le message porteur des tool_calls → 400 → résultat
# `read_emails` perdu → boucle « Max tool iterations » → fausse erreur d'auth.
# Le helper doit donc poser un content vide sur TOUT message à tool_calls, pour
# le tour courant ET les tours rejoués (prior_turns).
# ---------------------------------------------------------------------------


def _mistral(client):
    from app.services.providers.mistral import MistralProvider

    return MistralProvider(
        LLMConfig(provider=LLMProvider.MISTRAL, model="mistral-large-latest", api_key="x"),
        client=client,
    )


class _MistralStrictClient(_FakeClient):
    """Rejoue un 400 si un message assistant porte un content non vide + tool_calls
    (contrat réel de l'API Mistral)."""

    def stream(self, method, url, **kwargs):
        import copy

        captured = {k: copy.deepcopy(v) if k == "json" else v for k, v in kwargs.items()}
        self.requests.append({"method": method, "url": url, **captured})
        msgs = (kwargs.get("json") or {}).get("messages", [])
        bad = any(
            m.get("role") == "assistant"
            and m.get("tool_calls")
            and (m.get("content") or "").strip()
            for m in msgs
        )
        idx = min(self._call_index, len(self._responses) - 1)
        self._call_index += 1
        resp = (
            _FakeStreamResponse([], status=400, body=b'{"message":"content+tool_calls"}')
            if bad
            else self._responses[idx]
        )

        class _CM:
            async def __aenter__(_s):
                return resp

            async def __aexit__(_s, *a):
                return False

        return _CM()


@pytest.mark.asyncio
async def test_mistral_tool_turn_content_vide_pas_de_400_bug108():
    from app.services.providers.base import ToolTurn

    text_chunk = {"choices": [{"delta": {"content": "Voici tes 3 emails."}, "finish_reason": "stop"}]}
    client = _MistralStrictClient([f"data: {json.dumps(text_chunk)}", "data: [DONE]"])

    events = await _collect(
        _mistral(client).continue_with_tool_results(
            None,
            [{"role": "user", "content": "lis mes emails"}],
            # NON vide : c'est ce texte pré-appel qui déclenchait le 400 Mistral
            assistant_content="Je vais lire tes emails.",
            tool_calls=[ToolCall(id="call_2", name="read_emails", arguments={})],
            tool_results=[ToolResult(tool_call_id="call_2", result="3 emails")],
            tools=OPENAI_TOOLS,
            prior_turns=[
                ToolTurn(
                    assistant_content="Laisse-moi chercher.",  # NON vide aussi
                    tool_calls=[ToolCall(id="call_1", name="search_emails", arguments={})],
                    tool_results=[ToolResult(tool_call_id="call_1", result="5 emails")],
                )
            ],
        )
    )

    # Le 400 n'a PAS été déclenché : aucun event d'erreur, la réponse finale arrive
    assert not any(e.type == "error" for e in events)
    assert any(e.type == "text" for e in events)

    sent = client.last_request["json"]["messages"]
    assistant_tc = [m for m in sent if m.get("role") == "assistant" and m.get("tool_calls")]
    # Les deux tours (rejoué + courant) sont présents et SANS content non vide
    assert len(assistant_tc) == 2
    for m in assistant_tc:
        assert not (m.get("content") or "").strip(), "content non vide + tool_calls = 400 Mistral"
    tool_msgs = [m for m in sent if m.get("role") == "tool"]
    assert [t["tool_call_id"] for t in tool_msgs] == ["call_1", "call_2"]


# ---------------------------------------------------------------------------
# B-489 (05/09/2026) : l'identifiant d'un appel d'outil arrivant dans un
# fragment ULTÉRIEUR au premier était perdu (id figé à "" à la création de
# l'index). Le message role="tool" de la continuation ne se corrélait plus.
# Mistral corrigeait ce cas ; les cinq accumulateurs OpenAI-compatibles, non.
# ---------------------------------------------------------------------------


def _provider_openai_compatible(nom: str, client):
    from app.services.providers.deepseek import DeepSeekProvider
    from app.services.providers.infomaniak import InfomaniakProvider
    from app.services.providers.openai import OpenAIProvider
    from app.services.providers.openrouter import OpenRouterProvider
    from app.services.providers.perplexity import PerplexityProvider

    table = {
        "openai": (OpenAIProvider, LLMProvider.OPENAI, "gpt-5.6-sol"),
        "perplexity": (PerplexityProvider, LLMProvider.PERPLEXITY, "sonar"),
        "deepseek": (DeepSeekProvider, LLMProvider.DEEPSEEK, "deepseek-chat"),
        "infomaniak": (InfomaniakProvider, LLMProvider.INFOMANIAK, "llama3"),
        "openrouter": (OpenRouterProvider, LLMProvider.OPENROUTER, "openai/gpt-5.6-sol"),
    }
    classe, enum, modele = table[nom]
    return classe(LLMConfig(provider=enum, model=modele, api_key="k"), client=client)


@pytest.mark.parametrize("nom", ["openai", "perplexity", "deepseek", "infomaniak", "openrouter"])
@pytest.mark.asyncio
async def test_l_id_d_appel_d_outil_arrive_au_second_fragment(nom: str):
    premier = {"choices": [{"delta": {"tool_calls": [{"index": 0, "function": {"name": "create_contact"}}]}, "finish_reason": None}]}
    second = {"choices": [{"delta": {"tool_calls": [{"index": 0, "id": "call_abc", "function": {"arguments": '{"name": "Marie"}'}}]}, "finish_reason": None}]}
    finish = {"choices": [{"delta": {}, "finish_reason": "tool_calls"}]}
    client = _FakeClient([f"data: {json.dumps(premier)}", f"data: {json.dumps(second)}", f"data: {json.dumps(finish)}", "data: [DONE]"])

    events = await _collect(
        _provider_openai_compatible(nom, client).stream(None, [{"role": "user", "content": "crée Marie"}], tools=OPENAI_TOOLS)
    )

    tool_events = [e for e in events if e.type == "tool_call"]
    assert len(tool_events) == 1, [e.type for e in events]
    assert tool_events[0].tool_call.id == "call_abc", f"{nom} : id perdu -> {tool_events[0].tool_call.id!r}"
    assert tool_events[0].tool_call.name == "create_contact"


@pytest.mark.asyncio
@pytest.mark.parametrize(("fournisseur", "modele", "champ"), [
    ("kimi", "kimi-k3.1-pro", "reasoning_content"),
    ("minimax", "MiniMax-M3.1-Flash", "reasoning_content"),
    ("deepseek", "deepseek-flash", "reasoning_content"),
    ("qwen", "qwen4-max", "encrypted_content"),
])
async def test_le_rejeu_outils_reprend_les_champs_de_raisonnement(fournisseur, modele, champ):
    from app.services.providers.base import ToolTurn
    from app.services.providers.deepseek import DeepSeekProvider
    from app.services.providers.kimi import KimiProvider
    from app.services.providers.minimax import MiniMaxProvider
    from app.services.providers.qwen import QwenProvider

    def flux(opaque, id_appel):
        deltas = [{champ: opaque}] if champ == "encrypted_content" else [
            {champ: opaque[:3]}, {champ: opaque[3:]},
        ]
        deltas.append({
            "tool_calls": [{
                "index": 0, "id": id_appel, "type": "function",
                "function": {"name": "create_contact", "arguments": "{}"},
            }],
        })
        return _FakeStreamResponse([
            f"data: {json.dumps({'choices': [{'delta': delta}]})}"
            for delta in deltas
        ] + ['data: {"choices": [{"delta": {}, "finish_reason": "tool_calls"}]}', "data: [DONE]"])

    classes = {
        "kimi": KimiProvider, "minimax": MiniMaxProvider, "deepseek": DeepSeekProvider, "qwen": QwenProvider,
    }
    client = _FakeClient(responses=[
        flux(" premier ", "id1"), flux("second+", "id2"), _FakeStreamResponse(["data: [DONE]"]),
    ])
    provider = classes[fournisseur](LLMConfig(LLMProvider(fournisseur), modele), client)
    messages = [{"role": "user", "content": "Prépare la fiche."}]
    premier = [e for e in await _collect(provider.stream(None, messages, OPENAI_TOOLS)) if e.type == "tool_call"][0]
    resultats1 = [ToolResult(tool_call_id="id1", result="lu")]
    deuxieme = [e for e in await _collect(provider.continue_with_tool_results(
        None, messages, "", [premier.tool_call], resultats1, OPENAI_TOOLS,
        assistant_content_brut=premier.assistant_content_brut,
    )) if e.type == "tool_call"][0]
    await _collect(provider.continue_with_tool_results(
        None, messages, "", [deuxieme.tool_call], [ToolResult(tool_call_id="id2", result="ok")], OPENAI_TOOLS,
        prior_turns=[ToolTurn("", [premier.tool_call], resultats1, premier.assistant_content_brut)],
        assistant_content_brut=deuxieme.assistant_content_brut,
    ))
    corps = client.requests[-1]["json"]
    assert [m[champ] for m in corps["messages"] if m["role"] == "assistant"] == [" premier ", "second+"]
    if fournisseur == "qwen":
        assert corps["enable_thinking"] is True
        assert corps["preserve_thinking"] is True
        assert corps["thinking_display"] == "summarized"
