"""Contrat HTTP du pont Bot sur un profil et des contacts fictifs."""

import asyncio
from concurrent.futures import ThreadPoolExecutor

import pytest
from app.config import settings
from app.main import app
from app.models import database
from app.models.entities import Activity, Contact, Preference
from app.services.user_profile import PROFILE_CATEGORY, PROFILE_KEY
from fastapi.testclient import TestClient
from sqlalchemy import event
from sqlalchemy.exc import OperationalError

GESTION = "/api/config/integration-bot"
CONTACTS = "/api/bot/v1/contacts"
TACHES = "/api/bot/v1/taches"
BUREAU = {"X-Therese-Token": "session-fictive-bureau"}
ACCORD = {"portees": ["contacts:lire"]}


@pytest.fixture(name="bot")
def client_bot(client, monkeypatch, tmp_path):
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


def ouvrir_acces(bot, portees=("contacts:lire",)):
    reponse = bot.post(GESTION, headers=BUREAU, json={"portees": list(portees)})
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
    acces_persistes = (tmp_path / "integration-bot.json").read_text(encoding="utf-8")
    assert premier["X-Therese-Token"] not in acces_persistes
    assert second["X-Therese-Token"] not in acces_persistes
    assert "empreinte_lecture" not in acces_persistes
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


TACHE = {"contact_id": "c-01", "titre": "Proposer un créneau", "echeance": "2026-12-03"}
CLE = {"Idempotency-Key": "geste-fictif-123456"}


def test_hermes_separe_lecture_et_ecriture_et_conserve_le_recu(bot, tmp_path):
    demande = {"portees": ["contacts:lire", "taches:creer"], "separer_jetons": True}
    reponse = bot.post(GESTION, headers=BUREAU, json=demande)
    assert reponse.status_code == 201
    assert reponse.headers["Cache-Control"] == "no-store"
    acces = reponse.json()
    lecture = {"X-Therese-Token": acces["jeton_lecture"]}
    ecriture = {"X-Therese-Token": acces["jeton"]}
    assert lecture != ecriture
    assert bot.get(f"{CONTACTS}/c-01", headers=lecture).status_code == 200
    assert bot.get(f"{CONTACTS}/c-01", headers=ecriture).status_code == 403
    assert bot.post(TACHES, headers={**lecture, **CLE}, json=TACHE).status_code == 403
    for jeton in (lecture, ecriture):
        assert bot.get(GESTION, headers=jeton).status_code == 401
        assert bot.get("/api/config/llm", headers=jeton).status_code == 401

    creation = bot.post(TACHES, headers={**ecriture, **CLE}, json=TACHE)
    assert creation.status_code == 201
    etat = bot.get(GESTION, headers=BUREAU).json()
    assert etat["jetons_separes"] is True
    assert "jeton_lecture" not in etat and "jeton" not in etat
    stockage = (tmp_path / "integration-bot.json").read_text(encoding="utf-8")
    assert not any(jeton["X-Therese-Token"] in stockage for jeton in (lecture, ecriture))

    rotation = bot.post(f"{GESTION}/renouveler", headers=BUREAU)
    assert rotation.status_code == 200
    assert rotation.headers["Cache-Control"] == "no-store"
    nouveaux = rotation.json()
    assert nouveaux["id"] == acces["id"]
    assert bot.get(f"{CONTACTS}/c-01", headers=lecture).status_code == 401
    assert bot.post(TACHES, headers={**ecriture, **CLE}, json=TACHE).status_code == 401

    lecture = {"X-Therese-Token": nouveaux["jeton_lecture"]}
    ecriture = {"X-Therese-Token": nouveaux["jeton"]}
    assert bot.get(f"{CONTACTS}/c-01", headers=lecture).status_code == 200
    rejoue = bot.post(TACHES, headers={**ecriture, **CLE}, json=TACHE)
    assert rejoue.status_code == 200
    assert rejoue.json() == creation.json()
    assert len(bot.get("/api/tasks/", headers=BUREAU).json()) == 1
    assert bot.delete(GESTION, headers=BUREAU).status_code == 200
    assert bot.get(f"{CONTACTS}/c-01", headers=lecture).status_code == 401
    assert bot.post(TACHES, headers={**ecriture, **CLE}, json=TACHE).status_code == 401


@pytest.mark.parametrize("portees", [["contacts:lire"], ["taches:creer"]])
def test_hermes_exige_les_deux_familles_pour_separer_les_jetons(bot, portees):
    demande = {"portees": portees, "separer_jetons": True}
    reponse = bot.post(GESTION, headers=BUREAU, json=demande)
    assert reponse.status_code == 422
    assert reponse.json()["message"] == "Choisis au moins un accès de lecture et un accès d’écriture."
    assert bot.get(GESTION, headers=BUREAU).json()["actif"] is False


