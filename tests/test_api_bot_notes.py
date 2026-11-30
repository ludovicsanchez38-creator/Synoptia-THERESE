"""Contrat HTTP du Bot et chronologie commune des notes datées."""

import json
from datetime import UTC, datetime

import pytest
from app.models import database, entities
from sqlalchemy import event
from sqlalchemy.exc import OperationalError

from tests.test_api_bot_contacts import BUREAU, CLE, CONTACTS, TACHES, ouvrir_acces
from tests.test_api_bot_contacts import client_bot as client_bot

NOTES = "/api/bot/v1/notes"
NOTE = {
    "contact_id": "c-01",
    "date": "2026-02-13",
    "titre": "Visite fictive",
    "texte": "Le client confirme la pression.\nTester la pompe.",
    "prochaines_etapes": ["Proposer un créneau."],
}
ACTIVITES = "/api/crm/activities"


def activites(bot, type_activite, contact_id="c-01"):
    params = {"type": type_activite}
    if contact_id is not None:
        params["contact_id"] = contact_id
    resultat = bot.get(ACTIVITES, headers=BUREAU, params=params)
    assert resultat.status_code == 200
    return resultat.json()


@pytest.mark.parametrize(
    "instant", [datetime(2026, 2, 13, 12, 30, tzinfo=UTC), datetime(2026, 2, 14, 12, 30, tzinfo=UTC)],
    ids=("meme-jour", "lendemain"),
)
def test_note_datee_et_tache_ont_des_recus_distincts(bot, monkeypatch, instant):
    class HorlogeFigee(datetime):
        @classmethod
        def now(cls, tz=None):
            return instant.astimezone(tz) if tz is not None else instant.replace(tzinfo=None)

    monkeypatch.setattr(entities, "datetime", HorlogeFigee)
    avant = bot.get("/api/crm/contacts/c-01", headers=BUREAU).json()
    jeton = ouvrir_acces(bot, ("notes:creer", "taches:creer", "contacts:lire"))
    entetes = {**jeton, **CLE}

    premier = bot.post(NOTES, headers=entetes, json=NOTE)
    assert premier.status_code == 201
    recu = premier.json()
    assert set(recu) == {"id", "cree_le"} and recu["cree_le"].endswith("Z")
    rejeu = bot.post(NOTES, headers=entetes, json=NOTE)
    assert rejeu.status_code == 200 and rejeu.json() == recu
    conflit = bot.post(NOTES, headers=entetes, json={**NOTE, "titre": "Autre visite"})
    assert conflit.status_code == 409 and conflit.json()["code"] == "CLE_REUTILISEE"
    assert not bot.get("/api/tasks/", headers=BUREAU).json()
    tache = bot.post(TACHES, headers=entetes, json={"contact_id": "c-01", "titre": "Relancer"})
    assert tache.status_code == 201 and tache.json()["id"] != recu["id"]

    notes = activites(bot, "note")
    assert len(notes) == 4  # Trois traces antérieures et la nouvelle note.
    note = next(n for n in notes if n["id"] == recu["id"])
    assert json.loads(note["extra_data"])["note_datee"] == {
        "date_metier": NOTE["date"], "prochaines_etapes": NOTE["prochaines_etapes"],
    }
    assert datetime.fromisoformat(note["created_at"]).replace(tzinfo=UTC) == instant
    assert note["description"] == NOTE["texte"]
    fiche = bot.get(f"{CONTACTS}/c-01", headers=jeton)
    assert fiche.status_code == 200
    trace_note = next(trace for trace in fiche.json()["traces"] if trace["titre"] == NOTE["titre"])
    assert trace_note["date_metier"] == NOTE["date"]
    assert trace_note["prochaines_etapes"] == NOTE["prochaines_etapes"]
    assert trace_note["statut"] == "en_vigueur"
    assert {t["title"] for t in activites(bot, "agent_action")} == {
        "Création de note par THÉRÈSE Bot", "Création de tâche par THÉRÈSE Bot",
    }
    assert bot.get("/api/crm/contacts/c-01", headers=BUREAU).json()["last_interaction"] == avant["last_interaction"]


