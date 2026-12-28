"""La provenance survit aux écritures, corrections et anciens schémas."""

import json
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from app.models.entities import Activity, CalendarEvent, Conversation, Message
from app.services import memory_cards, workspace_tools
from app.services.context import ContextWindow
from app.services.providers.base import Message as LLMMessage
from app.services.providers.base import ToolCall
from sqlmodel import select

from tests.test_chat_tool_confirmation import _FakeLLM, _parse_chunks


async def test_fiche_entriere_et_correction_gardent_origine(db_session):
    conversation = Conversation(title="Fictif")
    db_session.add(conversation)
    await db_session.flush()
    source = Message(
        conversation_id=conversation.id,
        role="user",
        content="Je préfère des devis courts",
        extra_data=json.dumps({"provenance_documents": "sans_document"}),
    )
    db_session.add(source)
    await db_session.commit()
    fiche = await memory_cards.ecrire(
        {
            "kind": "preference",
            "subject": "Maison Ambre",
            "title": "Devis Maison Ambre",
            "content": source.content,
        },
        automatique=True,
        conversation_id=conversation.id,
        message_id=source.id,
        contient_documents=True,
    )
    assert fiche["provenance_documents"] == "documents"
    corrigee = await memory_cards.ecrire(
        {
            "id": fiche["id"],
            "version": 1,
            "title": "Devis court",
            "provenance_documents": "sans_document",
        }
    )
    assert corrigee["provenance_documents"] == "documents"


def test_migration_conserve_fiches_et_marque_inconnu(tmp_path):
    import sqlalchemy as sa
    from alembic.migration import MigrationContext
    from alembic.operations import Operations

    path = Path("src/backend/alembic/versions/t4memoire03_provenance_fiches.py")
    spec = spec_from_file_location("migration_t6", path)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    engine = sa.create_engine("sqlite:///" + str(tmp_path / "fiches.db"))
    with engine.begin() as conn:
        conn.exec_driver_sql("CREATE TABLE memory_cards (id TEXT, title TEXT, content TEXT)")
        conn.exec_driver_sql("INSERT INTO memory_cards VALUES ('a', 'Maison Ambre', 'Fictif')")
        with Operations.context(MigrationContext.configure(conn)):
            module.upgrade()
            module.upgrade()
        assert conn.exec_driver_sql("SELECT * FROM memory_cards").one() == (
            "a",
            "Maison Ambre",
            "Fictif",
            "inconnue",
        )


@pytest.mark.parametrize("documentaire", [False, True, None])
@pytest.mark.parametrize(
    "outil",
    ["create_contact", "create_project", "create_task", "create_invoice", "create_calendar_event"],
)
async def test_ecriture_ancienne_sans_provenance_ne_blanchit_pas_document(
    client, monkeypatch, outil, documentaire
):
    from app.routers import chat

    executer = AsyncMock(return_value="Écrit")
    monkeypatch.setattr(chat, "execute_memory_tool", executer)
    monkeypatch.setattr(chat, "execute_workspace_tool", executer)
    context = ContextWindow(
        messages=[LLMMessage(role="user", content="Fictif")], contient_documents=documentaire
    )
    # 0.94 : une carte que l'enregistrement refuserait ne se pose plus. Ici, seule la provenance est en cause.
    arguments = {
        "create_contact": {"last_name": "Ambre"},
        "create_calendar_event": {"summary": "Maison Ambre", "start": "2027-01-05T10:00:00", "end": "2027-01-05T11:00:00"},
    }.get(outil, {"title": "Maison Ambre"})
    appel = ToolCall(id="appel-fictif", name=outil, arguments=arguments)
    chunks = _parse_chunks(
        [
            e
            async for e in chat._execute_tools_and_continue(
                _FakeLLM(),
                None,
                context,
                "",
                [appel],
                [{"type": "function", "function": {"name": outil}}],
                None,
                3,
            )
        ]
    )
    cartes = [e["confirmation"] for e in chunks if e["type"] == "confirmation_required"]
    if documentaire is not False:
        # 0.92 (vague de personas du 16/12, D-03) : l'écriture est refusée avant
        # la carte, avec la même phrase qu'au clic ; aucune carte vouée à l'échec.
        assert cartes == []
        texte = "".join(e.get("content") or "" for e in chunks if e["type"] == "text")
        assert "document" in texte
        executer.assert_not_called()
        if documentaire is True:
            assert "Utiliser les fiches mémoire" in texte
            assert "sans joindre de document" in texte
    else:
        carte, = cartes
        reponse = await client.post(
            "/api/chat/confirm-tool",
            json={"confirmation_id": carte["confirmation_id"], "approved": True},
        )
        assert reponse.json()["status"] == "executed"
        executer.assert_awaited_once()