def test_tache_recue_une_fois_apres_rotation_et_visible_dans_le_journal(bot):
    jeton = ouvrir_acces(bot, ("contacts:lire", "taches:creer"))
    premier = bot.post(TACHES, headers={**jeton, **CLE}, json=TACHE)
    assert premier.status_code == 201
    recu = premier.json()
    assert set(recu) == {"id", "cree_le"}
    assert recu["cree_le"].endswith("Z")

    rotation = bot.post(f"{GESTION}/renouveler", headers=BUREAU)
    renouvele = {"X-Therese-Token": rotation.json()["jeton"], **CLE}
    rejoue = bot.post(TACHES, headers=renouvele, json={"description": None, **TACHE})
    assert rejoue.status_code == 200
    assert rejoue.json() == recu
    conflit = bot.post(TACHES, headers=renouvele, json={**TACHE, "titre": "Autre titre"})
    assert conflit.status_code == 409
    assert conflit.json() == {"code": "CLE_REUTILISEE", "message": "Cette clé désigne déjà un autre geste."}

    (tache,) = bot.get("/api/tasks/", headers=BUREAU).json()
    assert tache["id"] == recu["id"]
    assert tache["contact_id"] == "c-01"
    assert tache["due_date"].startswith("2026-12-03T00:00:00")
    assert (tache["status"], tache["priority"]) == ("todo", "medium")
    (trace,) = bot.get(
        "/api/crm/activities", headers=BUREAU, params={"type": "agent_action", "contact_id": "c-01"},
    ).json()
    assert trace["title"] == "Création de tâche par THÉRÈSE Bot"
    assert trace["description"] is None
    assert TACHE["titre"] not in str(trace)
    assert CLE["Idempotency-Key"] not in str(trace)


def test_tache_exige_une_portee_distincte(bot):
    jeton = ouvrir_acces(bot)
    assert bot.post(TACHES, headers={**BUREAU, **CLE}, json=TACHE).status_code == 401
    assert bot.post(TACHES, headers={**jeton, **CLE}, json=TACHE).status_code == 403
    assert bot.get("/api/tasks/", headers=BUREAU).json() == []


@pytest.mark.parametrize(("changement", "cle", "statut"), [
    ({}, {}, 422),
    ({}, {"Idempotency-Key": "trop-court"}, 422),
    ({"titre": "ligne\nsuivante"}, CLE, 422),
    ({"titre": "    "}, CLE, 422),
    ({"description": "texte\x00fictif"}, CLE, 422),
    ({"echeance": "2026-12-03T00:00:00Z"}, CLE, 422),
    ({"contact_id": ".."}, CLE, 422),
    ({"contact_id": "c-03"}, CLE, 404),
    ({"contact_id": "inconnu"}, CLE, 404),
    ({"project_id": "dossier"}, CLE, 422),
])
def test_tache_refuse_avant_mutation(bot, changement, cle, statut):
    jeton = ouvrir_acces(bot, ("taches:creer",))
    reponse = bot.post(TACHES, headers={**jeton, **cle}, json={**TACHE, **changement})
    assert reponse.status_code == statut
    assert set(reponse.json()) == {"code", "message"}
    assert bot.get("/api/tasks/", headers=BUREAU).json() == []
    assert bot.get("/api/crm/activities", headers=BUREAU, params={"type": "agent_action"}).json() == []


def test_deux_appels_simultanes_creent_une_seule_tache(bot):
    jeton = ouvrir_acces(bot, ("taches:creer",))

    def appeler():
        return bot.post(TACHES, headers={**jeton, **CLE}, json=TACHE)

    with ThreadPoolExecutor(max_workers=2) as pool:
        premier, second = [essai.result() for essai in (pool.submit(appeler), pool.submit(appeler))]
    assert sorted([premier.status_code, second.status_code]) == [200, 201]
    assert premier.json() == second.json()
    assert len(bot.get("/api/tasks/", headers=BUREAU).json()) == 1


def test_un_recu_non_persistable_annule_la_tache_et_la_trace(bot):
    jeton = ouvrir_acces(bot, ("taches:creer",))
    moteur = database.async_engine.sync_engine

    def refuser_le_recu(_conn, _curseur, sql, _params, _contexte, _lot):
        if sql.startswith("INSERT INTO bot_receipts"):
            raise OperationalError(None, None, OSError("Panne synthétique"))

    event.listen(moteur, "before_cursor_execute", refuser_le_recu)
    try:
        echec = bot.post(TACHES, headers={**jeton, **CLE}, json=TACHE)
    finally:
        event.remove(moteur, "before_cursor_execute", refuser_le_recu)
    assert echec.status_code == 503
    assert echec.json()["code"] == "BOT_INDISPONIBLE"
    assert bot.get("/api/tasks/", headers=BUREAU).json() == []
    assert bot.get("/api/crm/activities", headers=BUREAU, params={"type": "agent_action"}).json() == []
    assert bot.post(TACHES, headers={**jeton, **CLE}, json=TACHE).status_code == 201
