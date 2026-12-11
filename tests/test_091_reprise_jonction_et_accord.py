"""0.91, lot reprise : deux défauts vus par les personas sur la candidate.

1. Le texte d'avant un outil et celui d'après se collaient (« PowerPoint.J'ai
   lancé », Camille ; « ```J'ai préparé » qui laissait le bloc ouvert, Karim).
2. « Souviens-toi que… » sans accord des fiches : la fiche était écrite, puis
   l'accord demandé en plein tour ; la conversation restait muette, le coût
   n'était pas compté (Bruno, Karim).

Transport HTTPX en mémoire, adaptateur OpenAI réel, aucun envoi réseau.
"""
import json

import httpx
import pytest
from app.models.database import get_sync_session
from app.models.entities import MemoryCard, Message
from app.services.consentements import enregistrer_accord
from app.services.jonction_texte import separateur_de_reprise
from app.services.memory_card_tools import CONDITIONS_RELECTURE_FICHE
from sqlmodel import select

from tests.test_t4_5_chemins_differes import texte_sse
from tests.test_t4_7_rfc import evenements, preparer

FICHE = {"kind": "preference", "subject": "devis", "title": "Devis courts",
         "content": "Je préfère des devis courts"}


@pytest.mark.parametrize("avant, apres, attendu", [
    ("je préparerai le PowerPoint.", "J'ai lancé", "\n\n"),
    ("les totaux.", "Voilà", "\n\n"),
    ('demandées.\n\n```questions\n{"questions": []}\n```', "J'ai préparé", "\n\n"),
    ("Texte.\n", "Suite", ""),
    ("Texte.", "\n\nSuite", ""),
    ("", "Suite", ""),
    ("Texte. ", "Suite", ""),
    ("```python\nx = 1", "y = 2", "\n"),
    ("| a | b |\n| 1 | 2 |", "| 3 | 4 |", "\n"),
    ("- un", "- deux", "\n"),
])
def test_separateur_de_reprise(avant, apres, attendu):
    assert separateur_de_reprise(avant, apres) == attendu


def _texte_puis_outil(texte, nom, arguments):
    morceaux = [
        {"choices": [{"index": 0, "delta": {"content": texte}, "finish_reason": None}]},
        {"choices": [{"index": 0, "delta": {"tool_calls": [{"index": 0, "id": "appel-" + nom, "type": "function",
                      "function": {"name": nom, "arguments": json.dumps(arguments)}}]}, "finish_reason": None}]},
        {"choices": [{"index": 0, "delta": {}, "finish_reason": "tool_calls"}]},
    ]
    return "".join("data: " + json.dumps(m) + "\n\n" for m in morceaux) + "data: [DONE]\n\n"


def _transport(reponses, envois):
    async def transport(req):
        envois.append(req.content.decode())
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, text=reponses[len(envois) - 1])
    return transport


def _texte(ev):
    return "".join(e.get("content") or "" for e in ev if e.get("type") == "text")


def _messages(conversation_id):
    with get_sync_session() as s:
        return list(s.exec(select(Message).where(Message.conversation_id == conversation_id)
                           .order_by(Message.created_at)))


def _fiches():
    with get_sync_session() as s:
        return list(s.exec(select(MemoryCard).where(MemoryCard.title == "Devis courts")))


async def test_texte_avant_et_apres_outil_ne_se_collent_plus(client, monkeypatch):
    enregistrer_accord("llm", "openai", True, "3", ["memory_cards_r2_v1"])
    envois: list[str] = []
    reponses = [_texte_puis_outil("Je le note.", "upsert_memory_card", FICHE), texte_sse("C'est noté.")]
    async with httpx.AsyncClient(transport=httpx.MockTransport(_transport(reponses, envois))) as http:
        preparer(monkeypatch, http)
        ev = evenements(await client.post("/api/chat/send", json={
            "message": "Souviens-toi que je préfère des devis courts.", "include_memory": True, "stream": True}))
    attendu = "Je le note.\n\nC'est noté.\n\n" + CONDITIONS_RELECTURE_FICHE
    assert _texte(ev) == attendu, ev
    conversation_id = next(e["conversation_id"] for e in ev if e.get("conversation_id"))
    assert [m.content for m in _messages(conversation_id) if m.role == "assistant"] == [attendu]


