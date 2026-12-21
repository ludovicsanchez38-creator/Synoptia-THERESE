"""
THÉRÈSE v2 - Gmail Service

Client for Gmail API operations.
Handles email CRUD, labels, attachments, and sync.

Phase 1 - Core Native Email (Gmail)
"""

import base64
import logging
from collections.abc import Iterator
from datetime import UTC, datetime
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import Any

import httpx
from app.services.html_sanitizer import sanitize_html
from app.services.http_client import get_http_client
from bs4 import BeautifulSoup
from fastapi import HTTPException

logger = logging.getLogger(__name__)


# ============================================================
# Gmail API Constants
# ============================================================


GMAIL_API_BASE = "https://gmail.googleapis.com/gmail/v1"


# ============================================================
# Helper Functions
# ============================================================


def parse_email_body(payload: dict) -> tuple[str | None, str | None]:
    """
    Extract plain and HTML body from Gmail message payload.

    Args:
        payload: Gmail message payload

    Returns:
        (body_plain, body_html) tuple
    """
    body_plain = None
    body_html = None

    def decode_part(data: str) -> str:
        """Decode base64url data."""
        return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4)).decode('utf-8', errors='ignore')

    def extract_from_parts(parts: list[dict]):
        """Recursively extract body from parts."""
        nonlocal body_plain, body_html

        for part in parts:
            mime_type = part.get('mimeType', '')

            if 'parts' in part:
                # Multipart, recurse
                extract_from_parts(part['parts'])
            elif part.get('filename'):
                continue
            elif mime_type == 'text/plain' and 'data' in part.get('body', {}):
                body_plain = decode_part(part['body']['data'])
            elif mime_type == 'text/html' and 'data' in part.get('body', {}):
                body_html = decode_part(part['body']['data'])

    # Handle single part message
    if not payload.get('filename') and 'data' in payload.get('body', {}):
        mime_type = payload.get('mimeType', '')
        if mime_type == 'text/plain':
            body_plain = decode_part(payload['body']['data'])
        elif mime_type == 'text/html':
            body_html = decode_part(payload['body']['data'])

    # Handle multipart message
    if 'parts' in payload:
        extract_from_parts(payload['parts'])

    # Generate plain text from HTML if missing
    if body_html and not body_plain:
        soup = BeautifulSoup(body_html, 'html.parser')
        body_plain = soup.get_text(separator='\n').strip()

    return body_plain, body_html


def parse_email_address(header_value: str) -> tuple[str, str | None]:
    """
    Parse email address from header value.

    Args:
        header_value: Header value (e.g., "John Doe <john@example.com>")

    Returns:
        (email, name) tuple
    """
    if '<' in header_value and '>' in header_value:
        # Format: "Name <email@example.com>"
        parts = header_value.split('<')
        name = parts[0].strip().strip('"')
        email = parts[1].strip('>').strip()
        return email, name if name else None
    else:
        # Format: "email@example.com"
        return header_value.strip(), None


# ============================================================
# Gmail Service
# ============================================================


def _texte_depuis_html(html: str) -> str:
    """Version texte d'un corps HTML : sauts de ligne pour les blocs, balises
    retirées, entités décodées, lignes vides repliées."""
    import html as html_module
    import re

    texte = re.sub(r'(?i)<br\s*/?>', '\n', html)
    texte = re.sub(r'(?i)</(p|div|li|h[1-6]|tr)>', '\n', texte)
    texte = re.sub(r'<[^>]+>', '', texte)
    texte = html_module.unescape(texte)
    lignes = [ligne.strip() for ligne in texte.splitlines()]
    return re.sub(r'\n{3,}', '\n\n', '\n'.join(lignes)).strip()


