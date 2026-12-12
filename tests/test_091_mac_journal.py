"""L’avis de succès du chargement ne doit pas masquer les véritables anomalies."""

import json
import logging

import pytest
from app.config import settings
from app.core.logging_config import setup_logging


@pytest.mark.parametrize("niveau", ["INFO", "WARNING"])
def test_niveau_de_la_concordance_des_poids(monkeypatch, tmp_path, niveau):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setenv("THERESE_LOG_LEVEL", niveau)
    racine = logging.getLogger()
    monkeypatch.setattr(racine, "handlers", [])
    monkeypatch.setattr(racine, "level", racine.level)
    nomic = logging.getLogger("transformers_modules.nomic-ai.modeling_hf_nomic_bert")
    succes = "<All keys matched successfully>"
    probleme = "Missing keys: dense"
    try:
        setup_logging()
        nomic.warning("%s", succes)
        nomic.warning(probleme)
        nomic.warning("%s, puis anomalie", succes)
        nomic.error(succes)
        lignes = (tmp_path / "logs/therese.log").read_text(encoding="utf-8").splitlines()
        evenements = [json.loads(ligne) for ligne in lignes]
        assert [e["level"] for e in evenements if e["message"] == succes] == (
            ["INFO", "ERROR"] if niveau == "INFO" else ["ERROR"]
        )
        assert [e["message"] for e in evenements if e["level"] == "WARNING"] == [
            probleme, f"{succes}, puis anomalie",
        ]
    finally:
        for gestionnaire in racine.handlers:
            gestionnaire.close()
