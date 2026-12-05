"""0.90 (ajout de Ludo du 05/12/2026) : épingler une conversation.

Une conversation épinglée reste en tête des fils de la barre de gauche :
la liste du moteur la rend d'abord, et épingler n'avance pas sa date (sinon
la désépingler la ferait remonter parmi les fils récents).
"""

import pytest


async def _creer(client, titre: str) -> dict:
    reponse = await client.post("/api/chat/conversations", json={"title": titre})
    assert reponse.status_code == 200, reponse.text
    return reponse.json()


@pytest.mark.asyncio
async def test_une_conversation_epinglee_passe_en_tete_de_la_liste(client):
    ancienne = await _creer(client, "Suivi Orion")
    await _creer(client, "Devis Atelier")
    recente = await _creer(client, "Relance Martin")

    reponse = await client.patch(f"/api/chat/conversations/{ancienne['id']}/epingle", json={"epinglee": True})
    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["pinned_at"] is not None

    ids = [c["id"] for c in (await client.get("/api/chat/conversations")).json()]
    assert ids[0] == ancienne["id"], "la conversation épinglée vient en tête"
    assert ids[1] == recente["id"], "les autres restent du plus récent au plus ancien"


@pytest.mark.asyncio
async def test_epingler_ne_change_pas_la_date_de_la_conversation(client):
    creee = await _creer(client, "Suivi Orion")

    epinglee = (await client.patch(f"/api/chat/conversations/{creee['id']}/epingle", json={"epinglee": True})).json()
    assert epinglee["updated_at"] == creee["updated_at"]

    desepinglee = (await client.patch(f"/api/chat/conversations/{creee['id']}/epingle", json={"epinglee": False})).json()
    assert desepinglee["pinned_at"] is None
    assert desepinglee["updated_at"] == creee["updated_at"]


@pytest.mark.asyncio
async def test_epingler_deux_fois_garde_la_premiere_date(client):
    creee = await _creer(client, "Suivi Orion")
    premiere = (await client.patch(f"/api/chat/conversations/{creee['id']}/epingle", json={"epinglee": True})).json()
    seconde = (await client.patch(f"/api/chat/conversations/{creee['id']}/epingle", json={"epinglee": True})).json()
    assert seconde["pinned_at"] == premiere["pinned_at"]


@pytest.mark.asyncio
async def test_le_dernier_epingle_vient_en_tete_des_epingles(client):
    a = await _creer(client, "A")
    b = await _creer(client, "B")
    await client.patch(f"/api/chat/conversations/{a['id']}/epingle", json={"epinglee": True})
    await client.patch(f"/api/chat/conversations/{b['id']}/epingle", json={"epinglee": True})

    ids = [c["id"] for c in (await client.get("/api/chat/conversations")).json()]
    assert ids[:2] == [b["id"], a["id"]]


@pytest.mark.asyncio
async def test_epingler_une_conversation_inconnue_rend_404(client):
    reponse = await client.patch("/api/chat/conversations/inconnue/epingle", json={"epinglee": True})
    assert reponse.status_code == 404
