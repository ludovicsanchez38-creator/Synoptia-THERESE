"""
THÉRÈSE v2 - Embeddings Service

Generates embeddings for semantic search using sentence-transformers.
"""

import asyncio
import logging
import time
from concurrent.futures import Future
from functools import lru_cache
from threading import Lock
from typing import TYPE_CHECKING, Any, Sequence

from app.config import settings

if TYPE_CHECKING:
    from sentence_transformers import SentenceTransformer

logger = logging.getLogger(__name__)

# B-1337 : le code distant d'un modèle s'exécute avec les droits de
# l'utilisateur. Seul le modèle par défaut a une révision auditée (cycle 15,
# docs/SECURITE-DEPENDANCES-CYCLE15.md) : modèle et code y sont épinglés, le
# code de nomic-ai/nomic-bert-2048 vivant dans un autre dépôt (code_revision).
_REVISIONS_AUDITEES: dict[str, tuple[str, str]] = {
    "nomic-ai/nomic-embed-text-v1.5": (
        "e9b6763023c676ca8431644204f50c2b100d9aab",  # modèle
        "7710840340a098cfb869c4f65e87cf2b1b70caca",  # code (nomic-bert-2048)
    ),
}


#: Textes encodés d'affilée avant de rendre le verrou.
_LOT = 32


def _options_de_chargement(nom_modele: str) -> dict[str, Any]:
    """Révisions épinglées du modèle audité ; aucun code distant pour un autre."""
    revisions = _REVISIONS_AUDITEES.get(nom_modele)
    if revisions is None:
        logger.warning(
            "Modèle d'embeddings sans révision auditée (%s) : chargé sans code distant",
            nom_modele,
        )
        return {"trust_remote_code": False}
    revision_modele, revision_code = revisions
    return {
        "trust_remote_code": True,
        "revision": revision_modele,
        "model_kwargs": {"code_revision": revision_code},
        "config_kwargs": {"code_revision": revision_code},
    }


class EmbeddingsService:
    """Service for generating text embeddings."""

    _instance: "EmbeddingsService | None" = None
    _model: "SentenceTransformer | None" = None
    _verrou_initialisation = Lock()
    _chargement: tuple[float, Future[bool]] | None = None
    # 0.93 (Plateau, passe 9) : le modèle agrandit ses tables de position au premier texte plus long que les précédents. Deux fils
    # qui encodent alors en même temps se les partagent à moitié écrites, et l'un tombe (« size of tensor a must match… »).
    _verrou_d_encodage = Lock()

    async def attendre_chargement_en_cours(self, delai: float) -> None:
        """Ne pas empiler un fil de recherche par envoi derrière un modèle bloqué."""
        chargement = self._chargement
        if chargement is None:
            return
        debut, fin = chargement
        restant = delai - (time.monotonic() - debut)
        if restant <= 0:
            raise TimeoutError
        async with asyncio.timeout(restant):
            # Un départ ou un délai dépassé ne doit pas annuler l'attente des autres.
            if not await asyncio.shield(asyncio.wrap_future(fin)):
                raise RuntimeError("Chargement de la mémoire indisponible")

    def __new__(cls) -> "EmbeddingsService":
        """Singleton pattern for embedding model."""
        if cls._instance is None:
            with cls._verrou_initialisation:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
        return cls._instance

    @property
    def model(self) -> "SentenceTransformer":
        """Lazy load the embedding model.

        US-016 : l'import de sentence_transformers (qui tire torch, plusieurs
        secondes + centaines de Mo) est différé ICI - importer le module
        embeddings ne coûte plus rien tant qu'on n'embedde pas.
        """
        # Le préchargement et la première indexation tournent dans des fils
        # distincts. La première indexation attend le chargement déjà engagé.
        with self._verrou_initialisation:
            if self._model is None:
                fin: Future[bool] = Future()
                self._chargement = time.monotonic(), fin
                try:
                    from sentence_transformers import SentenceTransformer

                    logger.info(f"Loading embedding model: {settings.embedding_model}")
                    self._model = SentenceTransformer(
                        settings.embedding_model,
                        device="cpu",  # Force CPU : MPS (Metal) crash silencieusement sur certains Mac (M4 Max)
                        **_options_de_chargement(settings.embedding_model),
                    )
                    logger.info("Embedding model loaded successfully")
                finally:
                    fin.set_result(self._model is not None)
                    self._chargement = None
            return self._model

    def embed_text(self, text: str) -> list[float]:
        """
        Generate embedding for a single text.

        Args:
            text: Text to embed

        Returns:
            Embedding vector as list of floats
        """
        modele = self.model
        with self._verrou_d_encodage:
            embedding = modele.encode(text, convert_to_numpy=True)
        return embedding.tolist()

    def embed_texts(self, texts: Sequence[str]) -> list[list[float]]:
        """
        Generate embeddings for multiple texts.

        Args:
            texts: Texts to embed

        Returns:
            List of embedding vectors
        """
        modele, tous = self.model, list(texts)
        rendus: list[list[float]] = []
        # Par petits lots : une longue indexation laisse passer entre deux la recherche d'un message.
        for debut in range(0, len(tous), _LOT):
            with self._verrou_d_encodage:
                rendus += modele.encode(tous[debut:debut + _LOT], convert_to_numpy=True).tolist()
        return rendus

    def get_dimension(self) -> int:
        """Get the embedding dimension."""
        return self.model.get_sentence_embedding_dimension()


@lru_cache
def get_embeddings_service() -> EmbeddingsService:
    """Get cached embeddings service instance."""
    return EmbeddingsService()


# Convenience functions (synchronous)
def embed_text(text: str) -> list[float]:
    """Generate embedding for a single text."""
    return get_embeddings_service().embed_text(text)


def embed_texts(texts: Sequence[str]) -> list[list[float]]:
    """Generate embeddings for multiple texts."""
    return get_embeddings_service().embed_texts(texts)


# Async convenience functions (Sprint 2 - PERF-2.5)
async def embed_text_async(text: str) -> list[float]:
    """
    Generate embedding for a single text asynchronously.

    Uses asyncio.to_thread to avoid blocking the event loop
    since SentenceTransformer.encode() is CPU-bound.
    """
    service = get_embeddings_service()
    return await asyncio.to_thread(service.embed_text, text)


async def embed_texts_async(texts: Sequence[str]) -> list[list[float]]:
    """
    Generate embeddings for multiple texts asynchronously.

    Uses asyncio.to_thread to avoid blocking the event loop
    since SentenceTransformer.encode() is CPU-bound.
    """
    service = get_embeddings_service()
    return await asyncio.to_thread(service.embed_texts, texts)


async def preload_embedding_model() -> None:
    """
    Pre-charge le modele d'embeddings au demarrage de l'application.

    Evite le blocage de 5-10s lors du premier appel utilisateur.
    Utilise asyncio.to_thread car le chargement est CPU-bound.
    """
    def _load():
        service = get_embeddings_service()
        return service.get_dimension()

    dim = await asyncio.to_thread(_load)
    logger.info(f"Embedding model pre-loaded (dimension={dim})")
