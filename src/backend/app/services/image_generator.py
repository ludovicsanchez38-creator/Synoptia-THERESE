"""Génération d’images avec le fournisseur choisi dans THÉRÈSE."""

import asyncio
import base64
import json
import logging
import os
import re
import uuid
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Literal, TypedDict

import httpx
from app.services.consentements import exiger_accord
from app.services.envoi_fournisseur import (
    TransportAvecAccord,
    appeler_avec_accord,
    client_http_avec_accord,
)
from app.services.error_handler import ErrorCode, TheresError

logger = logging.getLogger(__name__)

# B-036 : forme d'un identifiant d'image, telle que `_save_image` la produit
# (`str(uuid.uuid4())[:8]`). Tout le reste est refusé AVANT le moindre glob.
IMAGE_ID_PATTERN = re.compile(r"^[0-9a-f]{8}$")


def _get_api_key_from_db(provider: str) -> str | None:
    """
    Load API key from database (Preferences table) et la déchiffrer.
    Falls back to environment variable if DB not available.

    US-014 : la base est chiffrée SQLCipher au repos. On passe par db_connect
    (qui pose la clé SQLCipher si nécessaire) au lieu d'une connexion SQLite
    standard, sinon la lecture échoue silencieusement (« file is not a
    database ») et toute génération d'image renvoie « clé non configurée ».
    """
    try:
        from contextlib import closing

        from app.config import settings
        from app.models.database import db_connect
        from app.services.encryption import get_encryption_service

        with closing(db_connect(settings.db_path)) as conn:
            cursor = conn.execute(
                "SELECT value FROM preferences WHERE key = ?",
                (f"{provider}_api_key",),
            )
            row = cursor.fetchone()
            if row and row[0]:
                value = row[0]
                encryption = get_encryption_service()
                if encryption.is_encrypted(value):
                    try:
                        value = encryption.decrypt(value)
                    except Exception as dec_err:
                        logger.error(f"Failed to decrypt {provider} API key: {dec_err}")
                        return None
                return value
    except Exception as e:
        logger.debug(f"Could not load {provider} API key from DB: {e}")

    return None


PREFERENCE_FOURNISSEUR_IMAGE = "fournisseur_images_par_defaut"


class ImageProvider(str, Enum):
    """Supported image generation providers."""

    OPENAI = "gpt-image-2"
    GEMINI = "nanobanan-pro"
    FAL = "fal-flux-pro"


# Les clés sont les identifiants historiques des accords et des préférences.
# Seules les valeurs du catalogue commun à l'écran et au moteur sont à changer.
MOTEURS_IMAGE: dict[str, dict[str, str]] = json.loads(
    (Path(__file__).resolve().parents[1] / "data" / "moteurs_image.json").read_text(encoding="utf-8")
)


class _OptionsRetouche(TypedDict, total=False):
    """Le modèle historique accepte cette option, son successeur exige son absence."""

    input_fidelity: Literal["high"]


def _verifier_le_refus(service: ImageProvider, erreur: Exception) -> None:
    """Aucun essai chez un autre fournisseur. Ne jamais journaliser la réponse brute."""
    exiger_accord("images", service.value)
    if isinstance(erreur, httpx.HTTPStatusError) and erreur.request.method == "GET":
        raise TheresError(
            ErrorCode.LLM_PROVIDER_UNAVAILABLE,
            f"Téléchargement de l’image impossible ({service.name})",
            user_message=(
                "Le moteur a créé l’image, mais son téléchargement a échoué. "
                "Vérifie les crédits utilisés chez le fournisseur avant de relancer la création."
            ),
        ) from None
    statut = getattr(erreur, "status_code", None) or getattr(getattr(erreur, "response", None), "status_code", None)
    code = getattr(erreur, "code", None)
    indisponible = statut in (404, 410) or code in (404, 410, "model_not_found", "model_deprecated")
    incompatible = service == ImageProvider.OPENAI and statut == 400 and getattr(erreur, "param", None) == "input_fidelity"
    if indisponible or incompatible:
        moteur = MOTEURS_IMAGE[service.value]["nom"]
        motif = "refuse cette option de retouche" if incompatible else "n’est pas disponible pour ce compte"
        raise TheresError(
            ErrorCode.LLM_PROVIDER_UNAVAILABLE,
            f"Moteur d’image indisponible ({service.name})",
            user_message=f"{moteur} {motif}. Vérifie les mises à jour de THÉRÈSE ou choisis un autre moteur dans Images, puis réessaie.",
        ) from None
    logger.error("Échec du service d’images %s (%s)", service.name, type(erreur).__name__)


