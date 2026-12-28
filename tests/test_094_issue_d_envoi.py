"""Un envoi qui casse : la carte acceptée dit « parti », « pas parti » ou « peut-être », selon ce que le serveur a vraiment pris (relecture des pannes)."""
import asyncio
import contextlib
import socket
import struct
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import aiosmtplib
import httpx
import pytest
from app.models.database import get_session_context
from app.models.entities import EmailAccount
from app.services import http_client, issue_envoi, workspace_tools
from app.services.email import imap_smtp_provider
from app.services.encryption import encrypt_value

ZOE = "zoe@exemple.test"
MAIL = {"to": ZOE, "subject": "Votre devis", "body": "Bonjour Zoé"}


class ServeurSmtp:
    """Il tombe à l'étape voulue, et retient ce qu'il a vraiment pris."""

    def __init__(self, etape):
        self.etape, self.pris = etape, 0

    async def servir(self, lire, ecrire):
        async def dire(ligne):
            ecrire.write(ligne.encode() + b"\r\n")
            await ecrire.drain()

        def couper():  # un vrai RST, comme une box qui oublie la connexion
            ecrire.get_extra_info("socket").setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
            ecrire.transport.abort()

        reponses = {"EHLO": "250-faux.test\r\n250 AUTH PLAIN LOGIN", "AUTH": "235 ok", "MAIL": "250 ok", "RCPT": "250 ok", "QUIT": "221 bye"}
        reponses |= {"535": {"AUTH": "535 5.7.8 authentication failed"}, "sans AUTH": {"EHLO": "250 faux.test"}, "450": {"RCPT": "450 4.2.1 greylisted"},
                     "550": {"RCPT": "550 5.1.1 unknown user"}}.get(self.etape, {})
        with contextlib.suppress(ConnectionError, asyncio.IncompleteReadError):
            if self.etape == "accueil":
                return couper()
            await dire("220 faux.test ESMTP")
            while ligne := await lire.readline():
                mot = ligne.decode().split()[0].upper()
                if mot != "DATA":
                    await dire(reponses.get(mot, "250 ok"))
                    continue
                await dire("354 go")
                await lire.readuntil(b"\r\n.\r\n")
                self.pris += 1
                if self.etape == "accuse":
                    return couper()
                await dire("250 2.0.0 queued")


async def envoyer(compte):
    async with get_session_context() as session:
        session.add(compte)
    async with get_session_context() as session:
        recu = await workspace_tools.execute_workspace_tool("send_email", dict(MAIL), session)
    return recu.issue["success"], str(recu)


@pytest.mark.parametrize(("etape", "pris", "issue", "attendu", "interdit"), [
    ("accuse", 1, None, "peut-être parti", "Rien n'a été envoyé"),
    ("accueil", 0, False, "ne répond pas", "peut-être"),
    ("535", 0, False, "refuse ton mot de passe", "peut-être"),
    ("sans AUTH", 0, False, "Vérifie la sécurité et le port", "peut-être"),
    ("450", 0, False, "L'adresse n'est pas en cause", "Vérifie-la avec la personne"),
    ("550", 0, False, "refuse l'adresse " + ZOE, "peut-être"),
    ("", 1, True, "E-mail envoyé à " + ZOE, "peut-être"),
])
async def test_smtp(client, monkeypatch, etape, pris, issue, attendu, interdit):
    vrai = aiosmtplib.send
    monkeypatch.setattr(imap_smtp_provider.aiosmtplib, "send", lambda msg, **o: vrai(msg, **{**o, "use_tls": False, "start_tls": False}))
    monkeypatch.setattr(workspace_tools, "ATTENTES_DE_LA_COPIE_S", ())
    monkeypatch.setattr(imap_smtp_provider.ImapSmtpProvider, "_connect_mailbox", lambda *_a, **_k: (_ for _ in ()).throw(OSError("pas de boîte")))
    double = ServeurSmtp(etape)
    serveur = await asyncio.start_server(double.servir, "127.0.0.1", 0)
    try:
        dite, recu = await envoyer(EmailAccount(
            id="atelier", email="atelier@exemple.test", provider="imap", imap_host="127.0.0.1", imap_password=encrypt_value("fictif"),
            smtp_host="127.0.0.1", smtp_port=serveur.sockets[0].getsockname()[1], smtp_use_tls=True))
    finally:
        serveur.close()
    assert double.pris == pris and dite is issue
    assert attendu in recu and interdit not in recu
    if etape == "accuse":  # un serveur SMTP ne range rien : l'absence de copie ne prouve rien
        assert "Vérifie avec la personne" in recu and "vérifie dans tes messages envoyés" not in recu


COUPURES = [httpx.ReadTimeout(""), httpx.ReadError("[Errno 104] Connection reset by peer"),
            httpx.RemoteProtocolError("Server disconnected without sending a response.")]
JAMAIS_ARRIVE = [httpx.ConnectError("[Errno -3] Temporary failure in name resolution"), httpx.ConnectTimeout("")]


@pytest.mark.parametrize("compte", ["gmail", "microsoft"])
@pytest.mark.parametrize(("reponse", "issue", "attendu"), [
    *((c, None, "vérifie dans tes messages envoyés") for c in COUPURES),
    *((c, False, "Vérifie ta connexion internet") for c in JAMAIS_ARRIVE),
    (500, None, "peut-être parti"), (429, False, "limite"), (401, False, "econnect"), (400, False, "a refusé"), (413, False, "Le mail n'est pas parti"),
])
async def test_gmail_et_microsoft(client, monkeypatch, compte, reponse, issue, attendu):
    def repondre(requete):
        if requete.url.path.endswith("/me/messages"):
            return httpx.Response(201, json={"id": "brouillon"})
        if not requete.url.path.endswith("/send"):
            return httpx.Response(200, json={"messages": [], "value": []})
        if isinstance(reponse, Exception):
            raise reponse
        return httpx.Response(reponse, json={"error": {"message": "Invalid something, please reconnect"}})

    monkeypatch.setattr(http_client, "_http_client", httpx.AsyncClient(transport=httpx.MockTransport(repondre)))
    if compte == "microsoft":
        from app.services.email.microsoft_provider import MicrosoftEmailProvider
        monkeypatch.setattr(workspace_tools, "_get_email_provider", AsyncMock(return_value=(MicrosoftEmailProvider("jeton", "atelier"), None)))
    dite, recu = await envoyer(EmailAccount(id="atelier", email="atelier@exemple.test", provider="gmail", access_token=encrypt_value("jeton"),
                                            token_expiry=datetime.now(UTC) + timedelta(hours=1)))
    assert dite is issue and attendu in recu
    assert ("Rien n'a été envoyé" in recu) is (issue is False) and "please" not in recu


@pytest.mark.parametrize(("panne", "attendu"), [
    (httpx.ConnectError("pas de réseau"), "Vérifie ta connexion internet"),
    (ValueError("jeton illisible"), "Reconnecte-le dans Mail"),
])
async def test_le_compte_ne_s_ouvre_pas(client, monkeypatch, panne, attendu):
    """« Issue indéterminée », ou une phrase en anglais, alors que rien n'avait pu partir."""
    monkeypatch.setattr(workspace_tools, "_get_email_provider", AsyncMock(side_effect=panne))
    async with get_session_context() as session:
        recu = await workspace_tools.execute_workspace_tool("send_email", dict(MAIL), session)
    assert recu.issue["success"] is False and attendu in recu and issue_envoi.RIEN in recu