def test_note_sur_la_fiche_dune_entreprise_sous_son_propre_identifiant(bot):
    jeton = ouvrir_acces(bot, ("notes:creer",))
    resultat = bot.post(NOTES, headers={**jeton, **CLE}, json={**NOTE, "contact_id": "c-05"})
    assert resultat.status_code == 201
    (note,) = activites(bot, "note", "c-05")
    assert note["id"] == resultat.json()["id"]
    assert json.loads(note["extra_data"])["note_datee"]["date_metier"] == NOTE["date"]


@pytest.mark.parametrize(("champs", "statut"), [
    ({"contact_id": "c-03"}, 404),
    ({"date": "2026-02-30"}, 422),
    ({"date": "2026-02-13T12:00:00Z"}, 422),
    ({"titre": "Titre\nautre ligne"}, 422),
    ({"texte": " \t\n"}, 422),
    ({"prochaines_etapes": ["Étape"] * 11}, 422),
    ({"prochaines_etapes": ["Étape\x00fictive"]}, 422),
    ({"calendar_event_id": "agenda"}, 422),
    ({"societe_id": "c-05"}, 422),
])
def test_note_refusee_avant_ecriture(bot, champs, statut):
    jeton = ouvrir_acces(bot, ("notes:creer",))
    notes_existantes = activites(bot, "note", None)
    reponse = bot.post(NOTES, headers={**jeton, **CLE}, json={**NOTE, **champs})
    assert reponse.status_code == statut
    assert set(reponse.json()) == {"code", "message"}
    assert activites(bot, "note", None) == notes_existantes
    assert not activites(bot, "agent_action", None)


def test_note_sensible_renvoie_un_code_bot_et_la_cle_reste_disponible(bot):
    jeton = ouvrir_acces(bot, ("notes:creer",))
    entetes = {**jeton, **CLE}
    nombre_notes = len(activites(bot, "note"))
    reponse = bot.post(NOTES, headers=entetes, json={**NOTE, "texte": "Mention fictive de diabète."})

    assert reponse.status_code == 422
    assert reponse.json()["code"] == "CHAMPS_INVALIDES"
    assert "diabète" not in reponse.text
    assert len(activites(bot, "note")) == nombre_notes
    assert not activites(bot, "agent_action")
    assert bot.post(NOTES, headers=entetes, json=NOTE).status_code == 201


def test_portee_note_distincte_de_la_creation_de_taches(bot):
    jeton = ouvrir_acces(bot, ("taches:creer",))
    assert bot.post(NOTES, headers={**jeton, **CLE}, json=NOTE).status_code == 403
    assert bot.post(NOTES, headers={**BUREAU, **CLE}, json=NOTE).status_code == 401
    assert not activites(bot, "agent_action")


def test_echec_du_recu_annule_la_note_datee_et_la_trace(bot):
    jeton = ouvrir_acces(bot, ("notes:creer",))
    moteur = database.async_engine.sync_engine

    def refuser_le_recu(_connexion, _curseur, sql, _parametres, _contexte, _lot):
        if sql.startswith("INSERT INTO bot_receipts"):
            raise OperationalError(None, None, OSError("Panne synthétique"))

    event.listen(moteur, "before_cursor_execute", refuser_le_recu)
    try:
        reponse = bot.post(NOTES, headers={**jeton, **CLE}, json=NOTE)
    finally:
        event.remove(moteur, "before_cursor_execute", refuser_le_recu)
    assert reponse.status_code == 503
    assert {n["title"] for n in activites(bot, "note")} == {"Visite passée", "Note de dossier", "Note de conversation"}
    assert not activites(bot, "agent_action")
    assert bot.post(NOTES, headers={**jeton, **CLE}, json=NOTE).status_code == 201
