"""US-005 en 0.94. Quitter et installer exigent la session privée du moteur.

Ces essais réactivent le contrôle coupé par le profil de test. L'arrêt différé
est intercepté dès sa programmation, avant tout signal au processus.
"""
import asyncio
import os

import pytest
from app.main import app


@pytest.fixture
def arrets(monkeypatch):
    demandes = []
    creer = asyncio.create_task

    def intercepter(coro, *args, **kwargs):
        if getattr(coro, "__name__", "") == "_delayed_shutdown":
            demandes.append("arrêt")
            coro.close()
            return None
        return creer(coro, *args, **kwargs)

    monkeypatch.setattr(asyncio, "create_task", intercepter)
    monkeypatch.setattr(os, "kill", lambda *a, **k: demandes.append("signal"))
    monkeypatch.setattr(app.state, "session_token", "session-fictive", raising=False)
    monkeypatch.setattr(app.state, "auth_disabled", False)
    return demandes


@pytest.mark.asyncio
@pytest.mark.parametrize("entetes", [
    {},
    {"Origin": "tauri://localhost"},
    {"X-Therese-Token": "ancienne-session"},
])
async def test_shutdown_exige_le_jeton_de_session(client, arrets, entetes):
    resp = await client.post("/api/shutdown", headers=entetes)
    assert resp.status_code == 401
    assert resp.json()["code"] == "UNAUTHORIZED"
    assert arrets == []


@pytest.mark.asyncio
async def test_shutdown_attend_la_session(client, arrets, monkeypatch):
    monkeypatch.setattr(app.state, "session_token", None)
    resp = await client.post("/api/shutdown")
    assert resp.status_code == 503
    assert resp.json()["code"] == "AUTH_NOT_READY"
    assert arrets == []


@pytest.mark.asyncio
@pytest.mark.parametrize("reprise", [None, "trousseau", True])
async def test_shutdown_prive_a_la_fermeture_meme_en_recuperation(client, arrets, monkeypatch, reprise, caplog):
    monkeypatch.setattr(app.state, "reprise_donnees", reprise, raising=False)
    resp = await client.post("/api/shutdown", headers={"X-Therese-Token": "session-fictive"})
    assert resp.status_code == 200
    assert resp.json()["status"] == "shutting_down"
    assert arrets == ["arrêt"]
    assert "session-fictive" not in resp.text + caplog.text


@pytest.mark.asyncio
async def test_endpoint_protege_reste_401_sans_token(client, monkeypatch):
    """Le changement d’arrêt préserve l’authentification des autres routes."""
    monkeypatch.setattr(app.state, "session_token", "tok-test", raising=False)

    resp = await client.get("/api/notifications/count")

    assert resp.status_code == 401


@pytest.mark.asyncio
@pytest.mark.parametrize("jeton", [{}, {"X-Therese-Token": "session-fictive"}])
async def test_shutdown_refuse_une_origine_de_navigateur_non_autorisee(client, arrets, jeton):
    """B-164. Une page web tierce ne doit pas pouvoir éteindre l'application."""
    resp = await client.post(
        "/api/shutdown", headers={"Origin": "http://evil.example", **jeton}
    )

    assert resp.status_code == 403, resp.text
    assert resp.json()["code"] == "ORIGINE_NON_AUTORISEE"
    assert arrets == []


@pytest.mark.asyncio
async def test_shutdown_accepte_l_origine_de_la_fenetre_tauri(client, arrets):
    """L’origine de la fenêtre reste autorisée avec une session en cours."""
    resp = await client.post(
        "/api/shutdown", headers={"Origin": "tauri://localhost", "X-Therese-Token": "session-fictive"}
    )

    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "shutting_down"
    assert arrets == ["arrêt"]
