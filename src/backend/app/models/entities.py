"""
THÉRÈSE v2 - SQLModel Entities

Database models for structured data storage.
"""

from datetime import UTC, date, datetime
from typing import Optional, get_args
from uuid import uuid4

from app.models.schemas import EtapePipeline
from sqlalchemy import JSON, CheckConstraint, Column, Text, UniqueConstraint
from sqlmodel import Field, Relationship, SQLModel


def generate_uuid() -> str:
    """Generate a UUID string for primary keys."""
    return str(uuid4())


class Contact(SQLModel, table=True):
    """Contact entity for memory system."""

    __tablename__ = "contacts"

    id: str = Field(default_factory=generate_uuid, primary_key=True)
    first_name: str | None = None
    last_name: str | None = None
    company: str | None = None
    email: str | None = Field(default=None, index=True)
    phone: str | None = None
    address: str | None = None  # Adresse postale du contact
    notes: str | None = None
    tags: str | None = None  # JSON array stored as string
    extra_data: str | None = None  # JSON object stored as string

    # CRM Pipeline (Phase 5)
    stage: str = Field(default="contact", index=True)  # contact, discovery, proposition, signature, delivery, active, lost, archive
    score: int = Field(default=50)  # Scoring prospect (0-100+)
    source: str | None = None  # website, referral, linkedin, etc.
    last_interaction: datetime | None = Field(default=None, index=True)  # Derniere interaction (pour decay)
    # La prochaine relance DECIDEE, pas deduite. Quand elle est vide, aucune
    # surface n'a le droit d'affirmer qu'il faut relancer (plan du 29/08).
    next_follow_up: datetime | None = Field(default=None, index=True)

    # RGPD (Phase 6)
    rgpd_base_legale: str | None = None  # consentement, contrat, interet_legitime, obligation_legale
    rgpd_date_collecte: datetime | None = None  # Date de collecte des données
    rgpd_date_expiration: datetime | None = None  # Date d'expiration (collecte + 3 ans par défaut)
    rgpd_consentement: bool = Field(default=False)  # Consentement explicite obtenu
    purge_excluded: bool = Field(default=False)  # US-017 : exclure de la purge automatique RGPD

    # Scope fields (E3-05)
    scope: str = Field(default="global", index=True)  # global, project, conversation
    scope_id: str | None = None  # ID of the project or conversation if scoped
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    # Relationships
    projects: list["Project"] = Relationship(back_populates="contact")
    activities: list["Activity"] = Relationship(back_populates="contact", sa_relationship_kwargs={"cascade": "all, delete-orphan"})
    # Une pièce comptable survit à la suppression de la fiche CRM. Le snapshot
    # destinataire ci-dessous reste la source légale du document historique.
    invoices: list["Invoice"] = Relationship(
        back_populates="contact",
        # SQLite garde le contact_id historique sans FK active. Sans
        # passive_deletes="all", SQLAlchemy tente de le passer à NULL et la
        # suppression CRM échoue malgré le snapshot complet.
        sa_relationship_kwargs={"passive_deletes": "all"},
    )

    @property
    def display_name(self) -> str:
        """Get display name for contact."""
        parts = [self.first_name, self.last_name]
        name = " ".join(p for p in parts if p)
        if self.company and not name:
            return self.company
        return name or "Sans nom"


class Project(SQLModel, table=True):
    """Project entity linked to contacts."""

    __tablename__ = "projects"

    id: str = Field(default_factory=generate_uuid, primary_key=True)
    name: str
    description: str | None = None
    contact_id: str | None = Field(default=None, foreign_key="contacts.id", index=True)
    status: str = Field(default="active")  # active, completed, on_hold
    budget: float | None = None
    notes: str | None = None
    tags: str | None = None  # JSON array stored as string
    extra_data: str | None = None  # JSON object stored as string
    # Scope fields (E3-05)
    scope: str = Field(default="global", index=True)  # global, project, conversation
    scope_id: str | None = None  # ID of the parent project or conversation if scoped
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    # Relationships
    contact: Contact | None = Relationship(back_populates="projects")
    tasks: list["Task"] = Relationship(back_populates="project", cascade_delete=True)
    deliverables: list["Deliverable"] = Relationship(back_populates="project", cascade_delete=True)
    planning_resources: list["PlanningResource"] = Relationship(
        back_populates="project", cascade_delete=True
    )
    planning_snapshots: list["PlanningSnapshot"] = Relationship(
        back_populates="project", cascade_delete=True
    )


# P-132 : une prestation parle la langue du pipeline. Mêmes identifiants,
# mêmes libellés (`LIBELLES_ETAPES`), une seule source : le domaine des étapes.
# Elle n'en prend que six : « contact » et « active » décrivent une personne
# (un premier contact, un client actif), pas une vente. Avant P-132 : piste,
# proposition, gagne, perdue, en_cours, terminee (réécrites au démarrage,
# `migrer_les_phases_de_prestation` dans database.py).
ETAPES_D_UNE_PERSONNE = frozenset({"contact", "active"})
PHASES_DE_PRESTATION: tuple[str, ...] = tuple(
    etape for etape in get_args(EtapePipeline) if etape not in ETAPES_D_UNE_PERSONNE
)
# Celles qui font qu'une prestation compte comme un etat courant de la fiche.
PHASES_OUVERTES = ("discovery", "proposition", "signature", "delivery")
# Le parcours d'un dossier chez un financeur (OPCO, AFDAS, Atlas, FIFPL...).
# C'est ce que les notes de Ludo corrigent le plus souvent.
STATUTS_DE_FINANCEMENT = ("depose", "valide", "refuse", "a_retravailler", "solde")


