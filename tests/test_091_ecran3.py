"""0.91, lot écran3 : ce que l'écran disait de faux à la troisième vague.

Point 1 (Nadia) : une carte (contact) est née de la demande, puis le modèle
veut écrire une fiche dans le même tour, sans accord des fiches. Le tour
s'arrêtait : « ta demande n'est pas encore partie », texte remis dans la
saisie, et « Autoriser et envoyer » renvoyait toute la demande.

Transport HTTPX en mémoire, adaptateur OpenAI réel, aucun envoi réseau.
"""
import json

import httpx
from app.models.database import get_sync_session
from app.models.entities import MemoryCard
from app.services.consentements import enregistrer_accord
from sqlmodel import select

from tests.test_t4_5_chemins_differes import texte_sse
from tests.test_t4_7_rfc import evenements, preparer

CONTACT = {"first_name": "Claire", "last_name": "Rossi", "phone": "06 12 34 56 78",
           "notes": "Propriétaire du T3 rue Cardinale à Aix, vend, mandat simple signé le 2 décembre."}
FICHE = {"kind": "fact", "subject": "Claire Rossi", "title": "Mandat Rossi",
         "content": "Claire Rossi vend, mandat simple signé le 2 décembre"}
PHRASE = ("Ajoute un contact : Claire Rossi, propriétaire du T3 rue Cardinale à Aix, 06 12 34 56 78, "
          "claire.rossi@exemple.fr. Elle vend, mandat simple signé le 2 décembre.")


def _deux_outils(*appels):
    morceaux = [
        {"choices": [{"index": 0, "delta": {"tool_calls": [
            {"index": i, "id": f"appel-{i}", "type": "function",
             "function": {"name": nom, "arguments": json.dumps(arguments)}}
            for i, (nom, arguments) in enumerate(appels)]}, "finish_reason": None}]},
        {"choices": [{"index": 0, "delta": {}, "finish_reason": "tool_calls"}]},
    ]
    return "".join("data: " + json.dumps(m) + "\n\n" for m in morceaux) + "data: [DONE]\n\n"


def _transport(reponses, envois):
    async def transport(req):
        envois.append(req.content.decode())
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, text=reponses[len(envois) - 1])
    return transport


def _fiches():
    with get_sync_session() as s:
        return list(s.exec(select(MemoryCard).where(MemoryCard.title == "Mandat Rossi")))


async def test_fiche_sans_accord_apres_une_carte_ne_retient_pas_la_demande(client, monkeypatch):
    enregistrer_accord("llm", "openai", True, "3", [])
    envois: list[str] = []
    reponses = [_deux_outils(("create_contact", CONTACT), ("upsert_memory_card", FICHE)),
                texte_sse("Confirme la carte pour créer le contact.")]
    async with httpx.AsyncClient(transport=httpx.MockTransport(_transport(reponses, envois))) as http:
        preparer(monkeypatch, http)
        ev = evenements(await client.post("/api/chat/send", json={
            "message": PHRASE, "include_memory": True, "stream": True}))
    cartes = [e for e in ev if e.get("type") == "confirmation_required"]
    accords = [e for e in ev if e.get("type") == "memory_consent_required"]
    assert len(cartes) == 1 and cartes[0]["tool_name"] == "create_contact", ev
    # La demande est partie : l'accord porte sur la fiche seule, dit comme tel.
    assert len(accords) == 1 and accords[0]["demande_partie"] is True, ev
    # Le tour va au bout : la réponse arrive, rien n'est en erreur.
    assert any(e.get("type") == "done" for e in ev), ev
    assert not [e for e in ev if e.get("type") == "error"], ev
    assert "Confirme la carte" in "".join(e.get("content") or "" for e in ev if e.get("type") == "text")
    # La garde ne bouge pas : sans accord, aucune fiche écrite ; le modèle le sait.
    assert _fiches() == []
    assert len(envois) == 2
    assert "Fiche NON enregistrée" in envois[1]


