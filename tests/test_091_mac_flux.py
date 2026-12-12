"""Attente et fin sans texte vues dans le chat sur une instance jetable."""

import asyncio
import json
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from app.models.database import get_session_context
from app.routers import chat
from app.services.llm import LLMConfig, LLMProvider
from app.services.providers.base import StreamEvent

from tests.test_t4_7_rfc import preparer

DEMANDE = "Test technique : réponds juste OK."


def _modele(monkeypatch, http, flux):
    service = preparer(monkeypatch, http)
    service.config = LLMConfig(LLMProvider.OLLAMA, "gemma4-tia", base_url="http://127.0.0.1:9")
    monkeypatch.setattr(service, "actualiser_fenetre_locale", AsyncMock())
    monkeypatch.setattr(service, "stream_response_with_tools", flux)
    return service


async def _envoyer(client):
    rep = await client.post("/api/chat/conversations", json={"title": "Attente"})
    assert rep.is_success, rep.text
    conversation = rep.json()["id"]
    async with get_session_context() as session:
        return [
            json.loads(morceau.removeprefix("data: "))
            async for morceau in chat._stream_response(conversation, DEMANDE, session, [], include_memory=False)
        ]


@pytest.mark.asyncio
@pytest.mark.parametrize("fin", ["stop", "interrompu", "espaces"])
async def test_un_flux_sans_texte_visible_est_explique_et_journalise(client, monkeypatch, fin):
    async def flux(*args, **kwargs):
        if fin == "espaces":
            yield StreamEvent(type="text", content="  \n")
        if fin != "interrompu":
            yield StreamEvent(type="done", stop_reason="stop", input_tokens=12100, output_tokens=0)

    async with httpx.AsyncClient() as http:
        _modele(monkeypatch, http, flux)
        with patch.object(chat.logger, "error") as erreurs:
            recus = await _envoyer(client)
    affiche = "".join(e["content"] for e in recus if e["type"] == "text").strip()
    assert "renvoyer" in affiche and "réponse" in affiche
    fin_flux = next(e for e in recus if e["type"] == "done")
    historique = await client.get(f"/api/chat/conversations/{fin_flux['conversation_id']}/messages")
    assert [m["content"] for m in historique.json() if m["role"] == "assistant"] == [affiche]
    journal = str(erreurs.call_args_list)
    assert "ollama" in journal and "gemma4-tia" in journal and "premier jeton" in journal
    assert DEMANDE not in journal


@pytest.mark.asyncio
async def test_prevenir_sans_couper_le_modele_qui_finit_par_repondre(client, monkeypatch):
    async def flux(*args, **kwargs):
        await asyncio.sleep(0.65)
        yield StreamEvent(type="text", content="OK")
        yield StreamEvent(type="done", stop_reason="stop")

    monkeypatch.setattr(chat, "_ALERTE_PREMIER_JETON_S", 0.50, raising=False)
    async with httpx.AsyncClient() as http:
        _modele(monkeypatch, http, flux)
        with patch.object(chat.logger, "error") as erreurs:
            recus = await _envoyer(client)
    assert [e["type"] for e in recus if e["type"] in {"notice", "text", "done"}] == ["notice", "text", "done"]
    assert "arrêter" in next(e["content"] for e in recus if e["type"] == "notice").lower()
    assert "modèle local" in next(e["content"] for e in recus if e["type"] == "notice")
    assert "".join(e["content"] for e in recus if e["type"] == "text") == "OK"
    journal = str(erreurs.call_args_list)
    assert "ollama" in journal and "gemma4-tia" in journal and "premier jeton" in journal
    assert DEMANDE not in journal


@pytest.mark.asyncio
@pytest.mark.parametrize("arret_demande", [True, False])
async def test_depart_avant_le_premier_jeton(client, monkeypatch, arret_demande):
    debut = asyncio.Event()
    termine = asyncio.Event()

    async def flux(*args, **kwargs):
        try:
            debut.set()
            await asyncio.Event().wait()
            yield StreamEvent(type="text", content="inaccessible")
        finally:
            termine.set()

    async with httpx.AsyncClient() as http, get_session_context() as session:
        _modele(monkeypatch, http, flux)
        conversation = (await client.post("/api/chat/conversations", json={"title": "Sortie"})).json()["id"]

        async def consommer():
            return [ligne async for ligne in chat._stream_response(conversation, DEMANDE, session, [], include_memory=False)]

        with patch.object(chat.logger, "error") as erreurs:
            async with asyncio.timeout(5):
                tache = asyncio.create_task(consommer())
                await debut.wait()
                if arret_demande:
                    chat._active_generations[conversation].demander_arret()
                    assert '"cancelled"' in (await tache)[-1]
                else:
                    tache.cancel()
                    with pytest.raises(asyncio.CancelledError):
                        await tache
    assert termine.is_set()
    assert conversation not in chat._active_generations
    journal = str(erreurs.call_args_list)
    if arret_demande:
        assert not erreurs.called
    else:
        assert "ollama" in journal and "gemma4-tia" in journal and "premier jeton" in journal
        assert DEMANDE not in journal


@pytest.mark.asyncio
async def test_seul_l_avis_d_attente_est_temporaire(client, monkeypatch):
    async def flux(*args, **kwargs):
        yield StreamEvent(type="notice", content="Ce fichier est absent.")
        await asyncio.sleep(0.65)
        yield StreamEvent(type="text", content="OK")
        yield StreamEvent(type="done", stop_reason="stop")

    monkeypatch.setattr(chat, "_ALERTE_PREMIER_JETON_S", 0.50, raising=False)
    async with httpx.AsyncClient() as http:
        _modele(monkeypatch, http, flux)
        recus = await _envoyer(client)
    avis = [e for e in recus if e["type"] == "notice"]
    assert len(avis) == 2
    assert [e["content"] for e in avis if not e.get("temporaire")] == ["Ce fichier est absent."]
    assert "Arrêter la réponse" in next(e["content"] for e in avis if e.get("temporaire"))
