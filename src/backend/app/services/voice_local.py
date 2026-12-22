"""Voix locale souveraine (STT + TTS) - OPTIONNELLE.

STT : faster-whisper (Whisper via CTranslate2, CPU, int8, léger).
TTS : Piper (rhasspy, ONNX, CPU, léger).

Ces dépendances sont dans le groupe pip OPTIONNEL `voice-local` (cf pyproject) :
elles NE SONT PAS incluses dans le build par défaut, pour garder le paquet léger
et le 100% souverain en option. Les modèles se téléchargent au premier usage.

Prérequis RAM : voir docs/VOICE-LOCAL.md (et WHISPER_MODELS ci-dessous).
"""

from __future__ import annotations

import importlib.util
import logging
import sys
from collections.abc import Sequence
from pathlib import Path
from threading import Lock
from typing import TYPE_CHECKING, cast

from app.services import voice_parakeet
from app.services.error_handler import ErreurPourEcran, message_pour_ecran

if TYPE_CHECKING:
    from faster_whisper import WhisperModel

logger = logging.getLogger(__name__)

# Mesures sur CPU à quatre fils, hors application et système.
WHISPER_MODELS: dict[str, dict[str, int | str]] = {
    "turbo": {"size_mb": 1600, "ram_mb": 1700, "label": "Turbo (par défaut, le plus précis)", "seconds": "6", "wer_pct": "6,5"},
    "tiny": {"size_mb": 75, "ram_mb": 1024, "label": "Whisper Tiny"},
    "base": {"size_mb": 142, "ram_mb": 760, "label": "Whisper Base (modèle précédent)", "seconds": "0,7", "wer_pct": "27,8"},
    "small": {"size_mb": 464, "ram_mb": 970, "label": "Whisper Small", "seconds": "1,8", "wer_pct": "14,1"},
}
STT_MODELS = {
    **WHISPER_MODELS,
    "parakeet": {"size_mb": 642, "ram_mb": 2840, "label": "Parakeet (le plus rapide mesuré)", "seconds": "0,4", "wer_pct": "8,0"},
}
_WHISPER_REPOS = {
    "turbo": "mobiuslabsgmbh/faster-whisper-large-v3-turbo",
    "tiny": "Systran/faster-whisper-tiny",
    "base": "Systran/faster-whisper-base",
    "small": "Systran/faster-whisper-small",
}

# Piper TTS : très léger, ~1 voix ONNX (60-110 Mo), faible RAM.
DEFAULT_PIPER_VOICE = "fr_FR-siwis-medium"
PIPER_TTS_RAM_MB = 512

def message_voix_locale_absente() -> str:
    """Indication partagée par le statut, les routes et les services vocaux."""
    if getattr(sys, "frozen", False):
        return (
            "Voix locale non installée. Dans l'application installée, les bibliothèques "
            "ne peuvent pas être ajoutées manuellement. Vérifie que ta version de "
            "THÉRÈSE inclut la voix locale."
        )
    return (
        "Voix locale non installée. Depuis les sources, installe l'option : "
        "`pip install 'therese-backend[voice-local]'`. "
        "Les modèles se téléchargent au premier usage."
    )


def stt_available() -> bool:
    """faster-whisper est-il installé (groupe optionnel voice-local) ?"""
    return importlib.util.find_spec("faster_whisper") is not None


def tts_available() -> bool:
    """Piper est-il installé (groupe optionnel voice-local) ? (piper-tts -> module `piper`)."""
    return importlib.util.find_spec("piper") is not None


def voices_dir() -> Path:
    """Dossier où sont rangées les voix Piper téléchargées."""
    from app.config import get_settings

    return Path(get_settings().data_dir) / "voices"


def whisper_models_dir() -> Path:
    """Dossier des modèles Whisper (dans ~/.therese, pas ~/.cache/huggingface).

    Sans download_root explicite, faster-whisper télécharge dans le cache
    HuggingFace global - hors du périmètre de données de THÉRÈSE (backup,
    RGPD, désinstallation propre).
    """
    from app.config import get_settings

    return Path(get_settings().data_dir) / "models" / "whisper"


def whisper_snapshot(size: str) -> Path | None:
    repo = _WHISPER_REPOS.get(size)
    if not repo:
        return None
    cache = whisper_models_dir() / ("models--" + repo.replace("/", "--"))
    for model in sorted((cache / "snapshots").glob("*/model.bin")):
        if model.is_file() and all((model.parent / nom).is_file() for nom in ("config.json", "tokenizer.json")):
            return model.parent
    return None


def stt_model_downloaded(size: str) -> bool:
    """Les fichiers requis pour transcrire sans réseau sont-ils présents ?"""
    if size == "parakeet":
        return cast(bool, voice_parakeet.telecharge(whisper_models_dir().parent))
    return whisper_snapshot(size) is not None


def stt_model_available(size: str) -> bool:
    return stt_available() and (size != "parakeet" or voice_parakeet.disponible())


def _selection_path() -> Path:
    return whisper_models_dir().parent / "modele-dictee"


