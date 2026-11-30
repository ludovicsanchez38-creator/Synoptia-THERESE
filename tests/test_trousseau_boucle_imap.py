"""Une demande de trousseau IMAP laisse /health répondre en même temps."""

import asyncio
import sys
from threading import Event
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from app import main
from app.main import app
from app.models.entities import EmailAccount
from app.routers import data, email
from app.services import encryption, reprise_auto
from app.services.maintenance import maintenance_mode
from cryptography.fernet import Fernet
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

COMPTE = {
    "email": "fictif@example.invalid",
    "password": "mot-de-passe-de-recette",
    "imap_host": "imap.example.invalid",
    "smtp_host": "smtp.example.invalid",
}


@pytest.fixture
def trousseau(monkeypatch, tmp_path):
    service = object.__new__(encryption.EncryptionService)
    monkeypatch.setattr(encryption, "_encryption_service", service)
    monkeypatch.setattr(encryption, "THERESE_DIR", tmp_path)
    monkeypatch.setattr(encryption, "KEY_FILE", tmp_path / ".encryption_key")
    monkeypatch.setattr(encryption, "_est_dossier_temporaire", lambda _: False)
    monkeypatch.setattr(encryption, "_try_keyring_available", lambda: True)
    monkeypatch.setattr(
        email.ImapSmtpProvider, "test_connection_details",
        AsyncMock(return_value={"success": True}),
    )


@pytest.mark.asyncio
@pytest.mark.usefixtures("db_session")
async def test_le_trousseau_imap_ne_retarde_pas_la_sante(monkeypatch, trousseau):
    boucle = asyncio.get_running_loop()
    trousseau_interroge = asyncio.Event()
    libere = Event()
    termine = Event()
    cle = Fernet.generate_key()

    def lire_cle(*_):
        boucle.call_soon_threadsafe(trousseau_interroge.set)
        libere.wait(timeout=2)
        termine.set()
        return cle.decode()

    monkeypatch.setitem(sys.modules, "keyring", SimpleNamespace(get_password=lire_cle))

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://127.0.0.1") as client:
        ajout = asyncio.create_task(client.post("/api/email/auth/imap-setup", json=COMPTE))
        try:
            await asyncio.wait_for(trousseau_interroge.wait(), timeout=6)
            assert not termine.is_set(), "La boucle HTTP a attendu la réponse du trousseau"
            assert (await client.get("/health")).status_code == 200
            assert not termine.is_set(), "La santé a attendu la réponse du trousseau"
        finally:
            libere.set()
            resultat = await ajout
        assert resultat.status_code == 200


@pytest.mark.asyncio
async def test_le_delai_imap_ne_cree_pas_de_compte_et_permet_de_reessayer(
    monkeypatch, tmp_path, trousseau, db_session,
):
    cle = Fernet.generate_key()
    libere = Event()
    appels = []

    def lire_cle(*_):
        appels.append(1)
        libere.wait(timeout=2)
        return cle.decode()

    monkeypatch.setattr(encryption, "DELAI_TROUSSEAU", 0.1, raising=False)
    monkeypatch.setitem(sys.modules, "keyring", SimpleNamespace(get_password=lire_cle))
    sauvegarde = tmp_path / "locale.db"
    sauvegarde.write_bytes(b"sauvegarde-simulee")
    monkeypatch.setattr(data, "_backups_dir", lambda: tmp_path)
    creer_archive = Mock(side_effect=RuntimeError("Aucune archive ne doit être créée"))
    monkeypatch.setattr(data, "_create_archive", creer_archive)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://127.0.0.1") as client:
        try:
            for _ in range(2):
                refus = await client.post("/api/email/auth/imap-setup", json=COMPTE)
                assert refus.status_code == 503
                assert "trousseau" in refus.json()["message"].lower()
            assert (await db_session.execute(select(EmailAccount))).scalars().all() == []
            assert appels == [1]
            refus = await client.post("/api/data/restore/locale?confirm=true")
            assert refus.status_code == 503
            assert "trousseau" in refus.json()["message"].lower()
            creer_archive.assert_not_called()
            assert not maintenance_mode.active
            assert sauvegarde.read_bytes() == b"sauvegarde-simulee"
        finally:
            libere.set()
        resultat = await client.post("/api/email/auth/imap-setup", json=COMPTE)
        assert resultat.status_code == 200
        comptes = (await db_session.execute(select(EmailAccount))).scalars().all()
        assert len(comptes) == 1
        assert encryption.decrypt_value(comptes[0].imap_password) == COMPTE["password"]
        assert appels == [1]


@pytest.mark.asyncio
async def test_un_trousseau_en_attente_ne_declenche_pas_la_restauration(
    monkeypatch, tmp_path, trousseau,
):
    cle = Fernet.generate_key()
    libere = Event()

    def lire_cle(*_):
        libere.wait(timeout=2)
        return cle.decode()

    monkeypatch.delenv("THERESE_DB_KEY", raising=False)
    monkeypatch.delenv("THERESE_DB_PLAINTEXT", raising=False)
    monkeypatch.setattr(main.settings, "data_dir", tmp_path)
    base = tmp_path / "therese.db"
    base.write_bytes(b"base-chiffree-simulee")
    monkeypatch.setattr(main.settings, "db_path", base)
    monkeypatch.setattr(main.app.state, "session_token", None, raising=False)
    monkeypatch.setattr(main.app.state, "reprise_donnees", None, raising=False)
    monkeypatch.setattr(encryption, "DELAI_TROUSSEAU", 0.1, raising=False)
    monkeypatch.setitem(sys.modules, "keyring", SimpleNamespace(get_password=lire_cle))
    def verifier(_base):
        encryption.get_db_key_hex()
        raise RuntimeError("Base simulée")

    verification = Mock(side_effect=verifier)
    monkeypatch.setattr(reprise_auto, "verifier_base", verification)

    try:
        async with main.lifespan(app):
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://127.0.0.1") as client:
                etat = await client.get("/health")
                assert etat.json()["status"] == "keychain_unavailable"
                headers = {"X-Therese-Token": app.state.session_token}
                refus = await client.post(
                    "/api/reprise/restaurer", headers=headers,
                    json={"copie": "20261130T220000Z-v0.85.0", "confirmer": True},
                )
                assert refus.status_code == 503
                assert base.read_bytes() == b"base-chiffree-simulee"
                verification.assert_not_called()
    finally:
        libere.set()
        # Laisser le double finir avant de retirer les chemins de test.
        await asyncio.to_thread(encryption.get_encryption_service()._ensure_initialized)
