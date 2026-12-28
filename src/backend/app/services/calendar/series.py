"""Changer un rendez-vous répété depuis le fil. Le clic choisit la portée.

La carte retient la séance ET sa série. Pour déplacer toutes les séances,
on applique le décalage à la première dans le fuseau de la série. Recopier la
date de la séance choisie sur la première ferait perdre le début de la série.
"""

import json
from collections.abc import Awaitable, Callable
from copy import deepcopy
from dataclasses import asdict
from datetime import UTC, date, datetime, time, timedelta
from hashlib import sha256
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from ..changements import Refus
from .base_provider import CalendarEventDTO, ConflitDeVersion, UpdateEventRequest
from .caldav_provider import CalDAVProvider
from .local_provider import LocalCalendarProvider

_JOURS = ("MO", "TU", "WE", "TH", "FR", "SA", "SU")
_OUTLOOK = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
_INDISPONIBLE = "Cette série a des dates particulières. Pour la changer en entier, ouvre l’agenda d’origine."
_PERIMEE = "Le rendez-vous ou sa série a changé depuis cette carte. Vérifie l’agenda et demande une nouvelle carte."


def _version(evenement: CalendarEventDTO) -> str:
    return sha256(json.dumps(asdict(evenement), sort_keys=True, default=str).encode()).hexdigest()


def _mural(instant: date, zone: ZoneInfo) -> date:
    if isinstance(instant, datetime):
        return instant.astimezone(zone) if instant.tzinfo else instant.replace(tzinfo=zone)
    return instant


def _jour(instant: date) -> date:
    return instant.date() if isinstance(instant, datetime) else instant


def _decaler_regle(regle: str, ecart: timedelta, jours: int, zone: ZoneInfo) -> str:
    """Ne pas ajouter une séance hors règle ni rétablir un jour exclu."""
    if regle.startswith("EXDATE;TZID=Europe/Paris:"):
        dates = regle.split(":", 1)[1].split(",")
        return "EXDATE;TZID=Europe/Paris:" + ",".join(
            (datetime.strptime(d, "%Y%m%dT%H%M%S") + ecart).strftime("%Y%m%dT%H%M%S") for d in dates
        )
    if regle.startswith("EXDATE;VALUE=DATE:"):
        dates = regle.split(":", 1)[1].split(",")
        return "EXDATE;VALUE=DATE:" + ",".join(
            (datetime.strptime(d, "%Y%m%d") + timedelta(days=jours)).strftime("%Y%m%d") for d in dates
        )
    morceaux = regle.removeprefix("RRULE:").split(";")
    if not any(m in ("FREQ=DAILY", "FREQ=WEEKLY", "FREQ=MONTHLY", "FREQ=YEARLY") for m in morceaux):
        raise ValueError
    if jours and ("FREQ=MONTHLY" in morceaux or "FREQ=YEARLY" in morceaux):
        raise ValueError
    for i, morceau in enumerate(morceaux):
        nom, valeur = morceau.split("=", 1)
        if nom in ("BYHOUR", "BYMINUTE", "BYSECOND"):
            raise ValueError
        if jours and nom == "BYDAY":
            morceaux[i] = "BYDAY=" + ",".join(_JOURS[(_JOURS.index(j) + jours) % 7] for j in valeur.split(","))
        elif nom == "UNTIL":
            if len(valeur) == 8:
                limite = datetime.strptime(valeur, "%Y%m%d") + timedelta(days=jours)
                morceaux[i] = "UNTIL=" + limite.strftime("%Y%m%d")
            else:
                limite = datetime.strptime(valeur.rstrip("Z"), "%Y%m%dT%H%M%S")
                if valeur.endswith("Z"):
                    limite = limite.replace(tzinfo=UTC).astimezone(zone)
                    morceaux[i] = "UNTIL=" + (limite + ecart).astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")
                else:
                    morceaux[i] = "UNTIL=" + (limite + ecart).strftime("%Y%m%dT%H%M%S")
        elif jours and nom not in ("FREQ", "INTERVAL", "COUNT", "WKST"):
            raise ValueError
    return "RRULE:" + ";".join(morceaux)


