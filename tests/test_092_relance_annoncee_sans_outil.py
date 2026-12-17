"""0.92, troisième vague de personas (relance annoncée, jamais proposée).

Constat (Mistral, une fois sur deux) : « Range tout ça et rappelle-moi de le
relancer dans une semaine ». Le modèle appelle create_contact et
create_project, puis écrit « J'ajoute maintenant la tâche de relance » sans
appeler create_task. Deux cartes, aucune tâche, aucune phrase.

Deux causes dans le moteur :
- la demande de rappel (« rappelle-moi ») n'était pas reconnue comme une
  demande de tâche : la carte du contact partait aussitôt, sans attendre la
  tâche liée, et une tâche appelée au tour suivant était perdue (garde
  BUG-121) ;
- quand le modèle annonçait la tâche sans l'appeler, rien ne la reprenait.

Attendu : le moteur redemande une fois la tâche au modèle, avec ce seul
outil ; la tâche arrive après le oui sur le contact. Si le modèle ne
l'appelle toujours pas, une phrase vraie le dit.

Données inventées : un menuisier fictif, une date fixe.
"""

import json

import httpx
import pytest
from app.routers import chat
from app.services.llm import LLMService
from app.services.providers.base import LLMConfig, LLMProvider
from app.services.providers.synthetic import SyntheticProvider

from tests.test_chat_contact_puis_tache import flux_outils
from tests.test_chat_tool_confirmation import _parse_chunks

DEMANDE = (
    "Je sors d'un rendez-vous avec Paul Ferrier de la menuiserie Ferrier, intéressé par une formation "
    "à 3 600 € HT. Range tout ça et rappelle-moi de le relancer dans une semaine."
)
SANS_RAPPEL = (
    "Je sors d'un rendez-vous avec Paul Ferrier de la menuiserie Ferrier, intéressé par une formation "
    "à 3 600 € HT. Range tout ça."
)
CONTACT = {"first_name": "Paul", "last_name": "Ferrier", "company": "Menuiserie Ferrier"}
PROJET = {"name": "Formation Menuiserie Ferrier", "budget": 3600, "status": "active"}
TACHE = {"title": "Relancer Paul Ferrier", "due_date": "2026-12-23T09:00:00", "lier_au_contact_en_attente": True}
ANNONCE = "J'ajoute maintenant la tâche de relance (dans une semaine) et une fiche mémoire."


def flux_texte(texte: str) -> str:
    blocs = [{"choices": [{"delta": {"content": texte}}]}, {"choices": [{"delta": {}, "finish_reason": "stop"}]}]
    return "".join(f"data: {json.dumps(bloc)}\n\n" for bloc in blocs)


def sse(texte: str) -> httpx.Response:
    return httpx.Response(200, text=texte, headers={"Content-Type": "text/event-stream"})


async def _jouer(client, monkeypatch, demande, reponses):
    """Joue la demande ; `reponses` donne le flux de chaque appel au modèle, dans l'ordre."""
    appels: list[dict] = []

    def simuler(requete):
        appels.append(json.loads(requete.content))
        rang = len(appels) - 1
        return sse(reponses[rang] if rang < len(reponses) else flux_texte("C'est noté."))

    assert (await client.post("/api/consents", json={
        "purpose": "llm", "provider": "synthetic", "granted": True,
        "text_version": "3", "data_categories": ["messages", "contexte utile"],
    })).status_code == 200
    assert (await client.post("/api/config/preferences", json={
        "key": "auto_extract_entities", "value": False, "category": "memory",
    })).status_code == 200
    transport = httpx.AsyncClient(transport=httpx.MockTransport(simuler))
    config = LLMConfig(LLMProvider.SYNTHETIC, "syn:large:text", api_key="identifiant-fictif-de-recette")
    service = LLMService(config)
    service._provider = SyntheticProvider(config, client=transport)
    monkeypatch.setattr(chat, "get_llm_service", lambda: service)
    reponse = await client.post("/api/chat/send", json={"message": demande, "include_memory": False, "stream": True})
    await transport.aclose()
    evenements = _parse_chunks(reponse.text.splitlines())
    cartes = {e["confirmation"]["tool_name"]: e for e in evenements if e["type"] == "confirmation_required"}
    texte = "".join(e["content"] for e in evenements if e["type"] == "text")
    return appels, cartes, texte


