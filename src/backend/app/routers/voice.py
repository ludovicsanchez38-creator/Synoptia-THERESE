"""
THÉRÈSE v2 - Voice Router

Endpoints for voice transcription using Groq Whisper API.
"""

import asyncio
import logging
import os
import tempfile
import time
from pathlib import Path

from app.models.database import get_session
from app.models.entities import Preference
from app.models.schemas_voice import TranscriptionResponse, TTSRequest
from app.services.error_handler import message_pour_ecran
from app.services.http_client import get_http_client
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select
from starlette.background import BackgroundTask

logger = logging.getLogger(__name__)

router = APIRouter()

# B-1516 : préfixe des audios temporaires, pour que le démarrage efface
# ceux qu'un arrêt brutal a laissés.
PREFIXE_AUDIO_TEMPORAIRE = "therese-voix-"
# B-1645 : le dossier temporaire est commun à tous les moteurs du compte ; un
# audio plus récent peut appartenir à une dictée en cours ailleurs.
AGE_MINIMUM_AUDIO_ORPHELIN_S = 3600


async def _get_groq_api_key(session: AsyncSession) -> str | None:
    """Get Groq API key from environment or database."""
    # Check environment first
    api_key = os.environ.get("GROQ_API_KEY")
    if api_key:
        return api_key

    # Check database (valeur chiffrée Fernet)
    result = await session.execute(
        select(Preference).where(Preference.key == "groq_api_key")
    )
    pref = result.scalar_one_or_none()
    if pref and pref.value:
        from app.services.encryption import decrypt_value, is_value_encrypted

        if is_value_encrypted(pref.value):
            try:
                return str(decrypt_value(pref.value))
            except Exception:
                logger.warning("Échec déchiffrement clé Groq")
                return None
        return str(pref.value)

    return None


@router.post("/transcribe", response_model=TranscriptionResponse)
async def transcribe_audio(
    audio: UploadFile = File(...),
    session: AsyncSession = Depends(get_session),
) -> TranscriptionResponse:
    """
    Transcribe audio to text using Groq Whisper API.

    Accepts audio files in various formats (webm, wav, mp3, m4a, etc.)
    and returns the transcribed text.
    """
    import httpx

    # Get API key
    api_key = await _get_groq_api_key(session)
    if not api_key:
        raise HTTPException(
            status_code=400,
            detail="Clé API Groq non configurée. Ajoute-la dans les paramètres.",
        )

    from app.services.consentements import exiger_accord
    exiger_accord('voice', 'groq')

    # Read audio data
    audio_data = await audio.read()

    if not audio_data:
        raise HTTPException(status_code=400, detail="Fichier audio vide")

    # Determine file extension
    filename = audio.filename or "recording.webm"
    extension = Path(filename).suffix or ".webm"

    # Save to temp file (Groq API requires file upload)
    with tempfile.NamedTemporaryFile(prefix=PREFIXE_AUDIO_TEMPORAIRE, suffix=extension, delete=False) as tmp:
        tmp.write(audio_data)
        tmp_path = tmp.name

    try:
        # Call Groq Whisper API
        from app.services.envoi_fournisseur import TransportAvecAccord
        client = TransportAvecAccord(await get_http_client(), lambda: exiger_accord('voice', 'groq'))
        with open(tmp_path, "rb") as f:
            response = await client.post(
                "https://api.groq.com/openai/v1/audio/transcriptions",
                headers={
                    "Authorization": f"Bearer {api_key}",
                },
                files={
                    "file": (filename, f, audio.content_type or "audio/webm"),
                },
                data={
                    "model": "whisper-large-v3-turbo",
                    "language": "fr",  # Default to French
                    "response_format": "verbose_json",
                },
                timeout=60.0,
            )

        if response.status_code != 200:
            error_msg = response.text
            logger.error(f"Groq API error: {response.status_code} - {error_msg}")

            if response.status_code == 401:
                raise HTTPException(
                    status_code=401,
                    detail="Clé API Groq invalide",
                )
            elif response.status_code == 429:
                raise HTTPException(
                    status_code=429,
                    detail="Limite de requêtes Groq dépassée. Réessaie dans quelques instants.",
                )
            else:
                raise HTTPException(
                    status_code=500,
                    detail="La transcription a échoué chez le fournisseur. Réessaie dans un instant.",
                )

        result = response.json()

        return TranscriptionResponse(
            text=result.get("text", "").strip(),
            duration_seconds=result.get("duration"),
            language=result.get("language"),
        )

    except httpx.TimeoutException:
        raise HTTPException(
            status_code=504,
            detail="Timeout lors de la transcription. Réessaie avec un audio plus court.",
        )
    except httpx.RequestError as e:
        logger.error(f"Network error during transcription: {e}")
        raise HTTPException(
            status_code=502,
            detail="Erreur réseau lors de la transcription",
        )
    finally:
        # Clean up temp file
        try:
            os.unlink(tmp_path)
        except Exception as e:
            logger.debug("Echec nettoyage fichier temp: %s", e)


