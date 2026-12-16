"""Multi-tours d'outils dans chat.py (bug lcjp 11/06/2026).

La récursion de _execute_tools_and_continue doit transmettre l'historique
cumulé des tours (prior_turns) à chaque continuation, sinon le modèle ne
voit jamais les résultats précédents et re-demande le même outil.
"""
import json
from unittest.mock import AsyncMock, patch

import pytest
from app.services.llm import ToolCall
from app.services.providers.base import StreamEvent


def _offerts(appels):
    """B-1489 : la boucle n'exécute que les outils offerts au tour ; le flux
    réel lui passe la liste offerte, ces tests offrent donc ce qu'ils appellent."""
    return [{"type": "function", "function": {"name": a.name}} for a in appels]


@pytest.mark.asyncio
async def test_recursion_accumule_les_tours_dans_prior_turns(client):
    from app.routers.chat import _execute_tools_and_continue

    captured_prior_turns: list = []

    class FakeLLMService:
        call_count = 0

        async def continue_with_tool_results(
            self, context, assistant_content, tool_calls, tool_results,
            tools, prior_turns=None, assistant_content_brut=None,
        ):
            captured_prior_turns.append(list(prior_turns or []))
            FakeLLMService.call_count += 1
            if FakeLLMService.call_count == 1:
                # 1er tour de continuation : le modèle redemande un outil
                yield StreamEvent(
                    type="tool_call",
                    tool_call=ToolCall(id="call_2", name="search_emails", arguments={"query": "b"}),
                )
                yield StreamEvent(type="done", stop_reason="tool_calls")
            else:
                yield StreamEvent(type="text", content="Réponse finale.")
                yield StreamEvent(type="done", stop_reason="end_turn")

    with patch("app.routers.chat.execute_workspace_tool", AsyncMock(return_value="résultat")):
        chunks = []
        async for chunk in _execute_tools_and_continue(
            FakeLLMService(),
            None,  # mcp_service inutile pour une lecture workspace
            context=None,
            assistant_content="",
            tool_calls=[ToolCall(id="call_1", name="search_emails", arguments={"query": "a"})],
            tools=_offerts([ToolCall(id="call_1", name="search_emails", arguments={"query": "a"})]),
            conversation_id="conv-1",
            remaining_iterations=3,
            session=AsyncMock(),
        ):
            chunks.append(chunk)

    assert FakeLLMService.call_count == 2
    # 1re continuation : aucun tour précédent
    assert captured_prior_turns[0] == []
    # 2e continuation : le tour 1 (call_1 + son résultat) est dans l'historique
    assert len(captured_prior_turns[1]) == 1
    turn = captured_prior_turns[1][0]
    assert turn.tool_calls[0].id == "call_1"
    assert turn.tool_results[0].tool_call_id == "call_1"
    assert any("finale." in c for c in chunks)  # marqueur fin de tours


# ============================================================
# BUG-124 : filet réponse vide (modèle enchaîne des outils sans texte)
# ============================================================


def test_fallback_remonte_le_dernier_resultat_exploitable():
    from app.routers.chat import _fallback_from_tool_outcomes

    outcomes = [
        ("read_emails", "1 email trouve de jd@tictec.fr", False),
    ]
    msg = _fallback_from_tool_outcomes(outcomes)
    assert msg is not None
    assert "jd@tictec.fr" in msg


def test_fallback_ignore_erreurs_et_attentes_de_confirmation():
    from app.routers.chat import _fallback_from_tool_outcomes

    outcomes = [
        ("send_email", "en attente de confirmation utilisateur", False),
        ("read_emails", "Error: boom", True),
    ]
    msg = _fallback_from_tool_outcomes(outcomes)
    # Rien d'exploitable, mais un message honnete plutot qu'une bulle vide.
    assert msg is not None
    # 0.92 (D-06) : une carte est affichée, la phrase la désigne au lieu de
    # « Reformule », et dit qu'une autre étape n'a pas abouti.
    assert "reformule" not in msg.lower()
    assert msg.startswith("Une action attend ta confirmation.")
    assert "Une autre étape n'a pas abouti" in msg


def test_fallback_none_si_aucun_outil():
    from app.routers.chat import _fallback_from_tool_outcomes

    assert _fallback_from_tool_outcomes([]) is None


