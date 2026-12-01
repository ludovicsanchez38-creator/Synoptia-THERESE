"""Lecture des pièces reçues par les routes publiques de la messagerie."""

from unittest.mock import AsyncMock, MagicMock, patch
from urllib.parse import unquote

import pytest
from app.models.database import get_session_context
from app.models.entities import EmailAccount
from app.routers import email
from app.services.email.base_provider import EmailAttachmentDTO, EmailMessageDTO
from app.services.gmail_service import GmailService

MESSAGE = "[Travail]/Devis::42"
NOM = "Devis été.pdf"
CONTENU = b"contenu du devis fictif"


@pytest.fixture
async def compte_pieces():
    async with get_session_context() as session:
        for fournisseur in ("imap", "gmail"):
            session.add(EmailAccount(
                id=f"pieces-{fournisseur}", email=f"{fournisseur}@example.test", provider=fournisseur,
            ))
        await session.commit()


async def test_lecture_imap_garde_le_dossier_et_les_octets(client, compte_pieces):
    transport = MagicMock()
    transport.get_message = AsyncMock(return_value=EmailMessageDTO(
        id=MESSAGE, body_plain="Voici le devis.", has_attachments=True, attachment_count=2,
        attachments=[
            EmailAttachmentDTO(NOM, "application/pdf", len(CONTENU), attachment_id="0"),
            EmailAttachmentDTO(NOM, "application/pdf", 0, attachment_id="1"),
        ],
    ))
    transport.get_attachment = AsyncMock(side_effect=[
        EmailAttachmentDTO(NOM, "application/pdf", len(CONTENU), CONTENU, "0"),
        EmailAttachmentDTO(NOM, "application/pdf", 0, b"", "1"),
        ValueError("Pièce absente"),
    ])
    paramètres = {"message_id": MESSAGE, "account_id": "pieces-imap"}
    with patch.object(email, "_provider_imap", return_value=transport):
        liste = await client.get("/api/email/attachments", params=paramètres)
        assert liste.status_code == 200, liste.text
        assert liste.json() == [
            {"id": "0", "filename": NOM, "content_type": "application/pdf", "size": len(CONTENU)},
            {"id": "1", "filename": NOM, "content_type": "application/pdf", "size": 0},
        ]
        transport.get_attachment.assert_not_called()
        for identifiant, contenu in [("0", CONTENU), ("1", b"")]:
            réponse = await client.get(
                "/api/email/attachments/content", params={**paramètres, "attachment_id": identifiant},
            )
            assert réponse.status_code == 200, réponse.text
            assert réponse.content == contenu
            assert réponse.headers["content-type"] == "application/octet-stream"
            assert réponse.headers["content-disposition"].startswith("attachment;")
            assert réponse.headers["x-content-type-options"] == "nosniff"
            assert réponse.headers["cache-control"] == "no-store"
            transport.get_attachment.assert_awaited_with(MESSAGE, identifiant)
        absente = await client.get(
            "/api/email/attachments/content", params={**paramètres, "attachment_id": "4"},
        )
        assert absente.status_code == 404


async def test_gmail_lit_une_piece_incluse_dans_le_message(client, compte_pieces):
    obtenir_message = AsyncMock(return_value={
        "id": "gmail-42", "threadId": "fil", "internalDate": "1796036400000",
        "payload": {"mimeType": "text/plain", "filename": "notes.txt",
                    "body": {"size": 2, "data": "T0s"}},
    })
    paramètres = {"message_id": "gmail-42", "account_id": "pieces-gmail"}
    with (
        patch.object(email, "ensure_valid_access_token", return_value="factice"),
        patch.object(GmailService, "get_message", obtenir_message),
    ):
        message = await client.get("/api/email/messages/gmail-42", params={"account_id": "pieces-gmail"})
        assert message.status_code == 200, message.text
        assert message.json()["has_attachments"] is True
        assert not message.json()["body_plain"]
        liste = await client.get("/api/email/attachments", params=paramètres)
        assert liste.status_code == 200, liste.text
        [piece] = liste.json()
        assert {k: v for k, v in piece.items() if k != "id"} == {
            "filename": "notes.txt", "content_type": "text/plain", "size": 2,
        }
        réponse = await client.get(
            "/api/email/attachments/content", params={**paramètres, "attachment_id": piece["id"]},
        )
        assert réponse.status_code == 200, réponse.text
        assert réponse.content == b"OK"


@pytest.mark.parametrize(("nom", "nom_attendu"), [
    ("AUX.pdf", "_AUX.pdf"),
    ("con", "_con"),
    ("NUL.tar.gz", "_NUL.tar.gz"),
    ("Lpt¹ .txt", "_Lpt¹ .txt"),
    (r"dossier\pRn.docx", "_pRn.docx"),
    ("CONIN$.txt", "_CONIN$.txt"),
    ("COM10.txt", "COM10.txt"),
    ("Devis été.pdf", "Devis été.pdf"),
])
async def test_nom_de_piece_enregistrable_sous_windows(client, compte_pieces, nom, nom_attendu):
    contenu = EmailAttachmentDTO(nom, "application/pdf", len(CONTENU), CONTENU, "0")
    transport = MagicMock()
    transport.get_message = AsyncMock(return_value=EmailMessageDTO(id=MESSAGE, attachments=[contenu]))
    transport.get_attachment = AsyncMock(return_value=contenu)
    paramètres = {"message_id": MESSAGE, "account_id": "pieces-imap"}

    with patch.object(email, "_provider_imap", return_value=transport):
        liste = await client.get("/api/email/attachments", params=paramètres)
        réponse = await client.get(
            "/api/email/attachments/content", params={**paramètres, "attachment_id": "0"},
        )

    assert liste.status_code == 200, liste.text
    assert réponse.status_code == 200, réponse.text
    assert réponse.content == CONTENU
    [piece] = liste.json()
    assert (piece["filename"], unquote(réponse.headers["content-disposition"])) == (
        nom_attendu, f"attachment; filename*=UTF-8''{nom_attendu}",
    )
