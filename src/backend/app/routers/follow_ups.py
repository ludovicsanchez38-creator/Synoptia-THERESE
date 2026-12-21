"""
THERESE v2 - Follow-Ups Router

Endpoints CRUD pour les suivis métier liés aux emails.
Email Backlog.
"""

import logging
from datetime import UTC, datetime

from app.models.database import get_session
from app.models.entities import Contact, EmailFollowUp, EmailMessage
from app.models.schemas_email import (
    CreateFollowUpRequest,
    FollowUpResponse,
    UpdateFollowUpRequest,
)
from app.services.civil_time import date_civile_paris
from app.services.email_cache import (
    ReferenceCacheAmbigue,
    identifiant_fournisseur,
    lire_message_cache,
    lire_reference_cache,
)
from app.services.suivi_reponses import SANS_REPONSE, destinataires_du
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select

logger = logging.getLogger(__name__)

router = APIRouter()


def _follow_up_to_response(
    fu: EmailFollowUp,
    message: EmailMessage | None = None,
    contact: Contact | None = None,
) -> FollowUpResponse:
    """Convertit un EmailFollowUp en FollowUpResponse."""
    note = fu.note
    correspondant = (message.from_name or message.from_email) if message else None
    if fu.attend_reponse:
        # 0.93 : mail envoyé dont on attend la réponse. C'est le destinataire qui compte.
        correspondant = f"À {', '.join(destinataires_du(message))}" if message else None
        note = note or fu.issue_detail or (
            "Pas de réponse." if fu.issue == SANS_REPONSE else "Tu attends une réponse."
        )
    return FollowUpResponse(
        id=fu.id,
        email_message_id=identifiant_fournisseur(message) if message else fu.email_message_id,
        contact_id=fu.contact_id,
        due_date=fu.due_date,
        note=note,
        status=fu.status,
        created_at=fu.created_at,
        email_subject=message.subject if message else None,
        email_from=correspondant,
        contact_name=contact.display_name if contact else None,
    )


@router.post("", response_model=FollowUpResponse)
async def create_follow_up(
    request: CreateFollowUpRequest,
    session: AsyncSession = Depends(get_session),
) -> FollowUpResponse:
    """
    Crée un suivi métier lié à un email.
    """
    # Vérifier que le message existe
    try:
        message = (
            await lire_message_cache(session, request.account_id, request.email_message_id)
            if request.account_id is not None
            else await lire_reference_cache(session, request.email_message_id)
        )
    except ReferenceCacheAmbigue as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if not message:
        raise HTTPException(status_code=404, detail="Email message not found")

    # Vérifier le contact si fourni
    if request.contact_id:
        contact = await session.get(Contact, request.contact_id)
        if not contact:
            raise HTTPException(status_code=404, detail="Contact not found")

    follow_up = EmailFollowUp(
        email_message_id=message.id,
        contact_id=request.contact_id,
        due_date=request.due_date,
        note=request.note,
    )
    session.add(follow_up)
    await session.commit()
    await session.refresh(follow_up)

    logger.info("Follow-up créé : %s (échéance %s)", follow_up.id, follow_up.due_date)

    return _follow_up_to_response(follow_up, message, contact if request.contact_id else None)


