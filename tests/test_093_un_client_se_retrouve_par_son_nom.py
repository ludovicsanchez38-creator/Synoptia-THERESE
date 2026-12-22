"""0.93 (Plateau, passe 7) : dans un carnet de trois cents fiches, « Véronique Turrel » tapée en entier sortait derrière cinquante
Véronique et autres Turrel, puis du résultat ; l'écran disait « Aucun contact ne correspond ». Données inventées."""
from unittest.mock import AsyncMock

from app.models.entities import Contact


async def test_le_nom_exact_passe_devant_les_ressemblances(client, db_session, monkeypatch):
    fiches = [Contact(first_name="Véronique", last_name=f"Voisine{k}") for k in range(40)]
    elle = Contact(first_name="Véronique", last_name="Turrel")
    db_session.add_all([*fiches, elle])
    await db_session.commit()

    class _Index:
        async_search = AsyncMock(return_value=[{"entity_id": f.id, "type": "contact", "score": 0.7} for f in fiches])

    monkeypatch.setattr("app.routers.memory.get_qdrant_service", lambda: _Index())
    lu = (await client.post("/api/memory/search", json={"query": "veronique turrel", "entity_types": ["contact"], "limit": 20})).json()
    assert lu["results"][0]["id"] == elle.id and lu["results"][0]["score"] == 1.0


async def test_un_nom_deja_trouve_par_le_sens_remonte_aussi(client, db_session, monkeypatch):
    a, b = Contact(company="Taxi du Lac"), Contact(company="Taxi du Lac Bleu et Fils", notes="Taxi")
    db_session.add_all([a, b])
    await db_session.commit()

    class _Index:
        async_search = AsyncMock(return_value=[{"entity_id": b.id, "type": "contact", "score": 0.9}, {"entity_id": a.id, "type": "contact", "score": 0.6}])

    monkeypatch.setattr("app.routers.memory.get_qdrant_service", lambda: _Index())
    lu = (await client.post("/api/memory/search", json={"query": "Taxi du Lac", "entity_types": ["contact"]})).json()
    assert {r["score"] for r in lu["results"]} == {1.0}
