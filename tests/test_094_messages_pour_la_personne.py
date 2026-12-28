"""Incidents rendus à la personne avec ce qui est connu et la suite possible."""

import pytest
from app.models.database import get_session_context
from app.models.entities import MemoryCard, Message, Notification, Programmation
from app.routers import chat
from app.services import memory_cards, programmations
from app.services.llm import _is_provider_outage
from sqlmodel import select

from tests.test_093_programmations import a, lignes, poser
from tests.test_b1155_erreur_fournisseur_traduite_dans_le_chat import _erreur, _faux_service
from tests.test_chat_tool_confirmation import _parse_chunks


@pytest.mark.parametrize("demande", [
    "Aide-moi à rédiger.",
    "Bonsoir, comment vas-tu ?",
    "Résume en une phrase les points de la réunion.",
    "Trouve une formule pour souhaiter de bonnes fêtes.",
])
async def test_la_panne_reste_comptable_et_la_personne_sait_quoi_verifier(client, monkeypatch, demande):
    panne = "Erreur réseau vers le service d'IA (ConnectError)"
    assert _is_provider_outage(panne)
    monkeypatch.setattr(chat, "get_llm_service", lambda: _faux_service(lambda: [_erreur(panne)]))
    retour = await client.post("/api/chat/send", json={"message": demande, "stream": True})
    assert retour.status_code == 200
    erreur, = [e for e in _parse_chunks(retour.text.splitlines()) if e["type"] == "error"]
    assert "Vérifie ta connexion" in erreur["content"] and "réessaie" in erreur["content"]
    fil = erreur["conversation_id"]
    assert "ConnectError" not in retour.text
    assert "ConnectError" not in (await client.get(f"/api/chat/conversations/{fil}/messages")).text


@pytest.mark.parametrize(("champs", "indication"), [
    ({"title": "a" * 121}, "titre à 120 caractères"),
    ({"content": "a" * 1201}, "contenu à 1 200 caractères"),
    ({"reason": "a" * 601}, "raison à 600 caractères"),
    ({"kind": "decision", "reason": "   "}, "pourquoi tu as pris cette décision"),
])
async def test_la_fiche_dit_ce_qui_lui_manque_et_necrit_rien(db_session, champs, indication):
    with pytest.raises(memory_cards.RefusMemoire) as erreur:
        await memory_cards.ecrire({"kind": "fait", "title": "Le local", "subject": "local",
                                    "content": "Le local est libre."} | champs)
    assert erreur.value.status == 422
    assert indication in str(erreur.value)
    assert not (await db_session.execute(select(MemoryCard))).scalars().all()


async def test_apres_la_veille_le_retard_et_les_heures_sont_connus_pas_la_cause(client):
    await poser()
    async with get_session_context() as session:
        session.add(Programmation(genre="rappel", texte="Le pain", heure="08:05", le="2026-12-21", derniere_echeance=""))
    assert await programmations.passer_les_echeances(a(heure=7, minute=59)) == 0
    assert await programmations.passer_les_echeances(a(heure=10, minute=25)) == 2
    assert await programmations.passer_les_echeances(a(heure=10, minute=26)) == 0
    point, = [m.content for m in await lignes(Message) if m.role == "assistant"]
    rappel, = [n.message for n in await lignes(Notification) if n.source == "rappel"]
    assert point.startswith("Point prévu à 8\u00a0h, préparé à 10\u00a0h\u00a025.")
    assert rappel == "Le pain (Prévu à 8\u00a0h\u00a005, repris à 10\u00a0h\u00a025.)"
    assert "fermée" not in point + rappel
