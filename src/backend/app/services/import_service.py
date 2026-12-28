"""
THÉRÈSE v2 - Import Service (ICS + VCard)

Parse et importe des fichiers .ics (calendrier) et .vcf (contacts).
"""

import logging
from datetime import UTC, datetime, timedelta
from typing import Any

import vobject
from app.services.calendar.base_provider import allday_end_from_wire
from app.services.civil_time import PARIS
from app.services.crm_import import _sanitize_field
from icalendar import Calendar

logger = logging.getLogger(__name__)
_HORAIRES_SERIE_INCOMPATIBLES = "L’agenda local ne peut pas conserver les horaires de cette série."


class InvitationICSInvalide(ValueError):
    """Un fichier iCalendar lisible qui ne correspond pas à une invitation importable."""

    def __init__(self, message_pour_ecran: str) -> None:
        super().__init__(message_pour_ecran)
        self.message_pour_ecran = message_pour_ecran


def _heure_murale_ics(valeur: datetime, *, invitation: bool) -> datetime:
    if valeur.tzinfo is None:
        return valeur
    # Le passage par UTC normalise aussi une heure située dans le saut de mars à Paris.
    mural = valeur.astimezone(UTC).astimezone(PARIS)
    if invitation and mural.fold:
        raise InvitationICSInvalide(
            "L’agenda local ne peut pas conserver la seconde occurrence de cette heure d’hiver."
        )
    return mural.replace(tzinfo=None)


def _seance_visee(component: Any) -> str:
    """La date d'origine de la séance que cette entrée remplace (RECURRENCE-ID), à l'heure de Paris. Vide pour un rendez-vous ordinaire."""
    origine = component.get("recurrence-id")
    if origine is None:
        return ""
    if not isinstance(origine.dt, datetime):
        return str(origine.dt.strftime("%Y%m%d"))
    return str(_heure_murale_ics(origine.dt, invitation=False).strftime("%Y%m%dT%H%M%S"))


