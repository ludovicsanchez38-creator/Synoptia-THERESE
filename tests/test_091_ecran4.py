"""0.91, lot écran4 : ce que l'écran disait de faux à la quatrième vague.

Point 1 (Bruno, les deux fournisseurs) : « Souviens-toi que notre Odoo est en
version 18… ». La demande part au service, le modèle répond en voulant écrire
une fiche, la garde (pas d'écriture sans accord des fiches) arrête le tour,
et la carte disait « Ta demande n'est pas encore partie ». L'événement dit
maintenant si la demande est déjà partie (`demande_envoyee`) ; la garde ne
bouge pas : aucune fiche écrite, aucune fiche envoyée avant l'accord.

Transport HTTPX en mémoire, adaptateur OpenAI réel, aucun envoi réseau.
"""
import httpx
from app.models.database import get_sync_session
from app.models.entities import MemoryCard
from app.services import memory_cards
from app.services.consentements import enregistrer_accord
from sqlmodel import select

from tests.test_091_ecran3 import _deux_outils, _transport
from tests.test_r2_3_outil import action
from tests.test_t4_5_chemins_differes import texte_sse
from tests.test_t4_7_rfc import evenements, preparer

PHRASE_BRUNO = ("Souviens-toi que notre Odoo est en version 18 et que le serveur "
                "s'appelle odoo.hydrosud.local.")
FICHE_ODOO = {"kind": "fait", "subject": "Odoo", "title": "Version d'Odoo",
              "content": "Odoo en version 18, serveur odoo.hydrosud.local"}


def _fiches_odoo():
    with get_sync_session() as s:
        return list(s.exec(select(MemoryCard).where(MemoryCard.title == "Version d'Odoo")))


async def test_souviens_toi_sans_accord_dit_que_la_demande_est_partie(client, monkeypatch):
    """Cas de Bruno : un appel au service a eu lieu avant la demande d'accord."""
    enregistrer_accord("llm", "openai", True, "3", [])
    envois: list[str] = []
    reponses = [_deux_outils(("upsert_memory_card", FICHE_ODOO)), texte_sse("C'est noté.")]
    async with httpx.AsyncClient(transport=httpx.MockTransport(_transport(reponses, envois))) as http:
        preparer(monkeypatch, http)
        ev = evenements(await client.post("/api/chat/send", json={
            "message": PHRASE_BRUNO, "include_memory": True, "stream": True}))
    accords = [e for e in ev if e.get("type") == "memory_consent_required"]
    assert len(accords) == 1, ev
    # La demande est partie une fois : l'écran doit pouvoir le dire.
    assert len(envois) == 1 and "odoo.hydrosud.local" in envois[0]
    assert accords[0]["demande_envoyee"] is True, accords
    # Le reste du contrat ne change pas : demande à renvoyer, rien d'écrit.
    assert accords[0]["message_id"] and not accords[0].get("demande_partie")
    assert _fiches_odoo() == []


async def test_accord_demande_avant_tout_envoi_reste_pas_encore_partie(client, monkeypatch):
    """Une fiche utile existe et l'accord manque : rien ne part au service,
    l'événement le dit (la carte garde « pas encore partie », qui est vrai)."""
    await memory_cards.ecrire(action())
    enregistrer_accord("llm", "openai", True, "3", [])
    envois: list[str] = []
    reponses = [texte_sse("Réponse.")]
    async with httpx.AsyncClient(transport=httpx.MockTransport(_transport(reponses, envois))) as http:
        preparer(monkeypatch, http)
        ev = evenements(await client.post("/api/chat/send", json={
            "message": "Aide-moi à rédiger.", "include_memory": True, "stream": True}))
    accords = [e for e in ev if e.get("type") == "memory_consent_required"]
    assert len(accords) == 1, ev
    assert envois == []
    assert accords[0]["demande_envoyee"] is False, accords


async def test_apres_accord_la_seconde_demande_ecrit_la_fiche(client, monkeypatch):
    """« Autoriser et envoyer » : l'accord est donné, la demande repart une
    seconde fois sous le même message, et la fiche peut alors être écrite."""
    enregistrer_accord("llm", "openai", True, "3", [])
    envois: list[str] = []
    reponses = [_deux_outils(("upsert_memory_card", FICHE_ODOO)),
                _deux_outils(("upsert_memory_card", FICHE_ODOO)), texte_sse("C'est noté.")]
    async with httpx.AsyncClient(transport=httpx.MockTransport(_transport(reponses, envois))) as http:
        preparer(monkeypatch, http)
        ev = evenements(await client.post("/api/chat/send", json={
            "message": PHRASE_BRUNO, "include_memory": True, "stream": True}))
        accord = next(e for e in ev if e.get("type") == "memory_consent_required")
        assert _fiches_odoo() == []
        enregistrer_accord("llm", "openai", True, "3", ["memory_cards_r2_v1"])
        ev2 = evenements(await client.post("/api/chat/send", json={
            "message": PHRASE_BRUNO, "include_memory": True, "stream": True,
            "conversation_id": accord["conversation_id"], "resume_message_id": accord["message_id"],
            "memory_card_grants": ["llm:openai"]}))
    assert not [e for e in ev2 if e.get("type") in ("memory_consent_required", "error")], ev2
    assert len(envois) == 3 and len(_fiches_odoo()) == 1


