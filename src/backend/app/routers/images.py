"""
THÉRÈSE v2 - Images Router

API endpoints for image generation with GPT Image 2 and Nano Banana 2.
"""

import logging
import os
from typing import Annotated, Literal

from app.models.database import get_session
from app.models.entities import Preference
from app.models.schemas_images import (
    ImageGenerateRequest,
    ImageListResponse,
    ImageProviderStatus,
    ImageResponse,
)
from app.services.error_handler import TheresError, message_pour_ecran
from app.services.image_generator import (
    PREFERENCE_FOURNISSEUR_IMAGE,
    ImageConfig,
    ImageProvider,
    get_image_service,
)
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select

logger = logging.getLogger(__name__)

def nom_de_fichier_de_reference(nom: str | None) -> str:
    """Nom de fichier sûr pour l'image de référence téléversée (B-589).

    Le nom vient du client : seule sa dernière composante est gardée, les
    séparateurs et les remontées de dossier sont écartés, et un nom vide
    devient « reference ».
    """
    from pathlib import PurePosixPath, PureWindowsPath

    base = PureWindowsPath(PurePosixPath(nom or "").name).name
    base = base.replace("\x00", "").strip().strip(".")
    return base or "reference"

router = APIRouter()


@router.get("/status")
async def get_image_status(session: Annotated[AsyncSession, Depends(get_session)]) -> ImageProviderStatus:
    """Check status of image generation providers."""
    from app.services.image_generator import _get_api_key_from_db

    openai_key = (
        os.getenv("OPENAI_IMAGE_API_KEY")
        or _get_api_key_from_db("openai_image")
        or os.getenv("OPENAI_API_KEY")
        or _get_api_key_from_db("openai")
    )
    gemini_key = (
        os.getenv("GEMINI_IMAGE_API_KEY")
        or _get_api_key_from_db("gemini_image")
        or os.getenv("GEMINI_API_KEY")
        or os.getenv("GOOGLE_API_KEY")
        or _get_api_key_from_db("gemini")
    )
    fal_key = os.getenv("FAL_API_KEY") or _get_api_key_from_db("fal")

    disponibles = {
        ImageProvider.OPENAI.value: bool(openai_key),
        ImageProvider.GEMINI.value: bool(gemini_key),
        ImageProvider.FAL.value: bool(fal_key),
    }
    prefere = await session.scalar(select(Preference.value).where(Preference.key == PREFERENCE_FOURNISSEUR_IMAGE))
    active = prefere if prefere and disponibles.get(prefere) else next(
        (fournisseur for fournisseur, disponible in disponibles.items() if disponible), None,
    )

    return ImageProviderStatus(
        openai_available=bool(openai_key),
        gemini_available=bool(gemini_key),
        fal_available=bool(fal_key),
        active_provider=active,
    )


@router.post("/generate")
async def generate_image(request: ImageGenerateRequest) -> ImageResponse:
    """
    Generate an image from a text prompt.

    Supports:
    - GPT Image 2 (OpenAI): High quality, good for portraits
    - Nano Banana 2 (Gemini): Up to 4K, good with reference images
    """
    # US-018 : valider AVANT d'appeler le service - un prompt vide partait en
    # appel API réel (donc 500 dépendant de l'environnement) au lieu d'un 422.
    if not request.prompt or not request.prompt.strip():
        raise HTTPException(status_code=422, detail="Le prompt ne peut pas être vide.")

    try:
        service = get_image_service()

        # Map string provider to enum
        provider = ImageProvider(request.provider)

        # Build config
        config = ImageConfig(
            provider=provider,
            size=request.size,
            quality=request.quality,
            aspect_ratio=request.aspect_ratio,
            image_size=request.image_size,
        )

        # Generate image
        result = await service.generate(
            prompt=request.prompt,
            provider=provider,
            config=config,
        )

        return ImageResponse(
            id=result.id,
            provider=result.provider,
            file_name=result.file_name,
            file_size=result.file_size,
            mime_type=result.mime_type,
            created_at=result.created_at,
            prompt=result.prompt,
            download_url=f"/api/images/download/{result.id}",
        )

    except TheresError as e:
        # Les messages écrits POUR l'utilisateur (clé manquante) traversent.
        logger.error(f"Image generation config error: {e.technical_message}")
        raise HTTPException(status_code=400, detail=e.user_message)
    except ValueError as e:
        # Revue 0.48 (F4) : le générateur lève aussi ValueError pour du
        # technique (« No image data in response ») - frontière, pas relais.
        logger.error(f"Image generation error: {e}")
        raise HTTPException(
            status_code=500,
            detail=message_pour_ecran(e, ou="pendant la génération d'image"),
        )
    except ImportError as e:
        logger.error(f"Missing dependency: {e}")
        raise HTTPException(
            status_code=503,
            detail=message_pour_ecran(e, ou="pendant la génération d'image"),
        )
    except Exception as e:
        logger.error(f"Image generation failed: {e}")
        raise HTTPException(
            status_code=500,
            detail=message_pour_ecran(e, ou="pendant la génération d'image"),
        )