@dataclass
class ImageConfig:
    """Image generation configuration."""

    provider: ImageProvider
    # OpenAI settings
    size: Literal["1024x1024", "1536x1024", "1024x1536"] = "1024x1024"
    quality: Literal["low", "medium", "high"] = "high"
    # Gemini settings
    aspect_ratio: str = "1:1"
    image_size: Literal["1K", "2K", "4K"] = "2K"


@dataclass
class GeneratedImage:
    """Generated image result."""

    id: str
    provider: str
    file_path: Path
    file_name: str
    file_size: int
    mime_type: str
    created_at: str
    prompt: str
    download_url: str | None = None


class ImageGeneratorService:
    """Service for generating images with multiple providers."""

    def __init__(self, output_dir: Path | None = None):
        """Initialize image generator."""
        # Respecte le répertoire de données configuré (settings.data_dir) au lieu
        # de coder ~/.therese en dur : sinon un espace THERESE_DATA_DIR distinct
        # voyait les images d'un autre espace (isolation cassée, finding Codex 16/07).
        from app.config import settings

        self.output_dir = output_dir or Path(str(settings.data_dir)) / "images"
        self.output_dir.mkdir(parents=True, exist_ok=True)

    async def generate(
        self,
        prompt: str,
        provider: ImageProvider = ImageProvider.OPENAI,
        config: ImageConfig | None = None,
        reference_image_path: str | None = None,
    ) -> GeneratedImage:
        """
        Generate an image from a prompt.

        Args:
            prompt: Text description of the image to generate
            provider: Which provider to use
            config: Generation configuration
            reference_image_path: Optional path to reference image

        Returns:
            GeneratedImage with file info
        """
        if config is None:
            config = ImageConfig(provider=provider)

        exiger_accord('images', provider.value)

        if provider == ImageProvider.OPENAI:
            return await self._generate_openai(prompt, config, reference_image_path)
        elif provider == ImageProvider.GEMINI:
            return await self._generate_gemini(prompt, config, reference_image_path)
        elif provider == ImageProvider.FAL:
            return await self._generate_fal(prompt, config, reference_image_path)
        else:
            raise ValueError(f"Unsupported provider: {provider}")

    async def _generate_openai(
        self,
        prompt: str,
        config: ImageConfig,
        reference_image_path: str | None = None,
    ) -> GeneratedImage:
        """Créer une image avec OpenAI."""
        try:
            from openai import OpenAI
        except ImportError:
            raise ImportError("openai package required. Install with: pip install openai")

        # Try image-specific key first, then fallback to general OpenAI key
        api_key = (
            os.getenv("OPENAI_IMAGE_API_KEY")
            or _get_api_key_from_db("openai_image")
            or os.getenv("OPENAI_API_KEY")
            or _get_api_key_from_db("openai")
        )
        if not api_key:
            raise TheresError(
                ErrorCode.API_AUTH_FAILED,
                "cle image absente",
                user_message="Clé API OpenAI (Image) non configurée. Ajoutez-la dans Paramètres > IA.",
            )

        modele = MOTEURS_IMAGE[ImageProvider.OPENAI.value]["modele"]
        with client_http_avec_accord(lambda: exiger_accord("images", ImageProvider.OPENAI.value)) as sdk_http:
            client = OpenAI(api_key=api_key, http_client=sdk_http)

            try:
                if reference_image_path and Path(reference_image_path).exists():
                    options: _OptionsRetouche = {"input_fidelity": "high"} if modele == "gpt-image-2" else {}
                    with open(reference_image_path, "rb") as ref_file:
                        # B-497 : appel SDK bloquant, hors de la boucle d'événements.
                        result = await asyncio.to_thread(
                            appeler_avec_accord,
                            lambda: exiger_accord('images', ImageProvider.OPENAI.value),
                            lambda: client.images.edit(
                                model=modele,
                                image=ref_file,
                                prompt=prompt,
                                size=config.size,
                                quality=config.quality,
                                **options,
                            )
                        )
                else:
                    # Generation mode without reference
                    result = await asyncio.to_thread(
                        appeler_avec_accord,
                        lambda: exiger_accord('images', ImageProvider.OPENAI.value),
                        lambda: client.images.generate(
                            model=modele,
                            prompt=prompt,
                            size=config.size,
                            quality=config.quality,
                        )
                    )

                # Get image data
                if hasattr(result.data[0], "b64_json") and result.data[0].b64_json:
                    image_bytes = base64.b64decode(result.data[0].b64_json)
                elif hasattr(result.data[0], "url") and result.data[0].url:
                    # Download from URL if b64 not available
                    from app.services.http_client import get_http_client

                    http_client = TransportAvecAccord(await get_http_client(), lambda: exiger_accord('images', ImageProvider.OPENAI.value))
                    resp = await http_client.get(result.data[0].url)
                    resp.raise_for_status()
                    image_bytes = resp.content
                else:
                    raise ValueError("No image data in response")

                return self._save_image(
                    image_bytes=image_bytes,
                    provider=ImageProvider.OPENAI.value,
                    prompt=prompt,
                    extension="png",
                )

            except Exception as e:
                _verifier_le_refus(ImageProvider.OPENAI, e)
                raise

    async def _generate_gemini(
        self,
        prompt: str,
        config: ImageConfig,
        reference_image_path: str | None = None,
    ) -> GeneratedImage:
        """Créer une image avec Gemini."""
        try:
            from google import genai
            from google.genai import types
        except ImportError:
            raise ImportError("google-genai package required. Install with: pip install google-genai")

        # Try image-specific key first, then fallback to general Gemini key
        api_key = (
            os.getenv("GEMINI_IMAGE_API_KEY")
            or _get_api_key_from_db("gemini_image")
            or os.getenv("GEMINI_API_KEY")
            or os.getenv("GOOGLE_API_KEY")
            or _get_api_key_from_db("gemini")
        )
        if not api_key:
            raise TheresError(
                ErrorCode.API_AUTH_FAILED,
                "cle image absente",
                user_message="Clé API Gemini (Image) non configurée. Ajoutez-la dans Paramètres > IA.",
            )

        with client_http_avec_accord(lambda: exiger_accord("images", ImageProvider.GEMINI.value)) as sdk_http:
            client = genai.Client(api_key=api_key, http_options=types.HttpOptions(httpx_client=sdk_http))

            try:
                # Build content list
                contents = [prompt]

                # Add reference image if provided
                if reference_image_path and Path(reference_image_path).exists():
                    from PIL import Image

                    ref_image = Image.open(reference_image_path)
                    contents.append(ref_image)

                # Generate image
                response = await asyncio.to_thread(
                    appeler_avec_accord,
                    lambda: exiger_accord('images', ImageProvider.GEMINI.value),
                    lambda: client.models.generate_content(
                        model=MOTEURS_IMAGE[ImageProvider.GEMINI.value]["modele"],
                        contents=contents,
                        config=types.GenerateContentConfig(
                            response_modalities=["TEXT", "IMAGE"],
                            image_config=types.ImageConfig(
                                aspect_ratio=config.aspect_ratio,
                                image_size=config.image_size,
                            ),
                        ),
                    )
                )

                # Extract image from response (BUG-085 : supporter plusieurs formats de réponse)
                image_bytes = None
                for part in response.candidates[0].content.parts:
                    if hasattr(part, "inline_data") and part.inline_data:
                        image_bytes = part.inline_data.data
                        break
                    elif hasattr(part, "data") and part.data:
                        image_bytes = part.data
                        break

                if not image_bytes:
                    part_types = [type(p).__name__ for p in response.candidates[0].content.parts]
                    logger.error(f"Gemini image: aucune donnée image. Parts: {part_types}")
                    raise ValueError(f"No image data in Gemini response (parts: {part_types})")

                return self._save_image(
                    image_bytes=image_bytes,
                    provider=ImageProvider.GEMINI.value,
                    prompt=prompt,
                    extension="png",
                )

            except Exception as e:
                _verifier_le_refus(ImageProvider.GEMINI, e)
                raise

    async def _generate_fal(
        self,
        prompt: str,
        config: ImageConfig,
        reference_image_path: str | None = None,
    ) -> GeneratedImage:
        """Créer une image avec Fal."""
        from app.services.http_client import get_http_client

        api_key = (
            os.getenv("FAL_API_KEY")
            or _get_api_key_from_db("fal")
        )
        if not api_key:
            raise TheresError(
                ErrorCode.API_AUTH_FAILED,
                "cle image absente",
                user_message="Clé API Fal non configurée. Ajoutez-la dans Paramètres > IA.",
            )

        client = TransportAvecAccord(await get_http_client(), lambda: exiger_accord('images', ImageProvider.FAL.value))

        try:
            # Déterminer la taille d'image
            image_size = config.size if config.size != "1024x1024" else "landscape_16_9"
            if config.size == "1024x1024":
                image_size = "square"
            elif config.size == "1536x1024":
                image_size = "landscape_16_9"
            elif config.size == "1024x1536":
                image_size = "portrait_16_9"

            payload = {
                "prompt": prompt,
                "image_size": image_size,
                "num_images": 1,
                "enable_safety_checker": True,
            }

            response = await client.post(
                "https://fal.run/" + MOTEURS_IMAGE[ImageProvider.FAL.value]["modele"],
                headers={
                    "Authorization": f"Key {api_key}",
                    "Content-Type": "application/json",
                },
                json=payload,
                timeout=120.0,
            )
            response.raise_for_status()
            data = response.json()

            # Récupérer l'URL de l'image générée
            images = data.get("images", [])
            if not images:
                raise ValueError("No image data in Fal response")

            image_url = images[0].get("url")
            if not image_url:
                raise ValueError("No image URL in Fal response")

            # Télécharger l'image
            img_response = await client.get(image_url, timeout=60.0)
            img_response.raise_for_status()
            image_bytes = img_response.content

            return self._save_image(
                image_bytes=image_bytes,
                provider=ImageProvider.FAL.value,
                prompt=prompt,
                extension="png",
            )

        except Exception as e:
            _verifier_le_refus(ImageProvider.FAL, e)
            raise

    def _save_image(
        self,
        image_bytes: bytes,
        provider: str,
        prompt: str,
        extension: str = "png",
    ) -> GeneratedImage:
        """Save generated image to disk."""
        # Generate unique ID and filename
        image_id = str(uuid.uuid4())[:8]
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        file_name = f"therese_{timestamp}_{image_id}.{extension}"
        file_path = self.output_dir / file_name

        from app.models.database import get_sync_session
        from app.services.marquage_ia import marquer_image, provenance_ia
        from app.services.provenance_store import ajouter_generation
        fournisseur = ImageProvider(provider).name.lower()
        champs = provenance_ia(fournisseur, MOTEURS_IMAGE[provider]["modele"])
        image_bytes = marquer_image(image_bytes, champs)
        with get_sync_session() as session:
            ajouter_generation(session, 'image', image_id, champs, image_id)
            session.commit()

        # Write image
        file_path.write_bytes(image_bytes)
        file_size = file_path.stat().st_size

        logger.info(f"Image saved: {file_path} ({file_size} bytes)")

        return GeneratedImage(
            id=image_id,
            provider=provider,
            file_path=file_path,
            file_name=file_name,
            file_size=file_size,
            mime_type=f"image/{extension}",
            created_at=datetime.now().isoformat(),
            prompt=prompt,
        )

    @staticmethod
    def _provider_image(image_id: str) -> str:
        from app.models.database import get_sync_session
        from app.models.entities import AIGeneration
        with get_sync_session() as session:
            record = session.get(AIGeneration, image_id)
            return record.provider if record else 'unknown'

    def get_image(self, image_id: str) -> GeneratedImage | None:
        """Get a previously generated image by ID."""
        # B-036 : l'identifiant vient d'un paramètre de chemin et partait tel
        # quel dans un motif glob. Un joker désignait alors des fichiers que
        # l'appelant n'avait pas nommés — DELETE /api/images/* supprimait une
        # image au hasard, GET /api/images/download/prive rendait un fichier
        # hors nomenclature. La forme réelle d'un identifiant est celle que
        # `generate` produit : un uuid4 tronqué à 8 caractères hexadécimaux.
        if not IMAGE_ID_PATTERN.match(image_id):
            logger.warning("Identifiant d'image refusé (forme invalide)")
            return None
        for file_path in self.output_dir.glob(f"therese_*_{image_id}.*"):
            if file_path.is_file():
                return GeneratedImage(
                    id=image_id,
                    provider=self._provider_image(image_id),
                    file_path=file_path,
                    file_name=file_path.name,
                    file_size=file_path.stat().st_size,
                    mime_type=f"image/{file_path.suffix[1:]}",
                    created_at=datetime.fromtimestamp(file_path.stat().st_mtime).isoformat(),
                    prompt="",
                )
        return None

    def list_images(self, limit: int = 50) -> list[GeneratedImage]:
        """List generated images."""
        images = []
        for file_path in sorted(self.output_dir.glob("therese_*.*"), reverse=True)[:limit]:
            if file_path.is_file():
                # Extract ID from filename
                parts = file_path.stem.split("_")
                image_id = parts[-1] if len(parts) > 2 else file_path.stem

                images.append(
                    GeneratedImage(
                        id=image_id,
                        provider=self._provider_image(image_id),
                        file_path=file_path,
                        file_name=file_path.name,
                        file_size=file_path.stat().st_size,
                        mime_type=f"image/{file_path.suffix[1:]}",
                        created_at=datetime.fromtimestamp(file_path.stat().st_mtime).isoformat(),
                        prompt="",
                    )
                )
        return images


# Global instance
_image_service: ImageGeneratorService | None = None


def get_image_service() -> ImageGeneratorService:
    """Get global image generator service instance."""
    global _image_service
    if _image_service is None:
        _image_service = ImageGeneratorService()
    return _image_service
