"""Une seule proposition Large 4.0, y compris pour un profil d’octobre."""

import pytest
from app.services.agents.config import AVAILABLE_MODELS
from app.services.modeles_catalogue import frontier, modele_en_service, modeles_ordonnes
from app.services.token_tracker import TokenTracker

ANCIEN = "mistral-large-4"
LARGE = "mistral-large-4-0"


def test_un_seul_large_dans_les_deux_listes_et_flash_en_tete():
    assert frontier("mistral") == "mistral-5-0-flash"
    for ids in (modeles_ordonnes("mistral"), [m["id"] for m in AVAILABLE_MODELS]):
        assert [m for m in ids if m in (ANCIEN, LARGE)] == [LARGE]


def test_ancien_nom_reconnu_et_tarif_unique():
    assert modele_en_service(ANCIEN, "ollama") == ANCIEN
    compteur = object.__new__(TokenTracker)
    for nom in (LARGE, ANCIEN):
        assert compteur.tarif_connu(nom)
        assert compteur.estimate_cost(nom, 1_000_000, 0) == pytest.approx(0.70)
        assert compteur.estimate_cost(nom, 0, 1_000_000) == pytest.approx(2.10)
        assert modele_en_service(nom) == LARGE


@pytest.mark.asyncio
async def test_profil_ancien_relu_sans_changer_le_fournisseur_ni_leffort(client):
    reponse = await client.post(
        "/api/config/llm", json={"provider": "mistral", "model": ANCIEN, "effort": "high"},
    )
    for resultat in (reponse, await client.get("/api/config/llm")):
        assert resultat.status_code == 200
        profil = resultat.json()
        assert (profil["provider"], profil["model"], profil["effort"]) == ("mistral", LARGE, "high")
        assert profil["effort_resolu"] == "high"
        assert ANCIEN not in profil["available_models"]
        assert profil["available_models"].count(LARGE) == 1
