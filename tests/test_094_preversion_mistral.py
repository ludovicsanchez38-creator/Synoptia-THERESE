"""Le choix de la préversion appartient au profil et ne donne aucun accord d’envoi."""

import pytest
from app.services.consentements import historique

CONFIG = "/api/config/llm"
OUVERTURE = "/api/config/onboarding-complete"
FLASH = "mistral-5-0-flash"
LARGE = "mistral-large-4-0"
PREVERSIONS = (FLASH, "mistral-5-flash", "mistral-5-0-nano", "mistral-5-nano")


def regler(client, modele, fournisseur="mistral", **options):
    return client.post(CONFIG, json={"provider": fournisseur, "model": modele, **options})


@pytest.mark.parametrize("modele", PREVERSIONS)
def test_mise_a_jour_fermee_puis_reouverte_sans_accord_implicite(client, modele):
    client.post(OUVERTURE)
    assert regler(client, modele).status_code == 200
    avant = historique()
    for _ in range(2):
        assert client.get(OUVERTURE).json()["preversion_mistral"] == modele
        assert client.get(CONFIG).json()["model"] == modele
        assert client.get(CONFIG).json()["choix_mistral_fait"] is False
    assert historique() == avant


@pytest.mark.parametrize("modele", PREVERSIONS)
@pytest.mark.parametrize("changer", [False, True])
def test_un_choix_retenu_sur_le_profil_sans_toucher_aux_accords(client, modele, changer, monkeypatch):
    from app.services.llm import invalidate_llm_service

    monkeypatch.setenv("MISTRAL_API_KEY", "m-test")
    client.post(OUVERTURE)
    regler(client, modele, effort="high")
    avant = historique()
    cible = LARGE if changer else modele
    reponse = regler(client, cible, preversion_mistral=modele)
    assert reponse.status_code == 200
    assert reponse.json()["choix_mistral_fait"] is True
    invalidate_llm_service()
    apres = client.get(CONFIG).json()
    assert (apres["provider"], apres["model"], apres["effort"]) == ("mistral", cible, "high")
    assert apres["choix_mistral_fait"] is True
    assert client.get(OUVERTURE).json().get("preversion_mistral") is None
    # Un choix explicite ultérieur du modèle ne fait pas répéter l’information.
    assert regler(client, FLASH).json()["choix_mistral_fait"] is True
    assert client.get(OUVERTURE).json().get("preversion_mistral") is None
    assert historique() == avant


@pytest.mark.parametrize("prestataire,modele", [
    ("mistral", LARGE), ("mistral", "mistral-large-4"),
    ("mistral", "mistral-small-2603"), ("openai", FLASH),
])
def test_aucun_ecran_sans_preversion_mistral(client, prestataire, modele):
    client.post(OUVERTURE)
    assert regler(client, modele, prestataire).status_code == 200
    assert client.get(OUVERTURE).json().get("preversion_mistral") is None
    assert client.get(CONFIG).json()["provider"] == prestataire


@pytest.mark.parametrize("montre,cible,prestataire", [
    ("mistral-5-nano", LARGE, "mistral"), (LARGE, FLASH, "mistral"),
    (FLASH, "mistral-5-nano", "mistral"), (FLASH, LARGE, "openai"),
])
def test_choix_perime_ou_hors_ecran_refuse_sans_effet(client, montre, cible, prestataire):
    client.post(OUVERTURE)
    regler(client, FLASH)
    assert regler(client, cible, prestataire, preversion_mistral=montre).status_code == 409
    assert client.get(CONFIG).json()["model"] == FLASH
    assert client.get(OUVERTURE).json()["preversion_mistral"] == FLASH


async def test_le_point_de_fond_garde_le_modele_et_l_avis_attend_l_ouverture(client, monkeypatch):
    from app.models.entities import Notification
    from app.services.llm import get_llm_service, get_llm_service_for_provider
    from app.services.programmations import passer_les_echeances

    from tests.test_093_programmations import a, lignes, poser

    client.post(OUVERTURE)
    monkeypatch.setenv("MISTRAL_API_KEY", "m-test")
    regler(client, FLASH)
    await poser()
    assert await passer_les_echeances(a()) == 1
    assert [n.source for n in await lignes(Notification)] == ["point"]
    assert get_llm_service().config.model == FLASH
    assert get_llm_service_for_provider("mistral").config.model == FLASH
    assert client.get(OUVERTURE).json()["preversion_mistral"] == FLASH


def test_un_ancien_ecran_ne_peut_pas_changer_le_modele_apres_un_autre_choix(client):
    client.post(OUVERTURE)
    regler(client, FLASH)
    regler(client, LARGE)
    assert regler(client, FLASH, preversion_mistral=FLASH).status_code == 409
    assert client.get(CONFIG).json()["model"] == LARGE
    assert client.get(CONFIG).json()["choix_mistral_fait"] is False


def test_choix_sur_profil_sans_cle_active_ne_demande_pas_de_connexion(client, monkeypatch):
    from app.services import llm

    client.post(OUVERTURE)
    regler(client, FLASH)
    llm.invalidate_llm_service()
    monkeypatch.setattr(llm, "_cle_depuis_environnement", lambda _nom: None)
    assert client.get(OUVERTURE).json()["preversion_mistral"] == FLASH
    assert regler(client, LARGE, preversion_mistral=FLASH).json()["model"] == LARGE
    assert client.get(OUVERTURE).json().get("preversion_mistral") is None


def test_verification_interactive_locale_sans_interroger_de_catalogue(client, monkeypatch):
    from app.routers import config

    regler(client, FLASH)
    lectures = []

    async def compter(service):
        lectures.append(service)
        return []

    monkeypatch.setattr(config, "_available_models_for", compter)
    destination = client.get(CONFIG, params={"sans_catalogue": True}).json()
    assert lectures == []
    assert (destination["provider"], destination["model"]) == ("mistral", FLASH)
    assert destination["choix_mistral_fait"] is False
    client.get(CONFIG)
    assert lectures == ["mistral"]