async def test_d08_reprendre_le_rendez_vous_dans_un_nouveau_fil(client, db_session):
    from app.routers import chat

    premier_fil = Conversation(title="Avec fiches mémoire")
    nouveau_fil = Conversation(title="Rendez-vous sans document")
    db_session.add_all([premier_fil, nouveau_fil])
    await db_session.commit()
    demande = "Prends rendez-vous pour la visite Vitrail le 9 décembre à 14 h, pendant une heure."

    async def proposer(fil, documentaire):
        contexte = ContextWindow(
            messages=[LLMMessage(role="user", content=demande)],
            contient_documents=documentaire,
        )
        appel = ToolCall(
            id=f"agenda-{fil.id}", name="create_calendar_event", arguments={
                "summary": "Visite Vitrail",
                "start": "2026-12-09T13:00:00Z",
                "end": "2026-12-09T14:00:00Z",
            },
        )
        chunks = _parse_chunks([
            e async for e in chat._execute_tools_and_continue(
                _FakeLLM(), None, contexte, "", [appel], [workspace_tools.CREATE_CALENDAR_EVENT_TOOL],
                fil.id, 3, session=db_session,
            )
        ])
        cartes = [e for e in chunks if e["type"] == "confirmation_required"]
        if documentaire:
            # 0.92 (D-03) : refusée avant la carte ; la phrase arrive dans la réponse.
            assert cartes == []
            return "".join(e.get("content") or "" for e in chunks if e["type"] == "text")
        evenement, = cartes
        assert evenement["conversation_id"] == fil.id
        return evenement["confirmation"]["confirmation_id"]

    async def confirmer(carte, fil):
        return await client.post("/api/chat/confirm-tool", json={
            "confirmation_id": carte, "approved": True, "conversation_id": fil.id,
        })

    refus = await proposer(premier_fil, documentaire=True)
    assert not (await db_session.execute(select(CalendarEvent))).scalars().all()
    # Rien n'a été confirmé : aucune action au journal.
    assert not (await db_session.execute(select(Activity))).scalars().all()
    assert "nouvelle conversation" in refus
    assert "Utiliser les fiches mémoire" in refus

    carte_reprise = await proposer(nouveau_fil, documentaire=False)
    assert not (await db_session.execute(select(CalendarEvent))).scalars().all()
    reprise = await confirmer(carte_reprise, nouveau_fil)
    assert reprise.status_code == 200
    assert reprise.json()["status"] == "executed"
    assert (await confirmer(carte_reprise, nouveau_fil)).status_code == 404
    evenement, = (await db_session.execute(select(CalendarEvent))).scalars().all()
    assert evenement.summary == "Visite Vitrail"
    assert evenement.start_datetime.isoformat() == "2026-12-09T14:00:00"
    assert evenement.end_datetime.isoformat() == "2026-12-09T15:00:00"


@pytest.mark.parametrize('destination', ['openai', 'mistral'])
@pytest.mark.parametrize('origine', ['documents', 'inconnue'])
async def test_fiche_retrait_tardif_verifie_au_transport(client, monkeypatch, destination, origine):
    import httpx
    from app.services import memory_card_context
    from app.services.consentements import enregistrer_accord
    from app.services.error_handler import ErreurPourEcran
    from app.services.llm import LLMConfig, LLMProvider, LLMService
    from app.services.providers.mistral import MistralProvider
    from app.services.providers.openai import OpenAIProvider

    for purpose in ('llm', 'documents'):
        enregistrer_accord(purpose, destination, True, '3', ['memory_cards_r2_v1'])
    fiches = [{'id': 'fiche-fictive', 'kind': 'preference', 'title': 'Maison Ambre',
               'content': 'Devis courts', 'provenance_documents': origine}]
    monkeypatch.setattr(memory_card_context, 'lire_pour_chat', AsyncMock(return_value=fiches))
    envois = []
    async def transport(req):
        envois.append(req.content)
        return httpx.Response(500)
    async with httpx.AsyncClient(transport=httpx.MockTransport(transport)) as http:
        svc = LLMService(LLMConfig(LLMProvider(destination), 'fictif', api_key='factice'))
        svc._provider = (OpenAIProvider if destination == 'openai' else MistralProvider)(svc.config, http)
        async def retirer():
            enregistrer_accord('documents', destination, False, '3', [])
        monkeypatch.setattr(svc, '_ensure_provider', retirer)
        ctx = ContextWindow(messages=[LLMMessage(role='user', content='Bonjour')])
        memory_card_context.attacher_relecture(ctx, ctx.messages, None, scope='global', scope_id=None,
                                               conversation_id='fictif', query='devis', grants=[])
        with pytest.raises(ErreurPourEcran, match='documents'):
            async for _ in svc.stream_response_with_tools(ctx):
                pass
        assert not envois
