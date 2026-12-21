"""
THÉRÈSE v2 - Email Router

REST API endpoints for email operations.
Supports Gmail (OAuth) and IMAP/SMTP (Local First).

Phase 1 - Core Native Email (Gmail)
Local First - IMAP/SMTP Provider
"""

import asyncio
import html
import json
import logging
import re
from base64 import b64decode, b64encode, urlsafe_b64decode
from datetime import UTC, datetime, timedelta, timezone
from email import policy
from email.parser import BytesParser
from email.utils import parseaddr, parsedate_to_datetime
from typing import Any, cast
from urllib.parse import quote
from uuid import NAMESPACE_URL, uuid5

from app.models.database import get_session
from app.models.entities import (
    Calendar,
    CalendarEvent,
    Contact,
    EmailAccount,
    EmailMessage,
    Notification,
)
from app.models.processing import EtatTache
from app.models.schemas_email import (
    ClassifyEmailRequest,
    EmailAccountResponse,
    EmailAttachment,
    GenerateNewEmailRequest,
    GenerateResponseRequest,
    ImapSetupRequest,
    ImapTestRequest,
    LabelCreateRequest,
    LinkContactRequest,
    ModifyMessageRequest,
    OAuthCallbackRequest,
    OAuthInitiateRequest,
    OAuthInitiateResponse,
    SendEmailRequest,
    UpdatePriorityRequest,
    UpdateSignatureRequest,
)
from app.routers.microsoft import router as microsoft_router
from app.routers.suivi_reponses import router as suivi_reponses_router
from app.services import traitements
from app.services.email.base_provider import (
    EmailFolderDTO,
    EmailMessageDTO,
    EmailProvider,
    LimiteTailleCourriel,
)
from app.services.email.base_provider import SendEmailRequest as ProviderSendRequest
from app.services.email.imap_smtp_provider import (
    DATE_IMAP_INCONNUE,
    PREFIXE_DOSSIER_IMAP,
    DossierArchivesAbsent,
    ImapSmtpProvider,
)
from app.services.email.microsoft_provider import MicrosoftEmailProvider
from app.services.email.provider_factory import (
    get_email_provider,
    list_common_providers,
)
from app.services.email_cache import (
    ReferenceCacheAmbigue,
    cle_cache_par_compte,
    identifiant_fournisseur,
    inserer_message_par_compte,
    lire_message_cache,
    lire_reference_cache,
)
from app.services.encryption import (
    CleMaitresseIntrouvableError,
    DelaiTrousseauDepasseError,
    decrypt_value,
    encrypt_value,
    get_encryption_service,
    is_value_encrypted,
)
from app.services.error_handler import message_pour_ecran
from app.services.gmail_service import GmailService, format_message_for_storage
from app.services.http_client import get_http_client
from app.services.marquage_ia import parametres_mime
from app.services.memory_tools import generation_des_donnees
from app.services.microsoft_auth import (
    MICROSOFT_PROVIDER,
    PORTEES_COURRIER,
    ensure_microsoft_access_token,
)
from app.services.oauth import (
    GOOGLE_ALL_SCOPES,
    GOOGLE_AUTH_URL,
    GOOGLE_TOKEN_URL,
    RUNTIME_PORT,
    OAuthConfig,
    get_oauth_service,
)
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import col, delete, select

from ..services import courrier_en_attente
from ..services.email.archive_locale import nom_piece_a_enregistrer, preparer_archive
from ..services.suivi_reponses import clore_le_suivi_relance, effacer_les_suivis_du_compte

logger = logging.getLogger(__name__)
LIMITE_PIECES_JOINTES = 25_000_000
_TYPE_PIECE_JOINTE = re.compile(r"(?:application|audio|font|image|model|text|video)/[\w!#$&^.+-]+", re.ASCII)


