"""THÉRÈSE 0.90, lot 4 : le volet Mail.

Deux routes demandées par l'audit des personas (Nathalie, assistante BTP,
cent mails par jour) :

- **Archiver** (`POST /api/email/messages/{id}/archive`) : le message quitte la
  boîte de réception sans passer par la corbeille. Gmail retire le libellé
  INBOX, Microsoft déplace vers le dossier Archive, IMAP vers le dossier
  d'archives du serveur ; sans ce dossier, refus 409 qui le dit, et rien
  n'est déplacé ailleurs en silence.
- **La fiche de l'expéditeur** (`GET /api/memory/contacts/par-adresse`) : le
  nom de l'expéditeur ouvre la fiche du client. Aucune, une, ou plusieurs
  fiches : l'écran choisit, le moteur ne tire pas au hasard.
"""

from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from app.models.entities import Contact, EmailAccount, EmailMessage
from app.services.email.imap_smtp_provider import DossierArchivesAbsent, ImapSmtpProvider
from app.services.email_cache import lire_message_cache


async def _poser_compte_imap(client) -> str:
    reponse = await client.post(
        "/api/email/auth/imap-setup",
        json={
            "email": "lot4@example.invalid", "password": "mot-de-passe",
            "imap_host": "127.0.0.1", "imap_port": 9, "smtp_host": "127.0.0.1", "smtp_port": 9,
        },
    )
    assert reponse.status_code == 200, reponse.text
    return reponse.json()["id"]


async def _poser_compte(db_session, provider: str) -> str:
    db_session.add(EmailAccount(id=f"compte-{provider}", email=f"{provider}@example.invalid", provider=provider))
    db_session.add(EmailMessage(
        id="msg1", account_id=f"compte-{provider}", thread_id="t1", subject="Facture", from_email="a@b.invalid",
        to_emails="[]", date=datetime(2026, 12, 5, 9, 0), internal_date=datetime(2026, 12, 5, 9, 0), labels='["INBOX"]',
    ))
    await db_session.commit()
    return f"compte-{provider}"


class TestArchiver:
    @pytest.mark.asyncio
    async def test_gmail_retire_le_libelle_inbox_et_rien_d_autre(self, client, db_session):
        compte = await _poser_compte(db_session, "gmail")
        gmail = MagicMock()
        gmail.modify_message = AsyncMock(return_value={"id": "msg1", "labelIds": []})
        with patch("app.routers.email.get_gmail_service_for_account", AsyncMock(return_value=gmail)):
            reponse = await client.post(f"/api/email/messages/msg1/archive?account_id={compte}")
        assert reponse.status_code == 200, reponse.text
        assert reponse.json() == {"archived": True, "message_id": "msg1"}
        gmail.modify_message.assert_awaited_once_with(message_id="msg1", remove_label_ids=["INBOX"])
        db_session.expire_all()
        assert await lire_message_cache(db_session, compte, "msg1") is None

    @pytest.mark.asyncio
    async def test_microsoft_deplace_vers_le_dossier_archive(self, client, db_session):
        compte = await _poser_compte(db_session, "microsoft")
        fournisseur = MagicMock()
        fournisseur.move_message = AsyncMock(return_value=SimpleNamespace(id="msg1"))
        with patch("app.routers.email.provider_courrier_microsoft", AsyncMock(return_value=fournisseur)):
            reponse = await client.post(f"/api/email/messages/msg1/archive?account_id={compte}")
        assert reponse.status_code == 200, reponse.text
        fournisseur.move_message.assert_awaited_once_with("msg1", "archive")

    @pytest.mark.asyncio
    async def test_imap_passe_par_le_dossier_d_archives(self, client):
        compte = await _poser_compte_imap(client)
        provider = MagicMock()
        provider.archive_message = AsyncMock(return_value="Archives")
        with (
            patch("app.routers.email.get_email_provider", return_value=provider),
            patch("app.routers.email.decrypt_value", return_value="secret"),
        ):
            reponse = await client.post(f"/api/email/messages/msg1/archive?account_id={compte}")
        assert reponse.status_code == 200, reponse.text
        provider.archive_message.assert_awaited_once_with("msg1")

    @pytest.mark.asyncio
    async def test_imap_sans_dossier_d_archives_refuse_en_le_disant(self, client):
        compte = await _poser_compte_imap(client)
        provider = MagicMock()
        provider.archive_message = AsyncMock(side_effect=DossierArchivesAbsent("Ce compte n'a pas de dossier d'archives."))
        with (
            patch("app.routers.email.get_email_provider", return_value=provider),
            patch("app.routers.email.decrypt_value", return_value="secret"),
        ):
            reponse = await client.post(f"/api/email/messages/msg1/archive?account_id={compte}")
        assert reponse.status_code == 409
        assert "dossier d'archives" in reponse.json()["message"]

    @pytest.mark.asyncio
    async def test_imap_en_panne_rend_502_sans_texte_technique(self, client):
        compte = await _poser_compte_imap(client)
        provider = MagicMock()
        provider.archive_message = AsyncMock(side_effect=OSError("[Errno 61] Connection refused"))
        with (
            patch("app.routers.email.get_email_provider", return_value=provider),
            patch("app.routers.email.decrypt_value", return_value="secret"),
        ):
            reponse = await client.post(f"/api/email/messages/msg1/archive?account_id={compte}")
        assert reponse.status_code == 502
        assert "Errno" not in reponse.json()["message"]

    @pytest.mark.asyncio
    async def test_compte_inconnu_404(self, client):
        reponse = await client.post("/api/email/messages/msg1/archive?account_id=inconnu")
        assert reponse.status_code == 404


