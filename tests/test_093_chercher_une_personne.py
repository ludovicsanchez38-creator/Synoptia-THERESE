"""0.93 : « envoie un mail à Mme Delorme » demandait « voulais-tu dire Martine Delorme ? », et « retrouve le
montant que j'avais proposé à M. Rossi » s'arrêtait sur « aucun devis », alors que le prix était dans un mail."""
import json
from unittest.mock import AsyncMock

import pytest
from app.models.database import get_session_context
from app.models.entities import Contact
from app.routers import chat
from app.services.context import ContextWindow
from app.services.memory_tools import execute_memory_tool
from app.services.providers.base import Message, StreamEvent, ToolCall


@pytest.fixture
async def carnet(client):
    async with get_session_context() as session:
        session.add_all([Contact(first_name="Martine", last_name="Delorme"), Contact(first_name="Paolo", last_name="Rossi", company="Garage Rossi"),
                         Contact(first_name="Marc", last_name="Delormeau")])


@pytest.mark.parametrize("requete,attendus", [
    ("Mme Delorme", {"Delorme"}), ("Madame Martine Delorme", {"Delorme"}), ("Delorme Martine", {"Delorme"}), ("M. Rossi", {"Rossi"}),
    ("monsieur rossi garage", {"Rossi"}), ("Delorme", {"Delorme", "Delormeau"})])
async def test_la_civilite_ne_cache_pas_la_fiche(carnet, requete, attendus):
    async with get_session_context() as session:
        lu = json.loads(await execute_memory_tool("read_contact", {"query": requete}, session, scope="global"))
    # Le nom est cherché dans la fiche entière rendue au modèle, quelle qu'en soit la forme.
    rendu = [json.dumps(c, ensure_ascii=False) for c in lu["contacts"]]
    assert len(rendu) == len(attendus) and all(any(nom in fiche for fiche in rendu) for nom in attendus)


async def test_une_civilite_seule_ne_rend_pas_tout_le_carnet(carnet):
    async with get_session_context() as session:
        lu = json.loads(await execute_memory_tool("read_contact", {"query": "Mme"}, session, scope="global"))
    assert lu["found"] is False


class Modele:
    def __init__(self, suite):
        self.suite, self.recus, self.offerts = suite, [], []

    async def continue_with_tool_results(self, contexte, texte, appels, resultats, outils, **_):
        self.recus.append(resultats[0].result)
        self.offerts.append({o["function"]["name"] for o in outils})
        if len(self.recus) == 1 and self.suite:
            yield StreamEvent(type="tool_call", tool_call=ToolCall(id="deux", name=self.suite, arguments={"query": "rossi"}))
            yield StreamEvent(type="done", stop_reason="tool_calls")
            return
        yield StreamEvent(type="text", content="Tu proposais 2 180 € HT.")
        yield StreamEvent(type="done", stop_reason="end_turn")


async def _jouer(monkeypatch, resultats, offerts, suite="search_emails"):
    modele = Modele(suite)
    monkeypatch.setattr(chat, "_perimetre_de_conversation", AsyncMock(return_value=("global", None)))
    monkeypatch.setattr(chat, "execute_workspace_tool", AsyncMock(side_effect=lambda nom, *_a, **_k: resultats[nom]))
    monkeypatch.setattr(chat, "_controle_du_prompt", lambda *_a: {"allowed": True})
    outils = [{"type": "function", "function": {"name": n}} for n in offerts]
    blocs = [json.loads(b.removeprefix("data: ")) async for b in chat._execute_tools_and_continue(
        modele, None, ContextWindow(messages=[Message(role="user", content="Retrouve le montant proposé à M. Rossi")]), "",
        [ToolCall(id="un", name="search_invoices", arguments={"query": "rossi"})], outils, "c-test", 4, session=object())]
    return modele, "".join(b.get("content") or "" for b in blocs if b["type"] == "text")


VIDE, MAIL_VIDE = "Aucune facture ni devis local ne correspond à « rossi ».", "Aucun email trouve pour la recherche 'rossi'."


async def test_une_facture_introuvable_se_cherche_dans_les_mails(monkeypatch):
    modele, texte = await _jouer(monkeypatch, {"search_invoices": VIDE, "search_emails": "Devis : 2 180 € HT"}, ["search_invoices", "search_emails"])
    assert "search_emails" in modele.recus[0] and "search_invoices" not in modele.offerts[0]
    assert "2 180 €" in texte


async def test_deux_recherches_vides_finissent_par_le_dire(monkeypatch):
    modele, texte = await _jouer(monkeypatch, {"search_invoices": VIDE, "search_emails": MAIL_VIDE}, ["search_invoices", "search_emails"])
    assert "aucun" in texte.lower() and "2 180" not in texte and len(modele.recus) == 1


async def test_sans_autre_endroit_ou_chercher_la_garde_reste(monkeypatch):
    modele, texte = await _jouer(monkeypatch, {"search_invoices": VIDE}, ["search_invoices"])
    assert modele.recus == [] and "aucun devis" in texte.lower()
