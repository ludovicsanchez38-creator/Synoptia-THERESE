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


def test_turbo_par_defaut_sur_un_profil_neuf(monkeypatch, tmp_path):
    monkeypatch.setattr(voice_local, "whisper_models_dir", lambda: tmp_path / "whisper")
    assert voice_local.voice_local_status()["default_whisper_model"] == "turbo"


def test_une_mise_a_jour_reprend_le_modele_deja_installe(monkeypatch, tmp_path):
    monkeypatch.setattr(voice_local, "whisper_models_dir", lambda: tmp_path / "whisper")
    monkeypatch.setattr(voice_local, "stt_available", lambda: True)
    monkeypatch.setattr(voice_local, "stt_model_downloaded", lambda modele: modele == "small")
    assert voice_local.active_whisper_model() == "small"


def test_le_choix_turbo_reste_actif_meme_si_small_est_installe(monkeypatch, tmp_path):
    monkeypatch.setattr(voice_local, "whisper_models_dir", lambda: tmp_path / "whisper")
    monkeypatch.setattr(voice_local, "stt_available", lambda: True)
    monkeypatch.setattr(voice_local, "stt_model_downloaded", lambda modele: modele in {"small", "turbo"})
    (tmp_path / "modele-dictee").write_text("turbo\n", encoding="utf-8")
    assert voice_local.active_whisper_model() == "turbo"


def test_le_catalogue_identifie_le_cache_turbo(monkeypatch, tmp_path):
    monkeypatch.setattr(voice_local, "whisper_models_dir", lambda: tmp_path)
    fichiers = tmp_path / "models--mobiuslabsgmbh--faster-whisper-large-v3-turbo" / "snapshots" / "version"
    fichiers.mkdir(parents=True)
    for nom in ("model.bin", "config.json", "tokenizer.json"):
        (fichiers / nom).touch()
    assert voice_local.stt_model_downloaded("turbo")
