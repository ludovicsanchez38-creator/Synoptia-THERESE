"""Recherche locale dans les messages d'un fil fermé (D18)."""

import pytest
import pytest_asyncio
from app.models import database
from app.models.entities import Conversation, Message, Project
from app.routers.chat import router
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient


@pytest_asyncio.fixture
async def moteur_rouvert(tmp_path, monkeypatch):
    """Le moteur ouvre deux fois la même base chiffrée, sans index ni modèle."""
    monkeypatch.setattr(database.settings, "data_dir", tmp_path)
    monkeypatch.setattr(database.settings, "db_path", tmp_path / "therese.db")
    await database.close_db()
    await database.init_db()
    try:
        async with database.AsyncSessionLocal() as session:
            session.add_all([
                Project(id="vitrail", name="Atelier Vitrail"),
                Project(id="opaline", name="Atelier Opaline"),
                Conversation(id="fil-vitrail", title="Note de suivi", project_id="vitrail"),
                Conversation(id="fil-opaline", title="Planning", project_id="opaline"),
                Conversation(id="fil-libre", title="Rendez-vous"),
                Conversation(id="fil-vide", title="Élodie a validé le vitrail"),
            ])
            await session.flush()
            session.add_all([
                Message(
                    conversation_id="fil-vitrail", role="user", content="As-tu reçu le compte rendu ?",
                ),
                Message(
                    conversation_id="fil-vitrail", role="assistant",
                    content="Élodie a validé le vitrail. Code de suivi : %_.",
                ),
                Message(
                    conversation_id="fil-vitrail", role="user", content="Élodie a validé, merci.",
                ),
                Message(
                    conversation_id="fil-opaline", role="user", content="Élodie a validé l'opaline.",
                ),
                Message(
                    conversation_id="fil-libre", role="assistant", content="Élodie a validé la visite.",
                ),
            ])
            await session.commit()
    finally:
        await database.close_db()

    assert database.db_is_encrypted(database.settings.db_path)
    await database.init_db()
    try:
        application = FastAPI()
        application.include_router(router, prefix="/api/chat")
        async with AsyncClient(
            transport=ASGITransport(app=application), base_url="http://test",
        ) as client:
            yield client
    finally:
        await database.close_db()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("corps", "attendus"),
    [
        pytest.param({"phrase": "ÉLODIE A VALIDÉ LE VITRAIL"}, ["fil-vitrail"], id="casse"),
        pytest.param({"phrase": "elodie a valide le vitrail"}, ["fil-vitrail"], id="accents"),
        pytest.param(
            {"phrase": "elodie a valide"}, ["fil-vitrail", "fil-opaline", "fil-libre"],
            id="tous-les-fils-sans-doublon",
        ),
        pytest.param({"phrase": "elodie", "project_id": "vitrail"}, ["fil-vitrail"], id="projet"),
        pytest.param({"phrase": "elodie", "project_id": ""}, ["fil-libre"], id="sans-projet"),
        pytest.param({"phrase": "elodie", "project_id": "absent"}, [], id="projet-inexistant"),
        pytest.param({"phrase": " \t\n "}, [], id="phrase-vide"),
        pytest.param({"phrase": "%_"}, ["fil-vitrail"], id="phrase-litterale"),
        pytest.param({"phrase": "carnet introuvable"}, [], id="phrase-absente"),
    ],
)
async def test_recherche_messages_sans_ouvrir_le_fil(moteur_rouvert, corps, attendus):
    reponse = await moteur_rouvert.post("/api/chat/conversations/search-messages", json=corps)

    assert reponse.status_code == 200
    assert sorted(reponse.json()) == sorted(attendus)
