"""Contrat de délégation locale des réglages, sur un profil fictif."""

import asyncio
import json
from datetime import timedelta

import pytest
from app.models import database
from app.models.entities import Preference
from app.services import reglages_bot
from app.services.consentements import enregistrer_accord
from app.services.integration_bot import (
    invalider_integration_apres_perte_des_recus,
    retablir_integration_apres_retour,
)
from sqlalchemy import select

from tests.test_api_bot_contacts import BUREAU, client_bot, ouvrir_acces  # noqa: F401

AGENT = "/api/bot/v1/reglages"
GESTION = "/api/config/integration-bot/reglages"
CHAT = {"famille": "chat", "fournisseur": "anthropic", "modele": "claude-sonnet-5-5"}
AUTRE_CHAT = {"famille": "chat", "fournisseur": "anthropic", "modele": "claude-opus-5-5"}
IMAGES = {"famille": "images", "fournisseur": "fal-flux-pro"}
CLE_FICTIVE = "sk-ant-banc-passe-18-aucune-cle-reelle"


def appairer(bot):
    reponse = bot.post(GESTION, headers=BUREAU)
    assert reponse.status_code == 201
    assert reponse.headers["Cache-Control"] == "no-store"
    return {"X-Therese-Token": reponse.json()["jeton"]}


def demander(bot, jeton, choix):
    return bot.post(AGENT, headers=jeton, json=choix)


def gerer_demande(bot, id_demande, decision="autoriser"):
    return bot.post(f"{GESTION}/demandes/{id_demande}", headers=BUREAU, json={"decision": decision})


def etat_bureau(bot):
    return bot.get(GESTION, headers=BUREAU).json()


def accorder_cloud(purpose, provider):
    enregistrer_accord(purpose, provider, True, "3", [])


def lire_preferences(*cles):
    async def lire():
        async with database.get_session_context() as session:
            resultat = await session.execute(select(Preference).where(Preference.key.in_(cles)))
            return {pref.key: pref.value for pref in resultat.scalars()}
    return asyncio.run(lire())


def test_du_modele_sans_cle_a_la_revocation_et_au_retour_arriere(bot, tmp_path, caplog):
    acces_metier = ouvrir_acces(bot)
    jeton = appairer(bot)
    for entetes in ({}, BUREAU, acces_metier):
        assert demander(bot, entetes, CHAT).status_code == 401
    assert bot.get(GESTION, headers=jeton).status_code == 401
    assert bot.get("/api/config/llm", headers=jeton).status_code == 401
    assert bot.get("/api/bot/v1/contacts", headers=jeton).status_code == 401
    assert demander(bot, {**jeton, "Origin": "https://exemple.invalid"}, CHAT).status_code == 403
    assert demander(bot, {**jeton, "X-Forwarded-For": "127.0.0.1"}, CHAT).status_code == 403

    reponse = demander(bot, jeton, CHAT)
    assert reponse.status_code == 202
    assert reponse.json()["etat"] == "accord_requis"
    apercu = etat_bureau(bot)["demandes"][0]
    assert apercu["agent"] == "Hermes"
    assert apercu["apres"] == CHAT
    assert apercu["avant"] == {}
    assert apercu["cle_disponible"] is False
    assert apercu["accord_cloud"] is False
    id_demande = apercu["id"]
    assert gerer_demande(bot, id_demande).status_code == 409
    assert lire_preferences("llm_provider", "llm_model") == {}

    saisie = bot.post("/api/config/api-key", headers=BUREAU, json={"provider": "anthropic", "api_key": CLE_FICTIVE})
    assert saisie.status_code == 200
    assert etat_bureau(bot)["demandes"][0]["cle_disponible"] is True
    assert gerer_demande(bot, id_demande).status_code == 409
    accorder_cloud("llm", "anthropic")
    assert gerer_demande(bot, id_demande).status_code == 200
    assert lire_preferences("llm_provider", "llm_model") == {
        "llm_provider": "anthropic", "llm_model": CHAT["modele"],
    }
    assert bot.get("/api/config/llm", headers=BUREAU).json()["model"] == CHAT["modele"]
    assert gerer_demande(bot, id_demande).status_code == 404

    hors_liste = demander(bot, jeton, AUTRE_CHAT)
    assert hors_liste.status_code == 202
    assert lire_preferences("llm_model") == {"llm_model": CHAT["modele"]}
    refus = gerer_demande(bot, hors_liste.json()["id"], "refuser")
    assert refus.status_code == 200
    assert demander(bot, jeton, CHAT).json()["etat"] == "deja_applique"

    journal = etat_bureau(bot)["journal"]
    assert len(journal) == 1
    assert journal[0]["agent"] == "Hermes"
    assert bot.delete(GESTION, headers=BUREAU).status_code == 200
    assert demander(bot, jeton, CHAT).status_code == 401
    assert bot.get("/api/bot/v1/contacts", headers=acces_metier, params={"q": "Élodie"}).status_code == 200
    retour = bot.post(f"{GESTION}/journal/{journal[0]['id']}/annuler", headers=BUREAU)
    assert retour.status_code == 200
    assert lire_preferences("llm_provider", "llm_model") == {}
    assert bot.post(f"{GESTION}/journal/{journal[0]['id']}/annuler", headers=BUREAU).status_code == 409

    assert CLE_FICTIVE not in json.dumps([reponse.json(), apercu, saisie.json(), etat_bureau(bot)])
    assert CLE_FICTIVE not in caplog.text
    assert CLE_FICTIVE not in str(lire_preferences("anthropic_api_key"))
    assert not any(CLE_FICTIVE.encode() in p.read_bytes() for p in tmp_path.iterdir() if p.is_file())