class Prestation(SQLModel, table=True):
    """Ce que Ludo vend a quelqu'un : une formation, un diagnostic, un suivi.

    Ce n'est PAS une opportunite commerciale. Ludo vend des formations : une
    negociation est une formation pas encore signee, un client actif est la
    meme chose en cours. Separer les deux aurait garanti deux pipelines, deux
    montants, deux etapes.

    Le plus petit objet qui ne mente pas : qui, quoi, combien, ou ca en est.
    Ni BANT, ni objections, ni score : `Contact.extra_data` a deja montre que
    ranger une donnee sans surface pour la lire, c'est la jeter avec des
    etapes en plus.

    P-132 : la prestation parle la langue du pipeline (`phase` prend six des
    huit étapes), mais elle ne pilote pas l'étape de la fiche, et la fiche ne
    pilote pas ses prestations. Ce couplage automatique est refusé : une
    personne peut avoir une vente en cours ET une autre en proposition
    (`tests/test_prestation.py`, premier test). `Contact.stage` dit où en est
    la relation, `Prestation.phase` où en est chacune de ses ventes.
    """

    __tablename__ = "prestations"

    id: str = Field(default_factory=generate_uuid, primary_key=True)
    contact_id: str = Field(foreign_key="contacts.id", index=True)
    intitule: str
    # Absent n'est pas zero : poser 0 affirmerait que c'est gratuit.
    montant_ht: float | None = None
    # P-132 : une étape du pipeline (`PHASES_DE_PRESTATION`) : Découverte,
    # Proposition, Signature, Livraison, Perdu, Archive. Elles couvrent la
    # vente ET le suivi (Livraison, puis Archive quand c'est mené à terme).
    # Pas de defaut : l'API l'exige, et un defaut ici ferait revenir une étape
    # par les chemins qui ne passent pas par elle (import, script, test).
    phase: str = Field(index=True)
    # Le financeur, quand il y en a un. La plupart des prestations n'en ont
    # pas : laisser vide plutot que d'affirmer « autofinance ».
    financeur: str | None = None
    statut_financement: str | None = Field(default=None, index=True)
    # La fin de formation, d'ou court le questionnaire a froid (Qualiopi).
    # Sans elle, aucune echeance n'est annoncee : une date reglementaire
    # devinee est pire qu'une date absente.
    fin_le: date | None = None
    # Le delai avant le suivi, en jours. Un plombier rappelle a 8 jours apres
    # une fuite, a un an apres une chaudiere ; un organisme de formation a 90
    # (le J+90 Qualiopi). Le defaut est VISIBLE dans la reponse : un defaut
    # invisible est une affirmation cachee.
    suivi_apres_jours: int = Field(default=90)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class Conversation(SQLModel, table=True):
    """Conversation container for messages."""

    __tablename__ = "conversations"

    id: str = Field(default_factory=generate_uuid, primary_key=True)
    title: str | None = None
    summary: str | None = None
    # 0.43 : projet de rattachement. Utilisé quand `memory_scope == "project"`.
    # Sans lui, un document du projet A pouvait être injecté dans une
    # conversation parlant du projet B, sans rien à l'écran pour le dire.
    project_id: str | None = Field(default=None, index=True)
    # Politique documentaire de la conversation (0.43, révisée après revue) :
    #   `global`  - documents généraux uniquement (DÉFAUT, moindre privilège) ;
    #   `project` - documents du projet rattaché + documents généraux ;
    #   `all`     - toute la mémoire, choix explicite et affiché.
    #
    # Le défaut suit la règle que la fonction annonce : une conversation qui
    # n'a rien demandé ne pioche pas dans les dossiers clients.
    memory_scope: str = Field(default="global")
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC), index=True)
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC), index=True)
    # 0.90 (ajout de Ludo du 05/12/2026) : une conversation épinglée reste en
    # tête des fils de la barre de gauche. La date d'épinglage range les fils
    # épinglés entre eux ; épingler n'avance pas `updated_at` (ce n'est pas
    # une activité de la conversation).
    pinned_at: datetime | None = Field(default=None)

    # Relationships
    memory_cards: list["MemoryCard"] = Relationship(sa_relationship_kwargs={"foreign_keys": "MemoryCard.conversation_id"})

    messages: list["Message"] = Relationship(
        back_populates="conversation",
        sa_relationship_kwargs={"cascade": "all, delete-orphan"},
    )


class Message(SQLModel, table=True):
    """Chat message within a conversation."""

    __tablename__ = "messages"

    id: str = Field(default_factory=generate_uuid, primary_key=True)
    conversation_id: str = Field(foreign_key="conversations.id", index=True)
    role: str  # user, assistant, system
    content: str
    tokens_in: int | None = None
    tokens_out: int | None = None
    model: str | None = None
    # Provider LLM utilisé (ollama, mistral, anthropic...) pour le badge local/cloud
    # par message (P0-IA-3 revue produit). None pour les réponses non-LLM
    # (commandes déterministes, recherche profonde).
    provider: str | None = None
    extra_data: str | None = None  # JSON object stored as string
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC), index=True)

    # Relationships
    conversation: Conversation | None = Relationship(back_populates="messages")
    memory_cards: list["MemoryCard"] = Relationship(sa_relationship_kwargs={"foreign_keys": "MemoryCard.message_id"})
    memory_card_uses: list["MemoryCardUse"] = Relationship()