class GmailService:
    """
    Gmail API client.

    Handles authentication, email operations, and sync.
    """

    def __init__(self, access_token: str):
        """
        Initialize Gmail service.

        Args:
            access_token: Valid OAuth access token
        """
        self.access_token = access_token
        self.headers = {
            'Authorization': f'Bearer {access_token}',
            'Accept': 'application/json',
        }

    async def _request(
        self,
        method: str,
        endpoint: str,
        params: dict | None = None,
        json_data: dict | None = None,
    ) -> dict:
        """Make authenticated request to Gmail API."""
        url = f"{GMAIL_API_BASE}/{endpoint}"

        client = await get_http_client()
        try:
            response = await client.request(
                method,
                url,
                headers=self.headers,
                params=params,
                json=json_data,
                timeout=30.0,
            )

            if response.status_code == 401:
                raise HTTPException(status_code=401, detail="Access token expired or invalid")

            if response.status_code >= 400:
                try:
                    error_data = response.json() if response.content else {}
                except ValueError:
                    error_data = {}
                logger.error(f"Gmail API error: {response.status_code} {error_data}")
                raise HTTPException(
                    status_code=response.status_code,
                    detail=error_data.get('error', {}).get('message', 'Gmail API error')
                )

            return response.json() if response.content else {}

        except httpx.HTTPError as e:
            logger.error(f"HTTP error: {e}")
            raise HTTPException(status_code=500, detail=f"Gmail API request failed: {str(e)}")

    # ============================================================
    # Messages
    # ============================================================

    async def list_messages(
        self,
        max_results: int = 50,
        page_token: str | None = None,
        query: str | None = None,
        label_ids: list[str] | None = None,
    ) -> dict:
        """
        List messages.

        Args:
            max_results: Max messages to return (1-500)
            page_token: Page token for pagination
            query: Gmail search query
            label_ids: Filter by label IDs

        Returns:
            dict with messages and nextPageToken
        """
        params = {
            'maxResults': min(max_results, 500),
        }

        if page_token:
            params['pageToken'] = page_token
        if query:
            params['q'] = query
        if label_ids:
            params['labelIds'] = ','.join(label_ids)

        return await self._request('GET', 'users/me/messages', params=params)

    async def get_message(self, message_id: str, format: str = 'full') -> dict:
        """
        Get message details.

        Args:
            message_id: Gmail message ID
            format: Format (minimal, full, raw, metadata)

        Returns:
            Message object
        """
        return await self._request('GET', f'users/me/messages/{message_id}', params={'format': format})

    async def get_thread(self, thread_id: str) -> dict[str, Any]:
        """Les en-têtes des messages d'un fil, sans leur corps (0.93, suivi des réponses)."""
        return await self._request('GET', f'users/me/threads/{thread_id}', params={'format': 'metadata'})

    async def send_message(
        self,
        to: list[str],
        subject: str,
        body: str,
        cc: list[str] | None = None,
        bcc: list[str] | None = None,
        html: bool = False,
        attachments: list[tuple[str, bytes, str]] | None = None,
        in_reply_to: str | None = None,
        references: str | None = None,
        thread_id: str | None = None,
        ai_provenance: dict[str, str] | None = None,
    ) -> dict:
        """Send an email (pièces jointes et fil de discussion compris, cycle 6)."""
        raw = self._encoder_message(to, subject, body, cc, bcc, html, attachments, in_reply_to, references, ai_provenance)
        charge: dict[str, Any] = {'raw': raw}
        if thread_id:
            charge['threadId'] = thread_id
        return await self._request('POST', 'users/me/messages/send', json_data=charge)

    @staticmethod
    def _encoder_message(
        to: list[str],
        subject: str,
        body: str,
        cc: list[str] | None = None,
        bcc: list[str] | None = None,
        html: bool = False,
        attachments: list[tuple[str, bytes, str]] | None = None,
        in_reply_to: str | None = None,
        references: str | None = None,
        ai_provenance: dict[str, str] | None = None,
    ) -> str:
        """MIME complet, encodé pour l'API : corps (texte ou HTML), en-têtes de fil,
        pièces jointes. Cycle 6 : `GmailProvider` recevait le contrat commun
        (`SendEmailRequest`) mais n'en transmettait que le corps ; un envoi ou un
        brouillon partait sans sa pièce jointe et hors du fil, sans erreur."""
        from email import encoders
        from email.mime.base import MIMEBase

        if html:
            # Revue Grok 0.70.0 : une alternative porte toujours sa version texte,
            # sinon un client qui préfère le texte n'affiche rien.
            message = MIMEMultipart('alternative')
            message.attach(MIMEText(_texte_depuis_html(body), 'plain', 'utf-8'))
            message.attach(MIMEText(body, 'html', 'utf-8'))
        else:
            message = MIMEMultipart()
            message.attach(MIMEText(body, 'plain', 'utf-8'))
        message['To'] = ', '.join(to)
        message['Subject'] = subject
        if cc:
            message['Cc'] = ', '.join(cc)
        if bcc:
            message['Bcc'] = ', '.join(bcc)
        if in_reply_to:
            message['In-Reply-To'] = in_reply_to
        if references:
            message['References'] = references
        if attachments:
            if html:
                # Une alternative ne porte pas de pièce : on l'emboîte dans un mixed.
                enveloppe = MIMEMultipart()
                for entete in ('To', 'Subject', 'Cc', 'Bcc', 'In-Reply-To', 'References'):
                    if message[entete]:
                        enveloppe[entete] = message[entete]
                        del message[entete]
                enveloppe.attach(message)
                message = enveloppe
            for filename, content, content_type in attachments:
                principal, _, sous = (content_type or 'application/octet-stream').partition('/')
                part = MIMEBase(principal, sous or 'octet-stream')
                part.set_payload(content)
                encoders.encode_base64(part)
                # Revue Grok 0.70.0 : le nom passe par l'encodeur d'en-tête (RFC 2231),
                # pas par une interpolation qu'un accent ou un guillemet cassait.
                part.add_header('Content-Disposition', 'attachment', filename=filename)
                message.attach(part)
        from app.services.marquage_ia import entete_ia
        marquage = entete_ia(ai_provenance)
        if marquage:
            message['X-Therese-IA'] = marquage
        return base64.urlsafe_b64encode(message.as_bytes()).decode('utf-8')

    @staticmethod
    def _encode_draft(
        to: list[str],
        subject: str,
        body: str,
        cc: list[str] | None = None,
        bcc: list[str] | None = None,
        html: bool = False,
        attachments: list[tuple[str, bytes, str]] | None = None,
        in_reply_to: str | None = None,
        references: str | None = None,
        ai_provenance: dict[str, str] | None = None,
    ) -> str:
        """MIME du brouillon, encodé pour l'API (créé comme remplacé)."""
        return GmailService._encoder_message(to, subject, body, cc, bcc, html, attachments, in_reply_to, references, ai_provenance)

    async def create_draft(
        self,
        to: list[str],
        subject: str,
        body: str,
        cc: list[str] | None = None,
        bcc: list[str] | None = None,
        html: bool = False,
        attachments: list[tuple[str, bytes, str]] | None = None,
        in_reply_to: str | None = None,
        references: str | None = None,
        thread_id: str | None = None,
        ai_provenance: dict[str, str] | None = None,
    ) -> dict:
        """Create a draft email."""
        raw = self._encode_draft(to, subject, body, cc, bcc, html, attachments, in_reply_to, references, ai_provenance)
        message: dict[str, Any] = {'raw': raw}
        if thread_id:
            message['threadId'] = thread_id
        return await self._request('POST', 'users/me/drafts', json_data={'message': message})

    async def update_draft(
        self,
        draft_id: str,
        to: list[str],
        subject: str,
        body: str,
        cc: list[str] | None = None,
        bcc: list[str] | None = None,
        html: bool = False,
        attachments: list[tuple[str, bytes, str]] | None = None,
        in_reply_to: str | None = None,
        references: str | None = None,
        thread_id: str | None = None,
        ai_provenance: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        """Replace the content of an existing draft (B-060).

        `drafts.update` remplace le message porté par le brouillon et garde
        son identifiant : ré-enregistrer une correction ne laisse donc pas un
        second exemplaire dans la boîte.
        """
        raw = self._encode_draft(to, subject, body, cc, bcc, html, attachments, in_reply_to, references, ai_provenance)
        message: dict[str, Any] = {'raw': raw}
        if thread_id:
            message['threadId'] = thread_id
        return await self._request(
            'PUT',
            f'users/me/drafts/{draft_id}',
            json_data={'id': draft_id, 'message': message}
        )

    async def modify_message(
        self,
        message_id: str,
        add_label_ids: list[str] | None = None,
        remove_label_ids: list[str] | None = None,
    ) -> dict:
        """
        Modify message labels.

        Args:
            message_id: Gmail message ID
            add_label_ids: Labels to add
            remove_label_ids: Labels to remove

        Returns:
            Updated message
        """
        data = {}
        if add_label_ids:
            data['addLabelIds'] = add_label_ids
        if remove_label_ids:
            data['removeLabelIds'] = remove_label_ids

        # B-310 : Gmail refuse `messages.modify` sans aucune modification
        # (400 "No label or Classification Label updates provided"). Le
        # service reste defensif meme si un client ancien envoie deux listes
        # vides : une absence de changement est un no-op, pas un appel reseau.
        if not data:
            return {'id': message_id}

        return await self._request('POST', f'users/me/messages/{message_id}/modify', json_data=data)

    async def trash_message(self, message_id: str) -> dict:
        """Move message to trash."""
        return await self._request('POST', f'users/me/messages/{message_id}/trash')

    async def delete_message(self, message_id: str):
        """Permanently delete message."""
        await self._request('DELETE', f'users/me/messages/{message_id}')

    # ============================================================
    # Labels
    # ============================================================

    async def list_labels(self) -> list[dict]:
        """List all labels."""
        result = await self._request('GET', 'users/me/labels')
        return result.get('labels', [])

    async def create_label(
        self,
        name: str,
        label_list_visibility: str = 'labelShow',
        message_list_visibility: str = 'show',
    ) -> dict:
        """Create a new label."""
        data = {
            'name': name,
            'labelListVisibility': label_list_visibility,
            'messageListVisibility': message_list_visibility,
        }
        return await self._request('POST', 'users/me/labels', json_data=data)

    async def update_label(self, label_id: str, name: str) -> dict:
        """Update label name."""
        return await self._request('PATCH', f'users/me/labels/{label_id}', json_data={'name': name})

    async def delete_label(self, label_id: str):
        """Delete a label."""
        await self._request('DELETE', f'users/me/labels/{label_id}')

    # ============================================================
    # Profile
    # ============================================================

    async def get_profile(self) -> dict:
        """Get user profile information."""
        return await self._request('GET', 'users/me/profile')

    # ============================================================
    # Batch Operations
    # ============================================================

    async def batch_modify_messages(
        self,
        message_ids: list[str],
        add_label_ids: list[str] | None = None,
        remove_label_ids: list[str] | None = None,
    ) -> dict:
        """Batch modify multiple messages."""
        data = {
            'ids': message_ids,
        }
        if add_label_ids:
            data['addLabelIds'] = add_label_ids
        if remove_label_ids:
            data['removeLabelIds'] = remove_label_ids

        return await self._request('POST', 'users/me/messages/batchModify', json_data=data)


# ============================================================
# Helper Functions
# ============================================================


def _iterer_pieces_nommees(payload: dict[str, Any]) -> Iterator[dict[str, Any]]:
    parts = payload.get('parts') or []
    corps = payload.get('body', {})
    if payload.get('filename') and (not parts or corps.get('attachmentId') or corps.get('data')):
        yield payload
    else:
        for part in parts:
            yield from _iterer_pieces_nommees(part)


def _iterer_invitations_sans_nom(payload: dict[str, Any]) -> Iterator[dict[str, Any]]:
    if not payload.get('filename') and payload.get('mimeType', '').split(';', 1)[0].lower() == 'text/calendar':
        yield {**payload, 'filename': 'invitation.ics'}
    for part in payload.get('parts') or []:
        yield from _iterer_invitations_sans_nom(part)


def iterer_pieces_jointes(payload: dict[str, Any]) -> Iterator[dict[str, Any]]:
    """Les invitations intégrées suivent les pièces nommées pour préserver leurs identifiants."""
    yield from _iterer_pieces_nommees(payload)
    yield from _iterer_invitations_sans_nom(payload)


def format_message_for_storage(gmail_message: dict) -> dict:
    """
    Format Gmail API message for storage in database.

    Args:
        gmail_message: Raw Gmail API message

    Returns:
        Formatted dict for EmailMessage model
    """
    from email.utils import getaddresses

    headers = {h['name'].lower(): h['value'] for h in gmail_message.get('payload', {}).get('headers', [])}
    reply_to = [adresse for _, adresse in getaddresses([
        h['value'] for h in gmail_message.get('payload', {}).get('headers', [])
        if h['name'].lower() == 'reply-to'
    ]) if adresse]

    # Parse from address
    from_email, from_name = parse_email_address(headers.get('from', ''))

    # Parse to/cc/bcc addresses
    to_emails = [parse_email_address(addr)[0] for addr in headers.get('to', '').split(',') if addr.strip()]
    cc_emails = [parse_email_address(addr)[0] for addr in headers.get('cc', '').split(',') if addr.strip()] if headers.get('cc') else None
    bcc_emails = [parse_email_address(addr)[0] for addr in headers.get('bcc', '').split(',') if addr.strip()] if headers.get('bcc') else None

    # Extract body
    body_plain, body_html = parse_email_body(gmail_message.get('payload', {}))
    # Défense en profondeur : le body_html est aujourd'hui sanitisé côté front
    # (sanitizeEmailHtml) au seul point de rendu actuel. Sanitiser aussi ici, au
    # moment du cache, protège un futur écran qui afficherait le corps sans
    # repasser par le sanitizer front.
    if body_html:
        body_html = sanitize_html(body_html)

    # Parse date
    internal_date = datetime.fromtimestamp(int(gmail_message['internalDate']) / 1000)
    # Use internal date (simpler than parsing RFC 2822 date header)
    date = internal_date

    import json

    nombre_pieces = sum(1 for _ in iterer_pieces_jointes(gmail_message.get('payload', {})))
    return {
        'id': gmail_message['id'],
        'thread_id': gmail_message['threadId'],
        'subject': headers.get('subject'),
        'snippet': gmail_message.get('snippet'),
        'from_email': from_email,
        'from_name': from_name,
        'reply_to_emails': json.dumps(reply_to),
        'to_emails': json.dumps(to_emails),
        'cc_emails': json.dumps(cc_emails) if cc_emails else None,
        'bcc_emails': json.dumps(bcc_emails) if bcc_emails else None,
        'date': date,
        'internal_date': internal_date,
        'labels': json.dumps(gmail_message.get('labelIds', [])),
        'is_read': 'UNREAD' not in gmail_message.get('labelIds', []),
        'is_starred': 'STARRED' in gmail_message.get('labelIds', []),
        'is_important': 'IMPORTANT' in gmail_message.get('labelIds', []),
        'is_draft': 'DRAFT' in gmail_message.get('labelIds', []),
        # B-478 (05/09/2026) : les pièces jointes d'un transfert vivent dans
        # des parts imbriquées (message/rfc822 > multipart/mixed) ; le
        # comptage de premier niveau disait « sans pièce jointe » quand le
        # détail en montrait une.
        'has_attachments': nombre_pieces > 0,
        'attachment_count': nombre_pieces,
        'body_plain': body_plain,
        'body_html': body_html,
        'size_bytes': gmail_message.get('sizeEstimate', 0),
        'synced_at': datetime.now(UTC),
    }
