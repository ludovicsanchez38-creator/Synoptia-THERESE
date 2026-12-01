"""Témoin BUG-160 avec un document de 2 Mio et un fournisseur simulé."""

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest
from app.models.database import get_sync_session
from app.models.entities import Preference
from app.routers import chat
from app.services import indexation
from app.services.consentements import enregistrer_accord
from app.services.llm import LLMConfig, LLMProvider, LLMService
from app.services.providers.openai import OpenAIProvider

from tests.test_t4_5_pieces_anciennes import texte_sse

DEBUT = "Balise unique du début du document 160."
FIN = "Balise unique de la fin du document 160."


@pytest.mark.parametrize("stream", [False, True], ids=["reponse-complete", "flux-chat"])
async def test_indexation_et_piece_jointe_de_deux_mio(client, monkeypatch, tmp_path, stream):
    fichier = tmp_path / "rapport.txt"
    debut = (DEBUT + "\n\n").encode()
    fin = ("\n\n" + FIN + "\n").encode()
    paragraphe = b"Description fictive du dossier. " * 20 + b"\n\n"
    longueur = 2 * 1024 * 1024 - len(debut) - len(fin)
    repetitions, reste = divmod(longueur, len(paragraphe))
    contenu = debut + paragraphe * repetitions + paragraphe[:reste] + fin
    fichier.write_bytes(contenu)
    assert fichier.stat().st_size == 2 * 1024 * 1024
    nb_caracteres = len(contenu.decode("utf-8"))
    marque_troncature = f"contenu tronque, {nb_caracteres} caracteres au total"

    qdrant = SimpleNamespace(async_add_memories=AsyncMock())
    monkeypatch.setattr(indexation, "get_qdrant_service", lambda: qdrant)
    for finalite in ("llm", "documents"):
        enregistrer_accord(finalite, "openai", True, "3", [])
    with get_sync_session() as session:
        session.merge(Preference(key="auto_extract_entities", value="false"))
        session.commit()

    corps_fournisseur = []

    async def transport(requete):
        corps_fournisseur.append(json.dumps(json.loads(requete.content), ensure_ascii=False))
        return httpx.Response(
            200, headers={"content-type": "text/event-stream"}, text=texte_sse("Réponse simulée")
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(transport)) as http:
        config = LLMConfig(LLMProvider.OPENAI, "gpt-4o", api_key="factice")
        service = LLMService(config)
        service._provider = OpenAIProvider(service.config, http)
        monkeypatch.setattr(chat, "get_llm_service", lambda: service)

        indexe = await client.post("/api/files/index", json={"path": str(fichier)})
        assert indexe.status_code == 200, indexe.text
        qdrant.async_add_memories.assert_awaited_once()
        (fragments,) = qdrant.async_add_memories.await_args.args
        assert len(fragments) == indexe.json()["chunk_count"] > 1
        assert DEBUT in fragments[0]["text"]
        assert FIN in fragments[-1]["text"]
        assert corps_fournisseur == []

        async def envoyer(message, **champs):
            reponse = await client.post(
                "/api/chat/send",
                json={
                    "message": message,
                    "stream": stream,
                    "include_memory": False,
                    "disable_tools": True,
                    **champs,
                },
            )
            assert reponse.status_code == 200, reponse.text
            if stream:
                evenements = [
                    json.loads(ligne[6:]) for ligne in reponse.text.splitlines()
                    if ligne.startswith("data: ") and ligne != "data: [DONE]"
                ]
                assert not any(e["type"] == "error" for e in evenements), evenements
                texte = "".join(e["content"] for e in evenements if e["type"] == "text")
                assert "Réponse simulée" in texte, evenements
                return next(e["conversation_id"] for e in evenements if e["type"] == "done")
            donnees = reponse.json()
            assert donnees["content"] == "Réponse simulée", donnees
            return donnees["conversation_id"]

        conversation = await envoyer("Bonjour")
        assert len(corps_fournisseur) == 1
        assert DEBUT not in corps_fournisseur[-1]
        assert FIN not in corps_fournisseur[-1]

        await envoyer("Lis ce document.", conversation_id=conversation, file_paths=[str(fichier)])
        assert len(corps_fournisseur) == 2
        assert DEBUT in corps_fournisseur[-1]
        assert FIN not in corps_fournisseur[-1]
        assert marque_troncature in corps_fournisseur[-1]

        await envoyer("Reprends la première ligne.", conversation_id=conversation)
        assert len(corps_fournisseur) == 3
        assert DEBUT in corps_fournisseur[-1]
        assert FIN not in corps_fournisseur[-1]
        assert marque_troncature in corps_fournisseur[-1]
        qdrant.async_add_memories.assert_awaited_once()
