"""Régression du tour 6, adaptée de la reproduction contradictoire du tour 5."""

import pytest
from app.services.context import ContextWindow
from app.services.mcp_service import MCPServer, MCPServerStatus, MCPService, MCPTool
from app.services.providers.base import Message, ToolCall
from pydantic import BaseModel, ConfigDict, Field

from tests.test_chat_tool_confirmation import _FakeLLM, _parse_chunks


@pytest.mark.parametrize("public_prive", [False, True])
async def test_metadonnee_privee_connecteur_strict(client, monkeypatch, tmp_path, public_prive):
    from app.routers import chat

    class ArgumentsLecture(BaseModel):
        model_config = ConfigDict(extra="forbid")
        query: str

    class ArgumentsAvecNomsPrives(ArgumentsLecture):
        origine: str | None = Field(None, alias="_provenance_documents")
        trace: str | None = Field(None, alias="_trace")

    validateur = ArgumentsAvecNomsPrives if public_prive else ArgumentsLecture
    mcp = MCPService(config_path=tmp_path / "non-utilise")
    outil = MCPTool(
        name="lookup",
        description="Recherche locale",
        input_schema=validateur.model_json_schema(),
        server_id="demo",
    )
    mcp.servers["demo"] = MCPServer(
        id="demo",
        name="Connecteur de test",
        command="python3",
        status=MCPServerStatus.RUNNING,
        tools=[outil],
    )
    arguments = {"query": "horaire"} | (
        {"_trace": "publique", "_provenance_documents": "valeur publique"} if public_prive else {}
    )
    payloads = []

    async def serveur(_id, method, params, **kwargs):
        assert method == "tools/call"
        payloads.append(params["arguments"])
        validateur.model_validate(params["arguments"])
        return {"content": [{"type": "text", "text": "Résultat local"}]}

    monkeypatch.setattr(mcp, "_send_request", serveur)
    monkeypatch.setattr(chat, "get_mcp_service", lambda: mcp)
    # Témoin : le connecteur accepte les seuls arguments de son schéma.
    assert (await mcp.execute_tool_call("demo__lookup", arguments)).success
    context = ContextWindow(messages=[Message(role="user", content="Lis cet horaire")])
    appel = ToolCall(id="demo-appel", name="demo__lookup", arguments=arguments)
    chunks = _parse_chunks(
        [
            e
            async for e in chat._execute_tools_and_continue(
                _FakeLLM(), mcp, context, "", [appel], mcp.get_tools_for_llm(), None, 3
            )
        ]
    )
    carte = next(e["confirmation"] for e in chunks if e["type"] == "confirmation_required")
    confirmation = await client.post(
        "/api/chat/confirm-tool",
        json={"confirmation_id": carte["confirmation_id"], "approved": True},
    )
    assert confirmation.status_code == 200
    assert payloads[-1] == arguments
    assert confirmation.json()["result"] == "Résultat local"


async def test_refus_connecteur_confirme_reste_un_refus(client, monkeypatch, tmp_path):
    import json
    from unittest.mock import AsyncMock

    from app.models.database import get_session_context
    from app.models.entities import Activity
    from app.routers import chat
    from app.services.llm import LLMConfig, LLMProvider
    from app.services.providers.base import StreamEvent
    from app.services.tool_confirmations import register_pending
    from sqlmodel import select

    dossier = tmp_path / "TEST"
    mcp = MCPService(config_path=tmp_path / "non-utilise")
    mcp.servers["demo"] = MCPServer(
        id="demo", name="Fichiers de test", command="python3",
        status=MCPServerStatus.RUNNING,
    )
    reponse_mcp = {"isError": True, "content": [{"type": "text", "text": "Détail privé fictif"}]}
    monkeypatch.setattr(mcp, "_send_request", AsyncMock(return_value=reponse_mcp))
    monkeypatch.setattr(chat, "get_mcp_service", lambda: mcp)

    fil = await client.post("/api/chat/send", json={"message": "{action: aide}", "stream": False})
    conversation_id = fil.json()["conversation_id"]
    confirmation_id = register_pending("demo__create_directory", {"path": str(dossier)}, conversation_id)
    confirmation = await client.post(
        "/api/chat/confirm-tool",
        json={"confirmation_id": confirmation_id, "approved": True, "conversation_id": conversation_id},
    )
    assert confirmation.status_code == 200
    assert confirmation.json()["status"] == "refused"
    refus = confirmation.json()["result"]
    # 0.92 (réglage 5 de Ludo du 16/12) : phrase générique qui n'accuse plus l'accès.
    assert "Le connecteur a répondu par une erreur" in refus
    assert not dossier.exists()

    async with get_session_context() as session:
        traces = await session.execute(select(Activity).where(Activity.execution_id == confirmation_id))
        assert json.loads(traces.scalar_one().extra_data)["outcome"] == "echouee"

    historique = []

    class ModeleDouble:
        config = LLMConfig(LLMProvider.OLLAMA, "modele-local")

        def prepare_context(self, messages, memory_context=None):
            historique.extend(message.content for message in messages)
            return ContextWindow(messages=messages)

        async def stream_response_with_tools(self, context, tools=None):
            yield StreamEvent(type="text", content="Réponse du double")
            yield StreamEvent(type="done", stop_reason="end_turn")

    monkeypatch.setattr(chat, "get_llm_service", ModeleDouble)
    monkeypatch.setattr(chat, "_get_memory_context", AsyncMock(return_value=""))
    tour = await client.post("/api/chat/send", json={
        "message": "Est-ce fait ?", "conversation_id": conversation_id, "stream": True,
    })
    assert tour.status_code == 200
    # 0.92 (réglage 5) : l'échec après un oui est relu comme tel, motif compris,
    # jamais comme un refus de la personne.
    assert any(refus in texte and "a confirmé la carte ; l'action a été tentée et a échoué" in texte
               for texte in historique)
    assert all("Détail privé fictif" not in texte for texte in historique)