async def test_souviens_toi_sans_accord_rien_n_est_ecrit_puis_une_seule_fiche(client, monkeypatch):
    from app.routers import chat

    enregistrer_accord("llm", "openai", True, "3", [])
    usages: list[dict] = []

    # Espion posé sur la classe : sur l'instance, la restauration laisserait une
    # méthode liée qui masquerait les patchs de classe des autres tests.
    classe = type(chat.get_token_tracker())
    enregistrer = classe.record_usage

    def espion(self, **kwargs):
        usages.append(kwargs)
        return enregistrer(self, **kwargs)

    monkeypatch.setattr(classe, "record_usage", espion)
    envois: list[str] = []
    reponses = [_texte_puis_outil("", "upsert_memory_card", FICHE),
                _texte_puis_outil("", "upsert_memory_card", FICHE), texte_sse("C'est noté.")]
    phrase = "Souviens-toi que je préfère des devis courts."
    async with httpx.AsyncClient(transport=httpx.MockTransport(_transport(reponses, envois))) as http:
        preparer(monkeypatch, http)
        ev = evenements(await client.post("/api/chat/send", json={
            "message": phrase, "include_memory": True, "stream": True}))
        accord = [e for e in ev if e.get("type") == "memory_consent_required"]
        # L'accord est demandé AVANT l'écriture : aucune fiche, un seul appel.
        assert accord and accord[0]["message_id"], ev
        assert _fiches() == []
        assert len(envois) == 1
        # L'appel déjà fait est compté.
        assert usages and usages[0]["conversation_id"] == accord[0]["conversation_id"]

        enregistrer_accord("llm", "openai", True, "3", ["memory_cards_r2_v1"])
        ev = evenements(await client.post("/api/chat/send", json={
            "message": phrase, "include_memory": True, "stream": True,
            "conversation_id": accord[0]["conversation_id"], "resume_message_id": accord[0]["message_id"]}))
    assert not [e for e in ev if e.get("type") in ("memory_consent_required", "error")], ev
    assert _texte(ev) == "C'est noté.\n\n" + CONDITIONS_RELECTURE_FICHE
    assert any(e.get("type") == "done" for e in ev)
    assert len(_fiches()) == 1
    messages = _messages(accord[0]["conversation_id"])
    assert [m.role for m in messages] == ["user", "assistant"]


def test_bloc_questions_vide_retire_a_l_export():
    """0.91 (Karim, Kimi K3.1 Pro) : un bloc ```questions vide ne sort jamais en JSON."""
    from app.services.questions_cliquables import questions_en_texte

    contenu = 'Voici les infos demandées.\n\n```questions\n{"questions": []}\n```\n\nJ\'ai préparé le classeur.'
    assert questions_en_texte(contenu) == "Voici les infos demandées.\n\nJ'ai préparé le classeur."


async def test_reprise_apres_recherche_ne_colle_pas_le_texte_d_apres_un_outil(client, monkeypatch):
    """Camille (« PowerPoint.J'ai lancé ») : même jonction dans la reprise après une recherche confirmée."""
    from unittest.mock import AsyncMock

    from app.routers import chat
    from app.services.llm import StreamEvent, ToolCall
    from app.services.tool_confirmations import register_pending

    from tests.test_091_reprise_apres_recherche import (
        FIL,
        MESSAGES_DIFFERES,
        ModeleScenarise,
        _brancher,
        _fil,
    )

    await _fil(client)
    lecture = ToolCall(id="lec000001", name="read_contact", arguments={"name": "Ferme Boa Vista"})
    modele = ModeleScenarise([
        [StreamEvent(type="text", content="Je relis la fiche du contact."),
         StreamEvent(type="tool_call", tool_call=lecture), StreamEvent(type="done", stop_reason="tool_calls")],
        [StreamEvent(type="text", content="J'ai lancé la préparation."), StreamEvent(type="done", stop_reason="end_turn")],
    ])
    _brancher(monkeypatch, modele)
    monkeypatch.setattr(chat, "_perimetre_de_conversation", AsyncMock(return_value=("global", None)))
    monkeypatch.setattr(chat, "execute_memory_tool", AsyncMock(return_value='{"found": false}'))
    cid = register_pending("web_search", {
        "query": "cheptel Brésil", "_provenance_documents": "sans_document",
        "_web_messages": MESSAGES_DIFFERES, "_outils_du_tour": ["read_contact", "generate_document"],
    }, FIL)
    reponse = await client.post("/api/chat/confirm-tool", json={
        "confirmation_id": cid, "approved": True, "conversation_id": FIL,
    })
    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["result"] == "Je relis la fiche du contact.\n\nJ'ai lancé la préparation."
