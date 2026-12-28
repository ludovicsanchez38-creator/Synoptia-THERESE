"""Une carte affichée s'exécute. Ce que l'enregistrement refuserait se dit avant elle, au modèle, qui corrige.

« Rappelle-moi à 14 h », demandé à 15 h : la carte se posait, la personne acceptait, et lisait « Choisis une date et
une heure à venir ». Les contrôles sont ceux de l'enregistrement, sur les mêmes valeurs : rien n'est refusé ici que le
clic accepterait."""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Callable
from datetime import UTC, datetime, time, timedelta
from typing import Any

from fastapi import HTTPException
from pydantic import ValidationError

logger = logging.getLogger(__name__)

#: Les créations du poste : deux appels identiques du même tour ne font qu'une carte.
CREATIONS = frozenset({"create_contact", "create_project", "create_task", "create_invoice", "create_calendar_event", "programmer"})
#: Le champ tel que l'outil le nomme, avec la forme attendue.
_FORMES = {"le": "date (AAAA-MM-JJ)", "heure": "heure (HH:MM)", "priority": "priority (low, medium, high ou urgent)"}


def mettre_en_forme(nom: str, arguments: dict[str, Any]) -> str:
    """Ce que le modèle écrit presque juste : « 9:00 » pour 09:00, des participants en liste, un rendez-vous sans fin.

    Rend ce que le modèle doit savoir de la carte, ou une chaîne vide."""
    if nom == "programmer" and isinstance(heure := arguments.get("heure"), str) and re.fullmatch(r"\d:[0-5]\d", heure.strip()):
        arguments["heure"] = "0" + heure.strip()
    if nom != "create_calendar_event":
        return ""
    if isinstance(participants := arguments.get("attendees"), list):
        arguments["attendees"] = ", ".join(str(p) for p in participants)
    if arguments.get("end") or not isinstance(arguments.get("start"), str):
        return ""
    from app.services.workspace_tools import _instant_dit, a_l_heure_du_poste

    try:
        debut = _instant_dit(arguments["start"], datetime.now().astimezone())
    except ValueError:
        return ""
    if a_l_heure_du_poste(debut).time() == time.min:
        arguments["end"] = arguments["start"]
        return " Aucune fin donnée : la carte prend la journée."
    # Même durée par défaut que le déplacement d'un rendez-vous (`changements._nouveau_creneau`).
    arguments["end"] = (debut + timedelta(hours=1)).astimezone(UTC).isoformat().replace("+00:00", "Z")
    return " Aucune fin donnée : la carte prévoit une heure."


def motif(nom: str, arguments: dict[str, Any]) -> str | None:
    """Ce que le clic répondrait à la place d'exécuter cette carte, ou None."""
    controle = _CONTROLES.get(nom)
    if controle is None:
        return None
    try:
        return controle(arguments)
    except HTTPException as refus:
        return str(refus.detail)[:1].lower() + str(refus.detail)[1:]
    except ValidationError as refus:
        champs = dict.fromkeys(str(e["loc"][0]) for e in refus.errors() if e["loc"])
        return "champ absent ou mal écrit : " + ", ".join(_FORMES.get(champ, champ) for champ in champs) + "."
    except Exception:  # noqa: BLE001 - un contrôle en panne ne retire pas une carte : le clic décidera
        logger.warning("Contrôle avant la carte en panne : %s", nom, exc_info=True)
        return None


def meme_creation(nom: str, arguments: dict[str, Any]) -> str | None:
    """L'identité d'une création, pour reconnaître un appel que le modèle répète."""
    if nom not in CREATIONS:
        return None
    return json.dumps([nom, {cle: v for cle, v in arguments.items() if not cle.startswith("_")}], sort_keys=True, ensure_ascii=False, default=str)


