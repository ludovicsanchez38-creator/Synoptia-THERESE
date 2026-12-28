"""Les rendez-vous d'une période, séries comprises : l'accueil, le point du matin et la semaine lisent la même chose que l'écran Agenda.

Ils lisaient les lignes de la base. Une série importée n'y a que sa première date : « Yoga » tous les lundis ne se montrait
jamais le lundi, la séance déplacée restait à son ancienne heure, et un salon de trois jours disparaissait dès le deuxième.
"""

import asyncio
import logging
from datetime import date, datetime, time
from typing import Any

from app.models.entities import CalendarEvent
from app.services.calendar.base_provider import CalendarEventDTO, id_occurrence
from app.services.calendar.local_provider import LocalCalendarProvider, _occurrences_locales
from app.services.origines_documentaires import noter_lecture
from sqlalchemy import and_, or_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import col

logger = logging.getLogger(__name__)
#: Une série toutes les cinq minutes ne remplit pas l'accueil à elle seule.
SEANCES_AU_PLUS = 50


def _a_sa_date(ligne: CalendarEvent, seance: CalendarEventDTO) -> CalendarEvent:
    """La séance, avec l'identifiant que l'écran Agenda lui donne. Une copie hors de la session : rien ne s'écrit."""
    assert seance.start is not None
    dates: dict[str, Any] = {"start_datetime": seance.start, "end_datetime": seance.end}
    if seance.all_day:
        dates = {"start_date": seance.start.isoformat(), "end_date": seance.end.isoformat() if seance.end else None}
    return CalendarEvent(**{**ligne.model_dump(), **dates, "id": id_occurrence(ligne.id, seance.start.isoformat())})


async def rendez_vous_de_la_periode(
    session: AsyncSession, rendez_vous: Any, premier: date, apres: date, *, a_commencer: bool = False,
) -> list[CalendarEvent]:
    """Les rendez-vous qui touchent ces jours, `apres` non compris, même commencés avant.

    `rendez_vous` : la sélection de départ, `select(CalendarEvent)` pour tous. `a_commencer` : seulement ceux qui commencent dans la période, et une séance par série, la prochaine."""
    debut, fin = datetime.combine(premier, time.min), datetime.combine(apres, time.min)
    lignes = (await session.execute(rendez_vous.where(
        CalendarEvent.status != "cancelled",
        or_(
            and_(col(CalendarEvent.start_datetime) < fin,
                 or_(col(CalendarEvent.start_datetime) >= debut, col(CalendarEvent.end_datetime) > debut)),
            and_(col(CalendarEvent.all_day).is_(True), col(CalendarEvent.start_date) < apres.isoformat(),
                 or_(col(CalendarEvent.start_date) >= premier.isoformat(), col(CalendarEvent.end_date) >= premier.isoformat(),
                     col(CalendarEvent.end_date).is_(None))),
            and_(col(CalendarEvent.recurrence).is_not(None), col(CalendarEvent.recurrence) != "[]"),
        ),
    ).order_by(col(CalendarEvent.start_datetime), col(CalendarEvent.start_date), col(CalendarEvent.id)))).scalars().all()
    noter_lecture("event", [ligne.id for ligne in lignes])

    def commence(ligne: CalendarEvent) -> bool:
        if ligne.start_datetime is not None:
            dedans: bool = debut <= ligne.start_datetime < fin
            return dedans
        return premier.isoformat() <= (ligne.start_date or "") < apres.isoformat()

    agenda = LocalCalendarProvider(session)
    trouves: list[CalendarEvent] = []
    for ligne in lignes:
        souche = agenda._event_to_dto(ligne)
        seances = [ligne]
        if souche.recurrence:
            try:
                seances = [_a_sa_date(ligne, s) for s in await asyncio.to_thread(_occurrences_locales, souche, debut, fin, SEANCES_AU_PLUS)
                           if s.start is not None]
            except Exception as exc:
                # Règle illisible : la ligne se montre à sa propre date, comme avant.
                logger.warning("Série illisible : %s (%s)", ligne.id, type(exc).__name__)
                seances = [ligne] if commence(ligne) else []
        if a_commencer:
            seances = [s for s in seances if commence(s)]
            seances = seances[:1] if souche.recurrence else seances
        trouves += seances
    return sorted(trouves, key=lambda ev: (ev.start_datetime.isoformat() if ev.start_datetime else ev.start_date or "", ev.id))