def _decaler_outlook(regle: dict[str, Any], jours: int) -> dict[str, Any]:
    copie = deepcopy(regle)
    if not jours:
        return copie
    rythme = copie["pattern"]
    if rythme["type"] == "weekly":
        rythme["daysOfWeek"] = [_OUTLOOK[(_OUTLOOK.index(j) + jours) % 7] for j in rythme["daysOfWeek"]]
    elif rythme["type"] != "daily":
        raise ValueError
    periode = copie["range"]
    for champ in (("startDate", "endDate") if periode["type"] == "endDate" else ("startDate",)):
        periode[champ] = (date.fromisoformat(periode[champ]) + timedelta(days=jours)).isoformat()
    return copie


def _demande(
    seance: CalendarEventDTO, souche: CalendarEventDTO, valeurs: dict[str, Any], ensemble: bool,
) -> UpdateEventRequest:
    cible = souche if ensemble else seance
    demande = UpdateEventRequest(summary=valeurs.get("summary"), location=valeurs.get("location"), version_attendue=cible.version)
    zone = ZoneInfo(souche.timezone)
    demande.timezone = souche.timezone
    if "start_datetime" in valeurs:
        demande.start = datetime.fromisoformat(valeurs["start_datetime"]).astimezone(zone)
        demande.end = datetime.fromisoformat(valeurs["end_datetime"]).astimezone(zone)
        demande.all_day = False
    elif "start_date" in valeurs:
        demande.start = date.fromisoformat(valeurs["start_date"])
        demande.end = date.fromisoformat(valeurs["end_date"])
        demande.all_day = True
    else:
        return demande
    if not seance.start or not souche.start or seance.all_day != demande.all_day or souche.all_day != demande.all_day:
        raise ValueError
    if demande.end < demande.start or (not demande.all_day and demande.end == demande.start):
        raise ValueError
    if not ensemble:
        return demande
    origine = _mural(seance.start, zone)
    premier = _mural(souche.start, zone)
    if souche.exceptions or (isinstance(origine, datetime) and isinstance(premier, datetime) and origine.time() != premier.time()):
        raise ValueError
    ecart = demande.start - origine
    jours = (_jour(demande.start) - _jour(origine)).days
    demande.end = premier + ecart + (demande.end - demande.start)
    demande.start = premier + ecart
    if souche.regle_outlook:
        demande.regle_outlook = _decaler_outlook(souche.regle_outlook, jours)
    elif souche.recurrence:
        regles = [_decaler_regle(r, ecart, jours, zone) for r in souche.recurrence]
        if regles != souche.recurrence:
            demande.recurrence = regles
    else:
        raise ValueError
    return demande


async def _parent(fournisseur: Any, agenda: str, parent: str) -> CalendarEventDTO:
    souche: CalendarEventDTO = await fournisseur.get_event(agenda, parent)
    if (souche.id != parent or souche.recurring_event_id or not souche.start or souche.status == "cancelled"
            or not (souche.recurrence or souche.regle_outlook)):
        raise Refus(_PERIMEE)
    return souche


async def preparer(
    fournisseur: Any, agenda: str, seance: CalendarEventDTO, valeurs: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, str]]:
    if not seance.recurring_event_id or not seance.start:
        raise Refus(_PERIMEE)
    try:
        souche = await _parent(fournisseur, agenda, seance.recurring_event_id)
        _demande(seance, souche, valeurs, False)
    except Exception as exc:
        raise Refus("Impossible de vérifier cette séance. Ouvre l’agenda d’origine pour la modifier.") from exc
    empreinte = {
        "agenda": agenda, "id": seance.id, "parent": souche.id, "jour": _jour(seance.start).isoformat(),
        "seance": _version(seance), "souche": _version(souche),
    }
    try:
        _demande(seance, souche, valeurs, True)
    except (ValueError, KeyError, TypeError, OverflowError, ZoneInfoNotFoundError):
        return empreinte, {"limite": _INDISPONIBLE}
    texte = "Toute la série, dates passées comprises."
    if any(r.startswith("EXDATE") for r in souche.recurrence or []):
        texte += " Les dates traitées séparément restent à part."
    if souche.attendees:
        texte += f" L’agenda peut prévenir les participants de la série ({len(souche.attendees)})."
    if not seance.all_day:
        texte += f" Les heures de la série suivent le fuseau {souche.timezone}."
    return empreinte, {"ensemble": texte}


