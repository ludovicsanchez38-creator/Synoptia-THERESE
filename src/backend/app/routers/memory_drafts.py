"""Consultation des brouillons et édition des courriels stockés sur le poste."""
import json
from datetime import UTC, datetime
from typing import Annotated, Any

from app.models import database
from app.models.database import get_session, get_session_context
from app.models.entities import BrouillonCourrielLocal, Document, EmailMessage, Invoice
from app.services.email_cache import (
    brouillons_par_identifiant_distant,
    identifiant_fournisseur,
    lire_message_cache,
)
from app.services.memory_cards import date_utc
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import Field
from sqlalchemy import Select, func, literal, select, union_all, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import col

from ..services.brouillons_courriel_locaux import ContenuBrouillonCourrielLocal

router = APIRouter(prefix='/drafts', tags=['mémoire'])
Session = Annotated[AsyncSession, Depends(get_session)]


@router.get('')
async def brouillons(
    reponse: Response, offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100),
) -> dict[str, Any]:
    factures: Select[Any] = select(col(Invoice.id).label('id'), col(Invoice.document_type).label('kind'),
        col(Invoice.invoice_number).label('title'), col(Invoice.status).label('status'),
        col(Invoice.updated_at).label('updated_at'), literal(None).label('account_id')).where(col(Invoice.status) == 'draft')
    documents: Select[Any] = select(col(Document.id).label('id'), literal('document').label('kind'),
        col(Document.title).label('title'), col(Document.status).label('status'),
        col(Document.updated_at).label('updated_at'), literal(None).label('account_id')).where(col(Document.status) == 'en_cours')
    mails: Select[Any] = select(col(EmailMessage.id).label('id'), literal('email').label('kind'),
        func.coalesce(col(EmailMessage.subject), 'Mail sans objet').label('title'), literal('draft').label('status'),
        col(EmailMessage.date).label('updated_at'), col(EmailMessage.account_id).label('account_id')).where(col(EmailMessage.is_draft).is_(True))
    courriels_locaux: Select[Any] = select(
        col(BrouillonCourrielLocal.id).label('id'), literal('email_local').label('kind'),
        col(BrouillonCourrielLocal.objet).label('title'), literal('draft').label('status'),
        col(BrouillonCourrielLocal.updated_at).label('updated_at'), literal(None).label('account_id'),
    )
    vue = union_all(factures, documents, mails, courriels_locaux).subquery()
    async with get_session_context() as session:
        total = (await session.execute(select(func.count()).select_from(vue))).scalar_one()
        lignes = (await session.execute(select(vue).order_by(vue.c.updated_at.desc(), vue.c.kind, vue.c.id)
            .offset(offset).limit(limit))).mappings().all()
        reponse.headers["Cache-Control"] = "no-store"
        return {'total': total, 'items': [dict(r) | {'updated_at': date_utc(r['updated_at']).isoformat()} for r in lignes]}


@router.get('/email/{message_id:path}')
async def mail_local(message_id: str, account_id: str | None = None) -> dict[str, Any]:
    async with get_session_context() as session:
        mail = await session.get(EmailMessage, message_id)
        if mail is None or identifiant_fournisseur(mail) == message_id:
            if account_id is not None:
                if mail is None or mail.account_id != account_id:
                    mail = await lire_message_cache(session, account_id, message_id)
            elif mail is None or mail.is_draft:
                correspondances = await brouillons_par_identifiant_distant(session, message_id)
                if len(correspondances) > 1:
                    raise HTTPException(409, 'Plusieurs boîtes ont ce brouillon. Choisis-le dans la liste des brouillons.')
                if mail is None and correspondances:
                    mail = correspondances[0]
        if mail is None or not mail.is_draft or (account_id is not None and mail.account_id != account_id):
            raise HTTPException(404, 'Brouillon supprimé ou déjà envoyé.')
        return {'id': identifiant_fournisseur(mail), 'account_id': mail.account_id, 'subject': mail.subject or '',
                'to_emails': json.loads(mail.to_emails or '[]'),
                'cc_emails': json.loads(mail.cc_emails or '[]'),
                'bcc_emails': json.loads(mail.bcc_emails or '[]'),
                'ai_generation_id': mail.ai_generation_id, 'body_plain': mail.body_plain, 'body_html': mail.body_html,
                'has_attachments': mail.has_attachments}


class VersionBrouillon(ContenuBrouillonCourrielLocal):
    revision: int = Field(strict=True, ge=1, le=2_147_483_647)


@router.get('/email-local/{id}')
async def lire_brouillon_local(id: str, reponse: Response, session: Session) -> VersionBrouillon:
    brouillon = await session.get(BrouillonCourrielLocal, id)
    if brouillon is None:
        raise HTTPException(404, 'Ce brouillon local est introuvable.')
    reponse.headers["Cache-Control"] = "no-store"
    return VersionBrouillon(
        destinataires=brouillon.destinataires, objet=brouillon.objet, texte=brouillon.texte, revision=brouillon.revision,
    )


@router.put('/email-local/{id}')
async def modifier_brouillon_local(
    id: str, saisie: VersionBrouillon, reponse: Response, session: Session,
) -> VersionBrouillon:
    if not database.chiffrement_base_actif():
        raise HTTPException(503, 'Le stockage chiffré des brouillons est indisponible.')
    revision = await session.scalar(
        update(BrouillonCourrielLocal)
        .where(col(BrouillonCourrielLocal.id) == id, col(BrouillonCourrielLocal.revision) == saisie.revision)
        .values(
            destinataires=saisie.destinataires, objet=saisie.objet, texte=saisie.texte,
            revision=col(BrouillonCourrielLocal.revision) + 1, updated_at=datetime.now(UTC),
        )
        .returning(col(BrouillonCourrielLocal.revision))
    )
    if revision is None:
        if await session.get(BrouillonCourrielLocal, id) is None:
            raise HTTPException(404, 'Ce brouillon local est introuvable.')
        raise HTTPException(409, 'Ce brouillon a changé ailleurs. Rouvre-le avant de le modifier.')
    await session.commit()
    reponse.headers["Cache-Control"] = "no-store"
    return saisie.model_copy(update={"revision": revision})