class FileMetadata(SQLModel, table=True):
    """Metadata for indexed files."""

    __tablename__ = "files"

    id: str = Field(default_factory=generate_uuid, primary_key=True)
    path: str = Field(unique=True)
    name: str
    extension: str
    size: int
    mime_type: str | None = None
    content_hash: str | None = None
    chunk_count: int = 0
    # Scope fields (E3-05) - for files linked to specific entities
    scope: str = Field(default="global")  # global, project, conversation, contact
    scope_id: str | None = None  # ID of the linked entity
    # BUG-165, revue Soso : provenance du périmètre. `True` = posé par défaut
    # lors du pré-index du composeur, alors que la conversation n'existait pas
    # encore côté backend — il pourra donc être rectifié à l'envoi. `False` =
    # périmètre voulu (explorateur, ou conversation déjà connue), qu'AUCUN
    # attachement ne doit modifier.
    #
    # Sans cette distinction, rectifier le périmètre d'un fichier « global »
    # revenait à confisquer un document que l'utilisateur avait délibérément
    # rendu général, et rien n'empêchait une conversation du projet B de capter
    # un document du projet A.
    scope_provisoire: bool = Field(default=False)
    indexed_at: datetime | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class Variable(SQLModel, table=True):
    """Variable utilisateur (chantier 4 Variables V1, design V4 11/07/2026).

    Mémoire de travail scalaire (kind="text", value=JSON str) ou liste
    (kind="list", value=JSON list[str]). L'invariant kind/value est validé
    par variables_service (point unique API + chat). PAS un coffre à
    secrets : les valeurs partent au LLM à l'usage.
    """

    __tablename__ = "variables"

    id: str = Field(default_factory=generate_uuid, primary_key=True)
    name: str = Field(unique=True, index=True)
    kind: str = Field(default="text")  # "text" | "list"
    value: str = Field(default='""')  # JSON (str ou list[str])
    description: str | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    @property
    def parsed_value(self) -> str | list[str]:
        """Valeur Python depuis le JSON stocké (repli tolérant si corrompu)."""
        import json

        try:
            value = json.loads(self.value)
        except (TypeError, json.JSONDecodeError):
            return "" if self.kind == "text" else []
        if self.kind == "text":
            return value if isinstance(value, str) else ""
        if isinstance(value, list):
            return [item for item in value if isinstance(item, str)]
        return []


class AIGeneration(SQLModel, table=True):
    """Provenance technique locale, sans prompt ni contenu généré."""
    __tablename__ = 'ai_generations'
    id: str = Field(default_factory=generate_uuid, primary_key=True)
    kind: str
    owner_id: str
    provider: str
    model: str
    created_at: str
    provenance: str


class CloudConsent(SQLModel, table=True):
    """Décision datée ; un retrait ajoute une ligne et conserve la preuve."""

    __tablename__ = "cloud_consents"
    event_id: str | None = Field(default=None, unique=True)
    id: int | None = Field(default=None, primary_key=True)
    purpose: str
    provider: str
    granted: bool
    text_version: str
    occurred_at: str
    recorded_at: str
    data_categories: str = "[]"
    source: str = "interface"


class Preference(SQLModel, table=True):
    """User preferences and settings."""

    __tablename__ = "preferences"

    id: str = Field(default_factory=generate_uuid, primary_key=True)
    key: str = Field(unique=True)
    value: str  # JSON-encoded value
    category: str = Field(default="general")  # general, ui, llm, memory
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class BoardDecisionDB(SQLModel, table=True):
    """Board decision stored in database."""

    __tablename__ = "board_decisions"

    id: str = Field(default_factory=generate_uuid, primary_key=True)
    question: str
    context: str | None = None
    opinions: str  # JSON array of AdvisorOpinion objects
    synthesis: str  # JSON object of BoardSynthesis
    confidence: str  # high, medium, low (denormalized for quick queries)
    recommendation: str  # Denormalized for quick display
    mode: str = Field(default="cloud")  # cloud or sovereign
    web_sources: str = Field(default="[]")  # JSON : sources consultées avant délibération
    synthesis_usage: str = Field(default="{}")  # JSON : modèle, tokens et coût de la synthèse
    fil_debat: str | None = None  # Tableau JSON numéroté, absent pour Avis rapide
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC), index=True)


class PromptTemplate(SQLModel, table=True):
    """User-created prompt templates (US-PERS-02)."""

    __tablename__ = "prompt_templates"

    id: str = Field(default_factory=generate_uuid, primary_key=True)
    name: str
    prompt: str
    category: str = Field(default="general")
    icon: str | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


# ============================================================
# Email Entities (Phase 1 - Core Native Email)
# ============================================================


class EmailAccount(SQLModel, table=True):
    """
    Email account configuration.

    Stores OAuth tokens for Gmail or IMAP/SMTP credentials.
    Phase 1 - Email (Gmail) + Local First (IMAP/SMTP)
    """
    __tablename__ = "email_accounts"

    id: str = Field(default_factory=generate_uuid, primary_key=True)
    email: str = Field(unique=True, index=True)
    provider: str = "gmail"  # gmail, imap

    # OAuth credentials (encrypted via encryption.py)
    client_id: str | None = None  # Encrypted - needed for token refresh
    client_secret: str | None = None  # Encrypted - needed for token refresh
    microsoft_tenant_id: str | None = None

    # OAuth tokens (for Gmail - encrypted via encryption.py)
    access_token: str | None = None  # Encrypted
    refresh_token: str | None = None  # Encrypted
    token_expiry: datetime | None = None
    scopes: str | None = None  # JSON array of scopes as string

    # IMAP/SMTP configuration (for IMAP provider - encrypted)
    imap_host: str | None = None
    imap_port: int = 993
    imap_username: str | None = None  # Usually same as email
    imap_password: str | None = None  # Encrypted (app password)

    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_use_tls: bool = True

    # Signature HTML (email backlog)
    signature_html: str | None = None

    # Metadata
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    last_sync: datetime | None = None

    # Relationships
    messages: list["EmailMessage"] = Relationship(back_populates="account")