# =============================================================================
# Voix LOCALE souveraine (STT + TTS) - OPTIONNELLE (groupe pip voice-local)
# =============================================================================


@router.get("/local/status")
async def voice_local_status_route() -> dict[str, object]:
    """Disponibilité de la voix locale (STT/TTS) + modèles + état du setup.

    Permet à l'UI d'afficher si la voix souveraine est prête, et sinon
    de proposer l'activation en un clic (téléchargement des modèles).
    """
    from app.services.voice_local import voice_local_status

    status: dict[str, object] = voice_local_status()
    return status


@router.post("/local/setup")
async def voice_local_setup_route(payload: dict[str, str] | None = None) -> dict[str, object]:
    """Active la voix locale : télécharge le modèle de dictée et la voix française.

    Lancé en tâche de fond ; l'UI suit la
    progression en interrogeant GET /local/status (champ `setup`).
    """
    import asyncio

    from app.services.voice_local import (
        STT_MODELS,
        get_setup_state,
        mark_setup_starting,
        message_voix_locale_absente,
        preferred_stt_model,
        run_voice_setup,
        stt_available,
        stt_model_available,
    )

    if not stt_available():
        raise HTTPException(
            status_code=503,
            detail=message_voix_locale_absente(),
        )
    if get_setup_state().get("state") == "running":
        raise HTTPException(status_code=409, detail="Un téléchargement est déjà en cours.")

    model_size = (payload or {}).get("model") or preferred_stt_model()
    if model_size not in STT_MODELS:
        raise HTTPException(status_code=400, detail="Ce modèle de dictée locale est inconnu.")
    if not stt_model_available(model_size):
        raise HTTPException(status_code=503, detail="Parakeet n’est pas inclus dans cette installation de THÉRÈSE.")
    # Revue 10/07 : poser `running` AVANT de rendre la main - sinon le refresh
    # immédiat de l'UI lit `idle` (pas de polling) et un 2e POST passe le 409
    # pendant la fenêtre de démarrage du thread.
    mark_setup_starting()
    loop = asyncio.get_running_loop()
    # Fire-and-forget dans l'executor : l'état est suivi via /local/status
    loop.run_in_executor(None, run_voice_setup, model_size)
    return {"started": True, "model": model_size}


@router.get("/local/contact-names")
async def voice_local_contact_names(session: AsyncSession = Depends(get_session)) -> dict[str, list[str]]:
    """Liste les noms qui aident le moteur de dictée local sélectionné."""
    from app.services.voice_contacts import noms_recents
    from app.services.voice_local import active_whisper_model, whisper_snapshot

    if active_whisper_model() == "turbo" and (modele := whisper_snapshot("turbo")):
        noms: list[str] = await noms_recents(session, modele)
        return {"noms": noms}
    return {"noms": []}


@router.post("/local/transcribe", response_model=TranscriptionResponse)
async def transcribe_audio_local(
    audio: UploadFile = File(...),
    session: AsyncSession = Depends(get_session),
) -> TranscriptionResponse:
    """Transcription 100% locale et souveraine, sans cloud.

    Nécessite le groupe optionnel `voice-local` installé (sinon 503 + indication).
    """
    from app.services.voice_contacts import noms_recents
    from app.services.voice_local import (
        active_whisper_model,
        get_setup_state,
        message_voix_locale_absente,
        stt_available,
        transcribe_local,
        whisper_snapshot,
    )

    # Revue 10/07 : une dictée PENDANT le téléchargement des modèles recevait
    # « Active la voix locale... » alors que l'installation tournait déjà.
    if get_setup_state().get("state") == "running":
        raise HTTPException(
            status_code=503,
            detail="Installation de la voix locale en cours (téléchargement du "
            "modèle). Réessaie dans un instant.",
        )

    if not stt_available():
        raise HTTPException(status_code=503, detail=message_voix_locale_absente())

    model = active_whisper_model()
    if model is None:
        raise HTTPException(
            status_code=503,
            detail="Aucun modèle vocal téléchargé. Active la voix locale dans "
            "Paramètres, Sécurité et confidentialité.",
        )

    audio_data = await audio.read()
    if not audio_data:
        raise HTTPException(status_code=400, detail="Fichier audio vide")

    extension = Path(audio.filename or "recording.webm").suffix or ".webm"
    with tempfile.NamedTemporaryFile(prefix=PREFIXE_AUDIO_TEMPORAIRE, suffix=extension, delete=False) as tmp:
        tmp.write(audio_data)
        tmp_path = tmp.name

    try:
        # B-466 : la dictée locale est CPU ; hors de la boucle d'événements.
        if model == "turbo" and (modele := whisper_snapshot(model)):
            noms: list[str] = await noms_recents(session, modele)
            text = await asyncio.to_thread(transcribe_local, tmp_path, model_size=model, contact_names=noms)
        else:
            text = await asyncio.to_thread(transcribe_local, tmp_path, model_size=model)
        return TranscriptionResponse(text=text, language="fr")
    except RuntimeError as e:
        # Cycle 6 : un message écrit pour l'écran (ErreurPourEcran) passe ; un
        # RuntimeError technique (chemin local) devient générique.
        raise HTTPException(status_code=503, detail=message_pour_ecran(e, ou="pendant la transcription locale")) from e
    except Exception as e:
        logger.exception("Erreur transcription locale")
        raise HTTPException(status_code=500, detail=message_pour_ecran(e, ou="pendant la transcription locale")) from e
    finally:
        try:
            os.unlink(tmp_path)
        except Exception as e:
            logger.debug("Echec nettoyage fichier temp: %s", e)


