"""Une conversation reprise trois semaines après (0.94, relecture du 28/12).

« Je vois Zoé demain à 14 h », écrit le 7 décembre et rejoué tel quel le 28, devenait un rendez-vous pour le 29 : rien ne
disait au modèle de quand datent les messages. Les dates vont dans la consigne, jamais dans les messages : les gardes qui
relisent les mots de la personne (dates d'un mail, sommes d'un paiement) les prendraient pour les siens."""
from __future__ import annotations

import logging
from datetime import date
from typing import Any

from app.models.entities import Message
from app.services.civil_time import date_civile_paris, heure_locale, jour_en_clair
from app.services.provenance_documents import provenance
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import col, select

logger = logging.getLogger(__name__)

#: Au-delà, les jours les plus anciens ne disent plus rien d'utile.
_JOURS = 8


async def dater_le_fil(context: Any, session: Any, conversation_id: str | None) -> None:
    """Une date illisible ne prive personne de sa réponse."""
    if not isinstance(context.system_prompt, str) or not isinstance(session, AsyncSession):
        return
    try:
        context.system_prompt += await dates_du_fil(session, conversation_id)
    except Exception:  # noqa: BLE001
        logger.warning("Dates du fil illisibles", exc_info=True)


async def dates_du_fil(session: Any, conversation_id: str | None, limite: int = 50) -> str:
    """De quel jour date chaque partie du fil ; vide quand tout a été écrit aujourd'hui."""
    if not conversation_id:
        return ""
    lignes = (await session.execute(
        select(Message).where(Message.conversation_id == conversation_id, Message.role == "user")
        .order_by(col(Message.created_at).desc(), col(Message.id).desc()).limit(limite))).scalars().all()
    aujourd_hui = date_civile_paris()
    jours: dict[date, str] = {}
    for message in reversed(lignes):
        locale = heure_locale(message.created_at)
        if locale is not None and locale.date() != aujourd_hui:
            # Un message né d'un document garde son accord : sa date suffit.
            debut = " ".join(message.content.replace("[", "(").replace("]", ")").split())[:70] if provenance(message) == "sans_document" else ""
            jours[locale.date()] = jours.get(locale.date()) or debut
    if not jours:
        return ""
    liste = "\n".join(f"- {jour_en_clair(jour)} {jour.year}" + (f", à partir de « {debut} »" if debut else "") for jour, debut in list(jours.items())[-_JOURS:])
    return ("\n\n## Cette conversation a commencé un autre jour\nDate des messages qui ne sont pas d'aujourd'hui :\n" + liste
            + "\n« Demain », « vendredi », « ce matin » s'y lisent à la date du message, jamais à celle d'aujourd'hui. Ce qui a pu changer "
              "depuis (rendez-vous, coordonnée, montant, statut) se relit avec l'outil avant d'être affirmé.")
