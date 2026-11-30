"""Le Bot prépare un brouillon éditable dans THÉRÈSE sans boîte connectée."""

import pytest
from app.main import app
from app.models import database
from sqlalchemy import event
from sqlalchemy.exc import OperationalError

from tests.test_api_bot_contacts import BUREAU, CLE, ouvrir_acces
from tests.test_api_bot_contacts import client_bot as client_bot

BROUILLONS = "/api/bot/v1/brouillons"
VUE_BUREAU = "/api/memory/drafts"
CONTENU = {
    "destinataires": ["elodie@example.invalid"],
    "objet": "Créneau d’essai",
    "texte": "Bonjour Élodie,\nVoici le créneau.",
}
BROUILLON = {"contact_id": "c-01", **CONTENU}


def test_brouillon_local_rejoue_apres_edition_sans_ecraser_la_version_bureau(bot, monkeypatch):
    monkeypatch.setattr(app.state, "auth_disabled", False)
    jeton = ouvrir_acces(bot, ("brouillons:creer",))
    premier = bot.post(BROUILLONS, headers={**jeton, **CLE}, json=BROUILLON)
    assert premier.status_code == 201
    recu = premier.json()
    assert set(recu) == {"id", "cree_le"}
    assert recu["cree_le"].endswith("Z")
    liste = bot.get(VUE_BUREAU, headers=BUREAU)
    assert liste.headers["Cache-Control"] == "no-store"
    (ligne,) = liste.json()["items"]
    assert (ligne["id"], ligne["kind"], ligne["account_id"]) == (recu["id"], "email_local", None)

    chemin = f"{VUE_BUREAU}/email-local/{recu['id']}"
    assert bot.get(chemin, headers=jeton).status_code == 401
    reponse = bot.get(chemin, headers=BUREAU)
    assert reponse.headers["Cache-Control"] == "no-store"
    version = reponse.json()
    assert version == {"revision": 1, **CONTENU}
    changements = {**version, "objet": "Objet relu", "texte": "Message corrigé."}
    edition = bot.put(chemin, headers=BUREAU, json=changements)
    assert edition.status_code == 200 and edition.json() == {**changements, "revision": 2}
    assert edition.headers["Cache-Control"] == "no-store"
    assert bot.put(chemin, headers=BUREAU, json=version).status_code == 409

    rejeu = bot.post(BROUILLONS, headers={**jeton, **CLE}, json=BROUILLON)
    assert rejeu.status_code == 200 and rejeu.json() == recu
    autre = bot.post(BROUILLONS, headers={**jeton, **CLE}, json={**BROUILLON, "objet": "Autre"})
    assert autre.status_code == 409 and autre.json()["code"] == "CLE_REUTILISEE"
    assert bot.get(chemin, headers=BUREAU).json() == edition.json()
    assert bot.get(VUE_BUREAU, headers=BUREAU).json()["total"] == 1
    (trace,) = bot.get("/api/crm/activities", headers=BUREAU, params={"type": "agent_action"}).json()
    assert trace["title"] == "Création de brouillon par THÉRÈSE Bot"
    assert trace["description"] is None
    assert "elodie@example.invalid" not in str(trace)


@pytest.mark.parametrize(("modification", "statut"), [
    ({"contact_id": "c-03"}, 404),
    ({"destinataires": []}, 422),
    ({"destinataires": ["elodie@example.invalid"] * 11}, 422),
    ({"destinataires": ["\nelodie@example.invalid"]}, 422),
    ({"destinataires": ["Nom <elodie@example.invalid>"]}, 422),
    ({"objet": "Objet\r\nAutre"}, 422),
    ({"texte": "x" * 5001}, 422),
    ({"texte": "\n\t "}, 422),
    ({"account_id": "compte"}, 422),
])
def test_refus_sans_mutation(bot, modification, statut):
    jeton = ouvrir_acces(bot, ("brouillons:creer",))
    reponse = bot.post(BROUILLONS, headers={**jeton, **CLE}, json={**BROUILLON, **modification})
    assert reponse.status_code == statut
    assert set(reponse.json()) == {"code", "message"}
    assert bot.get(VUE_BUREAU, headers=BUREAU).json()["total"] == 0
    assert bot.get("/api/crm/activities", headers=BUREAU, params={"type": "agent_action"}).json() == []