def test_images_apercu_puis_choix_reel_du_studio(bot):
    jeton = appairer(bot)
    for fournisseur in ("openai_image", "fal"):
        reponse = bot.post("/api/config/api-key", headers=BUREAU, json={
            "provider": fournisseur, "api_key": "sk-valeur-de-test-pour-images",
        })
        assert reponse.status_code == 200
    accorder_cloud("images", IMAGES["fournisseur"])
    initial = bot.get("/api/images/status", headers=BUREAU).json()
    assert initial["active_provider"] == "gpt-image-2"
    demande = demander(bot, jeton, IMAGES)
    assert demande.status_code == 202
    assert bot.get("/api/images/status", headers=BUREAU).json()["active_provider"] == "gpt-image-2"
    assert gerer_demande(bot, demande.json()["id"]).status_code == 200
    assert bot.get("/api/images/status", headers=BUREAU).json()["active_provider"] == IMAGES["fournisseur"]


def test_veille_images_suit_les_changements_et_le_retour_apres_revocation(bot):
    jeton = appairer(bot)
    veille = f"{GESTION}/attente"
    assert bot.post("/api/config/api-key", headers=BUREAU, json={
        "provider": "fal", "api_key": CLE_FICTIVE,
    }).status_code == 200
    accorder_cloud("images", IMAGES["fournisseur"])

    demande = demander(bot, jeton, IMAGES)
    assert demande.status_code == 202
    assert bot.get(veille, headers=BUREAU).json() == {
        "demandes": [demande.json()["id"]], "revision_chat": None, "revision_images": None,
    }
    assert gerer_demande(bot, demande.json()["id"]).status_code == 200
    trace = etat_bureau(bot)["journal"][0]["id"]
    assert bot.get(veille, headers=BUREAU).json()["revision_images"] == trace
    assert demander(bot, jeton, IMAGES).json()["etat"] == "deja_applique"
    assert bot.get(veille, headers=BUREAU).json()["revision_images"] == trace

    assert bot.delete(GESTION, headers=BUREAU).status_code == 200
    assert bot.get(veille, headers=BUREAU).json()["revision_images"] == trace
    assert bot.post(f"{GESTION}/journal/{trace}/annuler", headers=BUREAU).status_code == 200
    derniere = etat_bureau(bot)["journal"][0]["id"]
    assert derniere > trace
    assert bot.get(veille, headers=BUREAU).json() == {
        "demandes": [], "revision_chat": None, "revision_images": derniere,
    }


