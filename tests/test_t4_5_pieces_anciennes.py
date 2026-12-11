"""Reproductions API du cinquième tour : transport en mémoire exclusivement."""

import json
from unittest.mock import AsyncMock

import httpx
import pytest
from app.models.database import get_sync_session
from app.models.entities import Message, Preference
from app.services.consentements import enregistrer_accord
from app.services.llm import LLMConfig, LLMProvider, LLMService
from app.services.provenance_documents import AVIS_HISTORIQUE
from app.services.providers.openai import OpenAIProvider
from sqlmodel import select


def _avis_historique_lu(texte: str) -> bool:
    """0.91 (lot phrases) : l'avis lu ne parle plus d'« historique » ni
    d'« accord » ; on attend la phrase entière, brute ou échappée en JSON."""
    return AVIS_HISTORIQUE in texte or json.dumps(AVIS_HISTORIQUE)[1:-1] in texte


EXTRAIT = "TEMOIN_DOCUMENTAIRE_RELECTURE_QUATRE"


def texte_sse(texte):
    return (
        "data: "
        + json.dumps(
            {"choices": [{"index": 0, "delta": {"content": texte}, "finish_reason": None}]}
        )
        + "\n\n"
        + "data: "
        + json.dumps({"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]})
        + "\n\n"
        + "data: [DONE]\n\n"
    )


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("demande", ["ordinaire", "nouvelle_piece", "commande", "accord_maintenu"])
async def test_piece_ancienne_ecartee_question_ordinaire(
    client, monkeypatch, tmp_path, stream, demande
):
    from app.routers import chat

    for purpose in ("llm", "documents"):
        enregistrer_accord(purpose, "openai", True, "3", [])
    with get_sync_session() as s:
        s.merge(Preference(key="auto_extract_entities", value="false"))
        s.commit()
    doc = tmp_path / "temoin.txt"
    doc.write_text(EXTRAIT)
    monkeypatch.setattr(chat, "_get_file_context", AsyncMock(return_value=(EXTRAIT, None)))
    envois = []

    async def transport(req):
        envois.append(req.content.decode())
        return httpx.Response(
            200, headers={"content-type": "text/event-stream"}, text=texte_sse("Réponse au message")
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(transport)) as http:
        svc = LLMService(LLMConfig(LLMProvider.OPENAI, "gpt-4o", api_key="factice"))
        svc._provider = OpenAIProvider(svc.config, http)
        monkeypatch.setattr(chat, "get_llm_service", lambda: svc)
        premier = await client.post(
            "/api/chat/send",
            json={
                "message": "Lis ce fichier",
                "file_paths": [str(doc)],
                "stream": stream,
                "include_memory": False,
                "disable_tools": True,
            },
        )
        assert premier.status_code == 200 and len(envois) == 1
        with get_sync_session() as s:
            conv = (
                s.exec(select(Message).where(Message.role == "assistant")).all()[-1].conversation_id
            )
        if demande != "accord_maintenu":
            enregistrer_accord("documents", "openai", False, "3", [])
        err = None
        status = None
        body = None
        try:
            second = await client.post(
                "/api/chat/send",
                json={
                    "message": "/fichier " + str(doc) if demande == "commande" else "Bonjour",
                    "file_paths": [str(doc)] if demande == "nouvelle_piece" else [],
                    "conversation_id": conv,
                    "stream": stream,
                    "include_memory": False,
                    "disable_tools": True,
                },
            )
            status = second.status_code
            body = second.text
        except Exception as exc:
            err = str(exc)
        if demande in ("nouvelle_piece", "commande"):
            assert len(envois) == 1
            assert "documents" in (err or body) and "accord" in (err or body)
            return
        assert status == 200, err or body
        assert len(envois) == 2, body
        assert (EXTRAIT in envois[-1]) == (demande == "accord_maintenu")
        if stream:
            body = " ".join(
                json.loads(line[6:]).get("content") or ""
                for line in body.splitlines()
                if line.startswith("data: ")
            )
        assert "Réponse au message" in body
        if demande != "accord_maintenu":
            assert _avis_historique_lu(body)


@pytest.mark.parametrize("stream", [False, True], ids=["reponse-complete", "flux-chat"])
async def test_une_piece_deplacee_est_signalee_et_redevient_lisible(
    client, monkeypatch, tmp_path, stream,
):
    from app.routers import chat
    from app.services import indexation

    for finalite in ("llm", "documents"):
        enregistrer_accord(finalite, "openai", True, "3", [])
    with get_sync_session() as session:
        session.merge(Preference(key="auto_extract_entities", value="false"))
        session.commit()
    monkeypatch.setattr(indexation, "index_payload", AsyncMock())
    document = tmp_path / "Inventaire du stand.txt"
    document.write_text(EXTRAIT, encoding="utf-8")
    envois = []

    async def transport(requete):
        envois.append(requete.content.decode())
        return httpx.Response(
            200, headers={"content-type": "text/event-stream"}, text=texte_sse("Réponse au message"),
        )

    async def envoyer(message, **champs):
        reponse = await client.post("/api/chat/send", json={
            "message": message, "stream": stream, "include_memory": False,
            "disable_tools": True, **champs,
        })
        assert reponse.status_code == 200, reponse.text
        if not stream:
            donnees = reponse.json()
            return donnees["conversation_id"], donnees.get("avis") or []
        evenements = [
            json.loads(ligne[6:]) for ligne in reponse.text.splitlines()
            if ligne.startswith("data: ") and ligne != "data: [DONE]"
        ]
        assert not any(e["type"] == "error" for e in evenements), evenements
        return (
            next(e["conversation_id"] for e in evenements if e["type"] == "done"),
            [e["content"] for e in evenements if e["type"] == "notice"],
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(transport)) as http:
        service = LLMService(LLMConfig(LLMProvider.OPENAI, "gpt-4o", api_key="factice"))
        service._provider = OpenAIProvider(service.config, http)
        monkeypatch.setattr(chat, "get_llm_service", lambda: service)

        conversation, avis = await envoyer("Lis cet inventaire.", file_paths=[str(document)])
        assert EXTRAIT in envois[-1]
        assert not avis

        deplace = document.rename(tmp_path / "Inventaire déplacé.txt")
        _, avis = await envoyer("Relis cet inventaire.", conversation_id=conversation)
        assert EXTRAIT not in envois[-1]
        assert len(avis) == 1, avis
        assert document.name in avis[0] and "ajoute-le de nouveau" in avis[0]
        assert document.name in envois[-1] and "Pièces jointes non transmises" in envois[-1]
        assert str(tmp_path) not in avis[0] and str(tmp_path) not in envois[-1]
        with get_sync_session() as session:
            dernier = session.exec(select(Message).where(
                Message.conversation_id == conversation, Message.role == "assistant",
            ).order_by(Message.created_at.desc())).first()
            assert json.loads(dernier.extra_data)["avis"] == avis

        deplace.rename(document)
        _, avis = await envoyer("Relis encore cet inventaire.", conversation_id=conversation)
        assert EXTRAIT in envois[-1]
        assert not avis
