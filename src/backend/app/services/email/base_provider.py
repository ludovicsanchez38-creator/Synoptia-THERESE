"""
THERESE v2 - Email Provider Abstract Interface

Defines the contract for email providers (Gmail, IMAP/SMTP).
Part of the "Local First" architecture.
"""

import logging
from abc import ABC, abstractmethod
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal

logger = logging.getLogger(__name__)


@dataclass
class EmailAttachmentDTO:
    """Data Transfer Object for email attachments."""
    filename: str
    content_type: str
    size: int | None  # None when the provider did not declare the size
    content: bytes | None = None  # Only populated when explicitly requested
    attachment_id: str | None = None  # Provider-specific ID


@dataclass
class EmailMessageDTO:
    """Data Transfer Object for email messages."""
    id: str
    thread_id: str | None = None
    subject: str | None = None
    snippet: str | None = None

    # Sender
    from_email: str = ""
    from_name: str | None = None
    reply_to_emails: list[str] = field(default_factory=list)

    # Recipients
    to_emails: list[str] = field(default_factory=list)
    cc_emails: list[str] = field(default_factory=list)
    bcc_emails: list[str] = field(default_factory=list)

    # Timestamps
    date: datetime | None = None

    # Flags
    is_read: bool = False
    is_starred: bool = False
    is_important: bool = False
    is_draft: bool = False

    # Content
    body_plain: str | None = None
    body_html: str | None = None

    # Attachments
    has_attachments: bool = False
    attachment_count: int = 0
    attachments: list[EmailAttachmentDTO] = field(default_factory=list)

    # Labels/Folders
    labels: list[str] = field(default_factory=list)  # Gmail labels or IMAP folders

    # Size
    size_bytes: int = 0
    message_id: str | None = None
    in_reply_to: str | None = None
    references: str | None = None
    automatique: bool = False

    def ajouter_entetes_de_suivi(self, entetes: Mapping[str, str | Sequence[str]]) -> None:
        def lire(nom: str) -> str:
            valeurs = entetes.get(nom, "")
            return valeurs if isinstance(valeurs, str) else " ".join(valeurs)

        self.message_id = lire("message-id") or None
        self.in_reply_to = lire("in-reply-to") or None
        self.references = lire("references") or None
        # 0.93 : une lettre d'information se désabonne, elle n'attend pas de réponse.
        # Beaucoup n'ont pas de List-ID, seulement List-Unsubscribe ou Precedence.
        self.automatique = (
            bool(lire("list-id") or lire("list-unsubscribe"))
            or lire("precedence").strip().lower() in ("bulk", "list", "junk")
            or lire("auto-submitted").split(";", 1)[0].strip().lower() not in ("", "no")
        )


@dataclass
class EmailFolderDTO:
    """Data Transfer Object for email folders/labels."""
    id: str
    name: str
    type: Literal["system", "user"] = "user"
    message_count: int = 0
    unread_count: int = 0
    color: str | None = None

    # IMAP-specific
    path: str | None = None  # Full IMAP folder path
    delimiter: str | None = None  # IMAP hierarchy delimiter
    system_labels: tuple[str, ...] = ()


@dataclass
class SendEmailRequest:
    """Request to send an email."""
    to: list[str]
    subject: str
    body: str
    cc: list[str] = field(default_factory=list)
    bcc: list[str] = field(default_factory=list)
    is_html: bool = False
    attachments: list[tuple[str, bytes, str]] = field(default_factory=list)  # (filename, content, content_type)
    reply_to_message_id: str | None = None
    in_reply_to: str | None = None
    references: str | None = None
    ai_provenance: dict[str, str] | None = None


class EnvoiPartiel(str):
    """Identifiant de l'envoi accepté, accompagné des seules adresses refusées par le serveur."""

    refusees: tuple[str, ...]


class LimiteTailleCourriel(Exception):
    """Le serveur SMTP a refusé la taille du message."""