def effacer_les_audios_orphelins(dossier: Path | None = None) -> int:
    """B-1516 : efface au démarrage les audios temporaires qu'un arrêt brutal
    a laissés (dictée ou synthèse en cours quand le moteur a été tué).

    Seul le préfixe de THÉRÈSE est visé, et seulement les audios d'au moins
    une heure : un autre moteur du même compte peut transcrire en ce moment
    une dictée rangée dans le même dossier (B-1645).
    """
    dossier = dossier if dossier is not None else Path(tempfile.gettempdir())
    limite = time.time() - AGE_MINIMUM_AUDIO_ORPHELIN_S
    effaces = 0
    for chemin in dossier.glob(f"{PREFIXE_AUDIO_TEMPORAIRE}*"):
        try:
            if chemin.stat().st_mtime > limite:
                continue
            chemin.unlink()
            effaces += 1
        except OSError as e:
            logger.debug("Audio orphelin non effacé : %s", e)
    return effaces


def _effacer_fichier_temporaire(chemin: str) -> None:
    """Efface un fichier temporaire sans jamais faire echouer l'appelant.

    Meme geste que le `finally` des deux routes de transcription, extrait pour
    servir aussi la synthese (B-270), qui ne peut pas l'utiliser dans un
    `finally` : le fichier doit survivre au `return` le temps que Starlette le
    lise.
    """
    try:
        os.unlink(chemin)
    except OSError as e:
        logger.debug("Echec nettoyage fichier temp: %s", e)


@router.post("/tts")
async def text_to_speech_local(payload: TTSRequest) -> FileResponse:
    """Synthèse vocale 100% locale et souveraine (Piper) -> audio WAV.

    Nécessite le groupe optionnel `voice-local` + la voix téléchargée (sinon 503).
    """
    from app.services.voice_local import (
        DEFAULT_PIPER_VOICE,
        message_voix_locale_absente,
        synthesize_local,
        tts_available,
    )

    if not tts_available():
        raise HTTPException(status_code=503, detail=message_voix_locale_absente())

    text = (payload.text or "").strip()
    if not text:
        raise HTTPException(status_code=400, detail="Texte vide")

    with tempfile.NamedTemporaryFile(prefix=PREFIXE_AUDIO_TEMPORAIRE, suffix=".wav", delete=False) as tmp:
        out_path = tmp.name

    try:
        await asyncio.to_thread(synthesize_local, text, out_path, voice=payload.voice or DEFAULT_PIPER_VOICE)  # B-466
        # B-270 : le WAV restait sur disque, un fichier par phrase synthétisée,
        # que rien ne réclamait jamais. Un `finally` l'effacerait AVANT que
        # Starlette ne le lise et la réponse partirait vide : la tâche de fond
        # s'exécute, elle, une fois le corps envoyé.
        return FileResponse(
            out_path,
            media_type="audio/wav",
            filename="therese-tts.wav",
            background=BackgroundTask(_effacer_fichier_temporaire, out_path),
        )
    except RuntimeError as e:
        _effacer_fichier_temporaire(out_path)
        raise HTTPException(status_code=503, detail=message_pour_ecran(e, ou="pendant la synthèse vocale")) from e
    except Exception as e:
        _effacer_fichier_temporaire(out_path)
        logger.exception("Erreur synthèse vocale locale")
        raise HTTPException(status_code=500, detail=message_pour_ecran(e, ou="pendant la synthèse vocale")) from e