class _Boite:
    """Une boîte IMAP minimale : ses dossiers, et les déplacements demandés."""

    def __init__(self, dossiers):
        self.dossiers = dossiers
        self.deplacements: list[tuple[list[str], str]] = []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def move(self, uids, destination):
        self.deplacements.append((list(uids), destination))


def _fournisseur_imap(monkeypatch, dossiers):
    fournisseur = ImapSmtpProvider.__new__(ImapSmtpProvider)
    fournisseur._imap_host = "imap.example.invalid"
    boite = _Boite(dossiers)
    monkeypatch.setattr(fournisseur, "_dossier_et_uid", lambda _id: ("INBOX", "42"), raising=False)
    monkeypatch.setattr(fournisseur, "_connect_mailbox", lambda **_k: boite, raising=False)
    monkeypatch.setattr(ImapSmtpProvider, "_dossiers_selectionnables", staticmethod(lambda _m: dossiers))
    return fournisseur, boite


def _info(nom: str, *flags: str):
    return SimpleNamespace(name=nom, delim="/", flags=flags)


class TestArchiverImap:
    @pytest.mark.asyncio
    async def test_le_dossier_marque_archive_est_choisi(self, monkeypatch):
        fournisseur, boite = _fournisseur_imap(monkeypatch, {
            "INBOX": _info("INBOX"), "Classement": _info("Classement", "\\Archive"), "Archives": _info("Archives"),
        })
        assert await fournisseur.archive_message("INBOX:42") == "Classement"
        assert boite.deplacements == [(["42"], "Classement")]

    @pytest.mark.asyncio
    async def test_sans_attribut_le_nom_usuel_vaut(self, monkeypatch):
        fournisseur, boite = _fournisseur_imap(monkeypatch, {"INBOX": _info("INBOX"), "Archives": _info("Archives")})
        assert await fournisseur.archive_message("INBOX:42") == "Archives"
        assert boite.deplacements == [(["42"], "Archives")]

    @pytest.mark.asyncio
    async def test_sans_dossier_d_archives_rien_ne_bouge(self, monkeypatch):
        fournisseur, boite = _fournisseur_imap(monkeypatch, {"INBOX": _info("INBOX"), "Factures": _info("Factures")})
        with pytest.raises(DossierArchivesAbsent):
            await fournisseur.archive_message("INBOX:42")
        assert boite.deplacements == []


class TestFicheParAdresse:
    @pytest.mark.asyncio
    async def test_aucune_une_ou_plusieurs_fiches(self, client, db_session):
        db_session.add_all([
            Contact(id="c1", first_name="Paul", last_name="Fictif", email="Paul@Exemple.invalid"),
            Contact(id="c2", first_name="Inès", last_name="Modèle", email="ines@exemple.invalid"),
            Contact(id="c3", first_name="Inès", last_name="Doublon", email="ines@exemple.invalid"),
        ])
        await db_session.commit()

        aucune = (await client.get("/api/memory/contacts/par-adresse?email=personne@exemple.invalid")).json()
        assert aucune == {"contacts": [], "plus": False}

        une = (await client.get("/api/memory/contacts/par-adresse?email=%20paul@exemple.INVALID%20")).json()
        assert [c["id"] for c in une["contacts"]] == ["c1"]
        assert une["contacts"][0]["first_name"] == "Paul"

        plusieurs = (await client.get("/api/memory/contacts/par-adresse?email=ines@exemple.invalid")).json()
        assert sorted(c["id"] for c in plusieurs["contacts"]) == ["c2", "c3"]

    @pytest.mark.asyncio
    async def test_la_route_ne_se_confond_pas_avec_une_fiche(self, client):
        reponse = await client.get("/api/memory/contacts/par-adresse?email=ab")
        assert reponse.status_code == 422