def parse_ics(content: bytes, *, invitation: bool = False) -> list[dict]:
    """
    Parse un fichier .ics et retourne une liste d'événements.

    Returns:
        Liste de dicts avec les champs : summary, description, location,
        start, end, all_day, attendees, recurrence, status
    """
    cal = Calendar.from_ical(content)
    composants = cal.walk("VEVENT")
    if invitation:
        if str(cal.get("method", "")).upper() not in ("", "REQUEST", "PUBLISH"):
            raise InvitationICSInvalide("Ce message iCal n’est pas une invitation à ajouter.")
        if len(composants) != 1 or composants[0].get("recurrence-id"):
            raise InvitationICSInvalide("Ce fichier doit décrire un rendez-vous ou une série entière.")
        evenement = composants[0]
        if str(evenement.get("status", "")).upper() == "CANCELLED":
            raise InvitationICSInvalide("Ce rendez-vous a été annulé.")
        if not str(evenement.get("uid", "")).strip() or not evenement.get("dtstart"):
            raise InvitationICSInvalide("Cette invitation ne contient pas d’identifiant ou de date de début.")
    events = []

    for component in composants:
        dtstart = component.get("dtstart")
        dtend = component.get("dtend")

        if not dtstart:
            continue

        if invitation and any(
            propriete is not None and propriete.params.get("TZID")
            and isinstance(propriete.dt, datetime) and propriete.dt.tzinfo is None
            for propriete in (dtstart, dtend)
        ):
            raise InvitationICSInvalide("Cette invitation indique un fuseau horaire inconnu.")

        start_dt = dtstart.dt
        rrule = component.get("rrule")
        if invitation and rrule and isinstance(start_dt, datetime) and start_dt.tzinfo not in (None, PARIS):
            # Le développement des RRULE locales se fait à l'heure civile de Paris.
            raise InvitationICSInvalide(_HORAIRES_SERIE_INCOMPATIBLES)
        duree = component.decoded("duration", None)
        end_dt = start_dt
        if dtend:
            end_dt = dtend.dt
        elif duree is not None:
            if invitation and isinstance(start_dt, datetime) and start_dt.tzinfo is not None:
                # Les jours sont civils. Les heures et minutes écoulées se calculent sur l'instant.
                jours = timedelta(days=duree.days)
                end_dt = (start_dt + jours).astimezone(UTC) + (duree - jours)
            else:
                end_dt = start_dt + duree
        all_day = not hasattr(start_dt, "hour")
        if invitation and (
            (dtend and duree is not None)
            or (duree is not None and (duree <= timedelta(0) or (all_day and duree.seconds)))
            or (hasattr(end_dt, "hour") == all_day)
            or (end_dt < start_dt)
            or (dtend and end_dt == start_dt)
        ):
            raise InvitationICSInvalide("Les dates de cette invitation sont incohérentes.")

        # Convertir en datetime si c'est une date
        if all_day:
            # BUG-144 (F4 revue) : DTEND est EXCLUSIF dans ICS (RFC 5545),
            # l'app stocke une fin INCLUSIVE. Sans DTEND, l'événement dure
            # un seul jour (end_dt retombe déjà sur start_dt).
            if dtend is not None or duree is not None:
                end_dt = allday_end_from_wire(start_dt, end_dt)
            start_str = start_dt.isoformat()
            end_str = end_dt.isoformat()
        else:
            # B-1486 : l'agenda local range une heure murale de Paris sans
            # fuseau (B-275), et SQLite jette le décalage. Un instant daté
            # (Z ou TZID) est donc ramené à Paris ; une heure flottante
            # (RFC 5545 : l'heure du lieu) reste telle quelle.
            debut_mural = _heure_murale_ics(start_dt, invitation=invitation)
            fin_murale = _heure_murale_ics(end_dt, invitation=invitation)
            if invitation and rrule and start_dt.tzinfo is not None:
                # Une exception au saut d’heure ne doit pas décaler toute la série locale.
                duree_serie = duree if duree is not None else end_dt.astimezone(UTC) - start_dt.astimezone(UTC)
                if debut_mural != start_dt.replace(tzinfo=None) or fin_murale - debut_mural != duree_serie:
                    raise InvitationICSInvalide(_HORAIRES_SERIE_INCOMPATIBLES)
            start_str = debut_mural.isoformat()
            end_str = fin_murale.isoformat()

        # Participants
        attendees_list = []
        raw_attendees = component.get("attendee")
        if raw_attendees:
            if not isinstance(raw_attendees, list):
                raw_attendees = [raw_attendees]
            for att in raw_attendees:
                email = str(att).replace("mailto:", "").replace("MAILTO:", "")
                if email:
                    attendees_list.append(email)

        # Récurrence
        recurrence = [f"RRULE:{rrule.to_ical().decode()}"] if rrule else []
        for nom in ("RDATE", "EXDATE"):
            proprietes = component.get(nom, [])
            for propriete in proprietes if isinstance(proprietes, list) else [proprietes]:
                parametres = propriete.params.to_ical().decode()
                entete = f"{nom};{parametres}" if parametres else nom
                recurrence.append(f"{entete}:{propriete.to_ical().decode()}")

        events.append({
            "summary": str(component.get("summary", "Sans titre")),
            "description": str(component.get("description", "")) or None,
            "location": str(component.get("location", "")) or None,
            "start": start_str,
            "end": end_str,
            "all_day": all_day,
            "attendees": attendees_list,
            "recurrence": recurrence or None,
            "status": str(component.get("status", "confirmed")).lower(),
            "uid": str(component.get("uid", "")),
            "_seance": _seance_visee(component),
        })

    logger.info(f"Parsed {len(events)} events from ICS file")
    return _detacher_les_seances(events)


