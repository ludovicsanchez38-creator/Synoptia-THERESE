"""Lecture locale de l’agenda choisi pour THÉRÈSE Bot."""

import asyncio
import json
from datetime import UTC, date, datetime, time, timedelta
from typing import Literal, cast
from uuid import NAMESPACE_URL, uuid5

from app.models.entities import Calendar, CalendarEvent
from app.services.calendar.base_provider import CalendarEventDTO, allday_end_to_wire, id_occurrence
from app.services.calendar.local_provider import _occurrences_locales
from app.services.civil_time import PARIS
from app.services.integration_bot import ErreurBot, identifiant_valide
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import col, select

_PLAFOND = 50
_MAX_A_LIRE = 300


class EvenementBot(BaseModel):
    id: str
    calendrier_id: str
    titre: str
    debut: str
    fin: str
    journee: bool
    statut: str


class ResultatAgenda(BaseModel):
    evenements: list[EvenementBot]
    tronque: bool


def identifiant_calendrier_bot(identifiant: str) -> str:
    return "calendrier:" + uuid5(NAMESPACE_URL, "therese-bot/calendrier/" + identifiant).hex


def _convertir(evenement: CalendarEvent, developper: bool) -> CalendarEventDTO:
    debut: datetime | date
    fin: datetime | date
    if evenement.all_day and evenement.start_date:
        debut = date.fromisoformat(evenement.start_date)
        fin = date.fromisoformat(evenement.end_date) if evenement.end_date else debut
    elif not evenement.all_day and evenement.start_datetime_utc and evenement.end_datetime_utc:
        debut = evenement.start_datetime_utc.replace(tzinfo=UTC)
        fin = evenement.end_datetime_utc.replace(tzinfo=UTC)
    elif not evenement.all_day and evenement.start_datetime:
        debut = evenement.start_datetime
        fin = evenement.end_datetime or debut
    else:
        raise ValueError("Date de début absente.")
    regles = json.loads(evenement.recurrence) if developper and evenement.recurrence else None
    if regles is not None and (not isinstance(regles, list) or not all(isinstance(regle, str) for regle in regles)):
        raise ValueError("Récurrence illisible.")
    return CalendarEventDTO(
        id=evenement.id, calendar_id=evenement.calendar_id, summary=evenement.summary,
        start=debut, end=max(debut, fin), all_day=evenement.all_day, recurrence=regles,
        status=cast(Literal["confirmed", "tentative", "cancelled"], evenement.status),
    )


def _minuit(jour: date) -> datetime:
    return datetime.combine(jour, time.min)


def _dans_fenetre(evt: CalendarEventDTO, debut: date, fin: date) -> EvenementBot | None:
    if isinstance(evt.start, datetime) and isinstance(evt.end, datetime):
        borne_debut, borne_fin = _minuit(debut), _minuit(fin)
        if evt.start.tzinfo is not None:
            borne_debut = borne_debut.replace(tzinfo=PARIS).astimezone(UTC)
            borne_fin = borne_fin.replace(tzinfo=PARIS).astimezone(UTC)
            heure_debut, heure_fin = evt.start.astimezone(PARIS), evt.end.astimezone(PARIS)
        else:
            heure_debut = evt.start.replace(tzinfo=PARIS)
            heure_fin = evt.end.replace(tzinfo=PARIS)
        if evt.start >= borne_fin or (evt.start < borne_debut and evt.end <= borne_debut):
            return None
        date_debut, date_fin = heure_debut.isoformat(), heure_fin.isoformat()
    elif evt.start is not None and evt.end is not None:
        if evt.start >= fin or evt.end < debut:
            return None
        date_debut = evt.start.isoformat()
        date_fin = allday_end_to_wire(evt.end).isoformat()
    else:
        return None
    identifiant = evt.id
    if evt.recurring_event_id or not identifiant_valide(identifiant):
        identifiant = id_occurrence(evt.id, evt.calendar_id + ":" + date_debut)
    return EvenementBot(
        id=identifiant, calendrier_id=identifiant_calendrier_bot(evt.calendar_id), titre=evt.summary,
        debut=date_debut, fin=date_fin, journee=evt.all_day, statut=evt.status,
    )


async def lire_agenda_accorde(
    session: AsyncSession, calendriers: list[str], debut: date, fin: date,
) -> ResultatAgenda:
    disponibles = await session.execute(select(col(Calendar.id), col(Calendar.provider), col(Calendar.synced_at)))
    accords = set(calendriers)
    sources = [(id, fournisseur, synchro) for id, fournisseur, synchro in disponibles
               if identifiant_calendrier_bot(id) in accords]
    locaux = [id for id, fournisseur, _ in sources if fournisseur == "local"]
    externes = [id for id, fournisseur, _ in sources if fournisseur != "local"]
    if not locaux and not any(synchro for _, _, synchro in sources):
        existe = await session.scalar(select(col(CalendarEvent.id)).where(
            col(CalendarEvent.calendar_id).in_(externes), col(CalendarEvent.project_id).is_(None),
        ).limit(1))
        if existe is None:
            raise ErreurBot(503, "AGENDA_INDISPONIBLE", "Aucun calendrier autorisé n’est disponible localement.")

    jour_debut, jour_fin = debut.isoformat(), fin.isoformat()
    avant_fin = (col(CalendarEvent.start_date) < jour_fin) | (col(CalendarEvent.start_datetime) < _minuit(fin))
    apres_debut = (
        (col(CalendarEvent.start_date) >= jour_debut) | (col(CalendarEvent.end_date) >= jour_debut)
        | (col(CalendarEvent.start_datetime) >= _minuit(debut)) | (col(CalendarEvent.end_datetime) > _minuit(debut))
    )
    serie_locale = col(CalendarEvent.calendar_id).in_(locaux) & col(CalendarEvent.recurrence).is_not(None)
    lignes = (await session.scalars(select(CalendarEvent).where(
        col(CalendarEvent.calendar_id).in_(locaux + externes),
        col(CalendarEvent.project_id).is_(None), avant_fin, (apres_debut | serie_locale),
    ).order_by(col(CalendarEvent.start_datetime), col(CalendarEvent.start_date), col(CalendarEvent.id))
        .limit(_MAX_A_LIRE + 1))).all()

    # La présence d’un cache fournisseur ne prouve pas la couverture de cette période.
    partiel = bool(externes) or len(sources) < len(accords) or len(lignes) > _MAX_A_LIRE
    evenements = []
    for ligne in lignes[:_MAX_A_LIRE]:
        try:
            dto = _convertir(ligne, ligne.calendar_id in locaux)
            occurrences = [dto]
            if dto.recurrence and dto.start is not None and dto.end is not None:
                duree = dto.end - dto.start
                recul = min(duree.days + 1, (debut - date.min).days)
                occurrences = await asyncio.to_thread(
                    _occurrences_locales, dto, _minuit(debut - timedelta(days=recul)), _minuit(fin), _PLAFOND + 1,
                )
                partiel = partiel or len(occurrences) > _PLAFOND
            for occurrence in occurrences:
                projection = _dans_fenetre(occurrence, debut, fin)
                if projection is not None:
                    evenements.append(projection)
        except (ValueError, TypeError, OverflowError):
            partiel = True

    evenements.sort(key=lambda e: (e.debut, e.calendrier_id, e.id))
    return ResultatAgenda(evenements=evenements[:_PLAFOND], tronque=partiel or len(evenements) > _PLAFOND)
