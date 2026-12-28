"""Une boîte mail est branchée : la réponse s'écrit au fil de l'eau, et ce qui est lu reste lu.

Le 28/12/2026, le texte de chaque réponse attendait la fin dès que l'envoi était offert, pour
vérifier un éventuel mail : rien à l'écran, « La réponse tarde » pendant que le modèle écrivait, et
« Arrêter la réponse » ou une coupure perdait tout. Seule l'annonce d'un mail attend, et elle est courte.
"""

import asyncio
import json

import httpx
import pytest
from app.models.database import get_session_context
from app.models.entities import Conversation, EmailAccount, Message
from app.routers import chat
from app.services.llm import LLMService
from app.services.providers.base import LLMConfig, LLMProvider
from app.services.providers.synthetic import SyntheticProvider
from sqlmodel import select

from tests.test_093_changer_depuis_la_conversation import outils, ranger
from tests.test_chat_tool_confirmation import _parse_chunks

FIL = "fil-de-l-eau"
PHRASES = [f"Phrase numéro {i} de l'explication. " for i in range(1, 31)]


def bloc(texte=None, fin=None):
    delta = {"delta": {"content": texte} if texte else {}, **({"finish_reason": fin} if fin else {})}
    return ("data: " + json.dumps({"choices": [delta]}) + "\n\n").encode()


async def demander(client, monkeypatch, *, boite, incident=None, avant=(), attente=0.0, precedent=None):
    """`avant` : l'outil lu d'abord. `incident` : ce qui arrive après la vingtième phrase."""
    if boite:
        await ranger(EmailAccount(id="atelier", email="atelier@exemple.test", provider="imap", imap_host="i.test",
                                  imap_password="fictif", smtp_host="s.test"))
    for chemin, corps in (("/api/consents", {"purpose": "llm", "provider": "synthetic", "granted": True, "text_version": "3",
                                             "data_categories": ["messages", "contexte utile"]}),
                          ("/api/config/preferences", {"key": "auto_extract_entities", "value": False, "category": "memory"})):
        assert (await client.post(chemin, json=corps)).status_code == 200
    await ranger(Conversation(id=FIL, title="Question"))
    if precedent:
        monkeypatch.setattr(chat.mail_revu, "precedent", lambda _fil: precedent)
    rendus = [outils(appel).encode() for appel in avant]

    class Flux(httpx.AsyncByteStream):
        async def __aiter__(self):
            for rang, phrase in enumerate(PHRASES):
                if rang == 20 and incident == "arret":
                    assert chat._cancel_generation(FIL)
                if rang == 20 and incident == "coupure":
                    raise httpx.ReadError("connexion coupée")
                yield bloc(phrase)
                await asyncio.sleep(attente)
            yield bloc(fin="stop")

    def repondre(_requete):
        entetes = {"Content-Type": "text/event-stream"}
        return httpx.Response(200, headers=entetes, content=rendus.pop(0)) if rendus else httpx.Response(200, headers=entetes, stream=Flux())

    config = LLMConfig(LLMProvider.SYNTHETIC, "syn:large:text", api_key="identifiant-fictif-de-recette")
    service = LLMService(config)
    service._provider = SyntheticProvider(config, client=httpx.AsyncClient(transport=httpx.MockTransport(repondre)))
    monkeypatch.setattr(chat, "get_llm_service", lambda: service)
    reponse = await client.post("/api/chat/send", json={
        "message": "Explique-moi la différence entre un acompte et des arrhes", "conversation_id": FIL, "include_memory": False, "stream": True})
    recus = _parse_chunks(reponse.text.splitlines())
    async with get_session_context() as session:
        gardes = [m.content for m in (await session.execute(select(Message).where(
            Message.conversation_id == FIL, Message.role == "assistant"))).scalars()]
    return recus, [e["content"] for e in recus if e["type"] == "text"], gardes


LECTURES = [(), (("list_tasks", {}),), (("list_calendar_events", {"days": 7}),)]


@pytest.mark.parametrize("avant", LECTURES, ids=["sans lecture", "après les tâches", "après l'agenda"])
@pytest.mark.parametrize("boite", [False, True], ids=["sans boîte", "boîte branchée"])
async def test_la_reponse_s_ecrit_au_fil_de_l_eau(client, monkeypatch, boite, avant):
    _, textes, gardes = await demander(client, monkeypatch, boite=boite, avant=avant)
    assert "".join(PHRASES).strip() in "".join(textes) and len(textes) > 10
    assert "".join(PHRASES).strip() in gardes[-1]


@pytest.mark.parametrize("avant", LECTURES, ids=["sans lecture", "après les tâches", "après l'agenda"])
@pytest.mark.parametrize("incident", ["arret", "coupure"])
async def test_ce_qui_est_ecrit_reste(client, monkeypatch, incident, avant):
    recus, textes, gardes = await demander(client, monkeypatch, boite=True, incident=incident, avant=avant)
    assert PHRASES[18].strip() in "".join(textes)
    assert gardes and PHRASES[18].strip() in gardes[-1]
    assert ("cancelled" if incident == "arret" else "error") in {e["type"] for e in recus}


async def test_pas_d_avis_de_lenteur_pendant_que_le_modele_ecrit(client, monkeypatch):
    monkeypatch.setattr(chat, "_ALERTE_PREMIER_JETON_S", 0.5)
    recus, _, _ = await demander(client, monkeypatch, boite=True, attente=0.03)
    assert not [e["content"] for e in recus if e["type"] == "notice"]


async def test_une_vraie_question_apres_un_mail_en_carte(client, monkeypatch):
    """Un mail attend, la personne change de sujet : la réponse dépasse une annonce, elle se lit."""
    precedent = {"to": "karim@exemple.test", "subject": "Mardi", "body": "Bonjour", "_confirmation_destination": {"account_id": "atelier"}}
    _, textes, _ = await demander(client, monkeypatch, boite=True, precedent=precedent)
    assert "".join(PHRASES).strip() in "".join(textes) and len(textes) > 10


async def test_une_coupure_montre_aussi_l_annonce_retenue(client, monkeypatch):
    precedent = {"to": "karim@exemple.test", "subject": "Mardi", "body": "Bonjour", "_confirmation_destination": {"account_id": "atelier"}}
    monkeypatch.setattr(chat, "_ANNONCE_AU_PLUS", 100_000)
    _, textes, gardes = await demander(client, monkeypatch, boite=True, incident="coupure", precedent=precedent)
    assert PHRASES[18].strip() in "".join(textes) and PHRASES[18].strip() in gardes[-1]
