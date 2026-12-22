"""Dictée Parakeet avec détection de parole Silero, sur le processeur."""

from __future__ import annotations

import importlib.util
import os
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING

from app.services.error_handler import ErreurPourEcran

if TYPE_CHECKING:
    from onnx_asr.adapters import SegmentResultsAsrAdapter


_MODELES = (
    (
        "parakeet-tdt-0.6b-v3-int8",
        "istupakov/parakeet-tdt-0.6b-v3-onnx",
        "8f23f0c03c8761650bdb5b40aaf3e40d2c15f1ce",
        ("config.json", "encoder-model.int8.onnx", "decoder_joint-model.int8.onnx", "vocab.txt"),
    ),
    (
        "silero-vad",
        "istupakov/silero-vad-onnx",
        "97001b57f56c1d04527594beeeafa6f5f21466dc",
        ("config.json", "silero_vad.onnx"),
    ),
)


def disponible() -> bool:
    return importlib.util.find_spec("onnx_asr") is not None


def _fichiers_presents(dossier: Path, fichiers: tuple[str, ...]) -> bool:
    return all((dossier / nom).is_file() for nom in fichiers)


def telecharge(racine: Path) -> bool:
    return all(_fichiers_presents(racine / dossier, fichiers) for dossier, _, _, fichiers in _MODELES)


def installer(racine: Path) -> None:
    from huggingface_hub import snapshot_download

    for dossier, depot, revision, fichiers in _MODELES:
        cible = racine / dossier
        if not _fichiers_presents(cible, fichiers):
            snapshot_download(
                repo_id=depot,
                revision=revision,
                local_dir=cible,
                allow_patterns=list(fichiers),
                max_workers=2,
                token=False,
            )
    _charger(racine)


@lru_cache(maxsize=1)
def _charger(racine: Path) -> SegmentResultsAsrAdapter:
    from onnx_asr import load_model, load_vad
    from onnxruntime import SessionOptions

    if not telecharge(racine):
        raise ErreurPourEcran("Parakeet est incomplet. Télécharge-le dans Paramètres, Sécurité et confidentialité.")
    options = SessionOptions()
    options.intra_op_num_threads = min(4, os.cpu_count() or 1)
    options.inter_op_num_threads = 1
    options.add_session_config_entry("session.intra_op.allow_spinning", "0")
    model = load_model(
        "nemo-parakeet-tdt-0.6b-v3",
        racine / _MODELES[0][0],
        quantization="int8",
        sess_options=options,
        providers=["CPUExecutionProvider"],
    )
    vad = load_vad(
        "silero",
        racine / _MODELES[1][0],
        sess_options=options,
        providers=["CPUExecutionProvider"],
    )
    return model.with_vad(vad)


def liberer() -> None:
    _charger.cache_clear()


def transcrire(racine: Path, audio_path: str) -> str:
    # PyAV, déjà utilisé par Whisper, décode aussi le WebM/Opus du navigateur.
    from faster_whisper.audio import decode_audio

    audio = decode_audio(audio_path, sampling_rate=16000)
    if not audio.size:
        return ""
    model = _charger(racine)
    return " ".join(segment.text.strip() for segment in model.recognize(audio, sample_rate=16000)).strip()