async def test_fiche_sans_accord_sans_carte_arrete_toujours_le_tour(client, monkeypatch):
    """Sans carte née de la demande, rien ne change : accord demandé, demande à renvoyer."""
    enregistrer_accord("llm", "openai", True, "3", [])
    envois: list[str] = []
    reponses = [_deux_outils(("upsert_memory_card", FICHE)), texte_sse("C'est noté.")]
    async with httpx.AsyncClient(transport=httpx.MockTransport(_transport(reponses, envois))) as http:
        preparer(monkeypatch, http)
        ev = evenements(await client.post("/api/chat/send", json={
            "message": "Souviens-toi que Claire Rossi vend, mandat simple signé le 2 décembre.",
            "include_memory": True, "stream": True}))
    accords = [e for e in ev if e.get("type") == "memory_consent_required"]
    assert len(accords) == 1 and accords[0]["message_id"] and not accords[0].get("demande_partie"), ev
    assert _fiches() == [] and len(envois) == 1


# Point 2 (Hélène, Karim) : heures UTC données sans fuseau au modèle et à l'export.

import time  # noqa: E402
from datetime import datetime  # noqa: E402
from types import SimpleNamespace  # noqa: E402

import pytest  # noqa: E402


@pytest.fixture
def paris(monkeypatch):
    if not hasattr(time, "tzset"):
        pytest.skip("time.tzset n'existe pas sous Windows : le fuseau du processus ne se change pas dans un test")
    monkeypatch.setenv("TZ", "Europe/Paris")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


def test_heure_locale_rend_l_instant_de_la_base_a_l_heure_de_la_machine(paris):
    from app.services.civil_time import heure_locale

    # Base : 23 h 02 UTC sans fuseau = 0 h 02 le 8 à Manosque.
    assert heure_locale(datetime(2026, 12, 7, 23, 2)).isoformat() == "2026-12-08T00:02:00+01:00"
    assert heure_locale(None) is None


def test_les_traces_d_un_contact_portent_l_heure_locale(paris):
    from app.services.memory_tools import _traces_du_contact

    contact = SimpleNamespace(notes="")
    activite = SimpleNamespace(type="note", title="Devis", description="DEV-2026-001",
                               created_at=datetime(2026, 12, 7, 23, 2), extra_data=None)
    trace = _traces_du_contact(contact, [activite])[0]
    assert trace["date"] == "2026-12-08T00:02+01:00"


def test_l_export_de_conversation_est_a_l_heure_locale(paris):
    from app.routers.chat import _conversation_to_markdown

    instant = datetime(2026, 12, 7, 23, 4)
    conversation = SimpleNamespace(title="Livret A", created_at=instant)
    messages = [SimpleNamespace(role="user", content="Bonjour", created_at=instant, model=None)]
    markdown = _conversation_to_markdown(conversation, messages)
    assert "Conversation du 08/12/2026" in markdown
    assert "## Vous - 08/12/2026 00:04" in markdown
    maintenant = datetime.now().astimezone().strftime("%d/%m/%Y à %H")
    assert f"exportée le {maintenant}" in markdown


# Point 3 (Hélène) : la ponctuation de fin ne fait plus rater la demande de dossier.

from app.services.dossiers_du_chat import demande_de_dossier  # noqa: E402

from tests.test_dossier_mots_de_gerante_091 import REFUSEES  # noqa: E402


@pytest.mark.parametrize("fin", [",", " ,", ";", ":", "...", "…", ".", " ", ", stp,", " ?!"])
def test_ponctuation_finale_ne_fait_pas_rater_la_demande(fin):
    assert demande_de_dossier("Crée un dossier chantier Garnier sur le bureau" + fin, None) == (
        "bureau", "Chantier Garnier")


@pytest.mark.parametrize("phrase", REFUSEES)
@pytest.mark.parametrize("fin", [",", ";", "…"])
def test_les_pieges_restent_des_pieges_avec_une_ponctuation_finale(phrase, fin):
    assert demande_de_dossier(phrase.rstrip(" .?!") + fin, None) is None


# Point 5 (Hélène, Karim, Bruno) : une seule phrase vraie sur ce qui s'est finalement passé.

from unittest.mock import AsyncMock  # noqa: E402

from app.routers import chat  # noqa: E402
from app.services import memory_card_tools  # noqa: E402
from app.services.providers.base import StreamEvent, ToolCall  # noqa: E402

REFUS_MOTS = "Cette fiche doit reprendre uniquement une information donnée dans ton message."
DEJA = "Une fiche correspond déjà à ce sujet. Ouvre-la pour la modifier."
ECARTEE = ("J'ai écarté une version de la fiche qui ajoutait des mots absents de ton message ; "
           "elle n'a pas été enregistrée.")
