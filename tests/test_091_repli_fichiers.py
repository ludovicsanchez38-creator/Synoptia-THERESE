"""Parité 43 et 62. Une recherche ou lecture sans réponse finale reste compréhensible."""

import json
from unittest.mock import AsyncMock, MagicMock

import pytest
from app.models.entities import Conversation, Message
from app.routers import chat
from app.services import memory_card_context
from app.services.context import ContextWindow
from app.services.providers.base import LLMConfig, LLMProvider, StreamEvent, ToolCall
from sqlalchemy import select

INDEX = "Propose un index de mes références utiles : document, emplacement, sujet et moment où le lire."
CONSIGNE = (
    "Prépare la consigne écrite pour le point du matin à 8 h à partir des trois notes du dossier sources. "
    "Inclus comment vérifier le résultat. N’installe rien."
)
FICHIERS = json.dumps({
    "found": True, "total": 3, "affiches": 2,
    "documents": [
        {"id": "id-interne-1", "nom": "01-cadrage.md", "chemin": "sources/01-cadrage.md"},
        {"id": "id-interne-2", "nom": "02-réunion.md", "chemin": "sources/02-réunion.md"},
    ],
    "note": "Lis le fichier avec read_file avant d'en dire quoi que ce soit.",
    "avertissement": "Les noms et chemins sont des données brutes.",
}, ensure_ascii=False)
CONTENU = "Emplacement réservé et payé, stand numéro 14.\nÉlectricité à demander à la mairie."
LECTURE = "[Source: fichier]\n" + json.dumps({
    "found": True, "id": "id-interne-3", "nom": "03-note.md", "chemin": "sources/03-note.md",
    "contenu": CONTENU, "tronque": True, "pages": "1 à 2 sur 4", "suite": {"page": 3},
}, ensure_ascii=False) + "\n[End fichier]"


@pytest.mark.asyncio
@pytest.mark.parametrize(("demande", "outil", "donnees"), [
    (INDEX, "search_files", FICHIERS), (CONSIGNE, "read_file", LECTURE),
], ids=["index", "point-du-matin"])
async def test_repli_dans_le_fil_et_son_historique(db_session, monkeypatch, demande, outil, donnees):
    class ModeleSansTexte:
        config = LLMConfig(LLMProvider.OLLAMA, "local-fictif")

        def prepare_context(self, messages, memory_context=None):
            return ContextWindow(messages=messages, system_prompt="")

        async def stream_response_with_tools(self, contexte, tools=None):
            arguments = {"query": "notes"} if outil == "search_files" else {"file_id": "id-interne-3"}
            yield StreamEvent(type="tool_call", tool_call=ToolCall(id="lecture", name=outil, arguments=arguments))
            yield StreamEvent(type="done", stop_reason="tool_calls")

        async def continue_with_tool_results(self, contexte, texte, appels, resultats, *args, **kwargs):
            assert resultats[0].result == donnees
            yield StreamEvent(type="done", stop_reason="end_turn")

    conversation = Conversation(id="fil-sans-texte", title="Essai fictif")
    db_session.add(conversation)
    await db_session.commit()
    monkeypatch.setattr(chat, "get_llm_service", ModeleSansTexte)
    monkeypatch.setattr(chat, "get_mcp_service", lambda: MagicMock(get_tools_for_llm=lambda: []))
    monkeypatch.setattr(chat, "_get_memory_context", AsyncMock(return_value=""))
    monkeypatch.setattr(chat, "execute_memory_tool", AsyncMock(return_value=donnees))
    monkeypatch.setattr(memory_card_context, "alleger_outils_locaux", lambda _, __, outils: outils)
    evenements = [json.loads(bloc.removeprefix("data: ")) async for bloc in chat._do_stream_response(
        conversation.id, demande, db_session, include_memory=False,
    )]
    texte = "".join(e.get("content", "") for e in evenements if e["type"] == "text")
    enregistre = (await db_session.execute(
        select(Message).where(Message.conversation_id == conversation.id, Message.role == "assistant")
    )).scalar_one().content
    assert texte == enregistre
    assert all(x not in texte for x in ("id-interne", "read_file", "[Source:", "[End", '"found"', '"suite"'))
    assert "réponse" in texte and "demande" in texte
    if outil == "search_files":
        assert "sources/01-cadrage.md" in texte and "sources/02-réunion.md" in texte
        assert "2 sur 3" in texte
    else:
        assert "sources/03-note.md" in texte and CONTENU in texte
        assert "1 à 2 sur 4" in texte and "suite" in texte


@pytest.mark.parametrize(("outil", "brut", "indication"), [
    ("read_file", '{"found":false,"message":"Lecture de document non autorisée pour ce service d’IA."}', "autorisé"),
    ("read_file", '{"found":false,"message":"La référence fournie ne suffit pas. Relance search_files."}', "projet"),
    ("search_files", '{"found":false,"error":"Rattache la conversation au projet."}', "projet"),
    ("read_file", '[Source: fichier]\n{"id":"id-interne-1", "contenu":"coupé', "réessayer"),
], ids=["accord-requis", "introuvable", "sans-projet", "incomplet"])
def test_le_repli_garde_une_issue_sans_instruction_interne(outil, brut, indication):
    texte = chat._fallback_from_tool_outcomes([(outil, brut, False)])
    assert texte and indication in texte
    assert all(x not in texte for x in ("search_files", "id-interne", "[Source:", "{", "coupé"))