def test_un_aperçu_perime_si_le_reglage_bureau_change(bot):
    jeton = appairer(bot)
    demande = demander(bot, jeton, CHAT)
    assert demande.status_code == 202
    assert bot.post("/api/config/llm", headers=BUREAU, json={
        "provider": "anthropic", "model": AUTRE_CHAT["modele"],
    }).status_code == 200
    assert gerer_demande(bot, demande.json()["id"]).status_code == 409
    assert lire_preferences("llm_model") == {"llm_model": AUTRE_CHAT["modele"]}


def test_un_choix_exact_peut_revenir_seul_tant_que_les_plafonds_et_l_accord_tiennent(bot):
    jeton = appairer(bot)
    assert bot.post("/api/config/api-key", headers=BUREAU, json={
        "provider": "anthropic", "api_key": CLE_FICTIVE,
    }).status_code == 200
    accorder_cloud("llm", "anthropic")
    premiere = demander(bot, jeton, CHAT)
    assert premiere.status_code == 202
    assert demander(bot, jeton, CHAT).json() == premiere.json()
    assert demander(bot, jeton, AUTRE_CHAT).status_code == 409
    assert etat_bureau(bot)["demandes"][0]["plafonds"]["max_input_tokens"] == 8000
    assert gerer_demande(bot, premiere.json()["id"]).status_code == 200
    assert bot.post("/api/config/llm", headers=BUREAU, json={
        "provider": "anthropic", "model": AUTRE_CHAT["modele"],
    }).status_code == 200

    retour = demander(bot, jeton, CHAT)
    assert retour.status_code == 200
    assert retour.json()["etat"] == "applique"
    assert lire_preferences("llm_model") == {"llm_model": CHAT["modele"]}
    enregistrer_accord("llm", "anthropic", False, "3", [])
    assert demander(bot, jeton, CHAT).json()["etat"] == "accord_cloud_requis"
    accorder_cloud("llm", "anthropic")

    plafonds = bot.post("/api/escalation/limits", headers=BUREAU, json={"max_input_tokens": 9000})
    assert plafonds.status_code == 200
    assert demander(bot, jeton, CHAT).status_code == 202
    assert etat_bureau(bot)["demandes"][0]["plafonds"]["max_input_tokens"] == 9000
    assert len(etat_bureau(bot)["journal"]) == 2


def test_restauration_reussie_revoque_aussi_l_acces_aux_reglages(bot, tmp_path):
    jeton = appairer(bot)
    assert demander(bot, jeton, CHAT).status_code == 202
    retour_possible = invalider_integration_apres_perte_des_recus(tmp_path)
    assert retour_possible is not None
    assert demander(bot, jeton, CHAT).status_code == 401
    assert etat_bureau(bot)["demandes"] == []

    retablir_integration_apres_retour(tmp_path, retour_possible)
    assert demander(bot, jeton, CHAT).status_code == 202
    assert len(etat_bureau(bot)["demandes"]) == 1


def test_une_demande_expire_et_un_rejeu_cree_un_nouvel_apercu(bot, monkeypatch):
    jeton = appairer(bot)
    with monkeypatch.context() as chrono:
        chrono.setattr(reglages_bot, "VALIDITE_DEMANDE", timedelta(seconds=-1))
        perimee = demander(bot, jeton, CHAT)
    assert perimee.status_code == 202
    assert etat_bureau(bot)["demandes"] == []
    assert gerer_demande(bot, perimee.json()["id"]).status_code == 404
    suivante = demander(bot, jeton, CHAT)
    assert suivante.status_code == 202
    assert suivante.json()["id"] != perimee.json()["id"]


@pytest.mark.parametrize("charge", [
    {"famille": "chat", "fournisseur": "anthropic", "modele": CLE_FICTIVE},
    {**CHAT, "cle": CLE_FICTIVE},
    {**CHAT, "base_url": "https://exemple.invalid"},
    {"famille": "images", "fournisseur": "http://exemple.invalid"},
])
def test_arguments_limites_sans_echo(bot, charge):
    reponse = demander(bot, appairer(bot), charge)
    assert reponse.status_code == 422
    assert CLE_FICTIVE not in reponse.text
    assert etat_bureau(bot)["demandes"] == []