@pytest.mark.asyncio
async def test_tool_outcomes_accumule_les_resultats_reels(client):
    """BUG-124 : l'accumulateur tool_outcomes doit contenir le resultat reel des
    outils executes, pour servir de filet quand le modele ne produit pas de texte."""
    from app.routers.chat import _execute_tools_and_continue, _fallback_from_tool_outcomes

    class FakeLLMService:
        async def continue_with_tool_results(
            self, context, assistant_content, tool_calls, tool_results, tools, prior_turns=None,
            assistant_content_brut=None,
        ):
            # Le modele ne produit AUCUN texte (cas Nemotron gratuit).
            yield StreamEvent(type="done", stop_reason="end_turn")

    outcomes: list = []
    with patch("app.routers.chat.execute_workspace_tool", AsyncMock(return_value="emails de jd@tictec.fr")):
        async for _ in _execute_tools_and_continue(
            FakeLLMService(),
            None,
            context=None,
            assistant_content="",
            tool_calls=[ToolCall(id="c1", name="search_emails", arguments={"query": "q"})],
            tools=_offerts([ToolCall(id="c1", name="search_emails", arguments={"query": "q"})]),
            conversation_id="conv-1",
            remaining_iterations=3,
            tool_outcomes=outcomes,
            session=AsyncMock(),
        ):
            pass

    assert any((not is_err) and "jd@tictec.fr" in res for _, res, is_err in outcomes)
    assert "jd@tictec.fr" in (_fallback_from_tool_outcomes(outcomes) or "")  # json.dumps échappe le é en \u00e9


@pytest.mark.asyncio
async def test_le_chat_annonce_la_limite_quand_la_note_word_n_a_pas_ete_creee(client, monkeypatch):
    from app.routers import chat
    from app.services.context import ContextWindow
    from app.services.providers.base import LLMConfig, LLMProvider

    class Modele:
        config = LLMConfig(provider=LLMProvider.MISTRAL, model="mistral-large-4-0")

        def __init__(self):
            self.suites = 0

        def prepare_context(self, messages, system_prompt=None, memory_context=None):
            return ContextWindow(messages=messages, system_prompt=system_prompt or "")

        def outil(self):
            return StreamEvent(type="tool_call", tool_call=ToolCall(
                id=f"contact{self.suites:03d}", name="read_contact", arguments={"name": "Camille Durand"},
            ))

        async def stream_response_with_tools(self, context, tools=None):
            assert "read_contact" in {outil["function"]["name"] for outil in tools or []}
            yield StreamEvent(type="text", content="Je prépare la note Word.")
            yield self.outil()
            yield StreamEvent(type="done", stop_reason="tool_calls")

        async def continue_with_tool_results(self, *args, **kwargs):
            self.suites += 1
            yield self.outil()
            yield StreamEvent(type="done", stop_reason="tool_calls")

    modele = Modele()
    lecture = AsyncMock(return_value='{"found": false}')
    monkeypatch.setattr(chat, "get_llm_service", lambda: modele)
    monkeypatch.setattr(chat, "filtrer_historique", lambda messages, config: (messages, None))
    monkeypatch.setattr(chat, "execute_memory_tool", lecture)

    reponse = await client.post("/api/chat/send", json={
        "message": "Prépare une note au format Word à partir de la fiche de Camille Durand.",
        "stream": True,
    })

    assert reponse.status_code == 200, reponse.text
    # 0.92 (décision de Ludo du 16/12) : la limite passe de 5 à 25 appels par message.
    assert lecture.await_count == modele.suites == 25
    evenements = [json.loads(ligne[6:]) for ligne in reponse.text.splitlines() if ligne.startswith("data: ")]
    assert not any(evenement["type"] == "confirmation_required" for evenement in evenements)
    assert any("limite d’étapes" in evenement["content"] for evenement in evenements if evenement["type"] == "text")
    fil = next(evenement["conversation_id"] for evenement in evenements if evenement.get("conversation_id"))
    messages = await client.get(f"/api/chat/conversations/{fil}/messages")
    assert messages.status_code == 200, messages.text
    assert "limite d’étapes" in messages.json()[-1]["content"]