class EmailMessage(SQLModel, table=True):
    """Métadonnées et corps d’un courriel conservés pour la lecture locale."""
    __tablename__ = "email_messages"

    # Gmail et ancien cache IMAP : ID distant. Nouvelles lignes IMAP : clé par compte.
    id: str = Field(primary_key=True)
    thread_id: str = Field(index=True)
    account_id: str = Field(foreign_key="email_accounts.id", index=True)

    # Message metadata
    subject: str | None = None
    snippet: str | None = None  # Short preview
    from_email: str
    from_name: str | None = None
    reply_to_emails: str | None = None  # JSON ; None = ancien cache à relire
    to_emails: str  # JSON array
    cc_emails: str | None = None  # JSON array
    bcc_emails: str | None = None  # JSON array

    # Timestamps
    date: datetime = Field(index=True)
    internal_date: datetime  # Gmail internal timestamp

    # Labels and flags
    labels: str  # JSON array (INBOX, SENT, etc.)
    is_read: bool = False
    is_starred: bool = False
    is_important: bool = False
    is_draft: bool = False

    # Attachments
    has_attachments: bool = False
    attachment_count: int = 0

    ai_generation_id: str | None = None
    # 0.93 : Message-ID du mail relancé, pour que la relance reste dans son fil.
    in_reply_to: str | None = None

    # Body content
    body_plain: str | None = None
    body_html: str | None = None

    # Size
    size_bytes: int = 0

    # Sync metadata
    synced_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    # Email-CRM linking (email backlog)
    contact_id: str | None = Field(default=None, foreign_key="contacts.id", index=True)

    # Smart Email Features (US-EMAIL-08, US-EMAIL-10)
    priority: str | None = Field(default=None, index=True)  # 'high' | 'medium' | 'low'
    priority_score: int | None = Field(default=None)  # 0-100
    priority_reason: str | None = Field(default=None)  # Explanation
    category: str | None = Field(default=None)  # transactional, administrative, business, promotional, newsletter

    # Relationships
    account: EmailAccount | None = Relationship(back_populates="messages")


class BrouillonCourrielLocal(SQLModel, table=True):
    """Un message à relire sur le poste, indépendant d’une boîte distante."""

    __tablename__ = "email_local_drafts"

    id: str = Field(default_factory=generate_uuid, primary_key=True)
    contact_id: str = Field(foreign_key="contacts.id", ondelete="CASCADE", index=True)
    destinataires: list[str] = Field(sa_column=Column(JSON, nullable=False))
    objet: str
    texte: str
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    revision: int = 1


class EmailLabel(SQLModel, table=True):
    """
    Gmail labels (folders).

    Synced from Gmail, includes both system and custom labels.
    Phase 1 - Email (Gmail)
    """
    __tablename__ = "email_labels"

    id: str = Field(primary_key=True)  # Gmail label ID
    account_id: str = Field(foreign_key="email_accounts.id", index=True)

    name: str
    type: str  # system or user

    # Display settings
    color_background: str | None = None
    color_text: str | None = None

    # Message counts
    messages_total: int = 0
    messages_unread: int = 0

    # Metadata
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

# =============================================================================
# CALENDAR MODELS (Phase 2)
# =============================================================================


class Calendar(SQLModel, table=True):
    """Table calendriers (Google Calendar, CalDAV, Local)."""

    __tablename__ = "calendars"

    id: str = Field(default_factory=generate_uuid, primary_key=True)
    account_id: str | None = Field(default=None, foreign_key="email_accounts.id", index=True)
    summary: str  # Nom du calendrier
    description: str | None = None
    timezone: str = "Europe/Paris"
    primary: bool = False  # Est-ce le calendrier principal?

    # Provider configuration (Local First)
    provider: str = "local"  # local, google, caldav
    remote_id: str | None = None  # ID chez le provider externe (Google Calendar ID, etc.)

    # CalDAV configuration (encrypted)
    caldav_url: str | None = None
    caldav_username: str | None = None
    caldav_password: str | None = None  # Encrypted

    # Sync status
    sync_status: str = "idle"  # idle, syncing, error
    last_sync_error: str | None = None
    synced_at: datetime | None = None

    # Metadata
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    # Relationships
    events: list["CalendarEvent"] = Relationship(back_populates="calendar")


class CalendarEvent(SQLModel, table=True):
    """Table événements calendrier."""

    __tablename__ = "calendar_events"

    id: str = Field(primary_key=True)  # Google event ID
    calendar_id: str = Field(foreign_key="calendars.id", index=True)
    # 0.56 : le dossier depuis lequel l'evenement a ete cree. NULLABLE et SANS
    # backfill - coller un evenement existant au premier dossier venu serait
    # presomptueux, et ferait disparaitre l'agenda de tout le monde. Les
    # evenements d'avant 0.56 restent visibles partout (fail-open sur NULL).
    project_id: str | None = Field(default=None, foreign_key="projects.id", index=True)
    summary: str  # Titre événement
    description: str | None = None
    location: str | None = None
    start_datetime: datetime | None = None  # Pour events avec heure
    end_datetime: datetime | None = None
    # Instants des miroirs horaires Outlook, stockés sans décalage en UTC.
    start_datetime_utc: datetime | None = None
    end_datetime_utc: datetime | None = None
    start_date: str | None = None  # Pour all-day events (format YYYY-MM-DD)
    end_date: str | None = None
    all_day: bool = False
    attendees: str | None = None  # JSON array d'emails
    recurrence: str | None = None  # JSON array de règles RRULE
    # État au dernier import local, pour ne jamais écraser une retouche du poste.
    empreinte_ics: str | None = None
    # B-026 : minutes avant l'evenement, JSON array. NULL = jamais renseigne
    # (evenement d'avant la colonne), `[]` = absence de rappel VOULUE. La
    # distinction compte : sans elle, un rappel retire reviendrait au defaut
    # de 30 minutes a chaque relecture.
    reminders: str | None = None  # JSON array de minutes
    status: str = "confirmed"  # confirmed, tentative, cancelled
    # « Bloque » n'est PAS « annule ». Annule : ca n'aura pas lieu. Bloque :
    # ca ne peut pas avoir lieu en l'etat, et il y a quelque chose a faire.
    # L'OPCO qui ecrit « ne maintenez pas la seance du 24 sans l'attestation »
    # ne dit pas d'annuler. Le motif est obligatoire : un booleen sans raison
    # obligerait Ludo a se souvenir.
    blocage: str | None = None
    synced_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    # Relationships
    calendar: Calendar | None = Relationship(back_populates="events")

# =============================================================================
# TASK MODELS (Phase 3)
# =============================================================================


