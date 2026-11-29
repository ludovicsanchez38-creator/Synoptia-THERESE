"""Les octets choisis dans le composeur parviennent au bon transport."""
from base64 import b64encode
from unittest.mock import AsyncMock, MagicMock, patch
from urllib.parse import quote

import httpx
import pytest
from app.models.database import get_session_context
from app.models.entities import EmailAccount
from app.routers import email
from app.services.email.base_provider import EmailAttachmentDTO
from app.services.gmail_service import GmailService
from fastapi import HTTPException

PIECE = ("devis été.pdf", b"contenu fictif", "application/pdf")


@pytest.fixture
async def comptes_mail():
    async with get_session_context() as session:
        for fournisseur in ("gmail", "imap"):
            session.add(EmailAccount(id=f"jointes-{fournisseur}", email=f"{fournisseur}@example.test",
                                     provider=fournisseur))
        await session.commit()


def demande(contenu=PIECE[1]):
    return {
        "to": ["client@example.test"],
        "subject": "Devis",
        "body": "Bonjour",
        "attachments": [{
            "filename": PIECE[0], "content_type": PIECE[2],
            "content_base64": b64encode(contenu).decode(),
        }],
    }


@pytest.mark.asyncio
@pytest.mark.parametrize("fournisseur", ["gmail", "imap"])
@pytest.mark.parametrize("route", ["/messages", "/messages/draft"])
async def test_le_composeur_transmet_les_octets(client, comptes_mail, fournisseur, route):
    transport = MagicMock()
    if fournisseur == "gmail":
        transport.send_message = AsyncMock(return_value={"id": "envoye"})
        transport.create_draft = AsyncMock(return_value={"message": {"id": "brouillon"}})
    else:
        transport.send_message = AsyncMock(return_value="envoye")
        transport.create_draft = AsyncMock(return_value="brouillon")
    with (
        patch.object(email, "get_email_provider", return_value=transport),
        patch.object(email, "get_gmail_service_for_account", return_value=transport),
    ):
        réponse = await client.post(f"/api/email{route}?account_id=jointes-{fournisseur}", json=demande())
    assert réponse.status_code == 200, réponse.text
    appel = transport.create_draft.call_args if route.endswith("/draft") else transport.send_message.call_args
    envoyées = appel.kwargs.get("attachments") if fournisseur == "gmail" else appel.args[0].attachments
    assert envoyées == [PIECE]


@pytest.mark.asyncio
async def test_le_total_depasse_la_limite_avant_appel_du_transport(client, comptes_mail, monkeypatch):
    monkeypatch.setattr(email, "LIMITE_PIECES_JOINTES", 20, raising=False)
    charge = demande()
    charge["attachments"] *= 2
    with patch.object(email, "get_gmail_service_for_account") as transport:
        réponse = await client.post("/api/email/messages?account_id=jointes-gmail", json=charge)
    assert réponse.status_code == 413
    assert "poids" in réponse.json()["message"].lower()
    transport.assert_not_called()


@pytest.mark.asyncio
async def test_le_refus_de_taille_du_compte_gmail_reste_lisible(client, comptes_mail):
    transport = MagicMock()
    transport.send_message = AsyncMock(side_effect=HTTPException(400, "Message size exceeds fixed maximum message size"))
    with patch.object(email, "get_gmail_service_for_account", return_value=transport):
        réponse = await client.post("/api/email/messages?account_id=jointes-gmail", json=demande())
    assert réponse.status_code == 413
    assert "limite" in réponse.json()["message"].lower()


@pytest.mark.asyncio
async def test_le_refus_de_taille_gmail_sans_json_reste_lisible(client, comptes_mail):
    http = MagicMock()
    http.request = AsyncMock(return_value=httpx.Response(413, text="<html>Message too large</html>"))
    with (
        patch.object(email, "get_gmail_service_for_account", return_value=GmailService("factice")),
        patch("app.services.gmail_service.get_http_client", new=AsyncMock(return_value=http)),
    ):
        réponse = await client.post("/api/email/messages?account_id=jointes-gmail", json=demande())
    assert réponse.status_code == 413
    assert "limite" in réponse.json()["message"].lower()


@pytest.mark.asyncio
@pytest.mark.parametrize("fournisseur", ["gmail", "imap"])
async def test_la_reouverture_recharge_les_pieces_du_bon_compte(client, comptes_mail, fournisseur):
    transport = MagicMock()
    identifiant = "brouillon" if fournisseur == "gmail" else "[Mail]/Brouillons::42"
    if fournisseur == "gmail":
        transport.create_draft = AsyncMock(return_value={"message": {"id": identifiant}})
        transport.get_message = AsyncMock(return_value={"raw": GmailService._encoder_message(
            ["client@example.test"], "Devis", "<p>Bonjour</p>", html=True, attachments=[PIECE],
        )})
    else:
        transport.create_draft = AsyncMock(return_value=identifiant)
        transport.get_message = AsyncMock(return_value=MagicMock(attachments=[
            EmailAttachmentDTO(filename=PIECE[0], size=len(PIECE[1]), content_type=PIECE[2], content=PIECE[1]),
        ]))
    with (
        patch.object(email, "get_email_provider", return_value=transport),
        patch.object(email, "get_gmail_service_for_account", return_value=transport),
    ):
        sauvegarde = await client.post(f"/api/email/messages/draft?account_id=jointes-{fournisseur}", json=demande())
        assert sauvegarde.status_code == 200, sauvegarde.text
        local = await client.get(f"/api/memory/drafts/email/{quote(identifiant, safe='')}")
        assert local.status_code == 200, local.text
        assert local.json()["has_attachments"] is True
        url = "/api/email/draft-attachments"
        étranger = "imap" if fournisseur == "gmail" else "gmail"
        params = {"message_id": identifiant, "account_id": f"jointes-{étranger}"}
        refus = await client.get(url, params=params)
        assert refus.status_code == 404
        transport.get_message.assert_not_called()
        reprise = await client.get(url, params={**params, "account_id": f"jointes-{fournisseur}"})
        assert reprise.status_code == 200, reprise.text
        assert reprise.json() == demande()["attachments"]
