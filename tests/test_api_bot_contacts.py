"""Contrat HTTP du pont Bot sur un profil et des contacts fictifs."""

import asyncio

import pytest
from app.config import settings
from app.main import app
from app.models import database
from app.models.entities import Activity, Contact, Preference
from app.services.user_profile import PROFILE_CATEGORY, PROFILE_KEY
from fastapi.testclient import TestClient

GESTION = "/api/config/integration-bot"
CONTACTS = "/api/bot/v1/contacts"
BUREAU = {"X-Therese-Token": "session-fictive-bureau"}
ACCORD = {"portees": ["contacts:lire"]}


@pytest.fixture
def bot(client, monkeypatch, tmp_path):
    async def peupler():
        async with database.get_session_context() as session:
            session.add_all([
                Preference(id="profil-fictif", key=PROFILE_KEY, category=PROFILE_CATEGORY,
                           value='{"name":"Profil fictif"}'),
                Contact(id="c-01", first_name="Élodie", last_name="Straße",
                        company="Atelier Exemple", email="elodie@example.invalid",
                        phone="privé", notes="Résumé manuscrit"),
                Contact(id="c-02", first_name="Élodie", last_name="Martin"),
                Contact(id="c-03", first_name="Élodie", scope="project", scope_id="dossier"),
                Contact(id="c-04", first_name="Élodie", scope="conversation", scope_id="fil"),
                Contact(id="c-05", company="Bureau 100_!"),
                Activity(contact_id="c-01", type="note", title="Visite passée", statut="annulee"),
                Activity(contact_id="c-01", project_id="dossier", type="note", title="Note de dossier"),
                Activity(contact_id="c-01", conversation_id="fil", type="note", title="Note de conversation"),
            ])

    asyncio.run(peupler())
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(app.state, "session_token", BUREAU["X-Therese-Token"], raising=False)
    return TestClient(app, base_url="http://127.0.0.1:18400", client=("127.0.0.1", 21234),
                      raise_server_exceptions=False)


def ouvrir_acces(bot):
    reponse = bot.post(GESTION, headers=BUREAU, json=ACCORD)
    assert reponse.status_code == 201
    assert reponse.headers["Cache-Control"] == "no-store"
    return {"X-Therese-Token": reponse.json()["jeton"]}


def test_recherche_litterale_et_projection(bot):
    jeton = ouvrir_acces(bot)
    recherche = bot.get(CONTACTS, headers=jeton, params={"q": "ELODIE", "limit": 1})
    assert recherche.status_code == 200
    assert recherche.json() == {"contacts": [{
        "id": "c-01", "nom": "Élodie Straße", "societe": "Atelier Exemple",
        "email": "elodie@example.invalid",
    }], "tronque": True}
    for terme in ("STRASSE", "Atelier", "elodie@example"):
        assert bot.get(CONTACTS, headers=jeton, params={"q": terme}).json()["contacts"][0]["id"] == "c-01"
    assert bot.get(CONTACTS, headers=jeton, params={"q": "_!"}).json()["contacts"][0]["id"] == "c-05"
    assert bot.get(CONTACTS, headers=jeton, params={"q": "%%"}).json()["contacts"] == []


def test_fiche_bornee_sans_traces_des_dossiers(bot):
    jeton = ouvrir_acces(bot)
    fiche = bot.get(f"{CONTACTS}/c-01", headers=jeton)
    assert fiche.status_code == 200
    assert set(fiche.json()) == {"id", "nom", "societe", "email", "etat_courant", "traces", "consigne"}
    titres = {trace["titre"]: trace for trace in fiche.json()["traces"]}
    assert set(titres) == {None, "Visite passée"}
    assert titres["Visite passée"]["statut"] == "annulee"
    assert titres["Visite passée"]["date"]
    for identifiant in ("c-03", "c-04", "inconnu"):
        reponse = bot.get(f"{CONTACTS}/{identifiant}", headers=jeton)
        assert reponse.status_code == 404
        assert reponse.json()["code"] == "CONTACT_INTROUVABLE"


def test_jetons_distincts_et_acces_reserve_a_la_boucle_locale(bot):
    jeton = ouvrir_acces(bot)
    for entetes in ({}, BUREAU, {"X-Therese-Token": "incorrect"}):
        assert bot.get(f"{CONTACTS}/c-01", headers=entetes).status_code == 401
    assert bot.get(GESTION, headers=jeton).status_code == 401
    assert bot.get("/api/memory/contacts", headers=jeton).status_code == 401
    assert bot.get(f"{CONTACTS}/c-01", headers={**jeton, "X-Forwarded-For": "127.0.0.1"}).status_code == 403
    distant = TestClient(app, base_url="http://127.0.0.1:18400", client=("192.0.2.10", 21234))
    assert distant.get(f"{CONTACTS}/c-01", headers=jeton).status_code == 403


def test_rotation_et_revocation_du_jeton(bot, tmp_path):
    premier = ouvrir_acces(bot)
    identifiant = bot.get(GESTION, headers=BUREAU).json()["id"]
    reponse = bot.post(f"{GESTION}/renouveler", headers=BUREAU)
    assert reponse.status_code == 200
    assert reponse.json()["id"] == identifiant
    second = {"X-Therese-Token": reponse.json()["jeton"]}
    assert second != premier
    assert bot.get(f"{CONTACTS}/c-01", headers=premier).status_code == 401
    assert bot.get(f"{CONTACTS}/c-01", headers=second).status_code == 200
    assert premier["X-Therese-Token"] not in (tmp_path / "integration-bot.json").read_text()
    assert second["X-Therese-Token"] not in (tmp_path / "integration-bot.json").read_text()
    assert "jeton" not in bot.get(GESTION, headers=BUREAU).json()
    assert bot.delete(GESTION, headers=BUREAU).status_code == 200
    assert bot.get(f"{CONTACTS}/c-01", headers=second).status_code == 401
    assert bot.post(GESTION, headers=BUREAU, json=ACCORD).json()["id"] == identifiant


def test_jeton_lie_au_profil_charge(bot):
    jeton = ouvrir_acces(bot)

    async def remplacer_profil():
        async with database.get_session_context() as session:
            profil = await session.get(Preference, "profil-fictif")
            await session.delete(profil)
            await session.flush()
            session.add(Preference(id="autre-profil", key=PROFILE_KEY, category=PROFILE_CATEGORY,
                                   value='{"name":"Autre profil fictif"}'))

    asyncio.run(remplacer_profil())
    assert bot.get(f"{CONTACTS}/c-01", headers=jeton).status_code == 401
    assert bot.get(GESTION, headers=BUREAU).json()["actif"] is False
    assert bot.post(GESTION, headers=BUREAU, json=ACCORD).status_code == 201


@pytest.mark.parametrize("params", [{"q": "x"}, {"q": "  "}, {"q": "te\x00ste"}, {"q": "abc", "limit": 11}])
def test_recherche_refusee_sans_refleter_la_saisie(bot, params):
    reponse = bot.get(CONTACTS, headers=ouvrir_acces(bot), params=params)
    assert reponse.status_code == 422
    assert reponse.json() == {"code": "CHAMPS_INVALIDES", "message": "La demande contient des champs invalides."}
