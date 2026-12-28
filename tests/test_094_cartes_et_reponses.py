"""Au retour dans un fil, les cartes qui ont disparu ne sont plus promises."""

import json

import pytest
from app.models.database import get_session_context
from app.models.entities import Message, Task
from app.services.providers.base import LLMProvider
from app.services.tool_confirmations import pop_pending
from sqlmodel import select

from tests.test_092_relance_annoncee_sans_outil import _jouer, flux_texte
from tests.test_chat_contact_puis_tache import flux_outils


async def _proposer(client, monkeypatch, demande="Ajoute une tâche pour préparer le colis"):
    _, cartes, _ = await _jouer(client, monkeypatch, demande, [
        flux_outils(LLMProvider.SYNTHETIC, [("create_task", {"title": "Préparer le colis", "description": "Détail privé de la carte"})]),
        flux_texte("Confirme la carte pour l’ajouter à tes tâches."),
    ])
    carte = cartes["create_task"]
    return carte["conversation_id"], carte["confirmation"]["confirmation_id"]


async def _retour(client, fil, identifiant):
    rep = await client.get(f"/api/chat/conversations/{fil}/messages")
    assert rep.status_code == 200
    assert identifiant not in rep.text and "Détail privé de la carte" not in rep.text
    return next(m["content"] for m in rep.json() if m["role"] == "assistant")


async def test_la_carte_perdue_est_signalee_sans_executer_ni_modifier_le_message(client, monkeypatch):
    fil, identifiant = await _proposer(client, monkeypatch)
    avant = await _retour(client, fil, identifiant)
    assert "plus disponible" not in avant
    assert pop_pending(identifiant, fil=fil)
    assert not (await client.get(f"/api/chat/conversations/{fil}/confirmations")).json()["confirmations"]
    apres = await _retour(client, fil, identifiant)
    assert "plus disponible" in apres and "refais ta demande" in apres
    assert apres == await _retour(client, fil, identifiant)
    async with get_session_context() as session:
        assert not (await session.execute(select(Task))).scalars().all()
        message = (await session.execute(select(Message).where(Message.role == "assistant"))).scalars().one()
        assert message.content == avant
        assert "Détail privé de la carte" not in (message.extra_data or "")


@pytest.mark.parametrize("accord", (True, False))
async def test_une_carte_tranchee_ne_declenche_pas_l_avis(client, monkeypatch, accord):
    fil, identifiant = await _proposer(client, monkeypatch)
    rep = await client.post("/api/chat/confirm-tool", json={
        "confirmation_id": identifiant, "approved": accord, "conversation_id": fil,
    })
    assert rep.status_code == 200
    assert "plus disponible" not in await _retour(client, fil, identifiant)
    async with get_session_context() as session:
        assert len((await session.execute(select(Task))).scalars().all()) == int(accord)


async def test_le_mot_carte_dans_un_texte_ne_suffit_pas(client):
    from app.models.entities import Conversation

    async with get_session_context() as session:
        session.add(Conversation(id="texte", title="Lecture"))
        session.add(Message(conversation_id="texte", role="assistant", content="Confirme la carte."))
    assert await _retour(client, "texte", "identifiant-absent") == "Confirme la carte."


async def test_la_carte_du_premier_geste_et_la_question_suivante(client):
    from app.models.entities import Conversation
    from app.routers.chat import _reponse_premier_geste
    from app.services.tool_confirmations import register_pending

    fil = "rangement"
    async with get_session_context() as session:
        session.add(Conversation(id=fil, title="Le classeur"))
        question = Message(conversation_id=fil, role="user", content="Prépare un classeur")
        session.add(question)
        identifiant = register_pending("generate_document", {"format": "xlsx"}, fil)
        carte = {"tool_name": "generate_document", "confirmation_id": identifiant, "arguments": {"format": "xlsx"}}
        await _reponse_premier_geste(session, question, "Voici la carte.", False, carte=carte)
        session.add(Message(conversation_id=fil, role="assistant", content="Voici le reste."))
    assert pop_pending(identifiant, fil=fil)
    reponses = (await client.get(f"/api/chat/conversations/{fil}/messages")).json()
    assert len(reponses) == 3
    assert sum("plus disponible" in m["content"] for m in reponses) == 1
    assert any("Voici la carte." in m["content"] and "plus disponible" in m["content"] for m in reponses)
    assert identifiant not in json.dumps(reponses)


@pytest.mark.parametrize("demande", [
    "Pense à mettre le colis dans mes choses à faire.",
    "Il me reste à préparer le paquet, note-le.",
    "Ma liste pour demain doit comprendre l’emballage.",
])
async def test_la_perte_est_signalee_quels_que_soient_les_mots(client, monkeypatch, demande):
    fil, identifiant = await _proposer(client, monkeypatch, demande)
    assert pop_pending(identifiant, fil=fil)
    assert "plus disponible" in await _retour(client, fil, identifiant)


async def test_deux_cartes_dont_une_deja_tranchee(client, monkeypatch):
    _, cartes, _ = await _jouer(client, monkeypatch, "Prépare le projet de marché et une tâche pour le stand", [
        flux_outils(LLMProvider.SYNTHETIC, [
            ("create_project", {"name": "Marché"}),
            ("create_task", {"title": "Monter le stand"}),
        ]), flux_texte("Deux cartes proposées."),
    ])
    fil = cartes["create_task"]["conversation_id"]
    tache = cartes["create_task"]["confirmation"]["confirmation_id"]
    projet = cartes["create_project"]["confirmation"]["confirmation_id"]
    rep = await client.post("/api/chat/confirm-tool", json={
        "confirmation_id": projet, "approved": True, "conversation_id": fil,
    })
    assert rep.status_code == 200
    assert "plus disponible" not in await _retour(client, fil, tache)
    assert pop_pending(tache, fil=fil)
    assert (await _retour(client, fil, tache)).count("plus disponible") == 1
