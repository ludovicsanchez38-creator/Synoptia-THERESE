"""Une copie du message, réouvrable hors connexion avec toutes ses pièces."""

from datetime import datetime, timezone
from io import BytesIO
from unittest.mock import AsyncMock, MagicMock, patch
from zipfile import ZipFile

import pytest
from app.models.database import get_session_context
from app.models.entities import EmailAccount
from app.routers import email
from app.services import http_client
from app.services.email.base_provider import EmailAttachmentDTO, EmailMessageDTO
from app.services.gmail_service import GmailService

MESSAGE = "[Travail]/Devis::42"
PIECE = "Offre été.pdf"
OCTETS = b"%PDF-1.7 offre fictive"


@pytest.fixture
async def compte_archive():
    async with get_session_context() as session:
        for fournisseur in ("imap", "gmail"):
            session.add(EmailAccount(
                id=f"archive-{fournisseur}", email=f"{fournisseur}@example.test", provider=fournisseur,
            ))
        await session.commit()


def message_imap(*pieces, **options):
    valeurs = {
        "id": MESSAGE,
        "subject": "Offre été <pompes>",
        "from_email": "atelier@example.test",
        "to_emails": ["louis@example.test"],
        "date": datetime(2026, 11, 30, 8, 30, tzinfo=timezone.utc),
        "body_plain": "Pression à vérifier : 4 < 5 bars.",
        "has_attachments": bool(pieces),
        "attachment_count": len(pieces),
        "attachments": list(pieces),
    }
    return EmailMessageDTO(**(valeurs | options))


def vue_archive(reponse):
    assert reponse.status_code == 200, reponse.text
    assert reponse.headers["content-type"] == "application/zip"
    assert reponse.headers["cache-control"] == "no-store"
    disposition = reponse.headers["content-disposition"]
    assert disposition.startswith('attachment; filename="Courriel-')
    dossier = disposition.removeprefix('attachment; filename="').removesuffix('.zip"')
    assert datetime.strptime(dossier, "Courriel-%Y-%m-%d_%H%M%SZ")
    with ZipFile(BytesIO(reponse.content)) as archive:
        assert archive.testzip() is None
        noms = archive.namelist()
        assert all(nom.startswith(dossier + "/") for nom in noms)
        return {nom.removeprefix(dossier + "/"): archive.read(nom) for nom in noms}


async def test_archive_imap_avec_deux_pieces_de_meme_nom(client, compte_archive):
    transport = MagicMock(provider_name="imap")
    transport.get_message = AsyncMock(return_value=message_imap(
        EmailAttachmentDTO("../" + PIECE, "application/pdf", len(OCTETS), OCTETS, "0"),
        EmailAttachmentDTO(PIECE, "application/pdf", 0, b"", "1"),
    ))
    with patch.object(email, "_provider_imap", return_value=transport) as provider:
        reponse = await client.get("/api/email/archive", params={"account_id": "archive-imap", "message_id": MESSAGE})
    fichiers = vue_archive(reponse)
    assert set(fichiers) == {"message.html", f"pieces-jointes/001-{PIECE}", f"pieces-jointes/002-{PIECE}"}
    page = fichiers["message.html"].decode()
    assert "Offre été &lt;pompes&gt;" in page
    assert "Pression à vérifier : 4 &lt; 5 bars." in page
    assert "atelier@example.test" in page and "louis@example.test" in page
    assert "30/11/2026" in page
    assert 'href="pieces-jointes/001-Offre%20%C3%A9t%C3%A9.pdf"' in page
    assert 'href="pieces-jointes/002-Offre%20%C3%A9t%C3%A9.pdf"' in page
    assert fichiers[f"pieces-jointes/001-{PIECE}"] == OCTETS
    assert fichiers[f"pieces-jointes/002-{PIECE}"] == b""
    assert provider.call_args.args[0].id == "archive-imap"
    transport.get_message.assert_awaited_once_with(MESSAGE, include_attachments=True)
    transport.get_attachment.assert_not_called()
    transport.modify_message.assert_not_called()
    transport.move_message.assert_not_called()
    transport.delete_message.assert_not_called()


@pytest.mark.parametrize("cause", ["liste incomplète", "pièce absente", "taille différente", "pièce sans identifiant"])
async def test_aucun_zip_si_la_copie_ne_peut_pas_etre_verifiee(client, compte_archive, cause):
    transport = MagicMock(provider_name="imap")
    piece = EmailAttachmentDTO(PIECE, "application/pdf", len(OCTETS), attachment_id="0")
    transport.get_attachment = AsyncMock(return_value=EmailAttachmentDTO(PIECE, "application/pdf", 1, b"!", "0"))
    if cause == "pièce absente":
        transport.get_attachment.side_effect = ValueError("Manquante")
    if cause == "pièce sans identifiant":
        piece.attachment_id = None
    transport.get_message = AsyncMock(return_value=message_imap(
        piece, attachment_count=2 if cause == "liste incomplète" else 1,
    ))
    with patch.object(email, "_provider_imap", return_value=transport):
        reponse = await client.get("/api/email/archive", params={"account_id": "archive-imap", "message_id": MESSAGE})
    assert reponse.status_code == 502
    assert "copie complète" in reponse.json()["message"]
    assert "content-disposition" not in reponse.headers


