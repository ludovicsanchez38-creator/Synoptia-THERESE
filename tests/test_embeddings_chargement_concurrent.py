"""Le préchargement et la première pièce jointe partagent le même modèle."""

import asyncio
import sys
from threading import Event
from types import ModuleType, SimpleNamespace

import pytest
from app.services import embeddings


@pytest.fixture
def modele_a_froid(monkeypatch):
    monkeypatch.setattr(embeddings.EmbeddingsService, "_instance", None)
    service = embeddings.EmbeddingsService()
    monkeypatch.setattr(embeddings, "get_embeddings_service", lambda: service)
    module = ModuleType("sentence_transformers")
    monkeypatch.setitem(sys.modules, "sentence_transformers", module)
    return module


@pytest.mark.asyncio
async def test_indexation_pendant_le_prechargement(modele_a_froid):
    prechargement_entame = Event()
    terminer_prechargement = Event()
    indexation_entamee = Event()
    constructions = []

    class Modele:
        def __init__(self, *args, **kwargs):
            constructions.append(self)
            if len(constructions) == 1:
                prechargement_entame.set()
                assert terminer_prechargement.wait(10)

        def get_sentence_embedding_dimension(self):
            return 768

        def encode(self, textes, *, convert_to_numpy):
            return SimpleNamespace(tolist=lambda: [[1.0] * 768 for _ in textes])

    def indexer_piece():
        indexation_entamee.set()
        return embeddings.embed_texts(["La référence du devis est Corail-8462."])

    modele_a_froid.SentenceTransformer = Modele
    prechargement = asyncio.create_task(embeddings.preload_embedding_model())
    indexation = None
    try:
        assert await asyncio.to_thread(prechargement_entame.wait, 5)
        indexation = asyncio.create_task(asyncio.to_thread(indexer_piece))
        assert await asyncio.to_thread(indexation_entamee.wait, 5)
        # Laisser le fil d'indexation tenter le chargement avant de libérer
        # le premier constructeur. Sans partage, le deuxième termine seul.
        await asyncio.wait({indexation}, timeout=1)
    finally:
        terminer_prechargement.set()
        await prechargement
        if indexation is not None:
            vecteurs = await indexation

    assert len(constructions) == 1
    assert vecteurs == [[1.0] * 768]


def test_le_chargement_peut_reprendre_apres_un_echec(modele_a_froid):
    tentatives = 0

    class Modele:
        def __init__(self, *args, **kwargs):
            nonlocal tentatives
            tentatives += 1
            if tentatives == 1:
                raise OSError("Modèle temporairement indisponible")

        def get_sentence_embedding_dimension(self):
            return 768

    modele_a_froid.SentenceTransformer = Modele
    service = embeddings.get_embeddings_service()
    with pytest.raises(OSError, match="temporairement indisponible"):
        service.get_dimension()
    assert service.get_dimension() == 768
    assert service.get_dimension() == 768
    assert tentatives == 2
