"""0.93 : « Elle est relue quand… » s'écrivait deux fois sous chaque « retiens que », une par le modèle, une par le logiciel."""
import re

import pytest
from app.models.database import get_session_context
from app.models.entities import Message
from app.services.memory_card_tools import CONDITIONS_RELECTURE_FICHE
from app.services.providers.base import LLMProvider
from sqlmodel import select

from tests.test_092_relance_annoncee_sans_outil import _jouer, flux_texte
from tests.test_chat_contact_puis_tache import flux_outils

FICHE = {"kind": "preference", "subject": "tarif", "title": "Tarif horaire", "content": "Mon tarif horaire est de 48 €"}


@pytest.mark.parametrize("dit,fois", [
    ("C'est noté.", 1),
    (CONDITIONS_RELECTURE_FICHE.partition(" « Analyser")[0], 1),
    ("La fiche est relue lorsqu’une conversation porte sur ce sujet, si « Utiliser les fiches mémoire » est coché.", 1)])
async def test_les_conditions_se_lisent_une_fois(client, monkeypatch, dit, fois):
    from app.services import memory_card_tools

    async def noter(*_a, **_k):
        return {"success": True, "receipt": {"id": "f", "version": 1, "operation": "creation"}}
    monkeypatch.setattr(memory_card_tools, "executer_outil", noter)
    await _jouer(client, monkeypatch, "Retiens que mon tarif horaire est de 48 €", [
        flux_outils(LLMProvider.SYNTHETIC, [("upsert_memory_card", FICHE)]), flux_texte(dit)])
    async with get_session_context() as session:
        reponse = (await session.execute(select(Message).where(Message.role == "assistant"))).scalars().all()[-1].content
    assert len(re.findall(r"est relue", reponse)) == fois