class EmailProvider(ABC):
    """
    Abstract base class for email providers.

    Defines the contract that all email providers (Gmail, IMAP/SMTP) must implement.
    """

    @property
    @abstractmethod
    def provider_name(self) -> str:
        """Return the provider name (e.g., 'gmail', 'imap')."""
        pass

    @property
    def supports_labels(self) -> bool:
        """Whether the provider supports labels (Gmail-style) vs folders (IMAP)."""
        return False

    @property
    def supports_threads(self) -> bool:
        """Whether the provider supports email threading."""
        return False

    @property
    def supports_search(self) -> bool:
        """Whether the provider supports server-side search."""
        return True

    async def lire_en_tetes_suivi(
        self, limite: int, depuis: datetime,
    ) -> tuple[list[EmailMessageDTO], list[EmailMessageDTO], bool]:
        """Lire les en-têtes reçus et envoyés, sans toucher à la boîte distante."""
        raise NotImplementedError

    async def messages_apres_envoi(
        self, *, message_rfc: str | None, fil: str | None, correspondants: list[str], depuis: datetime,
    ) -> list[EmailMessageDTO]:
        """0.93 : ce qui a pu répondre à un mail envoyé, cherché sur le serveur.

        Réponses par en-têtes ou par fil, retours de remise, et derniers
        messages des mêmes correspondants. En-têtes seulement, lecture seule.
        Chercher sur le serveur évite la limite des cinquante derniers messages
        de `lire_en_tetes_suivi` : dans une boîte active, une réponse y passerait
        inaperçue et THÉRÈSE proposerait une relance de trop.
        """
        raise NotImplementedError

    async def entetes_du_message(self, message_id: str) -> EmailMessageDTO:
        """Message-ID, références et fil d'un message, sans son corps (0.93)."""
        raise NotImplementedError

    # ============================================================
    # Message Operations
    # ============================================================

    @abstractmethod
    async def list_messages(
        self,
        folder: str | None = None,
        max_results: int = 50,
        page_token: str | None = None,
        query: str | None = None,
        unread_only: bool = False,
    ) -> tuple[list[EmailMessageDTO], str | None]:
        """
        List messages from a folder.

        Args:
            folder: Folder/label to list from (None for inbox)
            max_results: Maximum number of messages to return
            page_token: Pagination token
            query: Search query (provider-specific syntax)
            unread_only: Only return unread messages

        Returns:
            Tuple of (messages, next_page_token)
        """
        pass

    @abstractmethod
    async def get_message(
        self,
        message_id: str,
        include_body: bool = True,
        include_attachments: bool = False,
    ) -> EmailMessageDTO:
        """
        Get a single message by ID.

        Args:
            message_id: Provider-specific message ID
            include_body: Whether to include the message body
            include_attachments: Whether to include attachment content

        Returns:
            EmailMessageDTO with message details
        """
        pass

    @abstractmethod
    async def send_message(self, request: SendEmailRequest) -> str:
        """
        Send an email.

        Args:
            request: SendEmailRequest with message details

        Returns:
            Sent message ID
        """
        pass

    @abstractmethod
    async def create_draft(self, request: SendEmailRequest) -> str:
        """
        Create a draft email.

        Args:
            request: SendEmailRequest with message details

        Returns:
            Draft message ID
        """
        pass

    async def update_draft(self, draft_id: str, request: SendEmailRequest) -> str:
        """
        Replace an already saved draft with a new content.

        B-060 : sans cette primitive, ré-enregistrer un brouillon corrigé
        empilait un exemplaire de plus chez le fournisseur - l'identifiant
        rendu au premier enregistrement n'avait aucune route pour revenir.

        Concrete (not abstract) on purpose : a provider that cannot replace a
        draft says so instead of silently creating a second one.

        Args:
            draft_id: Identifier returned by a previous create/update
            request: SendEmailRequest with the corrected message

        Returns:
            Identifier of the draft that now holds the content. Gmail returns
            the SAME id ; IMAP returns a new one, a message is replaced there,
            never edited in place.
        """
        raise NotImplementedError(
            "Ce fournisseur ne sait pas remplacer un brouillon déjà enregistré."
        )

    @abstractmethod
    async def modify_message(
        self,
        message_id: str,
        add_labels: list[str] | None = None,
        remove_labels: list[str] | None = None,
        mark_read: bool | None = None,
        mark_starred: bool | None = None,
    ) -> EmailMessageDTO:
        """
        Modify message labels/flags.

        Args:
            message_id: Message ID
            add_labels: Labels to add
            remove_labels: Labels to remove
            mark_read: Set read status
            mark_starred: Set starred status

        Returns:
            Updated EmailMessageDTO
        """
        pass

    @abstractmethod
    async def delete_message(self, message_id: str, permanent: bool = False) -> None:
        """
        Delete a message.

        Args:
            message_id: Message ID
            permanent: If True, permanently delete; otherwise move to trash
        """
        pass

    @abstractmethod
    async def move_message(self, message_id: str, destination_folder: str) -> EmailMessageDTO:
        """
        Move a message to another folder.

        Args:
            message_id: Message ID
            destination_folder: Target folder/label

        Returns:
            Updated EmailMessageDTO
        """
        pass

    # ============================================================
    # Folder/Label Operations
    # ============================================================

    @abstractmethod
    async def list_folders(self) -> list[EmailFolderDTO]:
        """
        List all folders/labels.

        Returns:
            List of EmailFolderDTO
        """
        pass

    async def create_folder(self, name: str, parent: str | None = None) -> EmailFolderDTO:
        """
        Create a new folder/label.

        Args:
            name: Folder name
            parent: Parent folder (for nested folders)

        Returns:
            Created EmailFolderDTO
        """
        raise NotImplementedError("Folder creation not supported by this provider")

    async def delete_folder(self, folder_id: str) -> None:
        """
        Delete a folder/label.

        Args:
            folder_id: Folder ID
        """
        raise NotImplementedError("Folder deletion not supported by this provider")

    # ============================================================
    # Attachment Operations
    # ============================================================

    async def get_attachment(
        self,
        message_id: str,
        attachment_id: str,
    ) -> EmailAttachmentDTO:
        """
        Get attachment content.

        Args:
            message_id: Message ID
            attachment_id: Attachment ID

        Returns:
            EmailAttachmentDTO with content
        """
        raise NotImplementedError("Attachment download not supported by this provider")

    # ============================================================
    # Account Operations
    # ============================================================

    @abstractmethod
    async def get_profile(self) -> dict:
        """
        Get account profile information.

        Returns:
            Dict with email, name, etc.
        """
        pass

    async def test_connection(self) -> bool:
        """
        Test the connection to the email server.

        Returns:
            True if connection successful
        """
        try:
            await self.get_profile()
            return True
        except Exception as e:
            logger.warning("Test connexion email echoue: %s", e)
            return False
