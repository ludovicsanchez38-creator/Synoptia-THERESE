from pathlib import Path

from app.services import qdrant
from qdrant_client import QdrantClient
from qdrant_client.models import Distance, PointStruct, VectorParams

NOM_FICTIF = "Coordonnées fictives Néflier-2026"
COURRIEL_FICTIF = "neflier@example.invalid"


def test_les_coordonnees_des_fiches_restent_utilisables_sans_charge_en_clair(monkeypatch, tmp_path):
    collection = "memoire-test"
    monkeypatch.setattr(qdrant.settings, "qdrant_path", tmp_path)
    monkeypatch.setattr(qdrant.settings, "qdrant_collection", collection)
    monkeypatch.setattr(qdrant, "_projets_des_contacts", lambda: {})
    monkeypatch.setattr(qdrant, "embed_text", lambda _: [1.0, 0.0])
    monkeypatch.setattr(qdrant, "embed_texts", lambda textes: [[1.0, 0.0] for _ in textes])
    stockage = Path(tmp_path) / "collection" / collection / "storage.sqlite"

    client = QdrantClient(path=str(tmp_path))
    client.create_collection(collection, vectors_config=VectorParams(size=2, distance=Distance.COSINE))
    historique = {
        "type": "contact", "entity_id": "fiche-A", "scope": "project", "scope_id": "projet-A",
        "text": NOM_FICTIF, "name": NOM_FICTIF, "email": COURRIEL_FICTIF,
    }
    client.upsert(collection, [PointStruct(id=1, vector=[1.0, 0.0], payload=historique)])
    client.close()
    assert COURRIEL_FICTIF.encode() in stockage.read_bytes()

    service = object.__new__(qdrant.QdrantService)
    try:
        service.add_memory(NOM_FICTIF, "contact", "fiche-B", {**historique, "entity_id": "fiche-B"})
        service.add_memories([
            {
                "text": NOM_FICTIF, "memory_type": "contact", "entity_id": "fiche-C",
                "metadata": {**historique, "entity_id": "fiche-C", "scope_id": "projet-C"},
            },
            {"text": "texte de contrôle", "memory_type": "file", "entity_id": "fichier"},
        ])
        points, _ = service.client.scroll(collection, limit=10)
        charges = {p.payload["entity_id"]: p.payload for p in points}
        assert charges["fichier"]["text"] == "texte de contrôle"
        for fiche in ("fiche-A", "fiche-B", "fiche-C"):
            assert NOM_FICTIF not in str(charges[fiche])
            assert COURRIEL_FICTIF not in str(charges[fiche])
        assert COURRIEL_FICTIF.encode() not in stockage.read_bytes()

        hits = service.search("témoin", ["contact"], scope="project", scope_id="projet-A", include_global=False)
        assert {hit["entity_id"] for hit in hits} == {"fiche-A", "fiche-B"}
        assert all(hit["text"] == NOM_FICTIF and hit["metadata"]["email"] == COURRIEL_FICTIF for hit in hits)
    finally:
        service.close()