class Task(SQLModel, table=True):
    """Table tâches locales."""

    __tablename__ = "tasks"

    id: str = Field(default_factory=generate_uuid, primary_key=True)
    title: str
    description: str | None = None
    status: str = "todo"  # todo, in_progress, done, cancelled
    priority: str = "medium"  # low, medium, high, urgent
    due_date: datetime | None = None
    project_id: str | None = Field(default=None, foreign_key="projects.id", index=True)
    # La personne que cette tache concerne. Sans ce lien, « Relancer Dupont »
    # et le prospect Dupont sont deux objets sans rapport (plan du 29/08).
    contact_id: str | None = Field(default=None, foreign_key="contacts.id", index=True)
    tags: str | None = None  # JSON array
    completed_at: datetime | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    # Relationships
    project: Optional["Project"] = Relationship(back_populates="tasks")
    planning_schedule: Optional["TaskSchedule"] = Relationship(
        back_populates="task", cascade_delete=True
    )
    planning_allocations: list["TaskAllocation"] = Relationship(
        back_populates="task", cascade_delete=True
    )
    planning_dependencies_before: list["TaskDependency"] = Relationship(
        back_populates="predecessor",
        sa_relationship_kwargs={
            "foreign_keys": "TaskDependency.predecessor_task_id",
            "cascade": "all, delete",
        },
    )
    planning_dependencies_after: list["TaskDependency"] = Relationship(
        back_populates="successor",
        sa_relationship_kwargs={
            "foreign_keys": "TaskDependency.successor_task_id",
            "cascade": "all, delete",
        },
    )


# =============================================================================
# PLANNING MODELS (P-039, lot A)
# =============================================================================


class TaskSchedule(SQLModel, table=True):
    """Données de calcul optionnelles d'une tâche existante."""

    __tablename__ = "task_schedules"
    __table_args__ = (
        CheckConstraint(
            "duration_optimistic_minutes IS NULL OR duration_optimistic_minutes > 0",
            name="ck_task_schedule_duration_optimistic_positive",
        ),
        CheckConstraint(
            "duration_likely_minutes IS NULL OR duration_likely_minutes > 0",
            name="ck_task_schedule_duration_likely_positive",
        ),
        CheckConstraint(
            "duration_pessimistic_minutes IS NULL OR duration_pessimistic_minutes > 0",
            name="ck_task_schedule_duration_pessimistic_positive",
        ),
        CheckConstraint(
            "duration_optimistic_minutes IS NULL OR duration_likely_minutes IS NULL "
            "OR duration_optimistic_minutes <= duration_likely_minutes",
            name="ck_task_schedule_duration_optimistic_likely_order",
        ),
        CheckConstraint(
            "duration_likely_minutes IS NULL OR duration_pessimistic_minutes IS NULL "
            "OR duration_likely_minutes <= duration_pessimistic_minutes",
            name="ck_task_schedule_duration_likely_pessimistic_order",
        ),
        CheckConstraint(
            "constraint_type IS NULL OR constraint_type IN "
            "('start_no_earlier', 'finish_no_later', 'fixed_start', 'fixed_finish')",
            name="ck_task_schedule_constraint_type",
        ),
        CheckConstraint(
            "(constraint_type IS NULL AND constraint_at IS NULL) OR "
            "(constraint_type IS NOT NULL AND constraint_at IS NOT NULL)",
            name="ck_task_schedule_constraint_pair",
        ),
        CheckConstraint(
            "progress_percent BETWEEN 0 AND 100",
            name="ck_task_schedule_progress",
        ),
    )

    task_id: str = Field(primary_key=True, foreign_key="tasks.id")
    duration_optimistic_minutes: int | None = None
    duration_likely_minutes: int | None = None
    duration_pessimistic_minutes: int | None = None
    constraint_type: str | None = None
    constraint_at: datetime | None = None
    progress_percent: int = 0
    is_milestone: bool = False
    billing_milestone: bool = False
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    task: Task = Relationship(back_populates="planning_schedule")


class TaskDependency(SQLModel, table=True):
    """Contrainte d'ordre entre deux tâches."""

    __tablename__ = "task_dependencies"
    __table_args__ = (
        UniqueConstraint(
            "predecessor_task_id",
            "successor_task_id",
            "kind",
            name="uq_task_dependency_edge",
        ),
        CheckConstraint(
            "predecessor_task_id <> successor_task_id",
            name="ck_task_dependency_distinct_tasks",
        ),
        CheckConstraint(
            "kind IN ('finish_start', 'start_start', 'finish_finish', 'start_finish')",
            name="ck_task_dependency_kind",
        ),
        CheckConstraint(
            "lag_minutes BETWEEN -525600 AND 525600",
            name="ck_task_dependency_lag",
        ),
    )

    id: str = Field(default_factory=generate_uuid, primary_key=True)
    predecessor_task_id: str = Field(foreign_key="tasks.id", index=True)
    successor_task_id: str = Field(foreign_key="tasks.id", index=True)
    kind: str = "finish_start"
    lag_minutes: int = 0
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    predecessor: Task = Relationship(
        back_populates="planning_dependencies_before",
        sa_relationship_kwargs={"foreign_keys": "TaskDependency.predecessor_task_id"},
    )
    successor: Task = Relationship(
        back_populates="planning_dependencies_after",
        sa_relationship_kwargs={"foreign_keys": "TaskDependency.successor_task_id"},
    )


class PlanningResource(SQLModel, table=True):
    """Ressource déclarée d'un projet, sans nivellement automatique en V1."""

    __tablename__ = "planning_resources"
    __table_args__ = (
        UniqueConstraint("project_id", "name", name="uq_planning_resource_name"),
        CheckConstraint(
            "capacity_percent BETWEEN 1 AND 100",
            name="ck_planning_resource_capacity",
        ),
    )

    id: str = Field(default_factory=generate_uuid, primary_key=True)
    project_id: str = Field(foreign_key="projects.id", index=True)
    name: str
    kind: str = "person"
    capacity_percent: int = 100
    timezone: str = "Europe/Paris"
    working_hours_json: str = (
        '{"monday":[["09:00","12:00"],["14:00","18:00"]],'
        '"tuesday":[["09:00","12:00"],["14:00","18:00"]],'
        '"wednesday":[["09:00","12:00"],["14:00","18:00"]],'
        '"thursday":[["09:00","12:00"],["14:00","18:00"]],'
        '"friday":[["09:00","12:00"],["14:00","18:00"]]}'
    )
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    project: Project = Relationship(back_populates="planning_resources")
    allocations: list["TaskAllocation"] = Relationship(
        back_populates="resource", cascade_delete=True
    )


