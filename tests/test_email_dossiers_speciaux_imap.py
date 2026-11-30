"""Le panneau de messagerie doit distinguer les dossiers physiques IMAP."""

from contextlib import contextmanager
from unittest.mock import AsyncMock, MagicMock
from urllib.parse import quote

import pytest
from app.services.email.imap_smtp_provider import ImapSmtpProvider
from imap_tools import MailMessage
from imap_tools.folder import FolderInfo


@pytest.fixture
def boite(monkeypatch):
    serveur = MagicMock()
    serveur.folder.list.return_value = [
        FolderInfo("INBOX", ".", ()),
        FolderInfo("INBOX.INBOX", ".", ("\\Noselect",)),
        FolderInfo("Clients.Drafts", ".", ()),
        FolderInfo("Archives.Drafts", ".", ()),
        FolderInfo("INBOX.Drafts", ".", ()),
        FolderInfo("INBOX.INBOX.Drafts", ".", ("\\dRaFtS",)),
        FolderInfo("INBOX.INBOX.Drafts", ".", ("\\Drafts",)),
        FolderInfo("INBOX.INBOX.Sent", ".", ()),
        FolderInfo("INBOX.Deleted Messages", ".", ()),
        FolderInfo("Courriers écartés", ".", ("\\Junk",)),
        FolderInfo("Clients.Étude, été", ".", ()),
        FolderInfo("INBOX.Consentements", ".", ()),
    ]
    serveur.folder.status.return_value = {"MESSAGES": 3, "UNSEEN": 2}
    serveur.fetch.return_value = []

    @contextmanager
    def connecter(self, initial_folder="INBOX", **_kwargs):
        serveur.dossier_ouvert = initial_folder
        yield serveur

    monkeypatch.setattr(ImapSmtpProvider, "_connect_mailbox", connecter)
    return serveur


async def creer_compte(client):
    reponse = await client.post("/api/email/auth/imap-setup", json={
        "email": "classement@example.test",
        "password": "fictif",
        "imap_host": "127.0.0.1",
        "smtp_host": "127.0.0.1",
    })
    assert reponse.status_code == 200, reponse.text
    return reponse.json()["id"]


@pytest.mark.asyncio
async def test_les_dossiers_systeme_correspondent_aux_rubriques(client, boite):
    compte = await creer_compte(client)
    reponse = await client.get("/api/email/labels", params={"account_id": compte})
    assert reponse.status_code == 200, reponse.text
    labels = reponse.json()
    assert {label["id"] for label in labels if label["type"] == "system"} == {
        "INBOX", "INBOX.INBOX.Drafts", "INBOX.INBOX.Sent", "INBOX.Deleted Messages", "Courriers écartés",
    }
    attendus = {
        "DRAFT": "INBOX.INBOX.Drafts",
        "SENT": "INBOX.INBOX.Sent",
        "TRASH": "INBOX.Deleted Messages",
        "SPAM": "Courriers écartés",
    }
    assert {
        rubrique: label["id"]
        for label in labels
        for rubrique in label.get("systemLabels", [])
        if rubrique in attendus
    } == attendus
    for rubrique, dossier in attendus.items():
        reponse = await client.get("/api/email/messages", params={"account_id": compte, "label_ids": rubrique})
        assert reponse.status_code == 200 and "warning" not in reponse.json()
        assert boite.dossier_ouvert == dossier


@pytest.mark.asyncio
async def test_les_homonymes_personnels_restent_distincts(client, boite):
    compte = await creer_compte(client)
    reponse = await client.get("/api/email/labels", params={"account_id": compte})
    labels = reponse.json()
    assert len(labels) == len({label["id"] for label in labels})
    assert "INBOX.INBOX" not in {label["id"] for label in labels}
    personnels = {label["id"]: label["name"] for label in labels if label["type"] == "user"}
    for dossier in ("Clients.Drafts", "Archives.Drafts", "INBOX.Drafts"):
        assert personnels[dossier] == dossier
    assert personnels["INBOX.Consentements"] == "Consentements"


