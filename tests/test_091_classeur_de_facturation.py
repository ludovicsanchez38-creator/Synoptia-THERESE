from unittest.mock import AsyncMock

import pytest
from app.routers import chat
from app.services.providers.base import LLMConfig, LLMProvider, StreamEvent, ToolCall

from tests.test_t4_7_rfc import evenements

DEMANDE = (
    "Crée un classeur Excel de facturation. Mission A le 2 décembre 2026 pour 950 € HT, "
    "mission B le 4 décembre pour 1 900 € HT. TVA 20 %, TTC et échéance à 30 jours avec formules, "
    "plus un total TTC."
)
CONTENU = (
    "| Mission | Date de facture | Montant HT | TVA (20 %) | TTC | Échéance (30 jours) |\n"
    "| --- | --- | --- | --- | --- | --- |\n"
    "| Mission A | 02/12/2026 | 950 | =C2*20% | =C2+D2 | =B2+30 |\n"
    "| Mission B | 04/12/2026 | 1900 | =C3*20% | =C3+D3 | =B3+30 |"
)


@pytest.mark.asyncio
@pytest.mark.parametrize("contact_demande", [False, True])
async def test_facturation_excel_propose_la_carte_demandee(client, monkeypatch, contact_demande):
    from app.services import llm

    simulation = llm.LLMService(LLMConfig(LLMProvider.SYNTHETIC, "syn:small:text"))
    monkeypatch.setattr(chat, "get_llm_service", lambda: simulation)
    monkeypatch.setattr(chat, "_get_memory_context", AsyncMock(return_value=""))
    outils_recus = set()

    async def flux(contexte, outils):
        if not contact_demande and "Laisse les champs facultatifs vides" not in contexte.system_prompt:
            yield StreamEvent(type="text", content="Veux-tu que j’ajoute ton nom et ton adresse professionnelle ?")
            yield StreamEvent(type="done", stop_reason="end_turn")
            return
        outils_recus.update(outil["function"]["name"] for outil in outils)
        if "create_contact" in outils_recus:
            yield StreamEvent(type="tool_call", tool_call=ToolCall(
                id="contact", name="create_contact",
                arguments={"first_name": "Claire", "last_name": "Essai"}
                if contact_demande else {"first_name": "Client", "last_name": "Facturation"},
            ))
        if contact_demande or "create_contact" not in outils_recus:
            yield StreamEvent(type="tool_call", tool_call=ToolCall(
                id="classeur", name="generate_document",
                arguments={"format": "xlsx", "title": "Facturation décembre 2026", "content": CONTENU},
            ))
        yield StreamEvent(type="done", stop_reason="tool_calls")

    async def suite(*args, **kwargs):
        yield StreamEvent(type="done", stop_reason="end_turn")

    monkeypatch.setattr(simulation, "stream_response_with_tools", flux)
    monkeypatch.setattr(simulation, "continue_with_tool_results", suite)

    fil = await client.post("/api/chat/conversations", json={"title": "Facturation fictive"})
    assert fil.status_code in (200, 201)
    demande = DEMANDE + (" Ajoute aussi Claire Essai à mes contacts." if contact_demande else "")
    resultat = await client.post("/api/chat/send", json={
        "conversation_id": fil.json()["id"], "message": demande, "include_memory": False,
    })
    assert resultat.status_code == 200
    cartes = [e["confirmation"] for e in evenements(resultat) if e["type"] == "confirmation_required"]
    attendu = ["create_contact", "generate_document"] if contact_demande else ["generate_document"]
    assert [carte["tool_name"] for carte in cartes] == attendu
    assert cartes[-1]["arguments"]["format"] == "xlsx"
    assert ("create_invoice" in outils_recus) is contact_demande
