"""0.92, vague de personas du 16/12 (défaut D-02) : la relance demandée après un
rendez-vous disparaissait quand le modèle préparait aussi un projet.

Constat (Mistral 2 fois sur 2, DeepSeek 1 fois sur 1) : au même tour, le
modèle appelle create_contact, create_project et create_task avec
`lier_au_contact_en_attente`. La tâche liée n'était acceptée que si le tour ne
contenait rien d'autre que le contact et la tâche : avec le projet, elle était
refusée (« Impossible de rattacher… »), sans carte et sans suite.

Attendu : deux cartes (contact, projet) ; le oui sur le contact propose la
tâche, liée au contact créé.

Données inventées : un menuisier fictif, une date fixe.
"""

import json

import httpx
import pytest
from app.routers import chat
from app.services.llm import LLMService
from app.services.providers.base import LLMConfig, LLMProvider
from app.services.providers.synthetic import SyntheticProvider

from tests.test_chat_contact_puis_tache import flux_outils
from tests.test_chat_tool_confirmation import _parse_chunks

DEMANDE = (
    "Je sors d'un rendez-vous avec Paul Ferrier de la menuiserie Ferrier, intéressé par une formation "
    "à 3 600 € HT. Range tout ça et rappelle-moi de le relancer dans une semaine."
)
CONTACT = {"first_name": "Paul", "last_name": "Ferrier", "company": "Menuiserie Ferrier"}
PROJET = {"name": "Formation Menuiserie Ferrier", "budget": 3600, "status": "active"}
TACHE = {"title": "Relancer Paul Ferrier", "due_date": "2026-12-23T09:00:00", "lier_au_contact_en_attente": True}


def flux_texte(texte: str) -> str:
    blocs = [{"choices": [{"delta": {"content": texte}}]}, {"choices": [{"delta": {}, "finish_reason": "stop"}]}]
    return "".join(f"data: {json.dumps(bloc)}\n\n" for bloc in blocs)


@pytest.mark.asyncio
@pytest.mark.parametrize("ordre", [
    ("create_contact", "create_project", "create_task"),
    ("create_task", "create_project", "create_contact"),
])
async def test_la_tache_liee_survit_au_projet_prepare_au_meme_tour(client, monkeypatch, ordre):
    arguments = {"create_contact": CONTACT, "create_project": PROJET, "create_task": TACHE}
    appels: list[dict] = []

    def simuler(requete):
        appels.append(json.loads(requete.content))
        if len(appels) == 1:
            return httpx.Response(200, text=flux_outils(LLMProvider.SYNTHETIC, [(n, arguments[n]) for n in ordre]),
                                  headers={"Content-Type": "text/event-stream"})
        return httpx.Response(200, text=flux_texte("Le contact, le projet et la relance attendent ta confirmation."),
                              headers={"Content-Type": "text/event-stream"})

    assert (await client.post("/api/consents", json={
        "purpose": "llm", "provider": "synthetic", "granted": True,
        "text_version": "3", "data_categories": ["messages", "contexte utile"],
    })).status_code == 200
    assert (await client.post("/api/config/preferences", json={
        "key": "auto_extract_entities", "value": False, "category": "memory",
    })).status_code == 200
    async with httpx.AsyncClient(transport=httpx.MockTransport(simuler)) as transport:
        config = LLMConfig(LLMProvider.SYNTHETIC, "syn:large:text", api_key="identifiant-fictif-de-recette")
        service = LLMService(config)
        service._provider = SyntheticProvider(config, client=transport)
        monkeypatch.setattr(chat, "get_llm_service", lambda: service)

        reponse = await client.post("/api/chat/send", json={
            "message": DEMANDE, "include_memory": False, "stream": True,
        })
        evenements = _parse_chunks(reponse.text.splitlines())
        cartes = {e["confirmation"]["tool_name"]: e for e in evenements if e["type"] == "confirmation_required"}
        assert set(cartes) == {"create_contact", "create_project"}, list(cartes)
        resultats = json.dumps(appels[1]["messages"], ensure_ascii=False)
        assert "Impossible de rattacher" not in resultats
        assert "La tâche pourra être proposée après l’accord sur le contact" in resultats
        texte = "".join(e["content"] for e in evenements if e["type"] == "text")
        assert "Je n'ai pas réussi" not in texte

        fil = cartes["create_contact"]["conversation_id"]
        oui_contact = await client.post("/api/chat/confirm-tool", json={
            "confirmation_id": cartes["create_contact"]["confirmation"]["confirmation_id"],
            "approved": True, "conversation_id": fil,
        })
        assert oui_contact.status_code == 200, oui_contact.text
        contact, = (await client.get("/api/memory/contacts")).json()
        suite = oui_contact.json()["confirmation"]
        assert suite["tool_name"] == "create_task"
        assert suite["arguments"]["contact_name"] == "Paul Ferrier"

        oui_tache = await client.post("/api/chat/confirm-tool", json={
            "confirmation_id": suite["confirmation_id"], "approved": True, "conversation_id": fil,
        })
        assert oui_tache.status_code == 200, oui_tache.text
        tache, = (await client.get("/api/tasks/")).json()
        assert tache["title"] == "Relancer Paul Ferrier"
        assert tache["contact_id"] == contact["id"]
        assert tache["due_date"].startswith("2026-12-23")
