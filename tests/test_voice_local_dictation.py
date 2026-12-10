import sys
from types import ModuleType, SimpleNamespace

from app.services import voice_local


def test_whisper_ecarte_les_silences_et_ne_reprend_pas_le_texte_precedent(monkeypatch):
    def transcrire(chemin, **options):
        assert chemin == "parole-puis-silence.wav"
        assert options["language"] == "fr"
        parole = [SimpleNamespace(text=" Bonjour Camille. ")]
        if not options.get("vad_filter") or options.get("condition_on_previous_text", True):
            parole.append(SimpleNamespace(text=" Sous-titres réalisés par Amara. "))
        return parole, None

    faster_whisper = ModuleType("faster_whisper")
    faster_whisper.WhisperModel = object
    monkeypatch.setitem(sys.modules, "faster_whisper", faster_whisper)
    monkeypatch.setattr(voice_local, "stt_available", lambda: True)
    monkeypatch.setitem(voice_local._whisper_cache, "small", SimpleNamespace(transcribe=transcrire))

    assert voice_local.transcribe_local("parole-puis-silence.wav", model_size="small") == "Bonjour Camille."