SOUVIENS = {"kind": "fact", "subject": "odoo", "title": "Version et serveur Odoo", "content": "Odoo 18"}


async def _souviens_toi(db_session, monkeypatch, resultats, relances, suite):
    """Bruno, Synthetic : écartée, puis « correspond déjà », puis enregistrée (version 2)."""
    monkeypatch.setattr(memory_card_tools, "executer_outil", AsyncMock(side_effect=resultats))
    monkeypatch.setattr(chat, "_perimetre_de_conversation", AsyncMock(return_value=("global", None)))
    tours = {"n": 0}

    class Modele:
        async def continue_with_tool_results(self, *args, **kwargs):
            tours["n"] += 1
            if tours["n"] <= len(relances):
                yield StreamEvent(type="tool_call", tool_call=ToolCall(
                    id=f"reprise-{tours['n']}", name="upsert_memory_card", arguments=relances[tours["n"] - 1]))
                yield StreamEvent(type="done", stop_reason="tool_use")
                return
            yield StreamEvent(type="text", content=suite)
            yield StreamEvent(type="done", stop_reason="end_turn")

    morceaux = []
    async for c in chat._execute_tools_and_continue(
        Modele(), None, context=SimpleNamespace(memory_cards_enabled=True), assistant_content="",
        tool_calls=[ToolCall(id="fiche", name="upsert_memory_card", arguments=SOUVIENS)],
        tools=[memory_card_tools.MEMORY_CARD_TOOL], conversation_id="conv-bruno", session=db_session,
        remaining_iterations=4,
    ):
        morceaux.append(json.loads(c.removeprefix("data: ")))
    texte = "".join(m.get("content", "") for m in morceaux if m["type"] == "text")
    recus = [m["receipt"] for m in morceaux if m["type"] == "memory_receipt"]
    return texte, recus


async def test_souviens_toi_enregistre_au_bout_du_compte_ne_dit_que_la_reussite(db_session, monkeypatch):
    texte, recus = await _souviens_toi(db_session, monkeypatch, [
        {"success": False, "message": REFUS_MOTS, "card_id": None},
        {"success": False, "message": DEJA, "card_id": "f1"},
        {"success": True, "receipt": {"id": "f1", "version": 2, "operation": "modification"}},
    ], [dict(SOUVIENS), {"id": "f1", "version": 1, "content": "Odoo 18"}], "C'est noté.")
    assert recus == [{"id": "f1", "version": 2, "operation": "modification"}]
    assert ECARTEE not in texte and DEJA not in texte and "écarté" not in texte
    assert texte.strip() == "C'est noté."


async def test_souviens_toi_jamais_enregistre_dit_une_seule_phrase(db_session, monkeypatch):
    texte, recus = await _souviens_toi(db_session, monkeypatch, [
        {"success": False, "message": REFUS_MOTS, "card_id": None},
        {"success": False, "message": DEJA, "card_id": "f1"},
    ], [dict(SOUVIENS)], "Je n'ai pas pu.")
    assert recus == []
    # Seul l'état final se dit : la fiche existante, pas la version écartée avant.
    assert ECARTEE not in texte and texte.count(DEJA) == 1
    assert texte.index("Je n'ai pas pu") < texte.index(DEJA)


@pytest.mark.asyncio
@pytest.mark.parametrize(("instant", "heure"), [
    (datetime(2026, 12, 11, 23, 14, 7), "2026-12-12T00:14+01:00"),
    (datetime(2026, 6, 30, 22, 14, 7), "2026-07-01T00:14+02:00"),
    (None, None),
])
async def test_derniere_interaction_locale_du_contact_sans_deplacer_la_relance(db_session, paris, instant, heure):
    from app.models.entities import Contact
    from app.services.memory_tools import execute_memory_tool

    contact = Contact(last_name="Martin", last_interaction=instant, next_follow_up=datetime(2026, 12, 14, 10))
    db_session.add(contact)
    await db_session.commit()
    await db_session.refresh(contact)
    assert contact.last_interaction == instant
    reponse = await execute_memory_tool("read_contact", {"query": "Martin"}, db_session)
    [fiche] = json.loads(reponse)["contacts"]
    assert fiche["next_follow_up"] == "2026-12-14T10:00:00"
    assert fiche["last_interaction"] == heure
