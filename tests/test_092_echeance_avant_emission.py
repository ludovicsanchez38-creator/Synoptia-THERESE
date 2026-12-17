"""0.92, troisième vague de personas (N-09) : une facture enregistrée avec une
échéance antérieure à sa date d'émission.

Constat (Mistral, une fois sur une) : « prépare la facture » ; la carte montre
une échéance au 16 janvier de l'année écoulée, la facture est enregistrée
émise le 17 décembre et due le 16 janvier précédent. Envoyée, elle serait
d'emblée « en retard ». Le module reprenait l'échéance saisie sans la comparer
à l'émission.

Attendu : le module refuse une telle date (création et modification) ; dans la
conversation, aucune carte n'est préparée et le modèle apprend pourquoi.

Données inventées.
"""

from datetime import datetime, timedelta
from unittest.mock import MagicMock

import pytest
from app.models.entities import Contact, Conversation
from app.routers.chat import _execute_tools_and_continue
from app.services.context import ContextWindow
from app.services.providers.base import ToolCall
from app.services.workspace_tools import WORKSPACE_TOOLS

from tests.test_chat_tool_confirmation import _FakeLLM, _parse_chunks

LIGNES = [{"description": "Formation de deux jours", "quantity": 1, "unit_price_ht": 1640, "tva_rate": 20}]


async def _contact(client) -> str:
    reponse = await client.post("/api/memory/contacts", json={"first_name": "Lucie", "last_name": "Fermier"})
    assert reponse.status_code in (200, 201), reponse.text
    return reponse.json()["id"]


@pytest.mark.asyncio
async def test_le_module_refuse_une_echeance_avant_l_emission(client):
    contact = await _contact(client)
    refus = await client.post("/api/invoices/", json={
        "contact_id": contact, "document_type": "facture", "lines": LIGNES,
        "issue_date": "2026-12-17", "due_date": "2026-01-16",
    })
    assert refus.status_code == 422, refus.text
    assert "jour de l’émission ou après" in refus.text, refus.text
    assert (await client.get("/api/invoices/")).json() == []

    # Le jour même reste permis (paiement comptant), comme le délai par défaut.
    meme_jour = await client.post("/api/invoices/", json={
        "contact_id": contact, "document_type": "facture", "lines": LIGNES,
        "issue_date": "2026-12-17", "due_date": "2026-12-17",
    })
    assert meme_jour.status_code == 200, meme_jour.text
    facture = meme_jour.json()

    modification = await client.put(f"/api/invoices/{facture['id']}", json={"due_date": "2026-01-16"})
    assert modification.status_code == 422, modification.text
    relue = (await client.get(f"/api/invoices/{facture['id']}")).json()
    assert relue["due_date"].startswith("2026-12-17")


@pytest.mark.asyncio
async def test_pas_de_carte_pour_une_echeance_avant_l_emission(client, db_session):
    contact = Contact(first_name="Lucie", last_name="Fermier")
    conv = Conversation(title="Facture de recette")
    db_session.add_all([contact, conv])
    await db_session.commit()
    une_annee_trop_tot = (datetime.now() - timedelta(days=335)).strftime("%Y-%m-%d")
    appel = ToolCall(id="appel", name="create_invoice", arguments={
        "contact_id": contact.id, "document_type": "facture", "lines": LIGNES, "due_date": une_annee_trop_tot,
    })
    outils = [t for t in WORKSPACE_TOOLS if t["function"]["name"] == "create_invoice"]
    modele = _FakeLLM()
    chunks = _parse_chunks([c async for c in _execute_tools_and_continue(
        modele, MagicMock(), ContextWindow(messages=[]), "", [appel], outils, conv.id, 3, session=db_session,
    )])
    assert not [c for c in chunks if c["type"] == "confirmation_required"]
    resultat, = modele.received_tool_results
    assert resultat.is_error
    assert "tombe avant la date d’émission" in resultat.result
    assert "sans due_date" in resultat.result
    assert (await client.get("/api/invoices/")).json() == []


@pytest.mark.asyncio
async def test_une_echeance_juste_garde_sa_carte(client, db_session):
    contact = Contact(first_name="Lucie", last_name="Fermier")
    conv = Conversation(title="Facture de recette juste")
    db_session.add_all([contact, conv])
    await db_session.commit()
    dans_un_mois = (datetime.now() + timedelta(days=30)).strftime("%Y-%m-%d")
    appel = ToolCall(id="appel", name="create_invoice", arguments={
        "contact_id": contact.id, "document_type": "facture", "lines": LIGNES, "due_date": dans_un_mois,
    })
    outils = [t for t in WORKSPACE_TOOLS if t["function"]["name"] == "create_invoice"]
    chunks = _parse_chunks([c async for c in _execute_tools_and_continue(
        _FakeLLM(), MagicMock(), ContextWindow(messages=[]), "", [appel], outils, conv.id, 3, session=db_session,
    )])
    assert [c for c in chunks if c["type"] == "confirmation_required"]
