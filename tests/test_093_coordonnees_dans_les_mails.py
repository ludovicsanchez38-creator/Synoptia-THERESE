"""0.93 : « tu as le numéro de Lucas Petit ? » répondait « aucune fiche, donc je n'ai pas son numéro ».
Il était dans la signature de son mail. Sans boîte branchée, la réponse reste celle d'avant."""
import json

import pytest
from app.models.database import get_session_context
from app.models.entities import Contact, EmailAccount
from app.services.memory_tools import execute_memory_tool


async def lire(nom):
    async with get_session_context() as session:
        return json.dumps(json.loads(await execute_memory_tool("read_contact", {"query": nom}, session, scope="global")), ensure_ascii=False)


@pytest.fixture
async def boite(client):
    async with get_session_context() as session:
        session.add(EmailAccount(id="atelier", email="atelier@exemple.test", provider="imap", imap_host="i.test", smtp_host="s.test"))


async def test_sans_fiche_la_boite_est_regardee(boite):
    lu = await lire("Lucas Petit")
    assert "search_emails" in lu and "Aucun contact trouvé" in lu


async def test_une_fiche_sans_telephone_renvoie_aussi_aux_mails(boite):
    async with get_session_context() as session:
        session.add_all([Contact(first_name="Paolo", last_name="Rossi", email="p@exemple.test"),
                         Contact(first_name="Aline", last_name="Blanc", email="a@exemple.test", phone="06 10 20 30 40")])
    assert "search_emails" in await lire("Rossi")
    assert "search_emails" not in await lire("Blanc")


async def test_sans_boite_rien_ne_change(client):
    assert "search_emails" not in await lire("Lucas Petit")
