"""Le chat doit répondre même si le premier chargement de Nomic se fige."""

import asyncio
import json
from threading import Event
from unittest.mock import patch

import httpx
import pytest
from app.models.database import get_session_context
from app.routers import chat
from app.services import embeddings
from app.services.providers.base import StreamEvent

from tests.test_embeddings_chargement_concurrent import modele_a_froid  # noqa: F401
from tests.test_t4_7_rfc import preparer


@pytest.mark.asyncio
@pytest.mark.parametrize("au_demarrage", [True, False])
async def test_repondre_sans_attendre_indefiniment_nomic(client, monkeypatch, request, au_demarrage):
    debut = Event()
    liberer = Event()
    constructions = []
    recherches = []
    contextes = []

    class Modele:
        def __init__(self, *args, **kwargs):
            constructions.append(self)
            debut.set()
            assert liberer.wait(10)

        def get_sentence_embedding_dimension(self):
            return 768

    async def chercher(**kwargs):
        recherches.append(kwargs["query"])
        await asyncio.to_thread(embeddings.get_embeddings_service().get_dimension)
        return []

    async def flux(contexte, outils):
        contextes.append(contexte)
        yield StreamEvent(type="text", content="OK")
        yield StreamEvent(type="done", stop_reason="stop")

    request.getfixturevalue("modele_a_froid").SentenceTransformer = Modele
    monkeypatch.setattr(chat, "_DELAI_RECHERCHE_MEMOIRE_S", 0.05, raising=False)

    async def envoyer(numero):
        conversation = (await client.post("/api/chat/conversations", json={"title": "Attente"})).json()["id"]
        async with get_session_context() as session:
            return [
                json.loads(morceau.removeprefix("data: "))
                async for morceau in chat._stream_response(conversation, f"Question fictive {numero}", session, [])
            ]

    async with httpx.AsyncClient() as http:
        service = preparer(monkeypatch, http, recherche=chercher)
        monkeypatch.setattr(service, "stream_response_with_tools", flux)
        precharge = asyncio.create_task(embeddings.preload_embedding_model()) if au_demarrage else None
        premier = None
        try:
            if precharge:
                assert await asyncio.to_thread(debut.wait, 3)
            with patch.object(chat.logger, "warning") as alertes:
                premier = asyncio.create_task(envoyer(1))
                assert await asyncio.to_thread(debut.wait, 3)
                finis, _ = await asyncio.wait({premier}, timeout=1.5)
                assert premier in finis, "le premier envoi est encore bloqué par le chargement"
                premier_flux = await premier
                second_flux = await asyncio.wait_for(envoyer(2), timeout=1.5)
            for recu in (premier_flux, second_flux):
                assert [e["content"] for e in recu if e["type"] == "text"] == ["OK"]
                assert recu[-1]["type"] == "done"
            assert len(contextes) == 2
            assert "mémoire" in str(alertes.call_args_list) and "Question fictive" not in str(alertes.call_args_list)
            assert recherches == ([] if au_demarrage else ["Question fictive 1"])
        finally:
            liberer.set()
            if precharge:
                await precharge
            if premier:
                await premier
        assert (await envoyer(3))[-1]["type"] == "done"
        assert recherches[-1] == "Question fictive 3"
        assert len(constructions) == 1