async def test_annuler_retire_le_message_sans_reponse_et_rien_d_autre(client, monkeypatch):
    """Karim (vague 4) : après « Annuler », le message sans réponse restait au
    rechargement, puis en double au renvoi. Seul le dernier message de la
    personne, sans suite, peut être retiré ; un message qui a une réponse, jamais."""
    await memory_cards.ecrire(action())
    enregistrer_accord("llm", "openai", True, "3", [])
    envois: list[str] = []
    reponses = [texte_sse("Réponse.")]
    async with httpx.AsyncClient(transport=httpx.MockTransport(_transport(reponses, envois))) as http:
        preparer(monkeypatch, http)
        ev = evenements(await client.post("/api/chat/send", json={
            "message": "Aide-moi à rédiger.", "include_memory": True, "stream": True}))
        accord = next(e for e in ev if e.get("type") == "memory_consent_required")
        conv, source = accord["conversation_id"], accord["message_id"]
        url = f"/api/chat/conversations/{conv}/messages"
        assert [m["id"] for m in (await client.get(url)).json()] == [source]
        rep = await client.delete(f"{url}/{source}/sans-reponse")
        assert rep.status_code == 200
        # Au rechargement, le fil est vide ; le renvoi n'y met qu'un message.
        assert (await client.get(url)).json() == []
        enregistrer_accord("llm", "openai", True, "3", ["memory_cards_r2_v1"])
        ev2 = evenements(await client.post("/api/chat/send", json={
            "message": "Aide-moi à rédiger.", "include_memory": True, "stream": True,
            "conversation_id": conv}))
        assert any(e.get("type") == "done" for e in ev2), ev2
        messages = (await client.get(url)).json()
        assert [m["role"] for m in messages] == ["user", "assistant"]
        # Un message qui a une suite ne se retire pas ; une réponse non plus.
        for m in messages:
            assert (await client.delete(f"{url}/{m['id']}/sans-reponse")).status_code == 409
        assert (await client.delete(f"/api/chat/conversations/autre/messages/{messages[0]['id']}/sans-reponse")).status_code == 404
        assert len((await client.get(url)).json()) == 2


# Point 2 (Hélène, vague 4) : « À quelle heure j'ai créé la tâche des Martin ? »
# donnait 0 h 15 pour 1 h 15 : l'outil des tâches rendait l'instant UTC sans fuseau.

import json  # noqa: E402
import time  # noqa: E402
from datetime import datetime  # noqa: E402

import pytest  # noqa: E402
from app.models.entities import Task  # noqa: E402


@pytest.fixture
def paris(monkeypatch):
    monkeypatch.setenv("TZ", "Europe/Paris")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


async def test_l_outil_des_taches_donne_l_heure_locale_au_modele(db_session, paris):
    from app.services.outils_metier import executer_outil_metier

    db_session.add(Task(title="Relancer les Martin", status="todo", priority="medium",
                        due_date=datetime(2026, 12, 15), created_at=datetime(2026, 12, 8, 0, 15),
                        updated_at=datetime(2026, 12, 8, 0, 15), completed_at=datetime(2026, 12, 8, 0, 20)))
    await db_session.commit()
    rendu = json.loads(await executer_outil_metier("list_tasks", {}, db_session, None))
    tache = next(t for t in rendu["tasks"] if t["title"] == "Relancer les Martin")
    # 0 h 15 UTC = 1 h 15 à Manosque, fuseau dit.
    assert tache["created_at"] == "2026-12-08T01:15:00+01:00"
    assert tache["updated_at"] == "2026-12-08T01:15:00+01:00"
    assert tache["completed_at"] == "2026-12-08T01:20:00+01:00"
    # L'échéance est une date civile : elle ne bouge pas.
    assert tache["due_date"] == "2026-12-15T00:00:00"


async def test_la_route_des_taches_rend_un_instant_avec_son_fuseau(client, paris):
    rep = await client.post("/api/tasks", json={"title": "Appeler le notaire"})
    assert rep.status_code in (200, 201), rep.text
    cree = rep.json()["created_at"]
    assert cree.endswith("+01:00"), cree
    lue = next(t for t in (await client.get("/api/tasks")).json() if t["title"] == "Appeler le notaire")
    assert lue["created_at"] == cree