class TaskAllocation(SQLModel, table=True):
    """Occupation informative d'une ressource par une tâche."""

    __tablename__ = "task_allocations"
    __table_args__ = (
        UniqueConstraint("task_id", "resource_id", name="uq_task_allocation"),
        CheckConstraint(
            "allocation_percent BETWEEN 1 AND 100",
            name="ck_task_allocation_percent",
        ),
    )

    id: str = Field(default_factory=generate_uuid, primary_key=True)
    task_id: str = Field(foreign_key="tasks.id", index=True)
    resource_id: str = Field(foreign_key="planning_resources.id", index=True)
    allocation_percent: int = 100
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    task: Task = Relationship(back_populates="planning_allocations")
    resource: PlanningResource = Relationship(back_populates="allocations")


class PlanningSnapshot(SQLModel, table=True):
    """Résultat immuable d'un calcul de planning."""

    __tablename__ = "planning_snapshots"
    __table_args__ = (
        CheckConstraint(
            "state IN ('complete', 'incomplete', 'invalid')",
            name="ck_planning_snapshot_state",
        ),
        UniqueConstraint(
            "project_id",
            "engine_version",
            "input_hash",
            name="uq_planning_snapshot_input",
        ),
    )

    id: str = Field(default_factory=generate_uuid, primary_key=True)
    project_id: str = Field(foreign_key="projects.id", index=True)
    engine_version: str
    input_hash: str = Field(index=True)
    calculated_at: datetime = Field(default_factory=lambda: datetime.now(UTC), index=True)
    state: str
    warnings_json: str = "[]"
    missing_fields_json: str = "[]"
    result_json: str

    project: Project = Relationship(back_populates="planning_snapshots")


# =============================================================================
# INVOICE MODELS (Phase 4)
# =============================================================================


class DebutFacturation(SQLModel, table=True):
    """Choix unique des premières installations de la 0.94, repris au démarrage."""

    __tablename__ = "debut_facturation"
    __table_args__ = (CheckConstraint("id = 1 AND rang BETWEEN 1 AND 999999999"),)

    id: int = Field(default=1, primary_key=True)
    annee: int
    rang: int


class SerieFacturation(SQLModel, table=True):
    """Un choix par année, y compris si aucune facture n’a finalement été émise."""

    __tablename__ = "series_facturation"
    __table_args__ = (CheckConstraint("rang BETWEEN 1 AND 999999999"),)

    annee: int = Field(primary_key=True, sa_column_kwargs={"autoincrement": False})
    rang: int


class Invoice(SQLModel, table=True):
    """Table factures."""

    __tablename__ = "invoices"

    id: str = Field(default_factory=generate_uuid, primary_key=True)
    invoice_number: str = Field(unique=True, index=True)  # FACT-2026-001, DEV-2026-001, AV-2026-001
    contact_id: str = Field(foreign_key="contacts.id", index=True)
    # Copie figée du destinataire. Le lien CRM reste utile pour naviguer tant
    # que la fiche existe, mais ne doit jamais réécrire une pièce passée.
    client_name: str | None = None
    client_company: str | None = None
    client_email: str | None = None
    client_phone: str | None = None
    client_address: str | None = None
    client_billing_address: str | None = None
    service_date: datetime | None = None
    purchase_order: str | None = None
    document_type: str = Field(default="facture", index=True)  # devis, facture, avoir
    tva_applicable: bool = Field(default=True)  # Si False: "TVA non applicable, art. 293 B du CGI"
    currency: str = Field(default="EUR")  # EUR, CHF, USD, GBP
    issue_date: datetime = Field(default_factory=lambda: datetime.now(UTC))
    due_date: datetime
    # Vrai si la personne a demandé cette date : l'envoi ne la déplace pas. Vide sur une pièce d'avant la 0.94.
    echeance_choisie: bool | None = None
    status: str = "draft"  # draft, sent, paid, overdue, cancelled
    subtotal_ht: float = 0.0  # Hors taxe
    total_tax: float = 0.0
    total_ttc: float = 0.0  # Toutes taxes comprises
    notes: str | None = None
    payment_terms: str | None = None  # "30 jours", "60 jours", etc.
    payment_method: str | None = None  # "Virement bancaire", "Chèque", etc.
    late_penalty_rate: float | None = None  # Taux de pénalité de retard (ex: 3x taux BCE)
    legal_mentions: str | None = None  # Mentions légales auto-générées
    converted_from_id: str | None = Field(default=None, index=True)  # ID du devis source si conversion
    validite_jours: int | None = Field(default=None)  # Duree de validite en jours (devis uniquement, defaut 30)
    payment_date: datetime | None = None
    # Paiements fractionnés, couples (jour civil ISO, centimes reçus).
    versements: str | None = None
    # Une facture d’acompte laisse le devis ouvert. Seul le solde le convertit.
    acompte_sur_id: str | None = None
    solde_devis: str | None = None  # Identifiants déduits, état précédent et empreinte de la carte.
    # Le premier PDF peut être demandé longtemps après l’émission.
    iban_emission: str | None = Field(default=None, exclude=True, repr=False)
    # P-139 : date du premier passage à « envoyé », jamais réécrite.
    sent_at: datetime | None = None
    # Émission par mail. La pièce est figée même si le fournisseur ne répond pas.
    envoi_non_confirme: bool = Field(default=False, sa_column_kwargs={"server_default": "0"})
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    # Relationships
    lines: list["InvoiceLine"] = Relationship(back_populates="invoice", cascade_delete=True)
    contact: Optional["Contact"] = Relationship(back_populates="invoices")
    # Les avoirs qui corrigent cette facture, lus avec elle par toute requête : le reste dû
    # les déduit (`reglements.reste_du`), sans que chaque écran ait à y penser.
    avoirs: list["Invoice"] = Relationship(sa_relationship_kwargs={
        "primaryjoin": "and_(Invoice.id == foreign(remote(Invoice.converted_from_id)), remote(Invoice.document_type) == 'avoir')",
        "viewonly": True, "lazy": "selectin", "join_depth": 1,
    })