def document_sans_carte(resultats: list[tuple[str, str, bool]], reponse: str) -> str:
    """La phrase vraie quand chaque document de la réponse a été rendu au modèle et qu'il n'a rien demandé à la personne."""
    documents = [(retour, erreur) for nom, retour, erreur in resultats if nom == "generate_document"]
    if not documents or not all(erreur for _, erreur in documents) or "?" in reponse:
        return ""
    calculs = "serait faux" in documents[-1][0]
    return "\n\nAucun fichier n’est préparé et aucune carte n’attend." + (
        " Les calculs du classeur ne tombaient pas juste. Redemande-le en disant ce que chaque total additionne." if calculs else " Redemande-le moi.")


def _rappel(arguments: dict[str, Any]) -> str | None:
    from app.routers.programmations import DemandeRappel

    if arguments.get("type") != "rappel":
        return None
    demande = DemandeRappel.model_validate(
        {"texte": arguments.get("texte") or "", "le": arguments.get("date"), "heure": arguments.get("heure")})
    if datetime.combine(demande.le, time.fromisoformat(demande.heure)) <= datetime.now():
        return "ce moment est déjà passé."
    return None


def _tache(arguments: dict[str, Any]) -> str | None:
    from app.models.schemas import CreateTaskRequest
    from app.services.outils_metier import CHAMPS_TACHE

    demande = CreateTaskRequest.model_validate({cle: v for cle, v in arguments.items() if cle in CHAMPS_TACHE})
    if demande.due_date:
        try:
            datetime.fromisoformat(demande.due_date.replace("Z", ""))
        except ValueError:
            return "l’échéance s’écrit AAAA-MM-JJ, ou AAAA-MM-JJTHH:MM avec une heure."
    return None


def _contact(arguments: dict[str, Any]) -> str | None:
    from app.models.schemas import adresse_unique_valide

    email = str(arguments.get("email") or "").strip()
    if email and not adresse_unique_valide(email):
        return "l’adresse e-mail n’a pas la forme nom@domaine. Une seule adresse par fiche."
    if not any(str(arguments.get(cle) or "").strip() for cle in ("first_name", "last_name", "company")):
        return "il faut au moins un nom ou une entreprise."
    return None


def _rendez_vous(arguments: dict[str, Any]) -> str | None:
    from app.services.workspace_tools import _instant_dit, _journees_entieres, a_l_heure_du_poste

    if manque := [mot for cle, mot in (("summary", "le titre"), ("start", "le début"), ("end", "la fin")) if not arguments.get(cle)]:
        return "il manque " + " et ".join(manque) + "."
    maintenant = datetime.now().astimezone()
    try:
        debut, fin = (_instant_dit(str(arguments[cle]), maintenant) for cle in ("start", "end"))
    except ValueError:
        return "le début et la fin s’écrivent AAAA-MM-JJTHH:MM:SS."
    if fin <= debut and _journees_entieres(*(a_l_heure_du_poste(h).replace(tzinfo=None) for h in (debut, fin))) is None:
        return "la fin du rendez-vous doit venir après son début."
    return None


def _brouillon(arguments: dict[str, Any]) -> str | None:
    from app.routers import invoices

    if arguments.get("service_date"):
        invoices._date_du_client(arguments["service_date"], "Date de livraison ou de prestation")
    emission = (invoices._date_du_client(arguments["issue_date"], "Date d’émission") if arguments.get("issue_date")
                else invoices._date_demission(datetime.now(UTC)))
    if echeance := arguments.get("due_date"):
        lue = invoices._date_du_client(echeance, "Date d’échéance")
        if arguments.get("document_type") == "devis":
            invoices._validite_du_devis(emission, lue, arguments.get("validite_jours"))
        else:
            invoices._verifier_l_echeance(emission, lue)
    return None


def _document(arguments: dict[str, Any]) -> str | None:
    from app.services.skills.essai_avant_carte import refus_du_clic

    return refus_du_clic(arguments)


_CONTROLES: dict[str, Callable[[dict[str, Any]], str | None]] = {
    "generate_document": _document, "programmer": _rappel, "create_task": _tache, "create_contact": _contact,
    "create_calendar_event": _rendez_vous, "create_invoice": _brouillon,
}
