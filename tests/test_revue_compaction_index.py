"""La compaction de l’index s’effectue hors client et peut reprendre."""

import sqlite3
from types import SimpleNamespace

from app.services import qdrant
from qdrant_client import QdrantClient
from qdrant_client.models import Distance, PointStruct, VectorParams


def test_une_compaction_verrouillee_reprend_au_redemarrage(tmp_path, monkeypatch):
    collection = "contacts-revue"
    courriel = "fictif@example.invalid"
    client = QdrantClient(path=str(tmp_path))
    try:
        client.create_collection(collection, vectors_config=VectorParams(size=2, distance=Distance.COSINE))
        client.upsert(collection, [PointStruct(id=1, vector=[1.0, 0.0], payload={
            "type": "contact", "entity_id": "contact-revue", "text": "Fiche fictive", "email": courriel,
        })])
    finally:
        client.close()

    monkeypatch.setattr(qdrant.settings, "qdrant_path", tmp_path)
    monkeypatch.setattr(qdrant.settings, "qdrant_collection", collection)
    monkeypatch.setattr(qdrant, "_projets_des_contacts", lambda: {})
    stockage = tmp_path / "collection" / collection / "storage.sqlite"
    temoin = stockage.with_name(".charges-contacts-chiffrees-v1")
    assert courriel.encode() in stockage.read_bytes()
    etapes = []
    clients = []

    class ClientObserve(QdrantClient):
        def __init__(self, path):
            super().__init__(path=path)
            clients.append(self)

        def close(self):
            etapes.append("fermeture")
            super().close()

    class CompactionVerrouillee:
        def execute(self, commande):
            assert commande == "VACUUM"
            etapes.append("compaction")
            raise sqlite3.OperationalError("database is locked")

        def close(self):
            pass

    monkeypatch.setattr(qdrant, "QdrantClient", ClientObserve)
    service = object.__new__(qdrant.QdrantService)
    with monkeypatch.context() as temporaire:
        temporaire.setattr(qdrant, "sqlite3", SimpleNamespace(
            connect=lambda *args, **kwargs: CompactionVerrouillee(),
            OperationalError=sqlite3.OperationalError,
        ))
        try:
            points, _ = service.client.scroll(collection)
            assert len(points) == 1
            charge = points[0].payload
            assert charge is not None and charge["entity_id"] == "contact-revue"
            assert courriel not in str(charge)
            assert etapes == ["fermeture", "compaction"]
            assert not temoin.exists()
        finally:
            service.close()

    try:
        points, _ = service.client.scroll(collection)
        assert len(points) == 1
        assert points[0].payload == charge
        assert temoin.is_file()
        assert courriel.encode() not in stockage.read_bytes()
    finally:
        service.close()