class InvoiceLine(SQLModel, table=True):
    """Table lignes de facturation."""

    __tablename__ = "invoice_lines"

    id: str = Field(default_factory=generate_uuid, primary_key=True)
    invoice_id: str = Field(foreign_key="invoices.id", index=True)
    description: str
    quantity: float = 1.0
    unit_price_ht: float  # Prix unitaire hors taxe
    tva_rate: float  # 20.0, 10.0, 5.5, 2.1
    total_ht: float  # quantity * unit_price_ht
    total_ttc: float  # total_ht * (1 + tva_rate/100)

    # Relationships
    invoice: Optional["Invoice"] = Relationship(back_populates="lines")


# =============================================================================
# CRM MODELS (Phase 5)
# =============================================================================


class Activity(SQLModel, table=True):
    """Timeline d'activités par contact."""

    __tablename__ = "activities"

    id: str = Field(default_factory=generate_uuid, primary_key=True)
    contact_id: str | None = Field(default=None, foreign_key="contacts.id", index=True)
    project_id: str | None = Field(default=None, foreign_key="projects.id", index=True)
    conversation_id: str | None = Field(default=None, foreign_key="conversations.id", ondelete="SET NULL", index=True)
    execution_id: str | None = Field(default=None, unique=True, index=True)
    type: str  # email, call, meeting, note, agent_action, stage_change, score_change
    title: str
    description: str | None = None
    # Une trace peut en annuler une autre. Ce n'est pas un moteur de versions :
    # un statut et un pointeur. Les notes de Ludo se corrigent en permanence
    # (17 des 120 notes importees portent une retractation).
    statut: str = Field(default="en_vigueur", index=True)  # en_vigueur | annulee
    remplace_id: str | None = Field(default=None, foreign_key="activities.id")
    extra_data: str | None = None  # JSON extra data (renamed from metadata to avoid SQLModel conflict)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    # Relationships
    contact: Optional["Contact"] = Relationship(back_populates="activities")


class RecuBot(SQLModel, table=True):
    """Reçu durable, indépendant de la suppression de l’objet et de sa trace."""

    __tablename__ = "bot_receipts"

    id: str = Field(primary_key=True)
    empreinte_charge: str
    objet_id: str
    cree_le: datetime


class Deliverable(SQLModel, table=True):
    """Livrables par projet (granularité)."""

    __tablename__ = "deliverables"

    id: str = Field(default_factory=generate_uuid, primary_key=True)
    project_id: str = Field(foreign_key="projects.id", index=True)
    title: str
    description: str | None = None
    status: str = Field(default="a_faire")  # a_faire, en_cours, en_revision, valide
    due_date: datetime | None = None
    completed_at: datetime | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    # Relationships
    project: Optional["Project"] = Relationship(back_populates="deliverables")


# B-469 (cycle 4) : le bloc « UPDATE RELATIONSHIPS » qui réaffectait
# Contact.invoices et Project.deliverables après les classes a été retiré. Il
# était sans effet sur le mapper déjà configuré, mais il affichait des options
# différentes de celles réellement en vigueur (passive_deletes, cascade) ; les
# relations vivent dans le corps des classes, un test verrouille leurs options.


# =============================================================================
# NOTIFICATION MODELS (US-004 - v0.9.0)
# =============================================================================


class Notification(SQLModel, table=True):
    """Notifications push in-app avec rappels automatiques."""

    __tablename__ = "notifications"

    id: str = Field(default_factory=generate_uuid, primary_key=True)
    title: str
    message: str
    type: str = Field(default="info", index=True)  # info, warning, action, reminder
    source: str = Field(default="system", index=True)  # crm, invoice, calendar, task, agent, system
    action_url: str | None = None  # ex: "/crm/contacts/123" pour navigation
    action_label: str | None = None  # ex: "Relancer"
    is_read: bool = Field(default=False, index=True)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    read_at: datetime | None = None


# =============================================================================
# EMAIL FOLLOW-UP MODELS (Email Backlog)
# =============================================================================


class EmailFollowUp(SQLModel, table=True):
    """Suivi métier lié aux emails (relances, rappels)."""

    __tablename__ = "email_follow_ups"

    id: str = Field(default_factory=generate_uuid, primary_key=True)
    email_message_id: str = Field(foreign_key="email_messages.id", index=True)
    contact_id: str | None = Field(default=None, foreign_key="contacts.id", index=True)
    due_date: str  # ISO 8601
    note: str | None = None
    status: str = Field(default="pending", index=True)  # pending, done, cancelled
    created_at: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())
    # 0.93 : « préviens-moi si je n'ai pas de réponse vendredi ». La relance
    # porte alors sur un mail ENVOYÉ ; à l'échéance, THÉRÈSE regarde dans la
    # boîte si une réponse est arrivée avant de prévenir.
    attend_reponse: bool = Field(default=False)
    message_rfc: str | None = None  # Message-ID du mail suivi, pour retrouver ses réponses
    # repondu, sans_reponse, non_remis, indisponible ; None tant que rien n'est constaté
    issue: str | None = None
    issue_detail: str | None = None
    verifie_le: str | None = None  # instant UTC du dernier regard dans la boîte


# =============================================================================
# PROGRAMMATIONS (0.93) : ce que THÉRÈSE prépare à une heure choisie
# =============================================================================


