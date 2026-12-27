"""Agenda Outlook via Microsoft Graph, avec les dates civiles de THÉRÈSE."""

import re
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from uuid import uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.services.civil_time import PARIS
from app.services.microsoft_graph import MicrosoftGraph, segment_graph
from bs4 import BeautifulSoup
from fastapi import HTTPException

from .base_provider import (
    CalendarDTO,
    CalendarEventDTO,
    CalendarProvider,
    ConflitDeVersion,
    CreateEventRequest,
    UpdateEventRequest,
    allday_end_from_wire,
    allday_end_to_wire,
)

_PREFERENCE_TEXTE = 'outlook.body-content-type="text"'
_FUSEAUX_COURANTS = {"Romance Standard Time": "Europe/Paris"}
_CALENDRIERS = "/me/calendars"


def _chemin_agenda(calendrier: str) -> str:
    return "/me/calendar" if calendrier == "primary" else f"{_CALENDRIERS}/{segment_graph(calendrier)}"


def _date_graph(valeur: dict[str, Any]) -> datetime:
    try:
        instant = datetime.fromisoformat(valeur["dateTime"])
        if instant.tzinfo is None:
            fuseau = valeur["timeZone"]
            instant = instant.replace(tzinfo=ZoneInfo(_FUSEAUX_COURANTS.get(fuseau, fuseau)))
        return instant
    except (KeyError, TypeError, ValueError) as exc:
        raise HTTPException(502, "Microsoft Graph a renvoyé un horaire illisible.") from exc


def _instant(valeur: datetime, fuseau: str) -> datetime:
    if valeur.tzinfo is None:
        valeur = valeur.replace(tzinfo=ZoneInfo(fuseau))
    return valeur.astimezone(UTC)


def _horaires(debut: date, fin: date, journee: bool, fuseau: str) -> dict[str, Any]:
    debut_graph: datetime
    fin_graph: datetime
    if journee and not isinstance(debut, datetime) and not isinstance(fin, datetime):
        if fin < debut:
            raise HTTPException(400, "La date de fin ne peut pas précéder la date de début.")
        debut_graph = datetime.combine(debut, time.min)
        fin_graph = datetime.combine(allday_end_to_wire(fin), time.min)
    elif not journee and isinstance(debut, datetime) and isinstance(fin, datetime):
        debut_graph = _instant(debut, fuseau).replace(tzinfo=None)
        fin_graph = _instant(fin, fuseau).replace(tzinfo=None)
        if fin_graph <= debut_graph:
            raise HTTPException(400, "La fin de l’événement doit être après son début.")
    else:
        raise HTTPException(400, "Renseigne ensemble le début et la fin du même type.")
    fuseau_graph = fuseau if journee else "UTC"
    return {
        "isAllDay": journee,
        "start": {"dateTime": debut_graph.isoformat(), "timeZone": fuseau_graph},
        "end": {"dateTime": fin_graph.isoformat(), "timeZone": fuseau_graph},
    }


def _participants(adresses: list[str]) -> list[dict[str, Any]]:
    return [{"emailAddress": {"address": adresse}, "type": "required"} for adresse in adresses]


def _rappel(minutes: list[int]) -> dict[str, Any]:
    return {"isReminderOn": True, "reminderMinutesBeforeStart": minutes[0]} if minutes else {"isReminderOn": False}


def _agenda(donnees: dict[str, Any]) -> CalendarDTO:
    return CalendarDTO(
        id=donnees["id"], name=donnees.get("name") or "Agenda Outlook",
        is_primary=donnees.get("isDefaultCalendar") is True,
        color=donnees.get("hexColor"), provider="microsoft", remote_id=donnees["id"],
    )