@pytest.mark.asyncio
@pytest.mark.parametrize("dossier", ["Clients.Drafts", "Archives.Drafts", "Clients.Étude, été"])
async def test_ouvre_le_chemin_personnel_exact(client, boite, dossier):
    compte = await creer_compte(client)
    reponse = await client.get("/api/email/messages", params={"account_id": compte, "label_ids": f"imap:{dossier}"})
    assert reponse.status_code == 200 and "warning" not in reponse.json()
    assert boite.dossier_ouvert == dossier


@pytest.mark.asyncio
async def test_un_dossier_indisponible_ne_montre_pas_la_reception(client, boite):
    compte = await creer_compte(client)
    reponse = await client.get("/api/email/messages", params={"account_id": compte, "label_ids": "imap:INBOX.INBOX"})
    assert reponse.status_code == 200
    assert reponse.json()["messages"] == []
    assert "warning" in reponse.json()
    boite.fetch.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("dossier, separateur", [
    ("INBOX.INBOX.Sent", "."),
    ("INBOX/INBOX/Sent Messages", "/"),
])
async def test_identifiant_envoi_ouvre_la_copie_des_envoyes(
    client, boite, monkeypatch, dossier, separateur,
):
    smtp = AsyncMock()
    monkeypatch.setattr("app.services.email.imap_smtp_provider.aiosmtplib.send", smtp)
    boite.append.return_value = ("OK", [b"[APPENDUID 4 214] Append completed."])
    boite.folder.list.return_value = [
        FolderInfo("INBOX", separateur, ()),
        FolderInfo(dossier, separateur, ("\\Sent",)),
    ]
    reception = MailMessage.from_bytes(
        b"From: autre@example.test\r\nSubject: Courrier entrant\r\n\r\nAutre message."
    )
    reception.uid = "214"

    def chercher(*_args, **_kwargs):
        if boite.dossier_ouvert == "INBOX":
            return [reception]
        if boite.dossier_ouvert != dossier:
            return []
        copie = MailMessage.from_bytes(boite.append.call_args.args[0])
        copie.uid = "214"
        return [copie]

    boite.fetch.side_effect = chercher
    compte = await creer_compte(client)
    params = {"account_id": compte}
    objet = "Courrier envoyé"
    envoi = await client.post("/api/email/messages", params=params, json={
        "to": ["destinataire@example.test"], "subject": objet, "body": "Notre message.",
    })
    assert envoi.status_code == 200, envoi.text
    assert boite.append.call_args.args[1] == dossier
    smtp.assert_awaited_once()

    identifiant = envoi.json()["id"]
    lecture = await client.get(f"/api/email/messages/{quote(identifiant, safe='')}", params=params)
    assert lecture.status_code == 200, lecture.text
    assert lecture.json()["subject"] == objet
    assert identifiant == lecture.json()["id"] == f"{dossier}::214"
    homonyme = await client.get("/api/email/messages/214", params=params)
    assert homonyme.status_code == 200, homonyme.text
    assert homonyme.json()["subject"] == "Courrier entrant"


@pytest.mark.asyncio
async def test_envoi_sans_appenduid_conserve_la_confirmation(client, boite, monkeypatch):
    smtp = AsyncMock()
    monkeypatch.setattr("app.services.email.imap_smtp_provider.aiosmtplib.send", smtp)
    boite.append.return_value = ("OK", [b"Append completed."])
    compte = await creer_compte(client)
    reponse = await client.post("/api/email/messages", params={"account_id": compte}, json={
        "to": ["destinataire@example.test"], "subject": "Essai", "body": "Notre message.",
    })
    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["id"].startswith("sent_")
    assert reponse.json()["labelIds"] == ["SENT"]
    smtp.assert_awaited_once()
