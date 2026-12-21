"""Une tâche que le modèle n'appelle qu'au tour suivant ne se perd pas en silence.

Piste laissée par la 0.92 (n° 8) : une action en attente de confirmation arrête
la chaîne d'outils (BUG-121). Une tâche appelée seulement ensuite disparaissait
sans carte et sans phrase. La 0.92 a réglé le cas « rappelle-moi » avec un
contact ; restaient les autres formulations et les autres premières cartes.

Données inventées : un menuisier fictif, une date fixe.
"""

import pytest
from app.services.providers.base import LLMProvider

from tests.test_092_relance_annoncee_sans_outil import CONTACT, PROJET, _jouer, flux_texte
from tests.test_chat_contact_puis_tache import flux_outils

TACHE = {"title": "Appeler Paul Ferrier", "due_date": "2026-12-28T09:00:00"}


async def _confirmer(client, evenement):
    reponse = await client.post("/api/chat/confirm-tool", json={
        "confirmation_id": evenement["confirmation"]["confirmation_id"], "approved": True,
        "conversation_id": evenement["conversation_id"],
    })
    assert reponse.status_code == 200, reponse.text
    return reponse.json()


@pytest.mark.parametrize(("demande", "premier", "arguments"), [
    ("Crée la fiche de Paul Ferrier et note qu'il faut l'appeler lundi.", "create_contact", CONTACT),
    ("Ouvre un projet pour la formation de la menuiserie Ferrier et note qu'il faut l'appeler lundi.",
     "create_project", PROJET),
    ("Crée le projet de la menuiserie Ferrier, puis la tâche « Appeler Paul Ferrier » pour lundi.",
     "create_project", PROJET),
])
async def test_la_tache_du_second_tour_a_sa_carte(client, monkeypatch, demande, premier, arguments):
    appels, cartes, texte = await _jouer(client, monkeypatch, demande, [
        flux_outils(LLMProvider.SYNTHETIC, [(premier, arguments)]),
        flux_outils(LLMProvider.SYNTHETIC, [("create_task", TACHE)]),
        flux_texte("Tout attend ta confirmation."),
    ])
    assert premier in cartes, list(cartes)
    oui = await _confirmer(client, cartes[premier])
    carte = cartes.get("create_task") or (
        {"confirmation": oui["confirmation"], "conversation_id": cartes[premier]["conversation_id"]}
        if oui.get("confirmation") else None
    )
    assert carte is not None, f"tâche perdue ; texte : {texte!r} ; appels : {len(appels)}"
    await _confirmer(client, carte)
    tache, = (await client.get("/api/tasks/")).json()
    assert tache["title"] == "Appeler Paul Ferrier"


async def test_une_seconde_action_identique_ne_cree_pas_de_seconde_carte(client, monkeypatch):
    """BUG-121 tient : un modèle qui répète la même tâche n'a qu'une carte."""
    _, cartes, _ = await _jouer(client, monkeypatch, "Crée la tâche « Appeler Paul Ferrier » pour lundi.", [
        flux_outils(LLMProvider.SYNTHETIC, [("create_task", TACHE)]),
        flux_outils(LLMProvider.SYNTHETIC, [("create_task", TACHE)]),
        flux_outils(LLMProvider.SYNTHETIC, [("create_task", TACHE)]),
    ])
    fil = cartes["create_task"]["conversation_id"]
    en_attente = (await client.get(f"/api/chat/conversations/{fil}/confirmations")).json()["confirmations"]
    assert [c["tool_name"] for c in en_attente] == ["create_task"]


async def test_la_tache_liee_au_contact_attend_le_oui_sur_le_contact(client, monkeypatch):
    """Le modèle lie la tâche au contact, un tour trop tard : une seule carte, puis la suivante."""
    _, cartes, texte = await _jouer(client, monkeypatch, "Crée la fiche de Paul Ferrier et note qu'il faut l'appeler lundi.", [
        flux_outils(LLMProvider.SYNTHETIC, [("create_contact", CONTACT)]),
        flux_outils(LLMProvider.SYNTHETIC, [("create_task", TACHE | {"lier_au_contact_en_attente": True})]),
        flux_texte("C'est prêt."),
    ])
    assert set(cartes) == {"create_contact"}
    assert "après ton accord sur le contact" in texte
    suite = (await _confirmer(client, cartes["create_contact"]))["confirmation"]
    await _confirmer(client, {"confirmation": suite, "conversation_id": cartes["create_contact"]["conversation_id"]})
    tache, = (await client.get("/api/tasks/")).json()
    contact, = (await client.get("/api/memory/contacts")).json()
    assert tache["contact_id"] == contact["id"]


async def test_un_modele_qui_varie_ses_taches_s_arrete_apres_un_tour(client, monkeypatch):
    """Un modèle faible qui invente une tâche par tour n'empile pas les cartes."""
    def tache(n):
        return flux_outils(LLMProvider.SYNTHETIC, [("create_task", TACHE | {"title": f"Appeler, version {n}"})])
    appels, cartes, _ = await _jouer(client, monkeypatch, "Ouvre le projet Ferrier et pense à l'appel de lundi.", [
        flux_outils(LLMProvider.SYNTHETIC, [("create_project", PROJET)]), *(tache(n) for n in range(6)),
    ])
    fil = cartes["create_project"]["conversation_id"]
    en_attente = (await client.get(f"/api/chat/conversations/{fil}/confirmations")).json()["confirmations"]
    assert sorted(c["tool_name"] for c in en_attente) == ["create_project", "create_task"]
    assert len(appels) == 3