def test_portee_brouillon_et_cle_requises(bot):
    jeton = ouvrir_acces(bot, ("contacts:lire", "taches:creer"))
    assert bot.post(BROUILLONS, headers={**BUREAU, **CLE}, json=BROUILLON).status_code == 401
    assert bot.post(BROUILLONS, headers={**jeton, **CLE}, json=BROUILLON).status_code == 403
    assert bot.delete("/api/config/integration-bot", headers=BUREAU).status_code == 200
    jeton = ouvrir_acces(bot, ("brouillons:creer",))
    assert bot.post(BROUILLONS, headers=jeton, json=BROUILLON).status_code == 422


def test_refuse_de_creer_un_brouillon_en_mode_base_claire(bot, monkeypatch):
    jeton = ouvrir_acces(bot, ("brouillons:creer",))
    monkeypatch.setattr(database, "chiffrement_base_actif", lambda: False)
    resultat = bot.post(BROUILLONS, headers={**jeton, **CLE}, json=BROUILLON)
    assert resultat.status_code == 503
    assert resultat.json()["code"] == "BOT_INDISPONIBLE"
    assert bot.get(VUE_BUREAU, headers=BUREAU).json()["total"] == 0


def test_echec_du_recu_annule_aussi_le_brouillon(bot):
    jeton = ouvrir_acces(bot, ("brouillons:creer",))
    moteur = database.async_engine.sync_engine

    def refuser_le_recu(_conn, _curseur, sql, _params, _contexte, _lot):
        if sql.startswith("INSERT INTO bot_receipts"):
            raise OperationalError(None, None, OSError("Panne synthétique"))

    event.listen(moteur, "before_cursor_execute", refuser_le_recu)
    try:
        echec = bot.post(BROUILLONS, headers={**jeton, **CLE}, json=BROUILLON)
    finally:
        event.remove(moteur, "before_cursor_execute", refuser_le_recu)
    assert echec.status_code == 503
    assert bot.get(VUE_BUREAU, headers=BUREAU).json()["total"] == 0
    assert bot.get("/api/crm/activities", headers=BUREAU, params={"type": "agent_action"}).json() == []
    assert bot.post(BROUILLONS, headers={**jeton, **CLE}, json=BROUILLON).status_code == 201


def test_effacement_de_la_fiche_et_rejeu_ne_recreent_pas_le_brouillon(bot):
    jeton = ouvrir_acces(bot, ("brouillons:creer",))
    premier = bot.post(BROUILLONS, headers={**jeton, **CLE}, json=BROUILLON)
    assert premier.status_code == 201
    export = bot.get("/api/rgpd/export/c-01", headers=BUREAU).json()
    (brouillon,) = export["email_local_drafts"]
    assert brouillon["texte"] == CONTENU["texte"]
    global_export = bot.get("/api/data/export", headers=BUREAU).json()
    assert global_export["email_local_drafts"] == [brouillon]
    assert bot.delete("/api/memory/contacts/c-01", headers=BUREAU).status_code == 200
    assert bot.get(VUE_BUREAU, headers=BUREAU).json()["total"] == 0
    rejeu = bot.post(BROUILLONS, headers={**jeton, **CLE}, json=BROUILLON)
    assert rejeu.status_code == 200 and rejeu.json() == premier.json()
    assert bot.get(VUE_BUREAU, headers=BUREAU).json()["total"] == 0


def test_anonymisation_retire_le_brouillon_local(bot):
    jeton = ouvrir_acces(bot, ("brouillons:creer",))
    assert bot.post(BROUILLONS, headers={**jeton, **CLE}, json=BROUILLON).status_code == 201
    resultat = bot.post("/api/rgpd/anonymize/c-01", headers=BUREAU, json={})
    assert resultat.status_code == 200
    assert bot.get(VUE_BUREAU, headers=BUREAU).json()["total"] == 0