@router.get("", response_model=list[FollowUpResponse])
async def list_follow_ups(
    status: str | None = Query(None, description="Filtrer par status (pending, done, cancelled)"),
    due_date: str | None = Query(None, description="Filtrer par date d'échéance (ISO 8601, ex: 2026-03-29)"),
    session: AsyncSession = Depends(get_session),
) -> list[FollowUpResponse]:
    """
    Liste les suivis métier avec filtres optionnels.
    """
    statement = select(EmailFollowUp)

    if status:
        statement = statement.where(EmailFollowUp.status == status)
    if due_date:
        # Filtre par préfixe de date (ex: "2026-03-29" matche "2026-03-29T...")
        statement = statement.where(EmailFollowUp.due_date.startswith(due_date))

    statement = statement.order_by(EmailFollowUp.due_date.asc())

    result = await session.execute(statement)
    follow_ups = result.scalars().all()

    message_ids = {fu.email_message_id for fu in follow_ups}
    contact_ids = {fu.contact_id for fu in follow_ups if fu.contact_id}
    messages = (
        await session.execute(select(EmailMessage).where(EmailMessage.id.in_(message_ids)))
    ).scalars().all() if message_ids else []
    contacts = (
        await session.execute(select(Contact).where(Contact.id.in_(contact_ids)))
    ).scalars().all() if contact_ids else []
    messages_by_id = {message.id: message for message in messages}
    contacts_by_id = {contact.id: contact for contact in contacts}

    return [
        _follow_up_to_response(
            fu,
            messages_by_id.get(fu.email_message_id),
            contacts_by_id.get(fu.contact_id) if fu.contact_id else None,
        )
        for fu in follow_ups
    ]


@router.get("/due", response_model=list[FollowUpResponse])
async def list_due_follow_ups(
    session: AsyncSession = Depends(get_session),
) -> list[FollowUpResponse]:
    """
    Liste les suivis échus ou du jour (status=pending, due_date <= aujourd'hui).
    """
    today = date_civile_paris(datetime.now(UTC)).isoformat()

    statement = (
        select(EmailFollowUp)
        .where(EmailFollowUp.status == "pending")
        .where(func.substr(EmailFollowUp.due_date, 1, 10) <= today)
        .order_by(EmailFollowUp.due_date.asc())
    )

    result = await session.execute(statement)
    follow_ups = result.scalars().all()

    message_ids = {fu.email_message_id for fu in follow_ups}
    messages = (
        await session.execute(select(EmailMessage).where(EmailMessage.id.in_(message_ids)))
    ).scalars().all() if message_ids else []
    messages_by_id = {message.id: message for message in messages}
    return [
        _follow_up_to_response(fu, messages_by_id.get(fu.email_message_id))
        for fu in follow_ups
    ]


@router.put("/{follow_up_id}", response_model=FollowUpResponse)
async def update_follow_up(
    follow_up_id: str,
    request: UpdateFollowUpRequest,
    session: AsyncSession = Depends(get_session),
) -> FollowUpResponse:
    """
    Met à jour un suivi métier.
    """
    follow_up = await session.get(EmailFollowUp, follow_up_id)
    if not follow_up:
        raise HTTPException(status_code=404, detail="Follow-up not found")

    if request.due_date is not None:
        follow_up.due_date = request.due_date
    if request.note is not None:
        follow_up.note = request.note
    if request.status is not None:
        if request.status not in ("pending", "done", "cancelled"):
            raise HTTPException(
                status_code=400,
                detail="Invalid status. Must be 'pending', 'done', or 'cancelled'.",
            )
        follow_up.status = request.status
    if request.contact_id is not None:
        # Vérifier que le contact existe
        contact = await session.get(Contact, request.contact_id)
        if not contact:
            raise HTTPException(status_code=404, detail="Contact not found")
        follow_up.contact_id = request.contact_id

    if follow_up.attend_reponse and (request.due_date is not None or request.status == "pending"):
        # Une nouvelle date demande un nouveau regard dans la boîte.
        follow_up.issue = follow_up.issue_detail = follow_up.verifie_le = None

    session.add(follow_up)
    await session.commit()
    await session.refresh(follow_up)

    message = await session.get(EmailMessage, follow_up.email_message_id)
    contact = await session.get(Contact, follow_up.contact_id) if follow_up.contact_id else None
    return _follow_up_to_response(follow_up, message, contact)


@router.delete("/{follow_up_id}")
async def delete_follow_up(
    follow_up_id: str,
    session: AsyncSession = Depends(get_session),
) -> dict:
    """
    Supprime un suivi métier.
    """
    follow_up = await session.get(EmailFollowUp, follow_up_id)
    if not follow_up:
        raise HTTPException(status_code=404, detail="Follow-up not found")

    await session.delete(follow_up)
    await session.commit()

    return {"deleted": True, "id": follow_up_id}
