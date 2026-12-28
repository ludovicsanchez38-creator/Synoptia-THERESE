"""L’aide ouverte dans THÉRÈSE décrit les deux écrans de choix."""

from pathlib import Path


def test_aide_de_la_preversion_mistral():
    guide = (Path.cwd() / "docs/USER_GUIDE_ALPHA.md").read_text(encoding="utf-8")
    assert "Mistral Large 4.0 par défaut" not in guide
    assert "Mistral 5 Flash par défaut" in guide
    for attendu in (
        "Mistral 5 Flash est une préversion.",
        "même si tu as refusé l'entraînement dans ton compte",
        "environ deux centimes la demande, au lieu d'un demi-centime",
        "Passer à Mistral Large 4.0", "Garder 5 Flash", "Continuer avec 5 Flash",
        "Fermer", "prochaine demande", "tâches de fond", "Mistral 5 Nano",
    ):
        assert attendu in guide