class Programmation(SQLModel, table=True):
    """Un point qui revient certains jours, ou un rappel à une date et une heure.

    Les heures sont celles du poste, sans fuseau : « 8 h » reste 8 h après un
    changement d'heure ou un déplacement. Rien ne tourne quand THÉRÈSE est
    fermée ; l'échéance manquée est rattrapée une seule fois à l'ouverture.
    """

    __tablename__ = "programmations"

    id: str = Field(default_factory=generate_uuid, primary_key=True)
    genre: str = Field(index=True)  # point, rappel
    texte: str | None = None  # le rappel, dans les mots de la personne
    heure: str  # HH:MM
    jours: str | None = None  # point : jours ISO choisis, « 12345 » du lundi au vendredi
    le: str | None = None  # rappel : AAAA-MM-JJ
    actif: bool = Field(default=True, index=True)
    # Le fil qui reçoit les points, un message par passage.
    conversation_id: str | None = None
    # Dernière échéance traitée (AAAA-MM-JJTHH:MM, heure du poste) : une échéance
    # ne passe qu'une fois, même après plusieurs jours de fermeture.
    derniere_echeance: str
    dernier_passage: datetime | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


# =============================================================================
# DOCUMENT MODELS (Atelier Documentaire)
# =============================================================================


class Document(SQLModel, table=True):
    """Document long construit dans l'atelier documentaire (design 07/07/2026)."""

    __tablename__ = "documents"

    id: str = Field(default_factory=generate_uuid, primary_key=True)
    title: str
    brief: str = ""  # description du besoin, nourrit chaque section
    status: str = Field(default="en_cours")  # en_cours | termine
    project_id: str | None = Field(default=None, foreign_key="projects.id")
    contact_id: str | None = Field(default=None, foreign_key="contacts.id")
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class DocumentSection(SQLModel, table=True):
    """Section d'un document. L'id est STABLE : posé à la création, jamais
    recalculé - c'est l'invariant anti-perte (vérification de complétude par
    comparaison d'ensembles d'ids à chaque réorganisation et à l'export)."""

    __tablename__ = "document_sections"

    id: str = Field(default_factory=generate_uuid, primary_key=True)
    document_id: str = Field(foreign_key="documents.id", index=True)
    title: str
    brief: str = ""  # consigne d'une ligne : ce que la section doit couvrir
    order: float = 0.0  # rang trié (float = insertion entre deux sans renuméroter)
    depth: int = 0  # 0 = section, 1 = sous-section
    content: str = ""  # markdown rédigé
    summary: str = ""  # résumé ~150 mots généré à la validation (contexte des suivantes)
    status: str = Field(default="vide")  # vide | brouillon | validee
    orphan: bool = False  # section détachée par une regénération de trame (jamais supprimée auto)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class DocumentPiste(SQLModel, table=True):
    """Idée annexe capturée pendant la rédaction (les « relances » de Dr_logic)."""

    __tablename__ = "document_pistes"

    id: str = Field(default_factory=generate_uuid, primary_key=True)
    document_id: str = Field(foreign_key="documents.id", index=True)
    section_origine_id: str | None = Field(default=None)
    texte: str
    status: str = Field(default="nouvelle")  # nouvelle | exploree | ignoree
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class MemoryCard(SQLModel, table=True):
    """Fiche de l'agent ; texte et index restent dans SQLCipher."""

    __tablename__ = 'memory_cards'
    __table_args__ = (
        CheckConstraint("kind IN ('preference','fait','decision','correction')"),
        CheckConstraint("state IN ('active','archivee')"),
        CheckConstraint("scope IN ('global','project')"),
        CheckConstraint("(scope = 'global' AND scope_id IS NULL) OR (scope = 'project' AND scope_id IS NOT NULL)"),
        CheckConstraint("length(title) BETWEEN 1 AND 120 AND length(content) BETWEEN 1 AND 1200"),
        CheckConstraint("length(reason) <= 600 AND (kind != 'decision' OR length(reason) > 0)"),
        CheckConstraint('version >= 1'),
        UniqueConstraint('dedup_key'),
    )
    id: str = Field(default_factory=generate_uuid, primary_key=True)
    kind: str = Field(index=True)
    subject: str
    dedup_key: str
    title: str
    content: str
    reason: str = ''
    search_text: str = ''
    # Indépendant de scope, qui détermine les dossiers autorisés.
    relecture: str | None = Field(default=None, sa_type=Text)
    provenance_documents: str = 'inconnue'
    scope: str = Field(default='global', index=True)
    scope_id: str | None = Field(default=None, foreign_key='projects.id', index=True)
    contact_id: str | None = Field(default=None, foreign_key='contacts.id', index=True)
    project_id: str | None = Field(default=None, foreign_key='projects.id', index=True)
    conversation_id: str | None = Field(default=None, foreign_key='conversations.id', ondelete='SET NULL')
    message_id: str | None = Field(default=None, foreign_key='messages.id', ondelete='SET NULL')
    author: str = 'therese'
    last_author: str = 'therese'
    protected: bool = False
    state: str = Field(default='active', index=True)
    version: int = 1
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class MemoryCardUse(SQLModel, table=True):
    """Rejeu consommé, sans texte ; survit à l'effacement de la fiche."""

    __tablename__ = 'memory_card_uses'
    id: str = Field(primary_key=True)
    message_id: str | None = Field(default=None, foreign_key='messages.id', ondelete='SET NULL', index=True)
    card_id: str = Field(index=True)
    version: int
    operation: str
    blocked: bool = False


class OrigineDocumentaire(SQLModel, table=True):
    """0.93 : une fiche écrite après la lecture d'un document garde son origine.

    À part des fiches elles-mêmes : contacts, projets, tâches, pièces et
    rendez-vous n'ont qu'une règle, écrite une fois
    (`services/origines_documentaires.py`)."""

    __tablename__ = "origines_documentaires"

    entity_type: str = Field(primary_key=True)  # contact, project, task, invoice, event, programmation
    entity_id: str = Field(primary_key=True)
    documents: str  # JSON : noms des documents
    conversation_id: str | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