async def _relire(
    fournisseur: Any, agenda: str, repere: dict[str, Any],
) -> tuple[CalendarEventDTO, CalendarEventDTO]:
    if agenda != repere["agenda"]:
        raise Refus(_PERIMEE)
    souche = await _parent(fournisseur, agenda, repere["parent"])
    if _version(souche) != repere["souche"]:
        raise Refus(_PERIMEE)
    # Refaire la même lecture que la carte. Ni une occurrence locale, ni un
    # RECURRENCE-ID CalDAV ne sont des identifiants de ressource consultables.
    debut = datetime.combine(date.fromisoformat(repere["jour"]), time.min, tzinfo=UTC)
    options = {"expand_recurring": True, "project_id": repere.get("dossier")} if isinstance(fournisseur, LocalCalendarProvider) else {}
    seances, _ = await fournisseur.list_events(
        calendar_id=agenda, time_min=debut - timedelta(days=1), time_max=debut + timedelta(days=2),
        max_results=250, **options,
    )
    trouvees = [e for e in seances if e.id == repere["id"] and e.recurring_event_id == souche.id and _version(e) == repere["seance"]]
    if len(trouvees) != 1:
        raise Refus(_PERIMEE)
    return trouvees[0], souche


async def appliquer(
    fournisseur: Any, agenda: str, repere: dict[str, Any], valeurs: dict[str, Any], carte: dict[str, Any],
    verifier_destination: Callable[[], Awaitable[None]],
) -> str:
    if carte.get("geste") == "annuler" and isinstance(fournisseur, LocalCalendarProvider):
        # La séance s'en va, la série reste. Aucune portée à choisir : rien n'efface toute une série d'ici.
        try:
            seance, souche = await _relire(fournisseur, agenda, repere)
            await verifier_destination()
            await fournisseur.modifier_serie(agenda, souche, seance, None, False)
        except ConflitDeVersion as exc:
            raise Refus(_PERIMEE) from exc
        return f'{carte["element"]} : supprimé pour ce jour seulement, {carte["avant"]}. Les autres dates restent.'
    portee = carte.get("_portee_rendez_vous")
    ensemble = portee == "serie"
    if carte.get("geste") != "modifier" or (portee != "jour" and not (ensemble and carte.get("_choix_serie", {}).get("ensemble"))):
        raise Refus("Choisis ce jour seulement ou toute la série sur la carte.")
    try:
        seance, souche = await _relire(fournisseur, agenda, repere)
        demande = _demande(seance, souche, valeurs, ensemble)
    except Exception as exc:
        raise Refus(_PERIMEE) from exc
    await verifier_destination()
    try:
        if isinstance(fournisseur, (LocalCalendarProvider, CalDAVProvider)):
            await fournisseur.modifier_serie(agenda, souche, seance, demande, ensemble)
        else:
            cible = souche if ensemble else seance
            if not demande.version_attendue or (not ensemble and cible.id == souche.id):
                raise Refus("La version du rendez-vous est inconnue. Vérifie dans l’agenda d’origine.")
            await fournisseur.update_event(agenda, cible.id, demande)
    except ConflitDeVersion as exc:
        raise Refus(_PERIMEE) from exc
    except Refus:
        raise
    except Exception as exc:
        raise Refus("Changement non confirmé. Vérifie l’agenda avant de réessayer.") from exc
    precision = "toute la série" if ensemble else "ce jour seulement"
    return f'{carte["element"]} modifié pour {precision} ({carte["apres"]}).'