async def _oui_contact_puis_tache(client, cartes):
    fil = cartes["create_contact"]["conversation_id"]
    oui_contact = await client.post("/api/chat/confirm-tool", json={
        "confirmation_id": cartes["create_contact"]["confirmation"]["confirmation_id"],
        "approved": True, "conversation_id": fil,
    })
    assert oui_contact.status_code == 200, oui_contact.text
    contact, = (await client.get("/api/memory/contacts")).json()
    suite = oui_contact.json().get("confirmation")
    assert suite is not None, "aucune carte de tâche après le oui sur le contact"
    assert suite["tool_name"] == "create_task"
    oui_tache = await client.post("/api/chat/confirm-tool", json={
        "confirmation_id": suite["confirmation_id"], "approved": True, "conversation_id": fil,
    })
    assert oui_tache.status_code == 200, oui_tache.text
    tache, = (await client.get("/api/tasks/")).json()
    assert tache["title"] == "Relancer Paul Ferrier"
    assert tache["contact_id"] == contact["id"]
    assert tache["due_date"].startswith("2026-12-23")


def _noms_offerts(appel: dict) -> set[str]:
    return {o.get("function", o)["name"] for o in appel.get("tools") or []}


@pytest.mark.asyncio
async def test_tache_annoncee_sans_appel_est_redemandee_puis_proposee(client, monkeypatch):
    appels, cartes, texte = await _jouer(client, monkeypatch, DEMANDE, [
        flux_outils(LLMProvider.SYNTHETIC, [("create_contact", CONTACT), ("create_project", PROJET)]),
        flux_texte(ANNONCE),
        flux_outils(LLMProvider.SYNTHETIC, [("create_task", TACHE)]),
    ])
    assert set(cartes) == {"create_contact", "create_project"}, list(cartes)
    # La relance unique n'offre que l'outil de tâche.
    assert len(appels) == 3, len(appels)
    assert _noms_offerts(appels[2]) == {"create_task"}
    assert "après ton accord sur le contact" in texte, texte
    await _oui_contact_puis_tache(client, cartes)


@pytest.mark.asyncio
async def test_tache_toujours_absente_apres_la_relance_se_dit(client, monkeypatch):
    appels, cartes, texte = await _jouer(client, monkeypatch, DEMANDE, [
        flux_outils(LLMProvider.SYNTHETIC, [("create_contact", CONTACT), ("create_project", PROJET)]),
        flux_texte(ANNONCE),
        flux_texte("La tâche est ajoutée."),
    ])
    assert set(cartes) == {"create_contact", "create_project"}, list(cartes)
    assert len(appels) == 3, len(appels)
    assert "Je n'ai pas pu préparer la tâche de rappel demandée" in texte, texte
    # Le texte de la relance ratée ne s'affiche pas.
    assert "La tâche est ajoutée." not in texte


@pytest.mark.asyncio
async def test_tache_appelee_au_tour_suivant_n_est_pas_perdue(client, monkeypatch):
    # Piste n° 8 : la tâche n'arrive qu'à la suite, après la carte du contact.
    appels, cartes, texte = await _jouer(client, monkeypatch, DEMANDE, [
        flux_outils(LLMProvider.SYNTHETIC, [("create_contact", CONTACT), ("create_project", PROJET)]),
        flux_outils(LLMProvider.SYNTHETIC, [("create_task", TACHE)]),
        flux_texte("Le contact, le projet et la relance attendent ta confirmation."),
    ])
    assert set(cartes) == {"create_contact", "create_project"}, list(cartes)
    resultats = json.dumps(appels[1]["messages"], ensure_ascii=False)
    assert "prépare maintenant create_task" in resultats
    await _oui_contact_puis_tache(client, cartes)


@pytest.mark.asyncio
async def test_sans_demande_de_rappel_aucune_relance(client, monkeypatch):
    appels, cartes, texte = await _jouer(client, monkeypatch, SANS_RAPPEL, [
        flux_outils(LLMProvider.SYNTHETIC, [("create_contact", CONTACT), ("create_project", PROJET)]),
        flux_texte("Le contact et le projet attendent ta confirmation."),
    ])
    assert set(cartes) == {"create_contact", "create_project"}, list(cartes)
    assert len(appels) == 2, len(appels)
    assert "rappel" not in texte.lower()
    oui = await client.post("/api/chat/confirm-tool", json={
        "confirmation_id": cartes["create_contact"]["confirmation"]["confirmation_id"],
        "approved": True, "conversation_id": cartes["create_contact"]["conversation_id"],
    })
    assert oui.status_code == 200, oui.text
    assert oui.json().get("confirmation") is None