class MicrosoftCalendarProvider(CalendarProvider):
    """Traduit les opérations de l'agenda en appels à la boîte autorisée."""

    def __init__(self, access_token: str) -> None:
        self._graph = MicrosoftGraph(access_token)

    @property
    def provider_name(self) -> str:
        return "microsoft"

    @property
    def supports_attendees(self) -> bool:
        return True

    @property
    def supports_reminders(self) -> bool:
        return True

    @property
    def supports_recurrence(self) -> bool:
        # calendarView étend les séries Outlook. L'édition de la règle RRULE
        # n'est pas proposée par le formulaire de THÉRÈSE.
        return False

    async def list_calendars(self) -> list[CalendarDTO]:
        return [_agenda(donnees) async for donnees in self._graph.collection(_CALENDRIERS)]

    async def get_calendar(self, calendar_id: str) -> CalendarDTO:
        return _agenda(await self._graph.objet("GET", _chemin_agenda(calendar_id)))

    async def create_calendar(
        self, name: str, description: str | None = None,
        timezone: str = "Europe/Paris", color: str | None = None,
    ) -> CalendarDTO:
        return _agenda(await self._graph.objet("POST", _CALENDRIERS, corps={"name": name}))

    async def update_calendar(
        self, calendar_id: str, name: str | None = None, description: str | None = None,
        timezone: str | None = None, color: str | None = None,
    ) -> CalendarDTO:
        if name is None:
            return await self.get_calendar(calendar_id)
        return _agenda(await self._graph.objet("PATCH", _chemin_agenda(calendar_id), corps={"name": name}))

    async def delete_calendar(self, calendar_id: str) -> None:
        await self._graph.requete("DELETE", _chemin_agenda(calendar_id))

    async def _journee_civile(
        self, calendar_id: str, donnees: dict[str, Any],
    ) -> tuple[date, date]:
        debut = datetime.fromisoformat(donnees["start"]["dateTime"])
        fin = datetime.fromisoformat(donnees["end"]["dateTime"])
        origine = donnees.get("originalStartTimeZone")
        # Graph rend par défaut les bornes en UTC. Une journée d'Outlook
        # commence à minuit dans son fuseau d'origine, même en été.
        if (debut.time() != time.min or fin.time() != time.min) and origine:
            try:
                zone = ZoneInfo(_FUSEAUX_COURANTS.get(origine, origine))
            except ZoneInfoNotFoundError:
                # Exchange connaît ses propres libellés de fuseau Windows.
                # Son nouvel affichage donne directement les dates civiles.
                if not re.fullmatch(r"[a-zA-Z0-9 _+./()\-]{1,100}", origine):
                    raise HTTPException(502, "Le fuseau de cette journée Outlook est illisible.") from None
                local = await self._graph.objet(
                    "GET", f"{_chemin_agenda(calendar_id)}/events/{segment_graph(donnees['id'])}",
                    preference=f'outlook.timezone="{origine}"',
                )
                return (date.fromisoformat(local["start"]["dateTime"][:10]),
                        date.fromisoformat(local["end"]["dateTime"][:10]))
            debut = (debut.replace(tzinfo=UTC) if debut.tzinfo is None else debut).astimezone(zone)
            fin = (fin.replace(tzinfo=UTC) if fin.tzinfo is None else fin).astimezone(zone)
        return debut.date(), fin.date()

    async def _evenement(self, calendar_id: str, donnees: dict[str, Any]) -> CalendarEventDTO:
        journee = donnees.get("isAllDay") is True
        debut: date
        fin: date
        if journee:
            debut, fin_exclue = await self._journee_civile(calendar_id, donnees)
            fin = allday_end_from_wire(debut, fin_exclue)
        else:
            debut, fin = _date_graph(donnees["start"]), _date_graph(donnees["end"])
        corps = donnees.get("body") or {}
        description = corps.get("content", "")
        if corps.get("contentType", "").lower() == "html":
            description = BeautifulSoup(description, "html.parser").get_text("\n", strip=True)
        invites = [
            adresse for invite in donnees.get("attendees", [])
            if (adresse := invite.get("emailAddress", {}).get("address"))
        ]
        return CalendarEventDTO(
            id=donnees["id"], remote_id=donnees["id"], calendar_id=calendar_id,
            summary=donnees.get("subject") or "(Sans titre)", description=description or None,
            location=(donnees.get("location") or {}).get("displayName"),
            start=debut, end=fin, all_day=journee, attendees=invites,
            organizer=(donnees.get("organizer") or {}).get("emailAddress", {}).get("address"),
            recurring_event_id=donnees.get("seriesMasterId") or None,
            version=donnees.get("@odata.etag"), regle_outlook=donnees.get("recurrence"),
            timezone=_FUSEAUX_COURANTS.get(donnees.get("originalStartTimeZone", ""), donnees.get("originalStartTimeZone") or "UTC"),
            status="cancelled" if donnees.get("isCancelled") else (
                "tentative" if donnees.get("showAs") == "tentative" else "confirmed"
            ),
            reminders=[donnees.get("reminderMinutesBeforeStart", 30)] if donnees.get("isReminderOn") else [],
        )

    async def list_events(
        self, calendar_id: str, time_min: datetime | None = None, time_max: datetime | None = None,
        max_results: int = 100, page_token: str | None = None,
    ) -> tuple[list[CalendarEventDTO], str | None]:
        # calendarView matérialise les occurrences, contrairement à /events.
        debut = time_min or (time_max - timedelta(days=30) if time_max else datetime.now(UTC))
        fin = time_max or debut + timedelta(days=30)
        debut = debut if debut.tzinfo is not None else debut.replace(tzinfo=PARIS)
        fin = fin if fin.tzinfo is not None else fin.replace(tzinfo=PARIS)
        chemin = f"{_chemin_agenda(calendar_id)}/calendarView"
        params = {
            "startDateTime": debut.isoformat(), "endDateTime": fin.isoformat(), "$top": str(max_results),
            "$select": (
                "id,subject,body,location,start,end,isAllDay,originalStartTimeZone,"
                "attendees,organizer,seriesMasterId,isCancelled,showAs,isReminderOn,reminderMinutesBeforeStart"
            ),
        }
        donnees = await self._graph.objet(
            "GET", chemin, params=None if page_token else params, page=page_token, preference=_PREFERENCE_TEXTE,
        )
        evenements = [await self._evenement(calendar_id, evt) for evt in self._graph.elements(donnees)]
        return evenements, donnees.get("@odata.nextLink")

    async def get_event(self, calendar_id: str, event_id: str) -> CalendarEventDTO:
        chemin = f"{_chemin_agenda(calendar_id)}/events/{segment_graph(event_id)}"
        donnees = await self._graph.objet("GET", chemin, preference=_PREFERENCE_TEXTE)
        return await self._evenement(calendar_id, donnees)

    async def create_event(self, request: CreateEventRequest) -> CalendarEventDTO:
        if request.recurrence:
            raise HTTPException(422, "Crée la série récurrente depuis Outlook.")
        corps = {
            "subject": request.summary,
            **_horaires(request.start, request.end, request.all_day, request.timezone),
            "transactionId": str(uuid4()),
            "attendees": _participants(request.attendees),
            **_rappel(request.reminders),
        }
        if request.description:
            corps["body"] = {"contentType": "text", "content": request.description}
        if request.location:
            corps["location"] = {"displayName": request.location}
        chemin = f"{_chemin_agenda(request.calendar_id)}/events"
        try:
            donnees = await self._graph.objet("POST", chemin, corps=corps, preference=_PREFERENCE_TEXTE)
        except HTTPException as exc:
            if exc.status_code == 502:
                raise HTTPException(
                    502, "Création Outlook à vérifier. Recharge l’agenda avant de réessayer.",
                ) from exc
            raise
        return await self._evenement(request.calendar_id, donnees)

    async def update_event(
        self, calendar_id: str, event_id: str, request: UpdateEventRequest,
    ) -> CalendarEventDTO:
        if request.recurrence is not None:
            raise HTTPException(422, "Modifie la règle de récurrence depuis Outlook.")
        chemin = f"{_chemin_agenda(calendar_id)}/events/{segment_graph(event_id)}"
        avant = await self._graph.objet("GET", chemin, preference=_PREFERENCE_TEXTE)
        if request.version_attendue and avant.get("@odata.etag") != request.version_attendue:
            raise ConflitDeVersion
        actuel = await self._evenement(calendar_id, avant)
        corps: dict[str, Any] = {}
        if request.summary is not None and request.summary != actuel.summary:
            corps["subject"] = request.summary
        if request.description is not None and request.description != (actuel.description or ""):
            if avant.get("isOnlineMeeting"):
                raise HTTPException(422, "Modifie la description de cette réunion en ligne dans Outlook pour conserver son lien.")
            corps["body"] = {"contentType": "text", "content": request.description}
        if request.location is not None and request.location != (actuel.location or ""):
            corps["location"] = {"displayName": request.location}
        if request.attendees is not None and set(request.attendees) != set(actuel.attendees):
            par_adresse = {
                invite["emailAddress"]["address"]: {
                    "emailAddress": invite["emailAddress"], "type": invite.get("type", "required"),
                }
                for invite in avant.get("attendees", [])
                if invite.get("emailAddress", {}).get("address")
            }
            corps["attendees"] = [
                par_adresse.get(invite["emailAddress"]["address"], invite)
                for invite in _participants(request.attendees)
            ]
        if request.reminders is not None and request.reminders != actuel.reminders:
            corps.update(_rappel(request.reminders))
        if request.status is not None and request.status != actuel.status:
            if request.status == "cancelled":
                raise HTTPException(422, "Utilise la suppression dans Agenda ou l’annulation dans Outlook.")
            corps["showAs"] = "tentative" if request.status == "tentative" else "busy"
        if request.start is not None or request.end is not None or request.all_day is not None:
            debut = request.start if request.start is not None else actuel.start
            fin = request.end if request.end is not None else actuel.end
            journee = request.all_day if request.all_day is not None else actuel.all_day
            fuseau = request.timezone or "Europe/Paris"
            if debut is None or fin is None:
                raise HTTPException(400, "Renseigne le début et la fin de l’événement.")
            origine = avant.get("originalStartTimeZone")
            if journee and actuel.all_day and origine and not origine.startswith("tzone://"):
                fuseau = origine
            horaires = _horaires(debut, fin, journee, fuseau)
            if actuel.start is None or actuel.end is None or horaires != _horaires(
                actuel.start, actuel.end, actuel.all_day, fuseau
            ):
                corps.update(horaires)
        if request.regle_outlook:
            # La série suit son horloge civile, y compris au changement d’heure.
            if not actuel.regle_outlook:
                raise ConflitDeVersion
            if request.regle_outlook != actuel.regle_outlook:
                corps["recurrence"] = request.regle_outlook
            if isinstance(request.start, datetime) and isinstance(request.end, datetime):
                for cle, instant in (("start", request.start), ("end", request.end)):
                    corps[cle] = {"dateTime": instant.replace(tzinfo=None).isoformat(), "timeZone": actuel.timezone}
        if not corps:
            return actuel
        try:
            apres = await self._graph.objet(
                "PATCH", chemin, corps=corps, preference=_PREFERENCE_TEXTE, version=avant.get("@odata.etag"),
            )
        except HTTPException as exc:
            if exc.status_code == 412:
                raise ConflitDeVersion from exc
            raise
        return await self._evenement(calendar_id, apres)

    async def delete_event(self, calendar_id: str, event_id: str) -> None:
        chemin = f"{_chemin_agenda(calendar_id)}/events/{segment_graph(event_id)}"
        await self._graph.requete("DELETE", chemin)