@router.post("/generate-with-reference")
async def generate_with_reference(
    prompt: str = Form(...),
    provider: Literal["gpt-image-2", "nanobanan-pro", "fal-flux-pro"] = Form("gpt-image-2"),
    size: Literal["1024x1024", "1536x1024", "1024x1536"] = Form("1024x1024"),
    quality: Literal["low", "medium", "high"] = Form("high"),
    aspect_ratio: str = Form("1:1"),
    image_size: Literal["1K", "2K", "4K"] = Form("2K"),
    reference: UploadFile = File(...),
) -> ImageResponse:
    """
    Generate an image with a reference image.

    Upload a reference image to guide the generation.
    Particularly useful for style transfer or editing.
    """
    try:
        service = get_image_service()

        # Save uploaded reference temporarily (B-589 : nom réduit à sa base,
        # jamais concaténé tel quel dans un chemin)
        temp_path = service.output_dir / f"ref_{nom_de_fichier_de_reference(reference.filename)}"
        with open(temp_path, "wb") as f:
            content = await reference.read()
            f.write(content)

        try:
            # Map string provider to enum
            provider_enum = ImageProvider(provider)

            # Build config
            config = ImageConfig(
                provider=provider_enum,
                size=size,
                quality=quality,
                aspect_ratio=aspect_ratio,
                image_size=image_size,
            )

            # Generate with reference
            result = await service.generate(
                prompt=prompt,
                provider=provider_enum,
                config=config,
                reference_image_path=str(temp_path),
            )

            return ImageResponse(
                id=result.id,
                provider=result.provider,
                file_name=result.file_name,
                file_size=result.file_size,
                mime_type=result.mime_type,
                created_at=result.created_at,
                prompt=result.prompt,
                download_url=f"/api/images/download/{result.id}",
            )

        finally:
            # Clean up temp file
            if temp_path.exists():
                temp_path.unlink()

    except TheresError as e:
        logger.error(f"Image generation config error: {e.technical_message}")
        raise HTTPException(status_code=400, detail=e.user_message)
    except ValueError as e:
        logger.error(f"Image generation error: {e}")
        raise HTTPException(
            status_code=500,
            detail=message_pour_ecran(e, ou="pendant la génération d'image"),
        )
    except Exception as e:
        logger.error(f"Image generation with reference failed: {e}")
        raise HTTPException(
            status_code=500,
            detail=message_pour_ecran(e, ou="pendant la génération d'image"),
        )


@router.get("/download/{image_id}")
async def download_image(image_id: str):
    """Download a generated image by ID."""
    service = get_image_service()
    image = service.get_image(image_id)

    if not image:
        raise HTTPException(status_code=404, detail="Image not found")

    return FileResponse(
        path=image.file_path,
        media_type=image.mime_type,
        filename=image.file_name,
        content_disposition_type="inline",
    )


@router.get("/list")
async def list_images(limit: int = 50) -> ImageListResponse:
    """List recently generated images."""
    service = get_image_service()
    images = service.list_images(limit=limit)

    return ImageListResponse(
        images=[
            ImageResponse(
                id=img.id,
                provider=img.provider,
                file_name=img.file_name,
                file_size=img.file_size,
                mime_type=img.mime_type,
                created_at=img.created_at,
                prompt=img.prompt,
                download_url=f"/api/images/download/{img.id}",
            )
            for img in images
        ],
        total=len(images),
    )


@router.delete("/{image_id}")
async def delete_image(image_id: str) -> dict:
    """Delete a generated image."""
    service = get_image_service()
    image = service.get_image(image_id)

    if not image:
        raise HTTPException(status_code=404, detail="Image not found")

    try:
        image.file_path.unlink()
        # B-036 : dire quel fichier a réellement été supprimé, pas seulement
        # l'identifiant demandé.
        return {"deleted": True, "id": image_id, "file_name": image.file_name}
    except Exception as e:
        logger.error(f"Failed to delete image {image_id}: {e}")
        raise HTTPException(status_code=500, detail=message_pour_ecran(e, ou="pendant la suppression de l'image"))
