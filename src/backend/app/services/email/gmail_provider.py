"""
THERESE v2 - Gmail Provider

Gmail OAuth implementation of EmailProvider.
Wraps the existing GmailService.
"""

import asyncio
import json
import logging
from base64 import b64decode
from binascii import Error as ErreurBase64
from datetime import UTC, datetime
from email.utils import getaddresses
from typing import Any
from urllib.parse import quote

from app.services.email.base_provider import (
    EmailAttachmentDTO,
    EmailFolderDTO,
    EmailMessageDTO,
    EmailProvider,
    SendEmailRequest,
)
from app.services.gmail_service import (
    GMAIL_API_BASE,
    GmailService,
    format_message_for_storage,
    iterer_pieces_jointes,
)
from app.services.marquage_ia import parametres_mime

logger = logging.getLogger(__name__)


class GmailProvider(EmailProvider):
    """
    Gmail implementation of EmailProvider.

    Uses OAuth2 access token for authentication.
    """

    def __init__(self, access_token: str):
        """
        Initialize Gmail provider.

        Args:
            access_token: Valid OAuth2 access token
        """
        self._service = GmailService(access_token)
        self._access_token = access_token

    @property
    def provider_name(self) -> str:
        return "gmail"

    @property
    def supports_labels(self) -> bool:
        return True  # Gmail uses labels instead of folders

    @property
    def supports_threads(self) -> bool:
        return True  # Gmail groups emails into threads

    @property
    def supports_search(self) -> bool:
        return True  # Gmail has powerful search

    # ============================================================
    # Message Operations
    # ============================================================

    @staticmethod
    def _entetes_vers_dto(message: dict[str, Any]) -> EmailMessageDTO:
        entetes = {h["name"].lower(): h["value"] for h in message.get("payload", {}).get("headers", [])}
        expediteurs = getaddresses([entetes.get("from", "")])
        dto = EmailMessageDTO(
            id=message["id"], thread_id=message.get("threadId"), subject=entetes.get("subject"),
            from_email=expediteurs[0][1] if expediteurs else "",
            from_name=(expediteurs[0][0] or None) if expediteurs else None,
            to_emails=[adresse for _, adresse in getaddresses([entetes.get("to", "")]) if adresse],
            cc_emails=[adresse for _, adresse in getaddresses([entetes.get("cc", "")]) if adresse],
            reply_to_emails=[adresse for _, adresse in getaddresses([entetes.get("reply-to", "")]) if adresse],
            date=datetime.fromtimestamp(int(message["internalDate"]) / 1000, UTC),
            is_draft="DRAFT" in message.get("labelIds", []),
        )
        dto.ajouter_entetes_de_suivi(entetes)
        return dto

    async def _lire_les_entetes(self, refs: list[dict[str, Any]]) -> list[EmailMessageDTO]:
        async def lire(message_id: str) -> EmailMessageDTO:
            message = await self._service.get_message(message_id, format="metadata")
            return self._entetes_vers_dto({**message, "id": message_id})

        messages: list[EmailMessageDTO] = []
        for position in range(0, len(refs), 4):
            messages.extend(await asyncio.gather(*(lire(ref["id"]) for ref in refs[position:position + 4])))
        return messages

    async def entetes_du_message(self, message_id: str) -> EmailMessageDTO:
        return (await self._lire_les_entetes([{"id": message_id}]))[0]

    async def lire_en_tetes_suivi(
        self, limite: int, depuis: datetime,
    ) -> tuple[list[EmailMessageDTO], list[EmailMessageDTO], bool]:
        borne = f"after:{int(depuis.timestamp())}"
        recus = await self._service.list_messages(limite, query=f"{borne} -in:sent -in:drafts")
        envoyes = await self._service.list_messages(limite, query=borne, label_ids=["SENT"])
        return (
            await self._lire_les_entetes(recus.get("messages", [])[:limite]),
            await self._lire_les_entetes(envoyes.get("messages", [])[:limite]),
            bool(recus.get("nextPageToken") or envoyes.get("nextPageToken")),
        )

    async def messages_apres_envoi(
        self, *, message_rfc: str | None, fil: str | None, correspondants: list[str], depuis: datetime,
    ) -> list[EmailMessageDTO]:
        trouves: dict[str, EmailMessageDTO] = {}
        if fil:
            # Gmail range la réponse, et l'avis de remise refusée, dans le même fil.
            distant = await self._service.get_thread(fil)
            for message in distant.get("messages", []):
                dto = self._entetes_vers_dto({"threadId": fil, **message})
                trouves[dto.id] = dto
        if correspondants:
            emetteurs = " OR ".join(f"from:{adresse}" for adresse in correspondants[:10])
            liste = await self._service.list_messages(
                10, query=f"after:{int(depuis.timestamp())} -in:sent -in:drafts ({emetteurs})",
            )
            refs = [ref for ref in liste.get("messages", [])[:10] if ref["id"] not in trouves]
            trouves.update({dto.id: dto for dto in await self._lire_les_entetes(refs)})
        return list(trouves.values())

    async def list_messages(
        self,
        folder: str | None = None,
        max_results: int = 50,
        page_token: str | None = None,
        query: str | None = None,
        unread_only: bool = False,
    ) -> tuple[list[EmailMessageDTO], str | None]:
        """List messages from Gmail."""
        label_ids = None
        if folder:
            label_ids = [folder]

        search_query = query or ""
        if unread_only:
            search_query = f"{search_query} is:unread".strip()

        result = await self._service.list_messages(
            max_results=max_results,
            page_token=page_token,
            query=search_query if search_query else None,
            label_ids=label_ids,
        )

        messages = []
        for msg_stub in result.get("messages", []):
            # Fetch full message
            full_msg = await self._service.get_message(msg_stub["id"])
            dto = self._gmail_to_dto(full_msg)
            messages.append(dto)

        return messages, result.get("nextPageToken")

    async def get_message(
        self,
        message_id: str,
        include_body: bool = True,
        include_attachments: bool = False,
    ) -> EmailMessageDTO:
        """Get a single message from Gmail."""
        msg_format = "full" if include_body else "metadata"
        gmail_msg = await self._service.get_message(message_id, format=msg_format)
        dto = self._gmail_to_dto(gmail_msg)

        if include_attachments and dto.has_attachments:
            # Fetch attachment details (not content yet)
            payload = gmail_msg.get("payload", {})
            dto.attachments = [
                self._piece_jointe(part, index)
                for index, part in enumerate(iterer_pieces_jointes(payload))
            ]

        return dto

    async def _complement_du_contrat(self, request: SendEmailRequest) -> dict[str, Any]:
        """Cycle 6 : le contrat commun déclare pièces jointes et fil de
        discussion ; Gmail les ignorait en silence. Le fil Gmail se retrouve
        par le message d'origine (`threadId`)."""
        thread_id = None
        if request.reply_to_message_id:
            try:
                origine = await self._service.get_message(request.reply_to_message_id, format="minimal")
                thread_id = origine.get("threadId")
            except Exception:
                logger.warning("Fil Gmail introuvable pour %s : envoi hors fil", request.reply_to_message_id, exc_info=True)
        return {
            "attachments": request.attachments or None,
            "in_reply_to": request.in_reply_to,
            "references": request.references,
            "thread_id": thread_id,
        }

    async def send_message(self, request: SendEmailRequest) -> str:
        """Send an email via Gmail."""
        result = await self._service.send_message(
            to=request.to,
            subject=request.subject,
            body=request.body,
            cc=request.cc if request.cc else None,
            bcc=request.bcc if request.bcc else None,
            html=request.is_html,
            **await self._complement_du_contrat(request),
            **parametres_mime(request.ai_provenance),
        )
        return result.get("id", "")

    async def create_draft(self, request: SendEmailRequest) -> str:
        """Create a draft in Gmail."""
        result = await self._service.create_draft(
            to=request.to,
            subject=request.subject,
            body=request.body,
            cc=request.cc if request.cc else None,
            bcc=request.bcc if request.bcc else None,
            html=request.is_html,
            **await self._complement_du_contrat(request),
            **parametres_mime(request.ai_provenance),
        )
        return result.get("id", "")

    async def update_draft(self, draft_id: str, request: SendEmailRequest) -> str:
        """Replace an existing Gmail draft, keeping its id (B-060)."""
        result = await self._service.update_draft(
            draft_id,
            to=request.to,
            subject=request.subject,
            body=request.body,
            cc=request.cc if request.cc else None,
            bcc=request.bcc if request.bcc else None,
            html=request.is_html,
            **await self._complement_du_contrat(request),
            **parametres_mime(request.ai_provenance),
        )
        return str(result.get("id", draft_id))

    async def modify_message(
        self,
        message_id: str,
        add_labels: list[str] | None = None,
        remove_labels: list[str] | None = None,
        mark_read: bool | None = None,
        mark_starred: bool | None = None,
    ) -> EmailMessageDTO:
        """Modify message labels/flags in Gmail."""
        add_label_ids = list(add_labels) if add_labels else []
        remove_label_ids = list(remove_labels) if remove_labels else []

        # Handle read/unread
        if mark_read is True:
            remove_label_ids.append("UNREAD")
        elif mark_read is False:
            add_label_ids.append("UNREAD")

        # Handle starred
        if mark_starred is True:
            add_label_ids.append("STARRED")
        elif mark_starred is False:
            remove_label_ids.append("STARRED")

        await self._service.modify_message(
            message_id,
            add_label_ids=add_label_ids if add_label_ids else None,
            remove_label_ids=remove_label_ids if remove_label_ids else None,
        )

        return await self.get_message(message_id)

    async def delete_message(self, message_id: str, permanent: bool = False) -> None:
        """Delete a message from Gmail."""
        if permanent:
            await self._service.delete_message(message_id)
        else:
            await self._service.trash_message(message_id)

    async def move_message(self, message_id: str, destination_folder: str) -> EmailMessageDTO:
        """Move a message to another label in Gmail.

        B-439 : « déplacer » ajoutait le libellé de destination sans retirer
        l'origine ; l'écran annonçait un déplacement, le message restait aussi
        dans la boîte de réception. Les libellés de dossier (INBOX et libellés
        utilisateur `Label_*`) sont retirés ; les drapeaux système (UNREAD,
        STARRED, IMPORTANT, catégories) sont conservés.
        """
        courant = await self._service.get_message(message_id, format="minimal")
        actuels = list(courant.get("labelIds") or [])
        a_retirer = [
            label
            for label in actuels
            if label != destination_folder and (label == "INBOX" or label.startswith("Label_"))
        ]
        await self._service.modify_message(
            message_id,
            add_label_ids=[destination_folder],
            remove_label_ids=a_retirer or None,
        )
        return await self.get_message(message_id)

    # ============================================================
    # Folder/Label Operations
    # ============================================================

    async def list_folders(self) -> list[EmailFolderDTO]:
        """List all Gmail labels."""
        labels = await self._service.list_labels()
        return [self._label_to_dto(label) for label in labels]

    async def create_folder(self, name: str, parent: str | None = None) -> EmailFolderDTO:
        """Create a new Gmail label."""
        label_name = f"{parent}/{name}" if parent else name
        result = await self._service.create_label(label_name)
        return self._label_to_dto(result)

    async def delete_folder(self, folder_id: str) -> None:
        """Delete a Gmail label."""
        await self._service.delete_label(folder_id)

    # ============================================================
    # Attachment Operations
    # ============================================================

    async def get_attachment(
        self,
        message_id: str,
        attachment_id: str,
    ) -> EmailAttachmentDTO:
        """Get attachment content from Gmail."""
        from app.services.http_client import get_http_client

        message = await self._service.get_message(message_id, format="full")
        for index, part in enumerate(iterer_pieces_jointes(message.get("payload", {}))):
            piece = self._piece_jointe(part, index)
            if piece.attachment_id != attachment_id:
                continue
            corps = part.get("body", {})
            if corps.get("attachmentId"):
                url = (f"{GMAIL_API_BASE}/users/me/messages/{quote(message_id, safe='')}"
                       f"/attachments/{quote(attachment_id, safe='')}")
                client = await get_http_client()
                réponse = await client.get(
                    url, headers={"Authorization": f"Bearer {self._access_token}"}, timeout=30.0,
                )
                réponse.raise_for_status()
                corps = réponse.json()
            taille = corps.get("size")
            if taille is None:
                taille = piece.size
            elif piece.size is not None and taille != piece.size:
                raise RuntimeError("Gmail annonce deux tailles différentes pour la pièce jointe.")
            données = corps.get("data", "") if taille == 0 else corps.get("data")
            if not isinstance(données, str):
                raise RuntimeError("Gmail n’a pas fourni le contenu de la pièce jointe.")
            try:
                contenu = b64decode(données + "=" * (-len(données) % 4), altchars=b"-_", validate=True)
            except ErreurBase64 as exc:
                raise RuntimeError("Le contenu de la pièce Gmail est illisible.") from exc
            if taille is not None and len(contenu) != taille:
                raise RuntimeError("Le contenu de la pièce Gmail ne correspond pas à la taille annoncée.")
            piece.content = contenu
            piece.size = taille
            return piece
        raise ValueError("Pièce jointe introuvable dans ce message.")

    # ============================================================
    # Account Operations
    # ============================================================

    async def get_profile(self) -> dict:
        """Get Gmail account profile."""
        return await self._service.get_profile()

    # ============================================================
    # Private Helpers
    # ============================================================

    def _gmail_to_dto(self, gmail_msg: dict) -> EmailMessageDTO:
        """Convert Gmail API message to EmailMessageDTO."""
        formatted = format_message_for_storage(gmail_msg)

        # Parse JSON arrays
        to_emails = json.loads(formatted.get("to_emails", "[]"))
        cc_emails = json.loads(formatted.get("cc_emails", "[]")) if formatted.get("cc_emails") else []
        labels = json.loads(formatted.get("labels", "[]"))

        return EmailMessageDTO(
            id=formatted["id"],
            thread_id=formatted.get("thread_id"),
            subject=formatted.get("subject"),
            snippet=formatted.get("snippet"),
            from_email=formatted.get("from_email", ""),
            from_name=formatted.get("from_name"),
            reply_to_emails=json.loads(formatted.get("reply_to_emails") or "[]"),
            to_emails=to_emails,
            cc_emails=cc_emails,
            date=formatted.get("date"),
            is_read=formatted.get("is_read", False),
            is_starred=formatted.get("is_starred", False),
            is_important=formatted.get("is_important", False),
            is_draft=formatted.get("is_draft", False),
            body_plain=formatted.get("body_plain"),
            body_html=formatted.get("body_html"),
            has_attachments=formatted.get("has_attachments", False),
            attachment_count=formatted.get("attachment_count", 0),
            labels=labels,
            size_bytes=formatted.get("size_bytes", 0),
        )

    def _label_to_dto(self, label: dict) -> EmailFolderDTO:
        """Convert Gmail label to EmailFolderDTO."""
        return EmailFolderDTO(
            id=label.get("id", ""),
            name=label.get("name", ""),
            type="system" if label.get("type") == "system" else "user",
            message_count=label.get("messagesTotal", 0),
            unread_count=label.get("messagesUnread", 0),
            color=label.get("color", {}).get("backgroundColor"),
        )

    @staticmethod
    def _piece_jointe(part: dict[str, Any], index: int) -> EmailAttachmentDTO:
        corps = part.get("body", {})
        return EmailAttachmentDTO(
            filename=part["filename"],
            content_type=part.get("mimeType") or "application/octet-stream",
            size=corps.get("size"),
            attachment_id=corps.get("attachmentId") or f"part:{index}",
        )