def _detacher_les_seances(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Une séance déplacée ou annulée d'une série a sa propre entrée, avec l'identifiant de la série.

    Prise pour un doublon, elle disparaissait : l'agenda gardait la séance à l'ancienne heure. Elle devient un rendez-vous
    à part et sort de la série, comme le fait un déplacement depuis la conversation."""
    series = {e["uid"]: e for e in events if e["uid"] and e["recurrence"] and not e["_seance"]}
    gardes = []
    for event in events:
        seance = event.pop("_seance")
        if not seance or not event["uid"]:
            gardes.append(event)
            continue
        if (serie := series.get(event["uid"])) is not None:
            serie["recurrence"] = [*serie["recurrence"], f"EXDATE;VALUE=DATE:{seance}" if len(seance) == 8 else f"EXDATE;TZID=Europe/Paris:{seance}"]
            event["_serie"] = event["uid"]
        if event["status"] != "cancelled":
            gardes.append({**event, "_serie": event["uid"], "uid": f"{event['uid']}#{seance}", "recurrence": None})
    return gardes


def parse_vcf(content: bytes) -> list[dict]:
    """
    Parse un fichier .vcf (VCard) et retourne une liste de contacts.

    Returns:
        Liste de dicts avec les champs : first_name, last_name, company,
        email, phone, address, notes
    """
    return parse_vcf_avec_ecarts(content)[0]


def parse_vcf_avec_ecarts(content: bytes) -> tuple[list[dict[str, Any]], list[str], int]:
    """Les contacts lus, ce qui a été écarté (en clair) et le nombre de cartes.

    B-1380 : une carte sans nom disparaissait avant tout comptage, et une
    adresse douteuse était vidée en silence ; l'import disait « terminé » sans
    dire ce qu'il avait écarté.
    """
    text = content.decode("utf-8", errors="replace")
    contacts = []
    ecartees: list[str] = []
    entreprises: set[int] = set()
    nb_cartes = 0

    for numero, vcard in enumerate(vobject.readComponents(text), start=1):
        nb_cartes = numero
        contact = {}

        # Nom
        if hasattr(vcard, "n"):
            n = vcard.n.value
            contact["first_name"] = n.given or ""
            contact["last_name"] = n.family or ""
        elif hasattr(vcard, "fn"):
            parts = vcard.fn.value.split(" ", 1)
            contact["first_name"] = parts[0]
            contact["last_name"] = parts[1] if len(parts) > 1 else ""
        else:
            ecartees.append(f"carte n° {numero} écartée : sans nom")
            continue

        # Organisation
        if hasattr(vcard, "org"):
            org_values = vcard.org.value
            if isinstance(org_values, list):
                contact["company"] = org_values[0] if org_values else ""
            else:
                contact["company"] = str(org_values)

        affiche = str(vcard.fn.value or "").strip() if hasattr(vcard, "fn") else ""
        if affiche and not (contact["first_name"] or contact["last_name"]).strip():
            # 0.94 : une entreprise rangée dans un téléphone a un nom vide, le sien est dans FN et ORG. Le fournisseur était écarté, « sans nom ».
            if affiche.casefold() == contact.get("company", "").strip().casefold():
                entreprises.add(numero)
            else:
                contact["first_name"], _, contact["last_name"] = affiche.partition(" ")

        # Email
        if hasattr(vcard, "email"):
            # B-1074 : une adresse double ou douteuse n'est pas importée ; la
            # fiche l'est, sans adresse.
            from app.models.schemas import adresse_unique_valide

            valeur = str(vcard.email.value or "").strip()
            contact["email"] = valeur if adresse_unique_valide(valeur) else None
            if valeur and contact["email"] is None:
                ecartees.append(
                    f"carte n° {numero} : adresse e-mail « {valeur} » illisible, non importée"
                )

        # Téléphone
        if hasattr(vcard, "tel"):
            contact["phone"] = vcard.tel.value

        # Adresse
        if hasattr(vcard, "adr"):
            adr = vcard.adr.value
            parts = [
                adr.street or "",
                adr.code or "",
                adr.city or "",
                adr.country or "",
            ]
            contact["address"] = ", ".join(p for p in parts if p)

        # Notes
        if hasattr(vcard, "note"):
            contact["notes"] = vcard.note.value

        # B-054 : la VCard est un fichier tiers, au même titre qu'un CSV. Les
        # deux routes qui appellent parse_vcf posaient ces valeurs directement
        # dans Contact(...) sans jamais passer par la neutralisation SEC-017
        # qu'applique le chemin CSV/Excel/JSON. Un `=HYPERLINK(...)` importé
        # ici redevenait une formule active au premier export tableur.
        # Neutraliser à la sortie du parseur ferme les DEUX routes d'un coup.
        contact = {
            champ: _sanitize_field(valeur, champ) for champ, valeur in contact.items()
        }

        # Ne garder que les contacts avec au moins un nom, ou l'entreprise que la carte affiche
        if contact.get("first_name") or contact.get("last_name") or numero in entreprises:
            contacts.append(contact)
        else:
            ecartees.append(f"carte n° {numero} écartée : sans nom")

    logger.info(f"Parsed {len(contacts)} contacts from VCF file")
    return contacts, ecartees, nb_cartes


def resume_des_ecarts(ecartees: list[str]) -> str:
    """B-1380 : la phrase qui suit le bilan d'un import vCard."""
    cartes = sum(1 for e in ecartees if "écartée" in e)
    adresses = len(ecartees) - cartes
    morceaux = []
    if cartes:
        morceaux.append(f"{cartes} carte{'s' if cartes > 1 else ''} écartée{'s' if cartes > 1 else ''} (sans nom)")
    if adresses:
        morceaux.append(
            f"{adresses} adresse{'s' if adresses > 1 else ''} e-mail illisible{'s' if adresses > 1 else ''} non importée{'s' if adresses > 1 else ''}"
        )
    return ", ".join(morceaux)
