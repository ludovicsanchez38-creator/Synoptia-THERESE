"""
THÉRÈSE v2 - Schemas Email

Request/Response models pour les opérations email (OAuth, IMAP, messages, labels).
"""

from datetime import datetime
from uuid import UUID

from app.services.civil_time import echeance_de_relance
from pydantic import BaseModel, Field, field_validator

# ============================================================
# OAuth
# ============================================================


class OAuthInitiateRequest(BaseModel):
    """OAuth flow initiation request (POST body).

    SEC-008: Les credentials OAuth sont transmis dans le body POST,
    pas en query parameters (visibles dans les logs serveur et l'historique navigateur).
    """

    client_id: str
    client_secret: str


class OAuthInitiateResponse(BaseModel):
    """OAuth flow initiation response."""

    auth_url: str
    state: str
    redirect_uri: str


class OAuthCallbackRequest(BaseModel):
    """OAuth callback request."""

    state: str
    code: str | None = None
    error: str | None = None


class EmailAccountResponse(BaseModel):
    """Email account response."""

    id: str
    email: str
    provider: str
    scopes: list[str] = []
    created_at: datetime
    last_sync: datetime | None = None


# ============================================================
# IMAP/SMTP
# ============================================================


class ImapSetupRequest(BaseModel):
    """IMAP/SMTP account setup request."""

    email: str
    password: str  # App password
    imap_host: str
    imap_port: int = 993
    smtp_host: str
    smtp_port: int = 587
    smtp_use_tls: bool = True


class ImapTestRequest(BaseModel):
    """Test IMAP/SMTP connection request."""

    email: str
    password: str
    imap_host: str
    imap_port: int = 993
    smtp_host: str
    smtp_port: int = 587
    smtp_use_tls: bool = True


# ============================================================
# Messages
# ============================================================


class MessageListRequest(BaseModel):
    """List messages request."""

    max_results: int = 50
    page_token: str | None = None
    query: str | None = None
    label_ids: list[str] | None = None


class EmailAttachment(BaseModel):
    filename: str = Field(min_length=1, max_length=255)
    content_type: str = "application/octet-stream"
    content_base64: str


class SendEmailRequest(BaseModel):
    """Send email request."""

    ai_generation_id: str | None = Field(default=None, max_length=64)
    ai_generation_source_account_id: str | None = Field(default=None, max_length=64)
    tentative_id: UUID | None = None
    brouillon_relance_id: str | None = Field(default=None, pattern=r'^relance-locale:[a-f0-9]{64}$')
    to: list[str]
    subject: str
    body: str
    cc: list[str] | None = None
    bcc: list[str] | None = None
    html: bool = False
    attachments: list[EmailAttachment] = Field(default_factory=list)
    # 0.93 : garder une réponse ou une relance dans le fil du message d'origine.
    en_reponse_a: str | None = Field(default=None, max_length=1000)  # identifiant du message lu dans la boîte
    in_reply_to: str | None = Field(default=None, max_length=1000, pattern=r'^<[^<>\s]+>$')
    references: str | None = Field(default=None, max_length=20_000, pattern=r'^[^\r\n]*$')
    thread_id: str | None = Field(default=None, max_length=200)


class ModifyMessageRequest(BaseModel):
    """Modify message request."""

    add_label_ids: list[str] | None = None
    remove_label_ids: list[str] | None = None


# ============================================================
# Labels
# ============================================================


class LabelCreateRequest(BaseModel):
    """Create label request."""

    name: str


# ============================================================
# Smart Email Features
# ============================================================


class ClassifyEmailRequest(BaseModel):
    """Classify email request."""

    force_reclassify: bool = False  # Force re-classification même si déjà classé


class GenerateResponseRequest(BaseModel):
    """Generate email response request."""

    tone: str = "formal"  # formal | friendly | neutral
    length: str = "medium"  # short | medium | detailed
    intent: str | None = None


class GenerateNewEmailRequest(BaseModel):
    """Rédaction d'un nouveau mail par l'IA (0.91, point 17 septies)."""

    intent: str
    tone: str = "formal"  # formal | friendly | neutral
    length: str = "medium"  # short | medium | detailed
    to: list[str] = []
    subject: str | None = None


class UpdatePriorityRequest(BaseModel):
    """Update email priority request."""

    priority: str  # 'high' | 'medium' | 'low'


# ============================================================
# Email Setup Wizard
# ============================================================


class ValidateCredentialsRequest(BaseModel):
    """Validate Gmail OAuth credentials request."""

    client_id: str
    client_secret: str


class ValidateCredentialsResponse(BaseModel):
    """Validate Gmail OAuth credentials response."""

    client_id: dict  # ValidationResult (dataclass depuis email_setup_assistant)
    client_secret: dict  # ValidationResult (dataclass depuis email_setup_assistant)
    all_valid: bool


class GenerateGuideRequest(BaseModel):
    """Generate setup guide request."""

    provider: str
    has_project: bool


class GenerateGuideResponse(BaseModel):
    """Generate setup guide response."""

    message: str


# ============================================================
# Signature HTML
# ============================================================


class UpdateSignatureRequest(BaseModel):
    """Update email signature request."""

    signature_html: str


# ============================================================
# Email-Contact Linking
# ============================================================


class LinkContactRequest(BaseModel):
    """Link email message to a CRM contact."""

    contact_id: str


# ============================================================
# Follow-Up (suivi métier)
# ============================================================


class CreateFollowUpRequest(BaseModel):
    """Create follow-up request."""

    email_message_id: str
    account_id: str | None = None
    contact_id: str | None = None
    due_date: str  # jour civil Europe/Paris, normalisé (B-062)
    note: str | None = None

    @field_validator("due_date")
    @classmethod
    def _jour_civil(cls, valeur: str) -> str:
        jour: str = echeance_de_relance(valeur)
        return jour


class UpdateFollowUpRequest(BaseModel):
    """Update follow-up request."""

    due_date: str | None = None  # jour civil Europe/Paris, normalisé (B-062)
    note: str | None = None
    status: str | None = None  # pending, done, cancelled
    contact_id: str | None = None

    @field_validator("due_date")
    @classmethod
    def _jour_civil(cls, valeur: str | None) -> str | None:
        if valeur is None:
            return None
        jour: str = echeance_de_relance(valeur)
        return jour


class FollowUpResponse(BaseModel):
    """Follow-up response."""

    id: str
    email_message_id: str
    contact_id: str | None = None
    due_date: str
    note: str | None = None
    status: str
    created_at: str
    email_subject: str | None = None
    email_from: str | None = None
    contact_name: str | None = None