async def test_archive_html_seule_se_rouvre_sans_ressource_distante(client, compte_archive):
    transport = MagicMock(provider_name="imap")
    transport.get_message = AsyncMock(return_value=message_imap(
        body_plain=None,
        body_html='<p>Relire <strong>la pression</strong>.</p><img src="https://example.test/pixel">'
                  '<a href="https://example.test/fiche">Référence</a><script>alert(1)</script>',
    ))
    with patch.object(email, "_provider_imap", return_value=transport):
        reponse = await client.get("/api/email/archive", params={"account_id": "archive-imap", "message_id": MESSAGE})
    fichiers = vue_archive(reponse)
    assert set(fichiers) == {"message.html"}
    page = fichiers["message.html"].decode()
    assert "<strong>la pression</strong>" in page and "Référence" in page
    assert "https://example.test" not in page and "<script" not in page
    assert "Aucune pièce jointe" in page


async def test_archive_gmail_lit_la_piece_et_son_corps(client, compte_archive):
    lire = AsyncMock(return_value={
        "id": "gmail-42", "threadId": "fil", "internalDate": "1796036400000",
        "payload": {"mimeType": "multipart/mixed", "parts": [
            {"mimeType": "text/plain", "body": {"data": "Q29ycHMgQ29tcGxldA"}},
            {"mimeType": "text/plain", "filename": "notes.txt", "body": {"size": 2, "data": "T0s"}},
        ]},
    })
    with (
        patch.object(email, "ensure_valid_access_token", return_value="factice"),
        patch.object(GmailService, "get_message", lire),
    ):
        reponse = await client.get("/api/email/archive", params={"account_id": "archive-gmail", "message_id": "gmail-42"})
    fichiers = vue_archive(reponse)
    assert b"Corps Complet" in fichiers["message.html"]
    assert fichiers["pieces-jointes/001-notes.txt"] == b"OK"
    assert lire.await_count == 2


@pytest.mark.parametrize(
    ("taille_message", "telechargement", "contenu"),
    [
        pytest.param(None, {"size": 2, "data": "T0s"}, b"OK", id="taille-donnee-au-telechargement"),
        pytest.param(2, {"size": 2, "data": "T0s"}, b"OK", id="tailles-exactes"),
        pytest.param(2, {"data": "T0s"}, b"OK", id="taille-donnee-dans-le-message"),
        pytest.param(None, {"size": 0}, b"", id="piece-vide-verifiee"),
        pytest.param(3, {"size": 2, "data": "T0s"}, None, id="taille-message-contradictoire"),
        pytest.param(2, {"size": 3, "data": "T0s"}, None, id="taille-telechargement-contradictoire"),
        pytest.param(0, {"size": 2, "data": "T0s"}, None, id="zero-explicite-contradictoire"),
        pytest.param(None, {"size": 3, "data": "T0s"}, None, id="contenu-tronque"),
        pytest.param(None, {"size": 2}, None, id="contenu-manquant"),
        pytest.param(None, {"size": 2, "data": "!?"}, None, id="base64-invalide"),
        pytest.param(None, {"data": "T0s"}, None, id="taille-inconnue"),
        pytest.param(None, {}, None, id="corps-vide-sans-taille"),
    ],
)
async def test_archive_gmail_verifie_la_piece_distante(
    client, compte_archive, taille_message, telechargement, contenu,
):
    corps = {"attachmentId": "piece-fictive"}
    if taille_message is not None:
        corps["size"] = taille_message
    lire = AsyncMock(return_value={
        "id": "gmail-42", "threadId": "fil", "internalDate": "1796036400000",
        "payload": {"mimeType": "multipart/mixed", "parts": [
            {"mimeType": "text/plain", "body": {"data": "Q29ycHMgQ29tcGxldA"}},
            {"mimeType": "text/plain", "filename": "notes.txt", "body": corps},
        ]},
    })
    distant = MagicMock()
    distant.json.return_value = telechargement
    http = MagicMock()
    http.get = AsyncMock(return_value=distant)
    with (
        patch.object(email, "ensure_valid_access_token", return_value="factice"),
        patch.object(GmailService, "get_message", lire),
        patch.object(http_client, "get_http_client", AsyncMock(return_value=http)),
    ):
        reponse = await client.get(
            "/api/email/archive", params={"account_id": "archive-gmail", "message_id": "gmail-42"},
        )

    http.get.assert_awaited_once()
    assert http.get.call_args.args[0].endswith("/gmail-42/attachments/piece-fictive")
    if contenu is None:
        assert reponse.status_code == 502, reponse.headers["content-type"]
        assert "copie complète" in reponse.json()["message"]
        assert "content-disposition" not in reponse.headers
    else:
        fichiers = vue_archive(reponse)
        assert fichiers["pieces-jointes/001-notes.txt"] == contenu