def _pieces_jointes(pieces: list[EmailAttachment]) -> list[tuple[str, bytes, str]]:
    fichiers = []
    restant = LIMITE_PIECES_JOINTES
    for piece in pieces:
        if len(piece.content_base64) > 4 * ((restant + 2) // 3):
            raise HTTPException(413, "Le poids total des pièces jointes dépasse la limite de 25 Mo.")
        try:
            contenu = b64decode(piece.content_base64, validate=True)
        except ValueError:
            raise HTTPException(422, "Une pièce jointe est illisible.") from None
        restant -= len(contenu)
        if restant < 0:
            raise HTTPException(413, "Le poids total des pièces jointes dépasse la limite de 25 Mo.")
        if not piece.filename.strip() or any(ord(c) < 32 or ord(c) == 127 for c in piece.filename):
            raise HTTPException(422, "Une pièce jointe porte un nom de fichier invalide.")
        type_mime = piece.content_type.lower()
        if not _TYPE_PIECE_JOINTE.fullmatch(type_mime):
            type_mime = "application/octet-stream"
        fichiers.append((piece.filename, contenu, type_mime))
    return fichiers


def _refus_taille_compte() -> HTTPException:
    return HTTPException(413, "Ce message dépasse la limite de taille de cette boîte. Retire une pièce jointe puis réessaie.")


def _est_refus_taille_gmail(exc: HTTPException) -> bool:
    detail = str(exc.detail).lower()
    return exc.status_code == 413 or (
        exc.status_code == 400
        and any(indice in detail for indice in ("message size", "message too large", "attachment size", "maximum size"))
    )


def _provider_imap(account: EmailAccount) -> EmailProvider:
    """Le provider IMAP d'un compte, monté comme partout ailleurs dans ce
    fichier. B-172 : cinq routes appelaient Gmail sans regarder
    `account.provider` ; elles passent par ici."""
    return get_email_provider(
        provider_type="imap",
        email_address=account.email,
        identifiant=account.imap_username,
        password=decrypt_value(account.imap_password),
        imap_host=account.imap_host,
        imap_port=account.imap_port,
        smtp_host=account.smtp_host,
        smtp_port=account.smtp_port,
        smtp_use_tls=account.smtp_use_tls,
    )


async def provider_courrier_microsoft(account: EmailAccount, session: AsyncSession) -> MicrosoftEmailProvider:
    jeton = await ensure_microsoft_access_token(account, session, portees=PORTEES_COURRIER)
    return cast(MicrosoftEmailProvider, get_email_provider("microsoft", access_token=jeton, account_id=account.id))


def _dossier_microsoft_reponse(dossier: EmailFolderDTO) -> dict[str, Any]:
    return {
        "id": dossier.id, "name": dossier.name, "type": dossier.type,
        "systemLabels": list(dossier.system_labels),
        "messagesTotal": dossier.message_count, "messagesUnread": dossier.unread_count,
    }


def _resume_message_dto(message: EmailMessageDTO) -> dict[str, Any]:
    return {
        "id": message.id,
        "threadId": message.thread_id or message.id,
        "snippet": message.snippet or "",
        "subject": message.subject or "(Pas de sujet)",
        "from": f"{message.from_name or ''} <{message.from_email}>".strip(),
        "date": message.date.isoformat() if message.date else "",
        "labelIds": message.labels or [],
        "is_read": message.is_read,
        "is_starred": message.is_starred,
    }


def _message_cache_depuis_dto(dto: Any, account_id: str) -> EmailMessage:
    """Un message de fournisseur mis en cache local, dans la forme que `EmailMessage`
    attend - l'equivalent de `format_message_for_storage` cote Gmail.

    B-259 : la colonne `date` est un DateTime SQLite, donc naif (cf `_utcnow`) ;
    un DTO horodate avec fuseau y entrerait sous une autre forme que ses
    voisins et fausserait les comparaisons de fil.
    """
    horodatage = dto.date or _utcnow()
    if horodatage.tzinfo is not None:
        horodatage = horodatage.astimezone(timezone.utc).replace(tzinfo=None)
    return EmailMessage(
        id=cle_cache_par_compte(account_id, dto.id),
        thread_id=dto.thread_id or dto.id,
        account_id=account_id,
        subject=dto.subject,
        snippet=dto.snippet,
        from_email=dto.from_email,
        from_name=dto.from_name,
        reply_to_emails=json.dumps(getattr(dto, "reply_to_emails", []) or []),
        to_emails=json.dumps(dto.to_emails or []),
        cc_emails=json.dumps(dto.cc_emails or []),
        bcc_emails=json.dumps(dto.bcc_emails or []),
        date=horodatage,
        internal_date=horodatage,
        labels=json.dumps(dto.labels or []),
        is_read=dto.is_read,
        is_starred=dto.is_starred,
        is_important=dto.is_important,
        is_draft=dto.is_draft,
        has_attachments=dto.has_attachments,
        attachment_count=dto.attachment_count,
        body_plain=dto.body_plain,
        body_html=dto.body_html,
    )


async def _compte_email(account_id: str, session: AsyncSession) -> EmailAccount:
    """Le compte, ou 404 - comme le fait déjà `get_gmail_service_for_account`."""
    account = await session.get(EmailAccount, account_id)
    if not account:
        raise HTTPException(status_code=404, detail="Email account not found")
    return account


def _utcnow() -> datetime:
    """UTC now as naive datetime (compatible SQLite)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


# BUG-162 : un jeton Google vit 3600 s. Deux minutes d'avance couvrent le trajet
# réseau et une dérive d'horloge raisonnable, sans provoquer de rafraîchissement
# à chaque appel.
_MARGE_RAFRAICHISSEMENT = timedelta(seconds=120)


router = APIRouter()
router.include_router(microsoft_router)
router.include_router(suivi_reponses_router)


# ============================================================
# Helper Functions
# ============================================================


def _email_message_response(message: EmailMessage, *, date_imap: bool = False) -> dict[str, Any]:
    """Normalise un message SQL dans le contrat consommé par les deux interfaces."""

    def _json_list(value: str | None) -> list[str]:
        if not value:
            return []
        try:
            parsed = json.loads(value)
            return parsed if isinstance(parsed, list) else []
        except (TypeError, json.JSONDecodeError):
            return []

    date = message.date
    if date_imap and date and date.tzinfo is None and date != DATE_IMAP_INCONNUE:
        date = date.replace(tzinfo=timezone.utc)

    return {
        "id": identifiant_fournisseur(message),
        "account_id": message.account_id,
        "thread_id": message.thread_id,
        "subject": message.subject,
        "from_email": message.from_email,
        "from_name": message.from_name,
        "reply_to_emails": _json_list(message.reply_to_emails) if message.reply_to_emails is not None else None,
        "to_emails": _json_list(message.to_emails),
        "cc_emails": _json_list(message.cc_emails),
        "bcc_emails": _json_list(message.bcc_emails),
        "date": date.isoformat() if date else "",
        "labels": _json_list(message.labels),
        "is_read": message.is_read,
        "is_starred": message.is_starred,
        "is_draft": message.is_draft,
        "has_attachments": message.has_attachments,
        "snippet": message.snippet,
        "ai_generation_id": message.ai_generation_id,
        "body_plain": message.body_plain,
        "body_html": message.body_html,
        "priority": message.priority,
        "priority_score": message.priority_score,
        "priority_reason": message.priority_reason,
        "category": message.category,
    }


def get_gmail_oauth_config(
    client_id: str,
    client_secret: str,
) -> OAuthConfig:
    """Get Google OAuth configuration (Gmail + Calendar scopes)."""
    return OAuthConfig(
        client_id=client_id,
        client_secret=client_secret,
        auth_url=GOOGLE_AUTH_URL,
        token_url=GOOGLE_TOKEN_URL,
        scopes=GOOGLE_ALL_SCOPES,
        redirect_uri=f"http://localhost:{RUNTIME_PORT}/api/email/auth/callback-redirect",
    )


async def get_crm_contact_by_email(
    session: AsyncSession, email: str | None
) -> Contact | None:
    """Retrouve le contact CRM correspondant à un email d'expéditeur (insensible à la casse).

    La table Contact est la source de vérité (score, téléphone, notes) - le
    payload Qdrant des contacts ne contient que name/company/email.
    """
    from sqlalchemy import func

    if not email:
        return None
    result = await session.execute(
        select(Contact).where(func.lower(Contact.email) == email.strip().lower())
    )
    fiches = list(result.scalars().all())
    # Finding 6 (30/08) : deux fiches, la même adresse, `limit(1)` en prenait
    # une au hasard, hors cloison. Les notes de l'un partaient dans le brouillon
    # de l'autre. Ambigu : on n'en prend aucune.
    if len(fiches) != 1:
        return None
    return fiches[0]


async def ensure_valid_access_token(
    account: EmailAccount,
    session: AsyncSession,
) -> str:
    """
    Ensure the access token is valid, refreshing if expired.

    Used by both email and calendar routers.

    Returns:
        Valid (decrypted) access token.
    """
    if account.provider == MICROSOFT_PROVIDER:
        raise HTTPException(409, "Utilise la connexion Microsoft pour ce compte.")

    access_token = (
        decrypt_value(account.access_token)
        if account.access_token and is_value_encrypted(account.access_token)
        else account.access_token
    )

    # BUG-162 : marge d'anticipation. La condition était `>= expiry`, soit une
    # marge nulle : un jeton encore « valide » d'une poignée de secondes partait
    # tel quel et pouvait être refusé par Google le temps du trajet réseau, ou
    # à la moindre dérive d'horloge de la machine. Le 401 qui s'ensuivait était
    # traduit à l'écran en « reconnecte ton compte », alors que le compte était
    # sain — d'où une erreur qui disparaissait d'elle-même au lancement suivant.
    if account.token_expiry and _utcnow() >= account.token_expiry - _MARGE_RAFRAICHISSEMENT:
        logger.info(f"Access token expired for {account.email}, refreshing...")
        refresh_token = (
            decrypt_value(account.refresh_token)
            if account.refresh_token and is_value_encrypted(account.refresh_token)
            else account.refresh_token
        )

        try:
            client_id = None
            client_secret = None

            # 1. Try stored credentials on the account
            if account.client_id and account.client_secret:
                client_id = (
                    decrypt_value(account.client_id)
                    if is_value_encrypted(account.client_id)
                    else account.client_id
                )
                client_secret = (
                    decrypt_value(account.client_secret)
                    if is_value_encrypted(account.client_secret)
                    else account.client_secret
                )
                logger.debug("Using stored OAuth credentials from account")

            # 2. Fallback: Try MCP Google Workspace server
            if not client_id or not client_secret:
                from app.services.mcp_service import get_mcp_service

                mcp_service = get_mcp_service()

                for _server_id, server in mcp_service.servers.items():
                    if 'google' in server.name.lower() and 'workspace' in server.name.lower():
                        env = server.env or {}
                        cid = env.get('GOOGLE_OAUTH_CLIENT_ID', '')
                        csecret = env.get('GOOGLE_OAUTH_CLIENT_SECRET', '')

                        if is_value_encrypted(cid):
                            cid = decrypt_value(cid)
                        if is_value_encrypted(csecret):
                            csecret = decrypt_value(csecret)

                        if cid and csecret:
                            client_id = cid
                            client_secret = csecret
                            break

            if not client_id or not client_secret:
                raise HTTPException(
                    status_code=401,
                    detail="OAuth credentials not found. Please reconnect your account."
                )

            # Refresh token using OAuth service
            oauth_service = get_oauth_service()
            config = get_gmail_oauth_config(client_id, client_secret)

            new_tokens = await oauth_service.refresh_access_token(
                refresh_token,
                config,
            )

            # Update account with new tokens
            account.access_token = encrypt_value(new_tokens['access_token'])
            account.token_expiry = _utcnow() + timedelta(seconds=new_tokens['expires_in'])
            account.updated_at = _utcnow()
            # Rotation du refresh_token (Google peut en émettre un nouveau)
            if new_tokens.get('refresh_token'):
                account.refresh_token = encrypt_value(new_tokens['refresh_token'])
                logger.info(f"Refresh token renouvelé pour {account.email}")
            session.add(account)
            await session.commit()

            logger.info(f"Access token refreshed for {account.email}")
            access_token = new_tokens['access_token']

        except HTTPException:
            raise
        except Exception as e:
            logger.error(f"Failed to refresh token: {e}")
            raise HTTPException(
                status_code=401,
                detail="Access token expired. Please reconnect your account."
            )

    return access_token


async def get_gmail_service_for_account(
    account_id: str,
    session: AsyncSession,
) -> GmailService:
    """
    Get authenticated Gmail service for account.

    Handles token refresh if needed.
    """
    account = await session.get(EmailAccount, account_id)
    if not account:
        raise HTTPException(status_code=404, detail="Email account not found")

    access_token = await ensure_valid_access_token(account, session)

    return GmailService(access_token)


# ============================================================
# OAuth Endpoints
# ============================================================


@router.post("/auth/initiate")
async def initiate_oauth(
    request: OAuthInitiateRequest,
) -> OAuthInitiateResponse:
    """
    Initiate Gmail OAuth flow.

    User should open the returned auth_url in browser.

    US-EMAIL-01: OAuth Gmail
    SEC-008: Credentials transmis dans le body POST (pas en query params).
    B-034: le secret peut rester côté serveur. Quand le corps ne le porte pas,
    on le retrouve dans le serveur MCP google qui porte le même client_id,
    au lieu d'exiger que la route de statut l'ait rendu en clair à l'écran.
    """
    from app.services.email_setup_assistant import identifiants_google_mcp

    client_secret = request.client_secret
    if not client_secret.strip():
        identifiants = identifiants_google_mcp()
        if identifiants is None or identifiants[0] != request.client_id:
            raise HTTPException(
                status_code=400,
                detail=(
                    "Aucun code secret client enregistré pour cet ID client. "
                    "Saisis-le, ou importe ton fichier credentials.json."
                ),
            )
        client_secret = identifiants[1]

    oauth_service = get_oauth_service()
    config = get_gmail_oauth_config(request.client_id, client_secret)

    flow_data = oauth_service.initiate_flow('gmail', config)

    return OAuthInitiateResponse(**flow_data)


@router.post("/auth/callback")
async def handle_oauth_callback(
    request: OAuthCallbackRequest,
    session: AsyncSession = Depends(get_session),
) -> EmailAccountResponse:
    """
    Handle OAuth callback.

    Exchanges authorization code for tokens and creates/updates email account.

    US-EMAIL-01: OAuth Gmail
    """
    oauth_service = get_oauth_service()

    # Exchange code for tokens
    tokens = await oauth_service.handle_callback(
        request.state,
        request.code,
        request.error,
    )

    if not tokens.get('refresh_token'):
        raise HTTPException(
            status_code=400,
            detail="No refresh token received. Please revoke access and try again."
        )

    # Get user email via Gmail API
    gmail = GmailService(tokens['access_token'])
    profile = await gmail.get_profile()
    email_address = profile['emailAddress']

    # Check if account already exists
    statement = select(EmailAccount).where(EmailAccount.email == email_address)
    result = await session.execute(statement)
    existing = result.scalar_one_or_none()
    if existing and existing.provider == MICROSOFT_PROVIDER:
        raise HTTPException(409, "Cette adresse est déjà connectée avec Microsoft.")

    if existing:
        # Update existing account
        existing.access_token = encrypt_value(tokens['access_token'])
        existing.refresh_token = encrypt_value(tokens['refresh_token'])
        existing.token_expiry = _utcnow() + timedelta(seconds=tokens['expires_in'])
        existing.scopes = json.dumps(tokens['scopes'])
        # Store OAuth credentials for token refresh
        if tokens.get('client_id'):
            existing.client_id = encrypt_value(tokens['client_id'])
        if tokens.get('client_secret'):
            existing.client_secret = encrypt_value(tokens['client_secret'])
        existing.updated_at = _utcnow()
        session.add(existing)
        await session.commit()
        await session.refresh(existing)
        account = existing
    else:
        # Create new account
        account = EmailAccount(
            email=email_address,
            access_token=encrypt_value(tokens['access_token']),
            refresh_token=encrypt_value(tokens['refresh_token']),
            token_expiry=_utcnow() + timedelta(seconds=tokens['expires_in']),
            scopes=json.dumps(tokens['scopes']),
            client_id=encrypt_value(tokens['client_id']) if tokens.get('client_id') else None,
            client_secret=encrypt_value(tokens['client_secret']) if tokens.get('client_secret') else None,
        )
        session.add(account)
        await session.commit()
        await session.refresh(account)

    logger.info(f"Email account {'updated' if existing else 'created'}: {email_address}")

    return EmailAccountResponse(
        id=account.id,
        email=account.email,
        provider=account.provider,
        scopes=json.loads(account.scopes),
        created_at=account.created_at,
        last_sync=account.last_sync,
    )


@router.get("/auth/callback-redirect", response_class=HTMLResponse)
async def handle_oauth_redirect(
    request: Request,
    session: AsyncSession = Depends(get_session),
):
    """
    Handle Google's OAuth GET redirect.

    Google redirects here with ?code=xxx&state=xxx after user authorizes.
    Exchanges the code for tokens, creates/updates the account,
    then shows a success HTML page.
    """
    code = request.query_params.get("code")
    state = request.query_params.get("state")
    error = request.query_params.get("error")

    if error:
        # BUG-Gmail-403 : message explicatif selon le type d'erreur OAuth
        if error == "access_denied":
            error_detail = """
            <p>Google a refusé l'accès à THÉRÈSE. Causes probables :</p>
            <ul style="text-align:left;color:#B6C7DA;margin:1rem 0;padding-left:1.5rem;line-height:1.8">
              <li><strong>App en mode Test</strong> : ton adresse email n'est pas dans la liste des utilisateurs de test.<br>
                  → Google Cloud Console → API &amp; Services → Écran de consentement OAuth → Utilisateurs de test → Ajouter ton adresse.</li>
              <li><strong>APIs non activées</strong> : Gmail API et/ou Google Calendar API ne sont pas activées dans ton projet.<br>
                  → Bibliothèque → chercher "Gmail API" → Activer. Même chose pour "Google Calendar API".</li>
              <li><strong>Client OAuth révoqué</strong> : les identifiants ont changé ou l'app a été supprimée.</li>
            </ul>
            <p style="font-size:0.85rem">Erreur Google : <code>{}</code></p>
            """.format(html.escape(error))
        else:
            error_detail = f"<p>{html.escape(error)}</p>"
        return HTMLResponse(content=f"""
        <!DOCTYPE html>
        <html lang="fr"><head><title>THÉRÈSE - Erreur OAuth</title>
        <style>body{{background:#0B1226;color:#E6EDF7;font-family:system-ui;display:flex;align-items:center;justify-content:center;height:100vh;margin:0}}
        .card{{text-align:center;padding:2rem;border:1px solid #22D3EE33;border-radius:1rem;max-width:500px}}
        h1{{color:#E11D8D;font-size:1.5rem}}p{{color:#B6C7DA;margin:1rem 0}}
        strong{{color:#E6EDF7}}code{{color:#22D3EE;font-size:0.8rem}}</style></head>
        <body><div class="card"><h1>Erreur d'autorisation</h1>{error_detail}<p>Tu peux fermer cette fenêtre et réessayer.</p></div></body></html>
        """, status_code=400)

    if not code or not state:
        return HTMLResponse(content="""
        <!DOCTYPE html>
        <html lang="fr"><head><title>THÉRÈSE - Erreur</title>
        <style>body{background:#0B1226;color:#E6EDF7;font-family:system-ui;display:flex;align-items:center;justify-content:center;height:100vh;margin:0}
        .card{text-align:center;padding:2rem;border:1px solid #22D3EE33;border-radius:1rem;max-width:400px}
        h1{color:#E11D8D;font-size:1.5rem}p{color:#B6C7DA}</style></head>
        <body><div class="card"><h1>Paramètres manquants</h1><p>Code ou state manquant dans la réponse Google.</p></div></body></html>
        """, status_code=400)

    try:
        oauth_service = get_oauth_service()
        tokens = await oauth_service.handle_callback(state, code, None)

        if not tokens.get('refresh_token'):
            return HTMLResponse(content="""
            <!DOCTYPE html>
            <html lang="fr"><head><title>THÉRÈSE - Erreur</title>
            <style>body{background:#0B1226;color:#E6EDF7;font-family:system-ui;display:flex;align-items:center;justify-content:center;height:100vh;margin:0}
            .card{text-align:center;padding:2rem;border:1px solid #22D3EE33;border-radius:1rem;max-width:400px}
            h1{color:#E11D8D;font-size:1.5rem}p{color:#B6C7DA}</style></head>
            <body><div class="card"><h1>Pas de refresh token</h1><p>Révoque l'accès THÉRÈSE dans tes paramètres Google et réessaye.</p></div></body></html>
            """, status_code=400)

        # Get user email
        gmail = GmailService(tokens['access_token'])
        profile = await gmail.get_profile()
        email_address = profile['emailAddress']

        # Create or update account
        statement = select(EmailAccount).where(EmailAccount.email == email_address)
        result = await session.execute(statement)
        existing = result.scalar_one_or_none()
        if existing and existing.provider == MICROSOFT_PROVIDER:
            return HTMLResponse(
                "<p>Cette adresse est déjà connectée avec Microsoft dans THÉRÈSE.</p>",
                status_code=409,
            )

        if existing:
            existing.access_token = encrypt_value(tokens['access_token'])
            existing.refresh_token = encrypt_value(tokens['refresh_token'])
            existing.token_expiry = _utcnow() + timedelta(seconds=tokens['expires_in'])
            existing.scopes = json.dumps(tokens['scopes'])
            if tokens.get('client_id'):
                existing.client_id = encrypt_value(tokens['client_id'])
            if tokens.get('client_secret'):
                existing.client_secret = encrypt_value(tokens['client_secret'])
            existing.updated_at = _utcnow()
            session.add(existing)
            await session.commit()
            logger.info(f"Email account updated via redirect: {email_address}")
        else:
            account = EmailAccount(
                email=email_address,
                access_token=encrypt_value(tokens['access_token']),
                refresh_token=encrypt_value(tokens['refresh_token']),
                token_expiry=_utcnow() + timedelta(seconds=tokens['expires_in']),
                scopes=json.dumps(tokens['scopes']),
                client_id=encrypt_value(tokens['client_id']) if tokens.get('client_id') else None,
                client_secret=encrypt_value(tokens['client_secret']) if tokens.get('client_secret') else None,
            )
            session.add(account)
            await session.commit()
            logger.info(f"Email account created via redirect: {email_address}")

        return HTMLResponse(content=f"""
        <!DOCTYPE html>
        <html lang="fr"><head><title>THÉRÈSE - Connexion réussie</title>
        <style>body{{background:#0B1226;color:#E6EDF7;font-family:system-ui;display:flex;align-items:center;justify-content:center;height:100vh;margin:0}}
        .card{{text-align:center;padding:2rem;border:1px solid #22D3EE33;border-radius:1rem;max-width:400px}}
        h1{{color:#22D3EE;font-size:1.5rem}}p{{color:#B6C7DA;margin:1rem 0}}
        .email{{color:#22D3EE;font-weight:600}}</style></head>
        <body><div class="card"><h1>Connexion réussie !</h1><p>Le compte <span class="email">{html.escape(email_address)}</span> est connecté à THERESE.</p><p>Tu peux fermer cette fenêtre.</p></div></body></html>
        """)
    except Exception as e:
        logger.error(f"OAuth redirect callback failed: {e}")
        return HTMLResponse(content=f"""
        <!DOCTYPE html>
        <html lang="fr"><head><title>THÉRÈSE - Erreur</title>
        <style>body{{background:#0B1226;color:#E6EDF7;font-family:system-ui;display:flex;align-items:center;justify-content:center;height:100vh;margin:0}}
        .card{{text-align:center;padding:2rem;border:1px solid #22D3EE33;border-radius:1rem;max-width:400px}}
        h1{{color:#E11D8D;font-size:1.5rem}}p{{color:#B6C7DA}}</style></head>
        <body><div class="card"><h1>Erreur</h1><p>{html.escape(str(e))}</p><p>Tu peux fermer cette fenêtre et réessayer.</p></div></body></html>
        """, status_code=500)


@router.post("/auth/reauthorize/{account_id}")
async def reauthorize_account(
    account_id: str,
    session: AsyncSession = Depends(get_session),
) -> OAuthInitiateResponse:
    """
    Re-authorize an existing account with expired/revoked token.

    Uses stored client_id/client_secret to initiate a new OAuth flow.
    Falls back to MCP Google Workspace credentials if needed.
    """
    account = await session.get(EmailAccount, account_id)
    if not account or account.provider == MICROSOFT_PROVIDER:
        raise HTTPException(status_code=404, detail="Account not found")

    client_id = None
    client_secret = None

    # 1. Try stored credentials on the account
    if account.client_id and account.client_secret:
        client_id = decrypt_value(account.client_id)
        client_secret = decrypt_value(account.client_secret)

    # 2. Fallback: MCP Google Workspace
    if not client_id or not client_secret:
        try:
            from app.services.mcp_service import get_mcp_service
            mcp_service = get_mcp_service()
            for _server_id, server in mcp_service.servers.items():
                if 'google' in server.name.lower() and 'workspace' in server.name.lower():
                    env = server.env or {}
                    cid = env.get('GOOGLE_OAUTH_CLIENT_ID', '')
                    csecret = env.get('GOOGLE_OAUTH_CLIENT_SECRET', '')
                    if is_value_encrypted(cid):
                        cid = decrypt_value(cid)
                    if is_value_encrypted(csecret):
                        csecret = decrypt_value(csecret)
                    if cid and csecret:
                        client_id = cid
                        client_secret = csecret
                        break
        except Exception as e:
            logger.warning(f"Failed to get MCP credentials: {e}")

    if not client_id or not client_secret:
        raise HTTPException(
            status_code=400,
            detail="Aucun identifiant OAuth trouvé. Reconfigure le compte via le wizard."
        )

    oauth_service = get_oauth_service()
    config = get_gmail_oauth_config(client_id, client_secret)
    flow_data = oauth_service.initiate_flow('gmail', config)

    logger.info(f"Re-authorization initiated for {account.email}")

    return OAuthInitiateResponse(**flow_data)


@router.get("/auth/status")
async def get_auth_status(
    session: AsyncSession = Depends(get_session),
) -> dict:
    """
    Get OAuth connection status.

    US-EMAIL-01: OAuth Gmail
    """
    statement = select(EmailAccount)
    result = await session.execute(statement)
    accounts = result.scalars().all()

    return {
        'connected': len(accounts) > 0,
        'accounts': [
            {
                'id': acc.id,
                'email': acc.email,
                'provider': acc.provider,
                'last_sync': acc.last_sync.isoformat() if acc.last_sync else None,
                'updated_at': acc.updated_at.isoformat() if getattr(acc, 'updated_at', None) else None,
            }
            for acc in accounts
        ],
    }


@router.post("/auth/update-credentials/{account_id}")
async def update_oauth_credentials(
    account_id: str,
    request: OAuthInitiateRequest,
    session: AsyncSession = Depends(get_session),
):
    """
    Enregistre les identifiants OAuth, puis renouvelle le jeton si nécessaire.
    """
    account = await session.get(EmailAccount, account_id)
    if not account or account.provider == MICROSOFT_PROVIDER:
        raise HTTPException(status_code=404, detail="Compte introuvable")

    # Store credentials
    account.client_id = encrypt_value(request.client_id)
    account.client_secret = encrypt_value(request.client_secret)
    account.updated_at = _utcnow()
    session.add(account)
    await session.commit()

    # Le jeton n'est renouvelé que s'il expire bientôt.
    try:
        await ensure_valid_access_token(account, session)
        return {
            "status": "ok",
            "message": "Identifiants mis à jour.",
            "email": account.email,
        }
    except HTTPException:
        return {
            "status": "credentials_saved",
            "message": (
                "Identifiants enregistrés, mais le renouvellement du jeton a échoué. "
                "Tu dois peut-être reconnecter ton compte."
            ),
            "email": account.email,
        }


@router.delete("/auth/disconnect/{account_id}")
async def disconnect_account(
    account_id: str,
    session: AsyncSession = Depends(get_session),
):
    """
    Disconnect email account.

    Deletes account and all synced messages.

    US-EMAIL-01: OAuth Gmail
    """
    account = await session.get(EmailAccount, account_id)
    if not account:
        raise HTTPException(status_code=404, detail="Account not found")

    # SEC-008: Revoquer le token OAuth Google avant suppression
    if account.provider == "gmail" and account.access_token:
        try:
            access_token = decrypt_value(account.access_token)
            client = await get_http_client()
            revoke_response = await client.post(
                "https://oauth2.googleapis.com/revoke",
                params={"token": access_token},
                headers={"Content-Type": "application/x-www-form-urlencoded"},
                timeout=10.0,
            )
            if revoke_response.status_code == 200:
                logger.info(f"OAuth token revoked for {account.email}")
            else:
                logger.warning(
                    f"OAuth revocation returned {revoke_response.status_code} for {account.email}. "
                    f"Continuing with account deletion."
                )
        except Exception as e:
            # Ne pas bloquer la deconnexion si la revocation echoue
            logger.warning(f"Failed to revoke OAuth token for {account.email}: {e}. Continuing with deletion.")

    # Delete messages
    statement = select(EmailMessage).where(EmailMessage.account_id == account_id)
    result = await session.execute(statement)
    messages = result.scalars().all()
    if messages:
        # 0.93 : sans sa boîte, un mail suivi ne peut plus être vérifié.
        await effacer_les_suivis_du_compte(session, account_id)
    for msg in messages:
        await session.delete(msg)

    if account.provider == MICROSOFT_PROVIDER:
        agendas = select(Calendar.id).where(Calendar.account_id == account_id, Calendar.provider == MICROSOFT_PROVIDER)
        await session.execute(delete(CalendarEvent).where(col(CalendarEvent.calendar_id).in_(agendas)))
        await session.execute(delete(Calendar).where(Calendar.account_id == account_id, Calendar.provider == MICROSOFT_PROVIDER))

    # Delete account
    await session.delete(account)
    await session.commit()

    logger.info(f"Disconnected email account: {account.email}")

    return {"deleted": True, "account_id": account_id}


# ============================================================
# IMAP/SMTP Endpoints (Local First)
# ============================================================


@router.post("/auth/imap-setup")
async def setup_imap_account(
    request: ImapSetupRequest,
    session: AsyncSession = Depends(get_session),
) -> EmailAccountResponse:
    """
    Configure un compte IMAP/SMTP.

    Local First - pas besoin d'OAuth, juste les credentials IMAP.
    """
    # Check if account already exists
    # B-194 (P-008, décision de Ludo) : la connexion est testée AVANT d'annoncer
    # « configuré ». Un hôte, un port ou un mot de passe faux sortait en 200 et
    # l'utilisateur découvrait la panne à la première lecture.
    sonde = ImapSmtpProvider(
        email_address=request.email,
        password=request.password,
        imap_host=request.imap_host,
        imap_port=request.imap_port,
        smtp_host=request.smtp_host,
        smtp_port=request.smtp_port,
        smtp_use_tls=request.smtp_use_tls,
    )
    verdict = await sonde.test_connection_details()
    # Revue COCO 0.68.0 (P1) : le détail répond `success` (+ `imap_ok`,
    # `smtp_ok`, `message`), pas `ok` ; lire la mauvaise clé refusait tout compte
    # valide en 400 avec le message « Connexion IMAP et SMTP reussie ».
    if not verdict.get("success"):
        raise HTTPException(
            status_code=400,
            detail=(
                "Connexion impossible avec ces réglages : "
                + str(verdict.get("message") or "vérifie l'hôte, le port et le mot de passe.")
            ),
        )

    statement = select(EmailAccount).where(EmailAccount.email == request.email)
    result = await session.execute(statement)
    existing = result.scalar_one_or_none()
    if existing and existing.provider == MICROSOFT_PROVIDER:
        raise HTTPException(409, "Cette adresse est déjà connectée avec Microsoft.")

    try:
        await get_encryption_service().preparer()
    except (DelaiTrousseauDepasseError, CleMaitresseIntrouvableError) as exc:
        raise HTTPException(503, str(exc)) from exc
    mot_de_passe_chiffre = encrypt_value(request.password)

    if existing:
        # Update existing
        existing.provider = "imap"
        existing.imap_host = request.imap_host
        existing.imap_port = request.imap_port
        existing.imap_username = sonde.identifiant
        existing.imap_password = mot_de_passe_chiffre
        existing.smtp_host = request.smtp_host
        existing.smtp_port = request.smtp_port
        existing.smtp_use_tls = request.smtp_use_tls
        existing.updated_at = _utcnow()
        session.add(existing)
        await session.commit()
        await session.refresh(existing)
        account = existing
    else:
        account = EmailAccount(
            email=request.email,
            provider="imap",
            imap_host=request.imap_host,
            imap_port=request.imap_port,
            imap_username=sonde.identifiant,
            imap_password=mot_de_passe_chiffre,
            smtp_host=request.smtp_host,
            smtp_port=request.smtp_port,
            smtp_use_tls=request.smtp_use_tls,
        )
        session.add(account)
        await session.commit()
        await session.refresh(account)

    logger.info(f"IMAP account {'updated' if existing else 'created'}: {request.email}")

    return EmailAccountResponse(
        id=account.id,
        email=account.email,
        provider=account.provider,
        scopes=[],
        created_at=account.created_at,
        last_sync=account.last_sync,
    )


@router.post("/auth/test-connection")
async def test_email_connection(
    request: ImapTestRequest,
) -> dict:
    """
    Teste la connexion IMAP/SMTP.

    Retourne le status de connexion sans sauvegarder.
    """
    try:
        provider = get_email_provider(
            provider_type="imap",
            email_address=request.email,
            password=request.password,
            imap_host=request.imap_host,
            imap_port=request.imap_port,
            smtp_host=request.smtp_host,
            smtp_port=request.smtp_port,
            smtp_use_tls=request.smtp_use_tls,
        )
        result = await provider.test_connection_details()
        return result
    except Exception as e:
        logger.error(f"Connection test failed: {e}")
        return {
            "success": False,
            "message": f"Échec de connexion: {str(e)}",
        }


@router.get("/providers")
async def list_email_providers() -> list[dict]:
    """
    Liste les providers email preconfigures (IMAP/SMTP).

    Retourne les configurations pour les providers courants
    (Gmail IMAP, Outlook, Yahoo, Fastmail, etc.)
    """
    return list_common_providers()


# ============================================================
# Messages Endpoints
# ============================================================


@router.get("/messages")
async def list_messages(
    account_id: str = Query(...),
    max_results: int = Query(50, ge=1, le=500),
    page_token: str | None = Query(None),
    query: str | None = Query(None),
    label_ids: str | None = Query(None),  # Comma-separated
    session: AsyncSession = Depends(get_session),
) -> dict:
    """
    List messages from email account (Gmail or IMAP).

    US-EMAIL-02: Lire emails
    """
    account = await session.get(EmailAccount, account_id)
    if not account:
        raise HTTPException(status_code=404, detail="Email account not found")

    if account.provider == MICROSOFT_PROVIDER:
        provider = await provider_courrier_microsoft(account, session)
        dossier = label_ids.split(",", 1)[0].strip() if label_ids else None
        messages, suite = await provider.list_messages(dossier, max_results, page_token, query)
        return {
            "messages": [_resume_message_dto(dto) for dto in messages],
            "nextPageToken": suite,
        }

    # Route based on provider
    if account.provider == "imap":
        return await _list_messages_imap(
            account, max_results, query, label_ids, page_token
        )
    else:
        return await _list_messages_gmail(account_id, session, max_results, page_token, query, label_ids)


async def _list_messages_gmail(
    account_id: str,
    session: AsyncSession,
    max_results: int,
    page_token: str | None,
    query: str | None,
    label_ids: str | None,
) -> dict:
    """List messages via Gmail API."""
    gmail = await get_gmail_service_for_account(account_id, session)

    label_ids_list = label_ids.split(',') if label_ids else None

    result = await gmail.list_messages(
        max_results=max_results,
        page_token=page_token,
        query=query,
        label_ids=label_ids_list,
    )

    # Enrich with metadata (concurrency limited to avoid Gmail API rate limits)
    import asyncio

    sem = asyncio.Semaphore(5)

    async def _enrich_one(msg: dict) -> dict:
        async with sem:
            try:
                msg_detail = await gmail.get_message(msg['id'], format='metadata')
                headers = {h['name']: h['value'] for h in msg_detail.get('payload', {}).get('headers', [])}
                label_ids_msg = msg_detail.get('labelIds', [])

                return {
                    'id': msg['id'],
                    'threadId': msg.get('threadId'),
                    'snippet': msg_detail.get('snippet', ''),
                    'subject': headers.get('Subject', '(No subject)'),
                    'from': headers.get('From', ''),
                    'date': headers.get('Date', ''),
                    'labelIds': label_ids_msg,
                    'is_read': 'UNREAD' not in label_ids_msg,
                    'is_starred': 'STARRED' in label_ids_msg,
                }
            except Exception as e:
                logger.error(f"Failed to get message {msg['id']}: {e}")
                return {
                    'id': msg['id'],
                    'threadId': msg.get('threadId'),
                    'error': str(e),
                }

    raw_messages = result.get('messages', [])
    enriched_messages = await asyncio.gather(
        *(_enrich_one(msg) for msg in raw_messages)
    ) if raw_messages else []

    error_count = sum(1 for m in enriched_messages if m.get('error'))
    if error_count:
        logger.warning(f"Email enrichment: {len(enriched_messages) - error_count}/{len(enriched_messages)} OK, {error_count} errors")

    return {
        'messages': list(enriched_messages),
        'nextPageToken': result.get('nextPageToken'),
        'resultSizeEstimate': result.get('resultSizeEstimate'),
    }


async def _list_messages_imap(
    account: EmailAccount,
    max_results: int,
    query: str | None,
    label_ids: str | None = None,
    page_token: str | None = None,
) -> dict:
    """List messages via IMAP provider with proper error handling."""
    # B-174 : côté IMAP, le jeton de pagination est un décalage entier
    # (`imap_smtp_provider.list_messages` fait `int(page_token)`). Sans ce
    # contrôle, « abc » traversait la route, et la ValueError Python ressortait
    # telle quelle en 502 « Erreur IMAP » : le texte d'une exception devant
    # l'utilisateur, et une saisie fautive présentée comme une panne de son
    # serveur de messagerie. Le contrôle est ici et non dans la route commune :
    # les jetons Gmail, eux, sont des chaînes opaques.
    # `isdecimal()` et non `isdigit()` : « ² » est un chiffre pour isdigit et
    # pas pour int(), qui lèverait la même ValueError. La longueur borne les
    # deux autres formes du même défaut : au-delà de 4300 chiffres int() refuse
    # aussi, et un décalage démesuré ferait chercher offset + max_results
    # messages au serveur.
    if page_token and not (page_token.isdecimal() and len(page_token) <= 18):
        raise HTTPException(
            status_code=422,
            detail="Jeton de pagination invalide : un nombre entier est attendu.",
        )

    provider = get_email_provider(
        provider_type="imap",
        email_address=account.email,
        identifiant=getattr(account, "imap_username", None),
        password=decrypt_value(account.imap_password),
        imap_host=account.imap_host,
        imap_port=account.imap_port,
        smtp_host=account.smtp_host,
        smtp_port=account.smtp_port,
        smtp_use_tls=account.smtp_use_tls,
    )

    # BUG-122 : label_ids (SENT, DRAFTS...) était ignoré côté IMAP -> l'onglet
    # Envoyé affichait l'INBOX. On résout le dossier réel correspondant.
    # ROUVERT 11/07 (capture Dr_logic) : STARRED n'est PAS un dossier mais le
    # flag \Flagged -> filtre par critère, plus de repli INBOX non filtrée.
    folder: str | None = None
    flagged_only = False
    if label_ids:
        # Un chemin IMAP personnel conserve sa casse, ses espaces et ses virgules.
        first_label = (label_ids if label_ids.startswith(PREFIXE_DOSSIER_IMAP)
                       else label_ids.split(",")[0].strip().upper())
        if first_label == "STARRED":
            flagged_only = True
        elif first_label and first_label != "INBOX":
            try:
                folder = await provider.resolve_folder_for_label(first_label)
            except Exception as e:
                logger.warning(
                    "Résolution du dossier IMAP pour %s échouée : %s",
                    first_label,
                    e,
                )
            # BUG-122 re-rouvert (harmonisation 17/07) : dossier spécial NON
            # résolu -> ne JAMAIS servir l'INBOX à sa place (c'était le repli
            # silencieux vu par Dr_logic : Envoyés/Brouillons/Corbeille
            # affichaient toute la boîte). Liste vide + avertissement honnête.
            if folder is None:
                label_fr = {
                    "SENT": "Envoyés",
                    "DRAFT": "Brouillons",
                    "DRAFTS": "Brouillons",
                    "TRASH": "Corbeille",
                    "SPAM": "Indésirables",
                }.get(first_label, first_label.removeprefix(PREFIXE_DOSSIER_IMAP))
                return {
                    "messages": [],
                    "nextPageToken": None,
                    "resultSizeEstimate": 0,
                    "warning": (
                        f"Dossier « {label_fr} » introuvable sur ce serveur IMAP. "
                        "Rien n'est affiché plutôt que de montrer la boîte de "
                        "réception à sa place."
                    ),
                }

    try:
        # BUG-095: list_messages returns a tuple (messages, next_token)
        messages, next_token = await provider.list_messages(
            folder=folder,
            max_results=max_results,
            page_token=page_token,
            query=query,
            flagged_only=flagged_only,
        )
    except TimeoutError as e:
        logger.error(f"IMAP timeout for account {account.email}: {e}")
        raise HTTPException(
            status_code=504,
            detail=("La lecture des derniers mails a dépassé le délai autorisé. "
                    "Réessaie avec moins de messages ou dans un dossier plus précis. "
                    "Si le problème persiste, teste la connexion dans les paramètres de messagerie."),
        )
    except Exception as e:
        logger.error(f"IMAP list_messages failed for {account.email}: {e}")
        raise HTTPException(
            status_code=502,
            detail=message_pour_ecran(e, ou="avec le serveur IMAP"),
        )

    return {
        'messages': [_resume_message_dto(message) for message in messages],
        'nextPageToken': next_token,
        'resultSizeEstimate': len(messages),
    }


@router.get("/messages/stats")
async def get_email_stats(
    account_id: str = Query(...),
    session: AsyncSession = Depends(get_session),
) -> dict:
    """
    Recupere les statistiques d'emails par priorite.

    US-EMAIL-12: Dashboard priorites

    NOTE: This route MUST be defined before /messages/{message_id}
    to avoid FastAPI matching 'stats' as a message_id parameter.
    """
    from sqlalchemy import func

    # High priority (unread)
    statement_high = select(func.count(EmailMessage.id)).where(
        EmailMessage.account_id == account_id,
        EmailMessage.priority == 'high',
        EmailMessage.is_read == False,  # noqa: E712 (SQLAlchemy column comparison)
    )
    result_high = await session.execute(statement_high)
    high_count = result_high.scalar_one()

    # Medium priority (unread)
    statement_medium = select(func.count(EmailMessage.id)).where(
        EmailMessage.account_id == account_id,
        EmailMessage.priority == 'medium',
        EmailMessage.is_read == False,  # noqa: E712 (SQLAlchemy column comparison)
    )
    result_medium = await session.execute(statement_medium)
    medium_count = result_medium.scalar_one()

    # Low priority (unread)
    statement_low = select(func.count(EmailMessage.id)).where(
        EmailMessage.account_id == account_id,
        EmailMessage.priority == 'low',
        EmailMessage.is_read == False,  # noqa: E712 (SQLAlchemy column comparison)
    )
    result_low = await session.execute(statement_low)
    low_count = result_low.scalar_one()

    # Total unread
    total_unread = high_count + medium_count + low_count

    # Total messages
    statement_total = select(func.count(EmailMessage.id)).where(
        EmailMessage.account_id == account_id,
    )
    result_total = await session.execute(statement_total)
    total_count = result_total.scalar_one()

    return {
        'high': high_count,
        'medium': medium_count,
        'low': low_count,
        'total_unread': total_unread,
        'total': total_count,
    }


@router.get("/messages/{message_id:path}")
async def get_message(
    message_id: str,
    account_id: str = Query(...),
    session: AsyncSession = Depends(get_session),
) -> dict:
    """
    Get message details.

    US-EMAIL-02: Lire emails
    """
    # BUG-081 : seul le cache avec le corps complet sert directement à la lecture.
    cached = await lire_message_cache(session, account_id, message_id)
    complet = (
        cached
        if cached and (cached.body_plain or cached.body_html) and cached.reply_to_emails is not None
        else None
    )
    account = await session.get(EmailAccount, account_id)
    imap = account is not None and account.provider == "imap"
    # Un ancien cache IMAP daté de 1900 est relu pour récupérer INTERNALDATE.
    if complet is not None and (not imap or complet.date != DATE_IMAP_INCONNUE):
        return _email_message_response(complet, date_imap=imap)

    # BUG-123 : router sur le bon provider. Forcer Gmail pour un compte IMAP
    # envoyait un token OAuth vide (`Authorization: Bearer `), l'API Gmail
    # répondait « Illegal header value b'Bearer ' » (500) et l'UI retombait sur
    # l'aperçu tronqué. On branche comme le font déjà /messages et /messages
    # (envoi).
    if not account:
        raise HTTPException(status_code=404, detail="Email account not found")

    if account.provider == MICROSOFT_PROVIDER:
        provider = await provider_courrier_microsoft(account, session)
        dto = await provider.get_message(message_id)
        nouveau = _message_cache_depuis_dto(dto, account_id)
        message = cached or await inserer_message_par_compte(session, nouveau)
        for champ in (
            "thread_id", "subject", "snippet", "from_email", "from_name", "reply_to_emails", "to_emails",
            "cc_emails", "bcc_emails", "date", "internal_date", "body_plain", "body_html", "is_read",
            "is_starred", "is_important", "is_draft", "labels", "has_attachments", "attachment_count",
        ):
            setattr(message, champ, getattr(nouveau, champ))
        await session.commit()
        return _email_message_response(message)

    if account.provider == "imap":
        try:
            dto = await _provider_imap(account).get_message(message_id)
        except Exception as e:
            logger.error(f"IMAP get_message failed for {account.email}: {e}")
            if complet is not None:
                return _email_message_response(complet, date_imap=True)
            raise HTTPException(
                status_code=502,
                detail=message_pour_ecran(e, ou="avec le serveur IMAP"),
            )
        # B-836 : le message lu est mis en cache comme côté Gmail ; sans cela,
        # generate-response, PATCH /priority et link-contact (qui lisent la base)
        # répondaient 404 sur tout compte IMAP.
        nouveau = _message_cache_depuis_dto(dto, account_id)
        cache_imap = cached if dto.id == message_id else await lire_message_cache(session, account_id, dto.id)
        if cache_imap is None:
            cache_imap = await inserer_message_par_compte(session, nouveau)
        for champ in ('subject', 'snippet', 'from_email', 'from_name', 'reply_to_emails', 'to_emails', 'cc_emails',
                      'bcc_emails', 'date', 'internal_date', 'body_plain', 'body_html',
                      'is_read', 'is_starred', 'labels', 'has_attachments', 'attachment_count'):
            setattr(cache_imap, champ, getattr(nouveau, champ))
        await session.commit()
        # body_html est déjà assaini au niveau du provider IMAP (_imap_to_dto).
        return {
            'id': dto.id,
            'account_id': account_id,
            'thread_id': dto.thread_id or dto.id,
            'subject': dto.subject,
            'from_email': dto.from_email,
            'from_name': dto.from_name,
            'reply_to_emails': getattr(dto, 'reply_to_emails', []) or [],
            'to_emails': dto.to_emails,
            'cc_emails': dto.cc_emails,
            'date': dto.date.isoformat() if dto.date else '',
            'labels': dto.labels,
            'is_read': dto.is_read,
            'is_starred': dto.is_starred,
            'has_attachments': dto.has_attachments,
            'body_plain': dto.body_plain,
            'body_html': dto.body_html,
        }

    # Fetch from Gmail
    gmail = await get_gmail_service_for_account(account_id, session)
    message = await gmail.get_message(message_id)

    # Store in cache
    formatted = format_message_for_storage(message)
    formatted['account_id'] = account_id

    if cached is not None:
        # B-429 (05/09/2026) : la ligne en cache sans corps (BUG-081) est
        # COMPLÉTÉE ; en insérer une seconde de même clé rendait un 500
        # IntegrityError UNIQUE email_messages.id.
        for champ, valeur in formatted.items():
            setattr(cached, champ, valeur)
        db_message = cached
    else:
        db_message = EmailMessage(**formatted)
    session.add(db_message)
    await session.commit()
    await session.refresh(db_message)

    return _email_message_response(db_message)


async def _provider_pieces_recues(account_id: str, session: AsyncSession) -> EmailProvider:
    compte = await _compte_email(account_id, session)
    if compte.provider == "imap":
        return _provider_imap(compte)
    if compte.provider == MICROSOFT_PROVIDER:
        return await provider_courrier_microsoft(compte, session)
    return get_email_provider("gmail", access_token=await ensure_valid_access_token(compte, session))


class DemandeCourrierEnAttente(BaseModel):
    id: str = Field(pattern=r'^[a-f0-9]{64}$')


@router.get('/en-attente/reglages')
async def reglages_courrier_en_attente(
    session: AsyncSession = Depends(get_session),
) -> courrier_en_attente.ReglagesCourrierEnAttente:
    return await courrier_en_attente.lire_reglages(session)


@router.put('/en-attente/reglages')
async def regler_courrier_en_attente(
    reglages: courrier_en_attente.ReglagesCourrierEnAttente, session: AsyncSession = Depends(get_session),
) -> courrier_en_attente.ReglagesCourrierEnAttente:
    generation = generation_des_donnees()
    await session.execute(text('BEGIN IMMEDIATE'))
    courrier_en_attente.autoriser_les_ecritures(generation)
    await courrier_en_attente.enregistrer_reglages(session, reglages)
    await session.commit()
    return reglages


@router.get('/en-attente')
async def lister_courrier_en_attente(reponse: Response, session: AsyncSession = Depends(get_session)) -> dict[str, Any]:
    reponse.headers['Cache-Control'] = 'no-store'
    releve = await courrier_en_attente.relever(session, _provider_pieces_recues, generation_des_donnees())
    return releve.resume()


@router.post('/en-attente/traiter')
async def traiter_courrier_en_attente(
    demande: DemandeCourrierEnAttente, session: AsyncSession = Depends(get_session),
) -> dict[str, bool]:
    generation = generation_des_donnees()
    await session.execute(text('BEGIN IMMEDIATE'))
    courrier_en_attente.autoriser_les_ecritures(generation)
    if not (await courrier_en_attente.lire_reglages(session)).actif:
        raise HTTPException(409, 'Active le rendez-vous courrier pour traiter ce message.')
    await courrier_en_attente.traiter(session, demande.id)
    await session.commit()
    return {'traite': True}


@router.post('/en-attente/brouillon')
async def brouillon_courrier_en_attente(
    demande: DemandeCourrierEnAttente, reponse: Response, session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    reponse.headers['Cache-Control'] = 'no-store'
    generation = generation_des_donnees()
    releve = await courrier_en_attente.relever(session, _provider_pieces_recues, generation)
    courrier = next((ligne for ligne in (*releve.envoyes, *releve.recus) if ligne.id == demande.id), None)
    if courrier is None:
        raise HTTPException(409, 'Ce message n’est plus dans la liste. Actualise les mails en attente.')
    await session.rollback()
    await session.execute(text('BEGIN IMMEDIATE'))
    courrier_en_attente.autoriser_les_ecritures(generation)
    if not (await courrier_en_attente.lire_reglages(session)).actif:
        raise HTTPException(409, 'Le rendez-vous courrier est désactivé.')
    if await session.get(EmailAccount, courrier.compte_id) is None:
        raise HTTPException(409, 'Le compte de ce message n’est plus connecté.')
    contact = await get_crm_contact_by_email(session, next(iter(courrier.correspondants))) if len(courrier.correspondants) == 1 else None
    brouillon = await courrier_en_attente.preparer_brouillon(session, courrier, contact.id if contact else None)
    await session.commit()
    return courrier_en_attente.resume_brouillon(brouillon)


@router.get('/en-attente/brouillons')
async def brouillons_de_relance(reponse: Response, session: AsyncSession = Depends(get_session)) -> list[dict[str, Any]]:
    reponse.headers['Cache-Control'] = 'no-store'
    messages = (await session.execute(select(EmailMessage).where(
        col(EmailMessage.id).startswith(courrier_en_attente.PREFIXE_BROUILLON), col(EmailMessage.is_draft).is_(True),
    ).order_by(col(EmailMessage.date).desc()))).scalars()
    return [courrier_en_attente.resume_brouillon(message) for message in messages]


@router.get('/en-attente/rappel')
async def rappel_courrier_en_attente(reponse: Response, session: AsyncSession = Depends(get_session)) -> dict[str, str] | None:
    from app.services.notification_service import identifiant_rendez_vous_courrier

    reponse.headers['Cache-Control'] = 'no-store'
    reglages = await courrier_en_attente.lire_reglages(session)
    instant = datetime.now().astimezone()
    if not reglages.actif or instant.strftime('%H:%M') < reglages.heure:
        return None
    if await session.scalar(select(col(EmailAccount.id)).limit(1)) is None:
        return None
    identifiant = identifiant_rendez_vous_courrier(instant)
    notification = await session.get(Notification, identifiant)
    if notification is None or notification.is_read:
        return None
    return {'id': notification.id, 'title': notification.title, 'message': notification.message}


@router.get("/attachments")
async def lister_pieces_recues(
    message_id: str, account_id: str = Query(...), session: AsyncSession = Depends(get_session),
) -> list[dict[str, str | int]]:
    provider = await _provider_pieces_recues(account_id, session)
    try:
        # IMAP fournit déjà les métadonnées. Gmail les extrait si l’option est activée.
        if isinstance(provider, MicrosoftEmailProvider):
            pieces = await provider.list_attachments(message_id)
        elif provider.provider_name == "gmail":
            pieces = (await provider.get_message(message_id, include_attachments=True)).attachments
        else:
            pieces = (await provider.get_message(message_id)).attachments
        return [
            {"id": piece.attachment_id, "filename": nom_piece_a_enregistrer(piece.filename),
             "content_type": piece.content_type, "size": piece.size if piece.size is not None else 0}
            for piece in pieces if piece.attachment_id is not None
        ]
    except HTTPException:
        raise
    except Exception as exc:
        logger.warning("Liste des pièces reçues indisponible (%s)", type(exc).__name__)
        raise HTTPException(502, "Impossible de lister les pièces jointes. Réessaie.") from None


@router.get("/attachments/content", response_class=Response)
async def telecharger_piece_recue(
    message_id: str, attachment_id: str, account_id: str = Query(...),
    session: AsyncSession = Depends(get_session),
) -> Response:
    provider = await _provider_pieces_recues(account_id, session)
    try:
        piece = await provider.get_attachment(message_id, attachment_id)
    except ValueError:
        raise HTTPException(404, "Cette pièce jointe est introuvable.") from None
    except HTTPException:
        raise
    except Exception as exc:
        logger.warning("Téléchargement d’une pièce reçue impossible (%s)", type(exc).__name__)
        raise HTTPException(502, "Impossible de télécharger cette pièce jointe. Réessaie.") from None
    if piece.content is None:
        raise HTTPException(502, "Le serveur de messagerie n’a pas fourni le fichier.")
    nom = quote(nom_piece_a_enregistrer(piece.filename), safe="")
    return Response(
        piece.content,
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{nom}",
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        },
    )


@router.get("/archive", response_class=Response)
async def exporter_message(
    message_id: str, account_id: str = Query(...), session: AsyncSession = Depends(get_session),
) -> Response:
    provider = await _provider_pieces_recues(account_id, session)
    try:
        nom, archive = await preparer_archive(provider, message_id)
    except HTTPException:
        raise
    except Exception as exc:
        logger.warning("Copie locale du courriel indisponible (%s)", type(exc).__name__)
        raise HTTPException(502, "Impossible d’exporter une copie complète du message. Réessaie.") from None
    return Response(
        archive,
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="{nom}"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        },
    )


@router.post("/messages")
async def send_email(
    request: SendEmailRequest,
    account_id: str = Query(...),
    session: AsyncSession = Depends(get_session),
) -> dict:
    """
    Send an email (Gmail or IMAP/SMTP).

    US-EMAIL-03: Envoyer email
    """
    account = await session.get(EmailAccount, account_id)
    if not account:
        raise HTTPException(status_code=404, detail="Email account not found")
    if request.tentative_id is None:
        return await _envoyer_et_ranger_relance(request, account, session)

    # Un navigateur peut renvoyer le POST si la connexion tombe avant le reçu.
    # Réserver la tentative sur disque avant de remettre le message au fournisseur.
    tentative = str(uuid5(NAMESPACE_URL, f"therese:envoi-courrier:{account_id}:{request.tentative_id}"))
    try:
        traitement = await traitements.creer_traitement(
            type="email_send", label="Envoi d’un courrier", id=tentative,
        )
    except (traitements.IdentifiantDejaPris, IntegrityError):
        precedent = await traitements.lire(tentative)
        if precedent is None:
            raise
        if precedent.state == EtatTache.DONE and precedent.entity_id:
            return {"id": precedent.entity_id, "labelIds": ["SENT"]}
        raise HTTPException(
            409, "L’envoi a déjà été tenté. Vérifie le résultat avant de recommencer.",
        ) from None

    try:
        await traitement.demarrer()
        resultat = await _envoyer_et_ranger_relance(request, account, session)
    except (Exception, asyncio.CancelledError):
        await traitement.terminer(EtatTache.FAILED, error="Le résultat de l’envoi n’a pas été confirmé.")
        raise
    await traitement.terminer(EtatTache.DONE, entity_id=resultat.get("id"))
    return resultat


async def _envoyer_et_ranger_relance(
    request: SendEmailRequest, account: EmailAccount, session: AsyncSession,
) -> dict[str, Any]:
    identifiant = request.brouillon_relance_id
    if not identifiant:
        return await _envoyer_courriel(request, account, session)
    async with courrier_en_attente.verrou_brouillon(identifiant):
        brouillon = await session.get(EmailMessage, identifiant)
        if brouillon is None or not brouillon.is_draft or brouillon.account_id != account.id:
            raise HTTPException(404, 'Ce brouillon de relance n’est plus disponible pour ce compte.')
        if brouillon.in_reply_to:
            request.in_reply_to = request.references = brouillon.in_reply_to
            request.thread_id = brouillon.thread_id
        resultat = await _envoyer_courriel(request, account, session)
        await session.delete(brouillon)
        await courrier_en_attente.traiter(session, identifiant.removeprefix(courrier_en_attente.PREFIXE_BROUILLON))
        await clore_le_suivi_relance(session, identifiant)
        await session.commit()
        return resultat


async def _garder_dans_le_fil(request: SendEmailRequest, account: EmailAccount, session: AsyncSession) -> None:
    """0.93 : une réponse porte les en-têtes du message reçu.

    Sans eux, elle ouvrait un nouveau fil chez le destinataire, et « En attente »
    croyait toujours devoir répondre. Un message d'origine illisible n'empêche
    pas l'envoi que la personne vient de confirmer.
    """
    if not request.en_reponse_a or request.in_reply_to or account.provider == MICROSOFT_PROVIDER:
        return
    try:
        # Borné : l'écran attend l'envoi 35 secondes au plus, cette lecture comprise.
        async with asyncio.timeout(8):
            provider = await _provider_pieces_recues(account.id, session)
            origine = await provider.entetes_du_message(request.en_reponse_a)
    except Exception as exc:
        logger.info("Fil d'origine illisible, réponse envoyée hors fil (%s)", type(exc).__name__)
        return
    identifiants = re.findall(r'<[^<>\s]{1,900}>', origine.message_id or '')
    if not identifiants:
        return
    chaine = [*re.findall(r'<[^<>\s]{1,900}>', origine.references or ''), identifiants[0]]
    request.in_reply_to = identifiants[0]
    request.references = ' '.join(dict.fromkeys(chaine[-20:]))
    request.thread_id = origine.thread_id


async def _envoyer_courriel(
    request: SendEmailRequest, account: EmailAccount, session: AsyncSession,
) -> dict[str, Any]:
    account_id = account.id
    await _garder_dans_le_fil(request, account, session)
    pieces = _pieces_jointes(request.attachments)
    from app.services.provenance_store import provenance_mail
    marque_ia = await provenance_mail(session, request.ai_generation_id, request.ai_generation_source_account_id or account_id)

    # Injection de la signature HTML si le compte en a une
    body = request.body
    is_html = request.html
    if account.signature_html:
        if is_html:
            body = body + "<br><br>" + account.signature_html
        else:
            # Convertir le body texte en HTML pour ajouter la signature.
            # Échapper le texte saisi (sinon < > & seraient interprétés comme du
            # HTML) et restituer les sauts de ligne.
            safe_body = html.escape(body).replace("\n", "<br>")
            body = f"<p>{safe_body}</p><br>" + account.signature_html
            is_html = True

    if account.provider == MICROSOFT_PROVIDER:
        provider_ms = await provider_courrier_microsoft(account, session)
        identifiant = await provider_ms.send_message(ProviderSendRequest(
            to=request.to, subject=request.subject, body=body, cc=request.cc or [], bcc=request.bcc or [],
            is_html=is_html, attachments=pieces, ai_provenance=marque_ia,
        ))
        return {"id": identifiant, "labelIds": ["SENT"]}

    if account.provider == "imap":
        provider = get_email_provider(
            provider_type="imap",
            email_address=account.email,
            identifiant=account.imap_username,
            password=decrypt_value(account.imap_password),
            imap_host=account.imap_host,
            imap_port=account.imap_port,
            smtp_host=account.smtp_host,
            smtp_port=account.smtp_port,
            smtp_use_tls=account.smtp_use_tls,
        )
        send_req = ProviderSendRequest(
            to=request.to,
            subject=request.subject,
            body=body,
            cc=request.cc or [],
            bcc=request.bcc or [],
            is_html=is_html,
            attachments=pieces,
            in_reply_to=request.in_reply_to,
            references=request.references,
            ai_provenance=marque_ia,
        )
        # B-819 : comme les branches IMAP, une panne SMTP se dit en 502 nommé,
        # le détail technique reste au journal.
        try:
            message_id = await provider.send_message(send_req)
        except LimiteTailleCourriel:
            raise _refus_taille_compte() from None
        except HTTPException:
            raise
        except Exception as e:
            logger.error(f"SMTP send_message failed for {account.email}: {e}")
            raise HTTPException(
                status_code=502,
                detail=message_pour_ecran(e, ou="avec le serveur SMTP"),
            )
        return {"id": message_id, "labelIds": ["SENT"]}
    else:
        gmail = await get_gmail_service_for_account(account_id, session)
        try:
            return await gmail.send_message(
                to=request.to,
                subject=request.subject,
                body=body,
                cc=request.cc,
                bcc=request.bcc,
                html=is_html,
                attachments=pieces or None,
                **parametres_mime(marque_ia),
                # Transmis seulement quand ils existent : un envoi neuf reste l'appel d'avant.
                **{cle: valeur for cle, valeur in (
                    ("in_reply_to", request.in_reply_to), ("references", request.references),
                    ("thread_id", request.thread_id),
                ) if valeur},
            )
        except HTTPException as exc:
            if pieces and _est_refus_taille_gmail(exc):
                raise _refus_taille_compte() from None
            raise


@router.get("/draft-attachments")
async def lire_pieces_du_brouillon(
    message_id: str, account_id: str = Query(...), session: AsyncSession = Depends(get_session),
) -> list[EmailAttachment]:
    account = await _compte_email(account_id, session)
    brouillon = await lire_message_cache(session, account_id, message_id)
    if brouillon is None or not brouillon.is_draft:
        raise HTTPException(404, "Brouillon supprimé ou déjà envoyé.")

    try:
        if account.provider in ("imap", MICROSOFT_PROVIDER):
            provider = (_provider_imap(account) if account.provider == "imap"
                        else await provider_courrier_microsoft(account, session))
            message = await provider.get_message(message_id, include_attachments=True)
            pieces = [
                EmailAttachment(filename=piece.filename, content_type=piece.content_type,
                                content_base64=b64encode(piece.content).decode("ascii"))
                for piece in message.attachments if piece.content is not None
            ]
        else:
            gmail = await get_gmail_service_for_account(account_id, session)
            distant = await gmail.get_message(message_id, format="raw")
            raw = distant["raw"]
            mime = BytesParser(policy=policy.default).parsebytes(urlsafe_b64decode(raw + "=" * (-len(raw) % 4)))
            pieces = []
            for part in mime.walk():
                if part.get_content_disposition() != "attachment":
                    continue
                contenu = part.get_payload(decode=True)
                if not isinstance(contenu, bytes):
                    raise ValueError("Pièce jointe MIME illisible")
                pieces.append(EmailAttachment(filename=part.get_filename() or "pièce jointe",
                                              content_type=part.get_content_type(),
                                              content_base64=b64encode(contenu).decode("ascii")))
        if len(pieces) < max(brouillon.attachment_count or 0, int(brouillon.has_attachments)):
            raise ValueError("Pièces jointes manquantes dans le brouillon distant")
        return pieces
    except HTTPException:
        raise
    except Exception as exc:
        logger.warning("Lecture des pièces jointes du brouillon impossible (%s)", type(exc).__name__)
        raise HTTPException(502, "Impossible de lire les pièces jointes du brouillon. Réessaie.") from None


@router.post("/messages/draft")
async def create_draft(
    request: SendEmailRequest,
    account_id: str = Query(...),
    draft_id: str | None = Query(
        None,
        description=(
            "Brouillon déjà enregistré à REMPLACER. Sans lui, un brouillon est "
            "créé."
        ),
    ),
    source_message_id: str | None = Query(None, description="Message brouillon local à remplacer."),
    session: AsyncSession = Depends(get_session),
) -> dict:
    """
    Create a draft email, or replace one already saved.

    US-EMAIL-04: Brouillons

    B-060 : la route ne savait que créer. L'écran gardait pourtant
    l'identifiant rendu au premier enregistrement, sans aucune porte pour le
    renvoyer : chaque correction ré-enregistrée laissait un exemplaire de plus
    chez le fournisseur, sous le même bandeau « Brouillon enregistré ».
    """
    from app.services.memory_tools import generation_des_donnees
    generation = generation_des_donnees()
    account = await _compte_email(account_id, session)
    if source_message_id and source_message_id.startswith(courrier_en_attente.PREFIXE_BROUILLON):
        from app.models.database import chiffrement_base_actif

        if draft_id or request.attachments:
            raise HTTPException(422, 'Un brouillon de relance local ne conserve pas les pièces jointes.')
        if not chiffrement_base_actif():
            raise HTTPException(503, 'Le stockage chiffré des brouillons est indisponible.')
        courrier_en_attente.autoriser_les_ecritures(generation)
        brouillon = await session.get(EmailMessage, source_message_id)
        if brouillon is None or not brouillon.is_draft or brouillon.account_id != account_id:
            raise HTTPException(404, 'Ce brouillon de relance n’est plus disponible pour ce compte.')
        brouillon.to_emails = json.dumps(request.to)
        brouillon.cc_emails = json.dumps(request.cc or [])
        brouillon.bcc_emails = json.dumps(request.bcc or [])
        brouillon.subject = request.subject
        brouillon.body_plain = None if request.html else request.body
        brouillon.body_html = request.body if request.html else None
        brouillon.date = datetime.now(UTC)
        await session.commit()
        return {'id': brouillon.id, 'labelIds': ['DRAFT']}
    pieces = _pieces_jointes(request.attachments)
    from app.services.local_drafts import actualiser_cache, identifiant_du_brouillon
    if source_message_id:
        source = await lire_message_cache(session, account_id, source_message_id)
        if source is None or not source.is_draft:
            raise HTTPException(404, 'Brouillon local supprimé ou déjà envoyé.')
        if draft_id:
            raise HTTPException(422, 'Choisis une seule référence de brouillon.')
        if account.provider in ('imap', MICROSOFT_PROVIDER):
            draft_id = source_message_id
        if not request.ai_generation_id:
            request.ai_generation_id = source.ai_generation_id

    from app.services.provenance_store import provenance_mail
    marque_ia = await provenance_mail(session, request.ai_generation_id, request.ai_generation_source_account_id or account_id)

    if account.provider == MICROSOFT_PROVIDER:
        provider_ms = await provider_courrier_microsoft(account, session)
        demande_ms = ProviderSendRequest(
            to=request.to, subject=request.subject, body=request.body, cc=request.cc or [], bcc=request.bcc or [],
            is_html=request.html, attachments=pieces, ai_provenance=marque_ia,
        )
        identifiant_ms = (await provider_ms.update_draft(draft_id, demande_ms) if draft_id
                          else await provider_ms.create_draft(demande_ms))
        await actualiser_cache(session, account, request, identifiant_ms, source_message_id, generation_attendue=generation)
        return {"id": identifiant_ms, "labelIds": ["DRAFT"]}

    if account.provider == "imap":
        provider = _provider_imap(account)

        demande = ProviderSendRequest(
            to=request.to,
            subject=request.subject,
            body=request.body,
            cc=request.cc or [],
            bcc=request.bcc or [],
            is_html=request.html,
            attachments=pieces,
            ai_provenance=marque_ia,
        )
        try:
            if draft_id:
                identifiant = await provider.update_draft(draft_id, demande)
            else:
                identifiant = await provider.create_draft(demande)
        except NotImplementedError as e:
            raise HTTPException(status_code=501, detail=str(e))
        except HTTPException:
            raise
        except Exception as e:
            logger.error(f"IMAP draft failed for {account.email}: {e}")
            raise HTTPException(
                status_code=502,
                detail=message_pour_ecran(e, ou="avec le serveur IMAP"),
            )
        await actualiser_cache(session, account, request, identifiant, source_message_id, generation_attendue=generation)
        return {"id": identifiant, "labelIds": ["DRAFT"]}

    gmail = await get_gmail_service_for_account(account_id, session)
    if source_message_id:
        draft_id = await identifiant_du_brouillon(gmail, source_message_id)
    if draft_id:
        remplace: dict[str, Any] = await gmail.update_draft(
            draft_id,
            to=request.to,
            subject=request.subject,
            body=request.body,
            cc=request.cc,
            bcc=request.bcc,
            html=request.html,
            attachments=pieces or None,
            **parametres_mime(marque_ia),
        )
        message = remplace.get('message') or {}
        await actualiser_cache(session, account, request, message.get('id'), source_message_id, message.get('threadId'), generation_attendue=generation)
        return remplace
    cree = await gmail.create_draft(
        to=request.to,
        subject=request.subject,
        body=request.body,
        cc=request.cc,
        bcc=request.bcc,
        html=request.html,
        attachments=pieces or None,
        **parametres_mime(marque_ia),
    )
    message = cree.get('message') or {}
    await actualiser_cache(session, account, request, message.get('id'), thread_id=message.get('threadId'), generation_attendue=generation)
    return dict(cree)



@router.put("/messages/{message_id}")
async def modify_message(
    message_id: str,
    request: ModifyMessageRequest,
    account_id: str = Query(...),
    session: AsyncSession = Depends(get_session),
) -> dict:
    """
    Modify message labels (mark read/unread, star, etc.).

    US-EMAIL-02: Lire emails
    """
    account = await _compte_email(account_id, session)

    if account.provider == MICROSOFT_PROVIDER:
        provider_ms = await provider_courrier_microsoft(account, session)
        dto_ms = await provider_ms.modify_message(message_id, request.add_label_ids, request.remove_label_ids)
        message = await lire_message_cache(session, account_id, message_id)
        if message:
            message.labels = json.dumps(dto_ms.labels)
            message.is_read = dto_ms.is_read
            message.is_starred = dto_ms.is_starred
            await session.commit()
        return {"id": dto_ms.id, "labelIds": dto_ms.labels}

    if account.provider == "imap":
        # B-172 : un compte IMAP n'a pas de jeton OAuth. Les étiquettes que
        # le serveur sait porter sont les DEUX drapeaux \\Seen et \\Flagged ;
        # les autres n'ont pas d'équivalent et sont ignorées, comme le fait
        # déjà la liste des messages pour les libellés Gmail.
        provider = _provider_imap(account)
        marquer_lu: bool | None = None
        marquer_suivi: bool | None = None
        for etiquette in request.add_label_ids or []:
            if etiquette.upper() == "UNREAD":
                marquer_lu = False
            elif etiquette.upper() == "STARRED":
                marquer_suivi = True
        for etiquette in request.remove_label_ids or []:
            if etiquette.upper() == "UNREAD":
                marquer_lu = True
            elif etiquette.upper() == "STARRED":
                marquer_suivi = False

        try:
            dto = await provider.modify_message(
                message_id,
                add_labels=request.add_label_ids,
                remove_labels=request.remove_label_ids,
                mark_read=marquer_lu,
                mark_starred=marquer_suivi,
            )
        except Exception as e:
            logger.error(f"IMAP modify_message failed for {account.email}: {e}")
            raise HTTPException(
                status_code=502,
                detail=message_pour_ecran(e, ou="avec le serveur IMAP"),
            )

        result = {"id": dto.id, "labelIds": list(dto.labels or [])}
    else:
        gmail = await get_gmail_service_for_account(account_id, session)

        result = await gmail.modify_message(
            message_id=message_id,
            add_label_ids=request.add_label_ids,
            remove_label_ids=request.remove_label_ids,
        )

    # Update cache
    cached = await lire_message_cache(session, account_id, message_id)
    if cached:
        labels = json.loads(cached.labels)
        if request.add_label_ids:
            labels.extend(request.add_label_ids)
        if request.remove_label_ids:
            labels = [lbl for lbl in labels if lbl not in request.remove_label_ids]
        cached.labels = json.dumps(list(set(labels)))
        cached.is_read = 'UNREAD' not in labels
        cached.is_starred = 'STARRED' in labels
        session.add(cached)
        await session.commit()

    return result


@router.delete("/messages/{message_id}")
async def delete_message(
    message_id: str,
    account_id: str = Query(...),
    permanent: bool = Query(False),
    session: AsyncSession = Depends(get_session),
):
    """
    Delete message (trash or permanent).

    US-EMAIL-02: Lire emails
    """
    account = await _compte_email(account_id, session)

    if account.provider == MICROSOFT_PROVIDER:
        provider_ms = await provider_courrier_microsoft(account, session)
        await provider_ms.delete_message(message_id, permanent=permanent)
    elif account.provider == "imap":
        # B-172 : le provider IMAP distingue déjà la corbeille (déplacement)
        # de la suppression définitive.
        provider = _provider_imap(account)
        try:
            await provider.delete_message(message_id, permanent=permanent)
        except Exception as e:
            logger.error(f"IMAP delete_message failed for {account.email}: {e}")
            raise HTTPException(
                status_code=502,
                detail=message_pour_ecran(e, ou="avec le serveur IMAP"),
            )
    else:
        gmail = await get_gmail_service_for_account(account_id, session)

        if permanent:
            await gmail.delete_message(message_id)
        else:
            await gmail.trash_message(message_id)

    # Remove from cache
    cached = await lire_message_cache(session, account_id, message_id)
    if cached:
        await session.delete(cached)
        await session.commit()

    return {"deleted": True, "message_id": message_id, "permanent": permanent}


@router.post("/messages/{message_id}/archive")
async def archive_message(
    message_id: str,
    account_id: str = Query(...),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """0.90, lot 4 : Archiver un message (demande de Nathalie, audit 090).

    Le message quitte la boîte de réception sans aller à la corbeille. Gmail :
    le libellé INBOX est retiré (le message reste dans « Tous les messages ») ;
    Microsoft : dossier Archive ; IMAP : le dossier d'archives du serveur,
    sinon refus 409 qui le dit (jamais un autre dossier en silence).
    """
    account = await _compte_email(account_id, session)

    if account.provider == MICROSOFT_PROVIDER:
        provider_ms = await provider_courrier_microsoft(account, session)
        await provider_ms.move_message(message_id, "archive")
    elif account.provider == "imap":
        provider = _provider_imap(account)
        try:
            await provider.archive_message(message_id)
        except DossierArchivesAbsent as e:
            raise HTTPException(status_code=409, detail=str(e))
        except Exception as e:
            logger.error(f"IMAP archive_message failed for {account.email}: {e}")
            raise HTTPException(
                status_code=502,
                detail=message_pour_ecran(e, ou="avec le serveur IMAP"),
            )
    else:
        gmail = await get_gmail_service_for_account(account_id, session)
        await gmail.modify_message(message_id=message_id, remove_label_ids=["INBOX"])

    # Comme la corbeille : le message n'est plus dans la boîte de réception.
    cached = await lire_message_cache(session, account_id, message_id)
    if cached:
        await session.delete(cached)
        await session.commit()

    return {"archived": True, "message_id": message_id}


# ============================================================
# Labels Endpoints
# ============================================================


@router.get("/labels")
async def list_labels(
    account_id: str = Query(...),
    session: AsyncSession = Depends(get_session),
) -> list[dict]:
    """
    List email labels/folders (Gmail labels or IMAP folders).

    US-EMAIL-05: Labels
    """
    account = await session.get(EmailAccount, account_id)
    if not account:
        raise HTTPException(status_code=404, detail="Email account not found")

    if account.provider == MICROSOFT_PROVIDER:
        provider_ms = await provider_courrier_microsoft(account, session)
        return [_dossier_microsoft_reponse(dossier) for dossier in await provider_ms.list_folders()]

    if account.provider == "imap":
        provider = get_email_provider(
            provider_type="imap",
            email_address=account.email,
            identifiant=account.imap_username,
            password=decrypt_value(account.imap_password),
            imap_host=account.imap_host,
            imap_port=account.imap_port,
            smtp_host=account.smtp_host,
            smtp_port=account.smtp_port,
            smtp_use_tls=account.smtp_use_tls,
        )
        # B-173 : cet appel était nu, quand son jumeau `_list_messages_imap`
        # est encadré. Un serveur éteint ou mal saisi rendait donc 500 « une
        # erreur inattendue, réessaie » sur les dossiers, et 502 « Erreur
        # IMAP: Connection refused » sur les messages - même panne, nommée
        # d'un seul côté.
        try:
            folders = await provider.list_folders()
        except TimeoutError as e:
            logger.error(f"IMAP timeout for account {account.email}: {e}")
            raise HTTPException(
                status_code=504,
                detail=f"Délai de connexion IMAP dépassé pour {account.imap_host}",
            )
        except Exception as e:
            logger.error(f"IMAP list_folders failed for {account.email}: {e}")
            raise HTTPException(
                status_code=502,
                detail=message_pour_ecran(e, ou="avec le serveur IMAP"),
            )

        def _get_folder_counter(folder, primary_attr: str, fallback_attr: str) -> int:
            primary_value = getattr(folder, primary_attr, None)
            if type(primary_value) is int:
                return primary_value

            fallback_value = getattr(folder, fallback_attr, 0)
            return fallback_value if type(fallback_value) is int else 0

        return [
            {
                "id": f.id,
                "name": f.name,
                "type": f.type,
                **({"systemLabels": f.system_labels} if f.system_labels else {}),
                "messagesTotal": _get_folder_counter(f, "message_count", "messages_total"),
                "messagesUnread": _get_folder_counter(f, "unread_count", "messages_unread"),
            }
            for f in folders
        ]
    else:
        gmail = await get_gmail_service_for_account(account_id, session)
        labels = await gmail.list_labels()
        return labels


@router.post("/labels")
async def create_label(
    request: LabelCreateRequest,
    account_id: str = Query(...),
    session: AsyncSession = Depends(get_session),
) -> dict:
    """
    Create a new label.

    US-EMAIL-05: Labels
    """
    account = await _compte_email(account_id, session)

    if account.provider == MICROSOFT_PROVIDER:
        provider_ms = await provider_courrier_microsoft(account, session)
        return _dossier_microsoft_reponse(await provider_ms.create_folder(request.name))

    if account.provider == "imap":
        # B-172 : un « label » IMAP est un dossier. Même forme de réponse que
        # `list_labels`, sinon l'écran qui vient de créer le dossier ne sait
        # pas le lire.
        provider = _provider_imap(account)
        try:
            dossier = await provider.create_folder(request.name)
        except Exception as e:
            logger.error(f"IMAP create_folder failed for {account.email}: {e}")
            raise HTTPException(
                status_code=502,
                detail=message_pour_ecran(e, ou="avec le serveur IMAP"),
            )
        return {
            "id": dossier.id,
            "name": dossier.name,
            "type": dossier.type,
            "messagesTotal": 0,
            "messagesUnread": 0,
        }

    gmail = await get_gmail_service_for_account(account_id, session)
    label = await gmail.create_label(request.name)
    return label


@router.put("/labels/{label_id}")
async def update_label(
    label_id: str,
    request: LabelCreateRequest,
    account_id: str = Query(...),
    session: AsyncSession = Depends(get_session),
) -> dict:
    """
    Update label name.

    US-EMAIL-05: Labels
    """
    account = await _compte_email(account_id, session)

    if account.provider == MICROSOFT_PROVIDER:
        provider_ms = await provider_courrier_microsoft(account, session)
        return _dossier_microsoft_reponse(await provider_ms.rename_folder(label_id, request.name))

    if account.provider == "imap":
        # B-172 : le provider IMAP ne sait pas renommer un dossier (il crée et
        # supprime). Le refus le dit, plutôt que de réclamer un jeton Google
        # sur un compte qui n'en a jamais eu.
        raise HTTPException(
            status_code=501,
            detail=(
                "Renommer un dossier IMAP n'est pas encore possible depuis "
                "THÉRÈSE. Renomme-le sur ton serveur de messagerie."
            ),
        )

    gmail = await get_gmail_service_for_account(account_id, session)
    label = await gmail.update_label(label_id, request.name)
    return label


@router.delete("/labels/{label_id}")
async def delete_label(
    label_id: str,
    account_id: str = Query(...),
    session: AsyncSession = Depends(get_session),
):
    """
    Delete a label.

    US-EMAIL-05: Labels
    """
    account = await _compte_email(account_id, session)

    if account.provider == MICROSOFT_PROVIDER:
        provider_ms = await provider_courrier_microsoft(account, session)
        await provider_ms.delete_folder(label_id)
        return {"deleted": True, "label_id": label_id}

    if account.provider == "imap":
        # B-172 : supprimer le dossier, pas réclamer un jeton Google.
        provider = _provider_imap(account)
        try:
            await provider.delete_folder(label_id)
        except Exception as e:
            logger.error(f"IMAP delete_folder failed for {account.email}: {e}")
            raise HTTPException(
                status_code=502,
                detail=message_pour_ecran(e, ou="avec le serveur IMAP"),
            )
        return {"deleted": True, "label_id": label_id}

    gmail = await get_gmail_service_for_account(account_id, session)
    await gmail.delete_label(label_id)
    return {"deleted": True, "label_id": label_id}


# ============================================================
# Smart Email Features Endpoints
# ============================================================


def _date_du_resume_courriel(valeur: str) -> datetime | None:
    for parser in (datetime.fromisoformat, parsedate_to_datetime):
        try:
            return parser(valeur)
        except ValueError:
            pass
    return None


@router.get("/tri-multi-boites")
async def suggerer_tri_multi_boites(
    response: Response,
    account_id: list[str] = Query(..., min_length=1),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """Propose des priorités à partir des résumés reçus, sans appliquer de tri."""
    from app.services.email_classifier_v2 import EmailClassifierV2

    boites = []
    for identifiant in dict.fromkeys(account_id):
        compte = await _compte_email(identifiant, session)
        page = await list_messages(
            account_id=identifiant, max_results=20, page_token=None, query=None, label_ids="INBOX", session=session,
        )
        compte_envoi = {"account_id": compte.id, "email": compte.email}
        suggestions = []
        for message in page["messages"]:
            if message.get("error"):
                continue
            nom, adresse = parseaddr(message.get("from") or "")
            sujet = message.get("subject") or "Sans objet"
            classement = EmailClassifierV2.classify(
                subject=sujet, from_email=adresse, from_name=nom, snippet=message.get("snippet") or "",
                labels=message.get("labelIds") or [], date=_date_du_resume_courriel(message.get("date") or ""),
            )
            suggestions.append({
                "message_id": message["id"], "sujet": sujet, "compte_envoi": compte_envoi,
                "priorite": classement.priority, "raison": classement.reason,
            })
        boites.append({"account_id": compte.id, "email": compte.email, "suggestions": suggestions})
    response.headers["Cache-Control"] = "no-store"
    return {"boites": boites}


@router.post("/messages/{message_id}/classify")
async def classify_email(
    message_id: str,
    request: ClassifyEmailRequest,
    account_id: str = Query(...),
    session: AsyncSession = Depends(get_session),
) -> dict:
    """
    Classifie un email par priorité (Rouge/Orange/Vert).

    US-EMAIL-08: Priorisation visuelle
    US-EMAIL-10: Classement automatique
    """
    from app.services.email_classifier_v2 import EmailClassifierV2, classement_obsolete

    # Lire le cache du compte, ou demander le message au fournisseur.
    message = await lire_message_cache(session, account_id, message_id)

    if not message:
        # B-259 : sixieme route de la famille B-172. Cette branche reclamait un
        # jeton Google a un compte qui n'en a jamais eu ; le cache la masquait
        # des qu'un message avait ete stocke une fois. `ImapSmtpProvider` sait
        # lire un message : c'est une branche, pas une fonctionnalite.
        account = await _compte_email(account_id, session)

        if account.provider == MICROSOFT_PROVIDER:
            provider_ms = await provider_courrier_microsoft(account, session)
            dto_ms = await provider_ms.get_message(message_id)
            message = await inserer_message_par_compte(session, _message_cache_depuis_dto(dto_ms, account_id))
        elif account.provider == "imap":
            provider = _provider_imap(account)
            try:
                dto = await provider.get_message(message_id)
            except Exception as e:
                logger.error(f"IMAP get_message failed for {account.email}: {e}")
                raise HTTPException(
                    status_code=502,
                    detail=message_pour_ecran(e, ou="avec le serveur IMAP"),
                )
            message = await inserer_message_par_compte(session, _message_cache_depuis_dto(dto, account_id))
        else:
            gmail = await get_gmail_service_for_account(account_id, session)
            gmail_msg = await gmail.get_message(message_id)

            # Store in cache
            formatted = format_message_for_storage(gmail_msg)
            formatted['account_id'] = account_id
            message = EmailMessage(**formatted)

        session.add(message)
        await session.commit()
        await session.refresh(message)

    # Réévaluer à la prochaine classification les anciens signaux automatiques erronés.
    if (
        message.priority
        and not request.force_reclassify
        and not classement_obsolete(
            message.priority_reason, message.subject, message.snippet, message.from_name
        )
    ):
        return {
            'message_id': message_id,
            'priority': message.priority,
            'score': message.priority_score,
            'reason': message.priority_reason,
            'cached': True,
        }

    # Get CRM contact score if exists (lookup SQL par email - la table Contact
    # est la source de vérité du score, le payload Qdrant ne le contient pas)
    contact_score = None
    try:
        contact = await get_crm_contact_by_email(session, message.from_email)
        if contact:
            contact_score = contact.score
    except Exception as e:
        logger.warning(f"Failed to get CRM score for {message.from_email}: {e}")

    # Classify
    labels_list = json.loads(message.labels) if message.labels else []
    result = EmailClassifierV2.classify(
        subject=message.subject or '',
        from_email=message.from_email,
        from_name=message.from_name or '',
        snippet=message.snippet or '',
        labels=labels_list,
        has_attachments=message.has_attachments,
        date=message.date,
        contact_score=contact_score,
    )

    # Update DB
    message.priority = result.priority
    message.priority_score = result.score
    message.priority_reason = result.reason
    message.category = result.category
    session.add(message)
    await session.commit()

    return {
        'message_id': message_id,
        'priority': result.priority,
        'category': result.category,
        'score': result.score,
        'reason': result.reason,
        'signals': result.signals,
        'cached': False,
    }



def ligne_de_contexte_du_fil(tm: Any) -> list[str]:
    """Trois lignes de contexte pour un message du fil (date/expéditeur, sujet, extrait).

    B-799 : `tm.snippet or tm.body_plain[:200]` levait TypeError sur un corps texte
    absent, et l'exception avalée faisait perdre tout le contexte du fil.
    """
    extrait = tm.snippet or (tm.body_plain or "")[:200]
    # B-820 : `date` est traitée comme nullable ailleurs dans ce routeur.
    horodatage = tm.date.strftime("%Y-%m-%d %H:%M") if tm.date else "date inconnue"
    return [
        f"[{horodatage}] De: {tm.from_name or tm.from_email}",
        f"Sujet: {tm.subject}",
        f"{extrait}",
    ]

@router.post("/messages/{message_id}/generate-response")
async def generate_email_response(
    message_id: str,
    request: GenerateResponseRequest,
    account_id: str = Query(...),
    session: AsyncSession = Depends(get_session),
) -> dict:
    """
    Génère une proposition de réponse intelligente via LLM.

    US-EMAIL-09: Génération de réponse IA
    """
    from app.services.email_response_generator import (
    EmailResponseGenerator,
    GenerationImpossible,
)

    # Get message from DB
    message = await lire_message_cache(session, account_id, message_id)
    if not account_id or not message:
        raise HTTPException(status_code=404, detail="Message introuvable")

    # Get CRM contact context if exists (lookup SQL par email - source de
    # vérité, le payload Qdrant ne contient ni score ni téléphone ni notes)
    contact_context = None
    try:
        contact = await get_crm_contact_by_email(session, message.from_email)
        if contact:
            tags_list = json.loads(contact.tags) if contact.tags else []
            contact_context = f"""Contact CRM :
- Nom : {contact.display_name or 'N/A'}
- Entreprise : {contact.company or 'N/A'}
- Email : {contact.email or 'N/A'}
- Téléphone : {contact.phone or 'N/A'}
- Score : {contact.score}/100
- Tags : {', '.join(tags_list) if tags_list else 'N/A'}
- Notes : {contact.notes or 'N/A'}"""
    except Exception as e:
        logger.warning(f"Failed to get CRM context for {message.from_email}: {e}")

    # Get thread context (previous emails in thread)
    thread_context = None
    try:
        statement = select(EmailMessage).where(
            EmailMessage.thread_id == message.thread_id,
            EmailMessage.thread_id != "",
            EmailMessage.account_id == message.account_id,
            EmailMessage.id != message.id,
        ).order_by(EmailMessage.date.desc()).limit(3)
        result = await session.execute(statement)
        thread_messages = result.scalars().all()

        if thread_messages:
            thread_lines = []
            for tm in thread_messages:
                thread_lines.extend(ligne_de_contexte_du_fil(tm))
                thread_lines.append("---")
            thread_context = "\n".join(thread_lines)
    except Exception as e:
        logger.warning(f"Failed to get thread context for {message_id}: {e}")

    # BUG-171 : la cause de l'échec doit arriver jusqu'à l'écran. Sans ce
    # traitement, l'exception remonterait en 500 générique et l'interface
    # afficherait de nouveau « la génération a échoué » sans dire pourquoi.
    # Le message porté par l'exception est déjà nettoyé : aucune URL, aucun nom
    # d'hôte, aucun fragment de clé n'y figure.
    try:
        response_text = await EmailResponseGenerator.generate_response(
            subject=message.subject or '',
            from_name=message.from_name or message.from_email,
            from_email=message.from_email,
            body=message.body_plain or message.snippet or '',
            tone=request.tone,
            length=request.length,
            contact_context=contact_context,
            thread_context=thread_context,
            session=session,
            intent=request.intent,
        )
    except GenerationImpossible as e:
        # 502 plutôt que 500 : la panne vient du fournisseur de modèle, pas de
        # THÉRÈSE. La distinction compte pour qui lit les journaux.
        raise HTTPException(status_code=502, detail=str(e)) from e

    from app.services.provenance_store import ajouter_generation
    champs = getattr(response_text, 'provenance', None)
    generation_id = ajouter_generation(session, 'email', account_id, champs) if isinstance(champs, dict) else None
    if generation_id:
        await session.commit()

    return {
        'message_id': message_id,
        'draft': str(response_text),
        'ai_generation_id': generation_id,
        'tone': request.tone,
        'length': request.length,
    }


@router.post("/compose/generate")
async def generate_new_email(
    request: GenerateNewEmailRequest,
    account_id: str | None = Query(None),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """Rédige un nouveau mail (objet et corps) à partir d'une consigne.

    0.91, point 17 septies (Ludo, 06/12) : depuis « Nouveau message », on dit
    en une phrase ce qu'on veut écrire. Même moteur que la réponse assistée ;
    rien n'est envoyé ici, le brouillon revient dans la fenêtre de rédaction.
    """
    from app.services.email_response_generator import (
        GenerationImpossible,
    )
    from app.services.email_response_generator import (
        generate_new_email as rediger_nouveau_mail,
    )

    consigne = (request.intent or "").strip()
    if not consigne:
        raise HTTPException(status_code=422, detail="Dis en une phrase ce que tu veux écrire.")

    destinataires = [adresse for adresse in request.to if adresse and adresse.strip()]
    contact_context = None
    if len(destinataires) == 1:
        try:
            contact = await get_crm_contact_by_email(session, destinataires[0])
            if contact:
                tags_list = json.loads(contact.tags) if contact.tags else []
                contact_context = f"""Contact CRM :
- Nom : {contact.display_name or 'N/A'}
- Entreprise : {contact.company or 'N/A'}
- Email : {contact.email or 'N/A'}
- Téléphone : {contact.phone or 'N/A'}
- Tags : {', '.join(tags_list) if tags_list else 'N/A'}
- Notes : {contact.notes or 'N/A'}"""
        except Exception as e:
            logger.warning(f"Failed to get CRM context for new email: {e}")

    try:
        objet, corps = await rediger_nouveau_mail(
            intent=consigne,
            tone=request.tone,
            length=request.length,
            recipients=destinataires,
            subject=request.subject,
            contact_context=contact_context,
            session=session,
        )
    except GenerationImpossible as e:
        raise HTTPException(status_code=502, detail=str(e)) from e

    from app.services.provenance_store import ajouter_generation
    champs = getattr(corps, 'provenance', None)
    generation_id = (
        ajouter_generation(session, 'email', account_id or 'nouveau-mail', champs)
        if isinstance(champs, dict) else None
    )
    if generation_id:
        await session.commit()

    return {
        'subject': objet,
        'body': str(corps),
        'ai_generation_id': generation_id,
        'tone': request.tone,
        'length': request.length,
    }


@router.patch("/messages/{message_id}/priority")
async def update_message_priority(
    message_id: str,
    request: UpdatePriorityRequest,
    account_id: str = Query(...),
    session: AsyncSession = Depends(get_session),
) -> dict:
    """
    Change manuellement la priorité d'un email.

    US-EMAIL-10: Classement automatique
    """
    # Validate priority
    if request.priority not in ['high', 'medium', 'low']:
        raise HTTPException(status_code=400, detail="Invalid priority. Must be 'high', 'medium', or 'low'.")

    # Get message from DB
    message = await lire_message_cache(session, account_id, message_id)
    if not message:
        raise HTTPException(status_code=404, detail="Message not found")

    # Update priority
    message.priority = request.priority
    message.priority_reason = "Défini manuellement par l'utilisateur"
    # Keep score or set default
    if not message.priority_score:
        score_map = {'high': 75, 'medium': 40, 'low': 10}
        message.priority_score = score_map[request.priority]

    session.add(message)
    await session.commit()

    return {
        'message_id': message_id,
        'priority': message.priority,
        'score': message.priority_score,
        'reason': message.priority_reason,
    }



# NOTE: get_email_stats (GET /messages/stats) has been moved above
# get_message (GET /messages/{message_id}) to avoid FastAPI route shadowing.


# ============================================================
# Signature HTML Endpoints (Email Backlog)
# ============================================================


@router.get("/accounts/{account_id}/signature")
async def get_signature(
    account_id: str,
    session: AsyncSession = Depends(get_session),
) -> dict:
    """
    Retourne la signature HTML d'un compte email.
    """
    account = await session.get(EmailAccount, account_id)
    if not account:
        raise HTTPException(status_code=404, detail="Email account not found")

    return {
        "account_id": account_id,
        "signature_html": account.signature_html,
    }


@router.put("/accounts/{account_id}/signature")
async def update_signature(
    account_id: str,
    request: UpdateSignatureRequest,
    session: AsyncSession = Depends(get_session),
) -> dict:
    """
    Met à jour la signature HTML d'un compte email.

    Le HTML est sanitisé avec nh3 avant sauvegarde.
    """
    from app.services.html_sanitizer import sanitize_html

    account = await session.get(EmailAccount, account_id)
    if not account:
        raise HTTPException(status_code=404, detail="Email account not found")

    account.signature_html = sanitize_html(request.signature_html)
    account.updated_at = _utcnow()
    session.add(account)
    await session.commit()

    return {
        "account_id": account_id,
        "signature_html": account.signature_html,
    }


# ============================================================
# Email-Contact Linking Endpoints (Email Backlog)
# ============================================================


@router.put("/messages/{message_id}/link-contact")
async def link_message_to_contact(
    message_id: str,
    request: LinkContactRequest,
    session: AsyncSession = Depends(get_session),
    account_id: str | None = Query(None),
) -> dict:
    """
    Associe manuellement un email à un contact CRM.
    """
    from app.models.entities import Contact

    try:
        message = (
            await lire_message_cache(session, account_id, message_id)
            if account_id is not None
            else await lire_reference_cache(session, message_id)
        )
    except ReferenceCacheAmbigue as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if not message:
        raise HTTPException(status_code=404, detail="Message not found")

    # Vérifier que le contact existe
    contact = await session.get(Contact, request.contact_id)
    if not contact:
        raise HTTPException(status_code=404, detail="Contact not found")

    message.contact_id = request.contact_id
    session.add(message)
    await session.commit()

    return {
        "message_id": message_id,
        "contact_id": request.contact_id,
    }