def preferred_stt_model() -> str:
    """Garde la sélection écrite ou le modèle actif d'une installation 0.90.2."""
    from app.config import get_settings

    path = _selection_path()
    if path.is_file():
        selection = path.read_text(encoding="utf-8").strip()
        if selection in STT_MODELS:
            return selection

    settings = get_settings()
    default: str = settings.voice_local_whisper_model
    if "voice_local_whisper_model" in settings.model_fields_set and stt_model_downloaded(default):
        return default
    for size in ("base", "tiny", "small"):
        if stt_model_downloaded(size):
            return size
    return default if default in STT_MODELS else "turbo"


def _save_stt_model(size: str) -> None:
    path = _selection_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".part")
    tmp.write_text(f"{size}\n", encoding="utf-8")
    tmp.replace(path)


def tts_voice_downloaded(voice: str = "") -> bool:
    """La voix Piper est-elle déjà téléchargée ?"""
    name = voice or DEFAULT_PIPER_VOICE
    if name not in _PIPER_VOICE_URLS:
        return False
    return (voices_dir() / f"{name}.onnx").exists()


# Voix Piper officielles (repo HuggingFace rhasspy/piper-voices)
_PIPER_VOICE_URLS = {
    "fr_FR-siwis-medium": (
        "https://huggingface.co/rhasspy/piper-voices/resolve/main/fr/fr_FR/siwis/medium/"
    ),
}


# B-1410 : langue seule -> voix par défaut de cette langue.
_VOIX_PAR_LANGUE = {"fr": DEFAULT_PIPER_VOICE}


def _voix_du_catalogue(voice: str) -> str:
    """Valide un nom de voix contre la liste blanche, ou lève.

    B-105 : `voice` vient d'une requête HTTP (`TTSRequest.voice`) et servait
    à construire `voices_dir() / f"{voice}.onnx"` sans contrôle. Un nom
    porteur de `../` désignait alors n'importe quel `.onnx` de la machine,
    chargé par le moteur d'inférence. `download_piper_voice` appliquait déjà
    cette liste blanche : un seul point de vérité, appliqué partout.
    """
    # B-1410 : l'interface envoie la langue seule (« fr ») ; elle désigne la
    # voix par défaut de cette langue. Seuls des noms de la liste sortent d'ici.
    voice = _VOIX_PAR_LANGUE.get(voice, voice)
    if voice not in _PIPER_VOICE_URLS:
        raise ErreurPourEcran(f"Voix Piper inconnue : {voice}")
    return voice


def download_piper_voice(voice: str = DEFAULT_PIPER_VOICE) -> Path:
    """Télécharge une voix Piper (.onnx + .onnx.json) dans voices_dir().

    Écriture atomique (fichier temporaire puis rename) : un téléchargement
    interrompu ne laisse jamais une voix corrompue considérée comme présente.
    """
    import httpx

    base_url = _PIPER_VOICE_URLS[_voix_du_catalogue(voice)]

    target_dir = voices_dir()
    target_dir.mkdir(parents=True, exist_ok=True)

    for suffix in (f"{voice}.onnx", f"{voice}.onnx.json"):
        target = target_dir / suffix
        if target.exists():
            continue
        tmp = target.with_suffix(target.suffix + ".part")
        logger.info("Téléchargement de la voix Piper : %s", suffix)
        with httpx.stream("GET", base_url + suffix, follow_redirects=True, timeout=120) as resp:
            resp.raise_for_status()
            with open(tmp, "wb") as f:
                for chunk in resp.iter_bytes(chunk_size=1 << 20):
                    f.write(chunk)
        tmp.rename(target)
    return target_dir / f"{voice}.onnx"


# État du setup en cours (téléchargement des modèles) - module-level, un seul
# setup à la fois (protégé par le router).
_setup_state: dict[str, object] = {"state": "idle", "step": "", "error": ""}


def get_setup_state() -> dict[str, object]:
    return dict(_setup_state)


def mark_setup_starting() -> None:
    """Pose l'état `running` de façon SYNCHRONE, avant le thread de setup.

    Revue 10/07 : `running` n'était posé que dans run_voice_setup (thread
    executor) - entre le POST /local/setup et le premier tour du thread, un
    status lisait encore `idle` (l'UI ne démarrait pas son polling) et un 2e
    POST passait le garde 409 (double téléchargement concurrent).
    """
    _setup_state.update(state="running", step="Préparation du téléchargement", error="")


def run_voice_setup(model_size: str) -> None:
    """Télécharge le modèle de dictée + la voix française (dans un executor).

    Met à jour _setup_state au fil des étapes pour l'UI (polling /local/status).
    """
    size = model_size
    try:
        _setup_state.update(state="running", step=f"Préparation du modèle « {size} »", error="")
        with _stt_lock:
            if size == "parakeet":
                _whisper_cache.clear()
                voice_parakeet.installer(whisper_models_dir().parent)
            else:
                _load_whisper(size, download=True)

        _setup_state.update(step="Téléchargement de la voix française")
        if tts_available():
            download_piper_voice(DEFAULT_PIPER_VOICE)

        _save_stt_model(size)
        _setup_state.update(state="done", step="Voix locale prête")
    except Exception as e:  # noqa: BLE001 - l'état d'erreur EST le contrat de l'UI
        logger.exception("Échec du setup voix locale")
        _setup_state.update(state="error", error=message_pour_ecran(e, ou="pendant le téléchargement du modèle"))


