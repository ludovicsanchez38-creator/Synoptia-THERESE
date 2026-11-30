"""Rejeu d’un geste après restauration confirmée d’une base SQLCipher jetable."""

import asyncio

import pytest
from app.main import app
from app.models import database
from app.models.entities import Contact, Preference
from app.routers import data
from app.services.user_profile import PROFILE_CATEGORY, PROFILE_KEY
from fastapi.testclient import TestClient

GESTION = "/api/config/integration-bot"
TACHES_BOT = "/api/bot/v1/taches"
BUREAU = {"X-Therese-Token": "session-fictive-de-restauration"}
PASSE = {"password": "Phrase-fictive-de-restauration"}
TACHE = {"contact_id": "c-restauration-fictive", "titre": "Reprendre le dossier fictif"}
CLE = {"Idempotency-Key": "geste-fictif-avant-la-reprise"}


@pytest.fixture
def local(client, monkeypatch):
    async def peupler():
        async with database.get_session_context() as session:
            session.add_all([
                Preference(
                    id="profil-restauration-fictif", key=PROFILE_KEY, category=PROFILE_CATEGORY,
                    value='{"name":"Profil fictif"}',
                ),
                Contact(id=TACHE["contact_id"], first_name="Camille"),
            ])

    asyncio.run(peupler())
    monkeypatch.setattr(app.state, "auth_disabled", False)
    monkeypatch.setattr(app.state, "session_token", BUREAU["X-Therese-Token"], raising=False)
    return TestClient(
        app, base_url="http://127.0.0.1:18400", client=("127.0.0.1", 21234),
        raise_server_exceptions=False,
    )


@pytest.mark.parametrize("geste_dans_la_sauvegarde", [False, True])
def test_restaurer_invalide_les_rejeux_du_jeton_precedent(local, geste_dans_la_sauvegarde):
    assert database.chiffrement_base_actif()
    accord = {"portees": ["taches:creer"]}
    assert local.delete(GESTION, headers=BUREAU).status_code == 200
    premier = local.post(GESTION, headers=BUREAU, json=accord)
    assert premier.status_code == 201
    ancien_id = premier.json()["id"]
    ancien_jeton = {"X-Therese-Token": premier.json()["jeton"], **CLE}

    if geste_dans_la_sauvegarde:
        assert local.post(TACHES_BOT, headers=ancien_jeton, json=TACHE).status_code == 201

    copie = local.post("/api/data/backup", headers=BUREAU, json=PASSE)
    assert copie.status_code == 200
    copie_id = copie.json()["backup_name"]
    geste = local.post(TACHES_BOT, headers=ancien_jeton, json=TACHE)
    assert geste.status_code == (200 if geste_dans_la_sauvegarde else 201)

    reprise = local.post(f"/api/data/restore/{copie_id}?confirm=true", headers=BUREAU, json=PASSE)
    assert reprise.status_code == 200
    assert local.get(GESTION, headers=BUREAU).json()["actif"] is False
    assert local.post(TACHES_BOT, headers=ancien_jeton, json=TACHE).status_code == 401
    assert len(local.get("/api/tasks/", headers=BUREAU).json()) == int(geste_dans_la_sauvegarde)
    journal = local.get("/api/crm/activities?type=agent_action", headers=BUREAU)
    assert journal.status_code == 200
    assert len(journal.json()) == int(geste_dans_la_sauvegarde)

    nouveau = local.post(GESTION, headers=BUREAU, json=accord)
    assert nouveau.status_code == 201 and nouveau.json()["id"] != ancien_id
    entetes = {"X-Therese-Token": nouveau.json()["jeton"], "Idempotency-Key": "nouveau-geste-fictif-apres-reprise"}
    assert local.post(TACHES_BOT, headers=entetes, json={**TACHE, "titre": "Nouveau geste"}).status_code == 201


def test_retablissement_confirme_conserve_le_jeton_et_le_recu(local, monkeypatch):
    assert local.delete(GESTION, headers=BUREAU).status_code == 200
    accord = local.post(GESTION, headers=BUREAU, json={"portees": ["taches:creer"]})
    assert accord.status_code == 201
    integration = accord.json()
    entetes = {"X-Therese-Token": integration["jeton"], **CLE}
    copie_initiale = local.post("/api/data/backup", headers=BUREAU, json=PASSE)
    assert copie_initiale.status_code == 200
    geste = local.post(TACHES_BOT, headers=entetes, json=TACHE)
    assert geste.status_code == 201

    def signaler_une_base_de_remplacement_illisible():
        raise RuntimeError("Échec fictif du contrôle de la base de remplacement.")

    monkeypatch.setattr(data, "_verify_restored_db", signaler_une_base_de_remplacement_illisible)
    nom = copie_initiale.json()["backup_name"]
    reprise = local.post(f"/api/data/restore/{nom}?confirm=true", headers=BUREAU, json=PASSE)
    assert reprise.status_code == 500
    assert data.RETOUR_ARRIERE_REUSSI in reprise.json()["message"]
    assert [tache["id"] for tache in local.get("/api/tasks/", headers=BUREAU).json()] == [geste.json()["id"]]
    etat = local.get(GESTION, headers=BUREAU).json()
    assert etat["id"] == integration["id"] and etat["actif"] is True
    rejeu = local.post(TACHES_BOT, headers=entetes, json=TACHE)
    assert rejeu.status_code == 200 and rejeu.json() == geste.json()
