from base64 import urlsafe_b64encode
from unittest.mock import AsyncMock, MagicMock

import pytest
from app.services.email.gmail_provider import GmailProvider
from app.services.email.imap_smtp_provider import ImapSmtpProvider
from imap_tools import MailMessage

CONTENU = b"BEGIN:VCALENDAR\r\nEND:VCALENDAR\r\n"


@pytest.mark.asyncio
async def test_gmail_retrouve_une_invitation_mime_sans_nom(monkeypatch):
    gmail = GmailProvider(access_token="factice")
    payload = {
        "id": "42", "threadId": "42", "internalDate": "1796115600000",
        "payload": {"mimeType": "multipart/alternative", "parts": [
            {"partId": "0", "mimeType": "text/calendar", "body": {
                "size": len(CONTENU), "data": urlsafe_b64encode(CONTENU).decode(),
            }},
            {"partId": "1", "mimeType": "text/plain", "filename": "note.txt",
             "body": {"size": 0}},
        ]},
    }
    monkeypatch.setattr(gmail._service, "get_message", AsyncMock(return_value=payload))

    message = await gmail.get_message("42", include_attachments=True)
    assert message.has_attachments
    note, invitation = message.attachments
    assert note.attachment_id == "part:0"
    assert (invitation.filename, invitation.content_type) == ("invitation.ics", "text/calendar")
    piece = await gmail.get_attachment("42", invitation.attachment_id)
    assert piece.content == CONTENU


@pytest.mark.asyncio
async def test_imap_retrouve_une_invitation_mime_sans_nom(monkeypatch):
    imap = ImapSmtpProvider(
        email_address="terrain@example.test", password="factice",
        imap_host="imap.example.test", smtp_host="smtp.example.test",
    )
    courriel = MailMessage.from_bytes(
        b"From: collegue@example.test\r\n"
        b"Date: Tue, 1 Dec 2026 10:00:00 +0100\r\n"
        b"Content-Type: multipart/mixed; boundary=separation\r\n\r\n"
        b"--separation\r\nContent-Type: text/calendar; method=REQUEST\r\n\r\n"
        + CONTENU
        + b"\r\n--separation\r\nContent-Type: text/plain; name=note.txt\r\n\r\n"
        b"note\r\n--separation--\r\n"
    )
    boite = MagicMock()
    boite.__enter__.return_value = boite
    boite.fetch.return_value = [courriel]
    monkeypatch.setattr(imap, "_connect_mailbox", lambda **_: boite)

    message = await imap.get_message("INBOX::42")
    assert message.has_attachments
    note, invitation = message.attachments
    assert note.attachment_id == "0"
    assert (invitation.filename, invitation.content_type) == ("invitation.ics", "text/calendar")
    piece = await imap.get_attachment("INBOX::42", invitation.attachment_id)
    assert piece.content == CONTENU