def active_whisper_model() -> str | None:
    """Modèle de dictée utilisable, d'après le choix du profil."""
    size = preferred_stt_model()
    return size if stt_model_available(size) and stt_model_downloaded(size) else None


def voice_local_status() -> dict[str, object]:
    """État de la voix locale : disponibilité + modèles + prérequis RAM."""
    from app.config import get_settings

    settings = get_settings()
    stt_ok = stt_available()
    tts_ok = tts_available()
    models_downloaded = {size: stt_model_downloaded(size) for size in STT_MODELS}
    active = active_whisper_model()
    voice_ok = tts_voice_downloaded()
    return {
        "enabled": bool(getattr(settings, "voice_local_enabled", False)),
        "stt_available": stt_ok,
        "tts_available": tts_ok,
        "whisper_models": STT_MODELS,
        "models_available": {size: stt_model_available(size) for size in STT_MODELS},
        "default_whisper_model": preferred_stt_model(),
        "active_whisper_model": active,
        "models_downloaded": models_downloaded,
        "tts_voice": DEFAULT_PIPER_VOICE,
        "tts_voice_downloaded": voice_ok,
        "tts_ram_mb": PIPER_TTS_RAM_MB,
        # Prêt à l'emploi = libs embarquées ET au moins un modèle sur disque
        "ready": stt_ok and active is not None,
        "setup": get_setup_state(),
        "install_hint": message_voix_locale_absente(),
    }


_whisper_cache: dict[str, WhisperModel] = {}
_stt_lock = Lock()


def _load_whisper(size: str, *, download: bool = False) -> WhisperModel:
    model = _whisper_cache.get(size)
    if model is not None:
        return model
    from faster_whisper import WhisperModel  # dépendance optionnelle

    snapshot = whisper_snapshot(size)
    if snapshot is None and not download:
        raise ErreurPourEcran("Modèle incomplet. Télécharge-le dans Paramètres, Sécurité et confidentialité.")
    # Un seul modèle de dictée reste chargé, même après un changement de moteur.
    voice_parakeet.liberer()
    _whisper_cache.clear()
    model = WhisperModel(
        str(snapshot) if snapshot else _WHISPER_REPOS[size],
        device="cpu",
        compute_type="int8",
        download_root=str(whisper_models_dir()),
        local_files_only=not download,
        use_auth_token=False,
    )
    _whisper_cache[size] = model
    return model


def transcribe_local(
    audio_path: str,
    model_size: str | None = None,
    language: str = "fr",
    *,
    contact_names: Sequence[str] = (),
) -> str:
    """Transcrit un fichier audio avec le modèle choisi, sans réseau."""
    size = model_size if model_size is not None and model_size in STT_MODELS else preferred_stt_model()
    if not stt_model_available(size):
        raise ErreurPourEcran(message_voix_locale_absente())

    with _stt_lock:
        if size == "parakeet":
            _whisper_cache.clear()
            return cast(str, voice_parakeet.transcrire(whisper_models_dir().parent, audio_path))
        model = _load_whisper(size)
        segments, _info = model.transcribe(
            audio_path,
            language=language,
            vad_filter=True,
            condition_on_previous_text=False,
            hotwords=", ".join(contact_names) if size == "turbo" and contact_names else None,
        )
        return " ".join(seg.text.strip() for seg in segments).strip()


def synthesize_local(text: str, out_path: str, voice: str = DEFAULT_PIPER_VOICE) -> str:
    """Synthétise du texte en audio WAV, 100% local (Piper).

    Lève RuntimeError si la dépendance ou la voix n'est pas disponible.
    """
    if not tts_available():
        raise ErreurPourEcran(message_voix_locale_absente())

    # B-105 : `voice` vient de la requête. Liste blanche AVANT toute
    # construction de chemin et avant le chargement du moteur.
    voice = _voix_du_catalogue(voice)

    import wave

    from piper import PiperVoice  # import paresseux (dépendance optionnelle)

    onnx = voices_dir() / f"{voice}.onnx"
    if not onnx.exists():
        # Cycle 6 : pas de chemin absolu à l'écran ; le nom du fichier attendu suffit.
        raise ErreurPourEcran(
            f"Voix Piper '{voice}' absente (fichier {onnx.name} attendu dans le dossier des voix). "
            "Télécharge-la (voir docs/VOICE-LOCAL.md) puis réessaie."
        )

    loaded = PiperVoice.load(str(onnx))
    # piper-tts >= 1.3 : synthesize() renvoie un flux d'AudioChunk ; l'écriture
    # WAV passe par synthesize_wav (l'ancien synthesize(text, wav) de la 1.2
    # laissait un WAV vide - jamais exécuté en réel avant le 07/07/2026).
    with wave.open(out_path, "wb") as wav:
        loaded.synthesize_wav(text, wav)
    return out_path
