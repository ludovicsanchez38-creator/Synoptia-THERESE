"""Une carte affichée s'exécute. Ce que l'enregistrement refuserait se dit avant elle, au modèle, qui corrige.

« Rappelle-moi à 14 h », demandé à 15 h : la carte se posait, la personne acceptait, et lisait « Choisis une date et
une heure à venir ». Les contrôles sont ceux de l'enregistrement, sur les mêmes valeurs : rien n'est refusé ici que le
clic accepterait."""

from __future__ import annotations

import contextlib
import json
import logging
import re
from collections.abc import Callable
from datetime import UTC, datetime, time, timedelta
from types import SimpleNamespace
from typing import Any

from fastapi import HTTPException
from pydantic import ValidationError

logger = logging.getLogger(__name__)

#: Les créations du poste : deux appels identiques du même tour ne font qu'une carte.
CREATIONS = frozenset({"create_contact", "create_project", "create_task", "create_invoice", "create_calendar_event", "programmer"})
_CHAMPS_DU_RENDEZ_VOUS = frozenset({"summary", "start", "end", "description", "location", "attendees"})
#: Le champ tel que l'outil le nomme, avec la forme attendue.
_FORMES = {"le": "date (AAAA-MM-JJ)", "heure": "heure (HH:MM)", "priority": "priority (low, medium, high ou urgent)"}


def separer_date_et_heure(arguments: dict[str, Any]) -> None:
    """« 2027-01-05T14:00:00 » dans date : le jour seul était lu, et le rendez-vous déplacé gardait son ancienne heure sans un mot."""
    ecrite = re.fullmatch(r"(\d{4}-\d\d-\d\d)[T ](\d\d:\d\d)(?::\d\d.*|Z|[+-]\d\d:\d\d)?", str(arguments.get("date") or "").strip())
    if ecrite is None:
        return
    arguments["date"] = ecrite[1]
    if not arguments.get("heure") and ecrite[2] != "00:00":
        arguments["heure"] = ecrite[2]


def mettre_en_forme(nom: str, arguments: dict[str, Any]) -> str:
    """Ce que le modèle écrit presque juste : « 9:00 » pour 09:00, des participants en liste, un rendez-vous sans fin.

    Rend ce que le modèle doit savoir de la carte, ou une chaîne vide."""
    if nom in ("create_task", "programmer"):
        arguments.pop("a_savoir", None)  # Cette ligne de la carte appartient au moteur.
    if nom == "programmer":
        separer_date_et_heure(arguments)
        if isinstance(heure := arguments.get("heure"), str) and (lue := re.fullmatch(r"(\d{1,2}:[0-5]\d)(?::00)?", heure.strip())):
            arguments["heure"] = lue[1].rjust(5, "0")
    if nom == "create_task":
        # Une priorité vide faisait refuser la tâche : un champ facultatif laissé vide n'est pas un champ reçu.
        for champ in ("priority", "due_date", "description", "contact_id"):
            if arguments.get(champ) in ("", None):
                arguments.pop(champ, None)
    if nom == "create_task" and isinstance(echeance := arguments.get("due_date"), str):
        # « 14:00:00Z » s'enregistrait à 14 h et se lisait 15 h sur la carte. Une tâche garde l'heure écrite, la carte montre la même.
        with contextlib.suppress(ValueError):
            if (limite := datetime.fromisoformat(echeance.strip())).tzinfo is not None:
                arguments["due_date"] = limite.replace(tzinfo=None).isoformat()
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


async def avis(nom: str, arguments: dict[str, Any], session: Any, fil: str | None = None) -> str:
    """Ce que la personne doit savoir avant de dire oui, posé sur la carte. Rend au modèle le moment que la carte montre."""
    try:
        return await _avis(nom, arguments, session, fil)
    except Exception:  # noqa: BLE001 - un avis en panne ne retire ni cette carte ni les autres
        logger.warning("Avis avant la carte en panne : %s", nom, exc_info=True)
        return ""


async def _avis(nom: str, arguments: dict[str, Any], session: Any, fil: str | None) -> str:
    """Le reçu disait « ton agenda a déjà » une fois le rendez-vous posé. Et sans le moment, le modèle annonce sa date, la carte la sienne."""
    from app.services import changements, date_de_la_carte
    from app.services.civil_time import a_l_heure_du_poste, heure_en_clair

    if nom == changements.OUTIL or (moment := date_de_la_carte.moment_de_la_carte(nom, arguments)) is None:
        return ""
    debut, fin = moment
    dits = [arguments.get("a_savoir")]
    if nom == "create_calendar_event":
        clair = changements._creneau(debut, fin)
        destination = arguments.get("_confirmation_destination") or {}
        if destination.get("provider") == "local" and not destination.get("will_create_calendar"):
            from app.services.calendar.local_provider import LocalCalendarProvider
            from app.services.workspace_tools import _deja_pris, _dossier_de_la_conversation

            du_poste, au_poste = (a_l_heure_du_poste(h) if isinstance(h, datetime) else h for h in (debut, fin))
            pris = await _deja_pris(LocalCalendarProvider(session), destination["calendar_id"], SimpleNamespace(
                id=None, start=du_poste, end=au_poste, all_day=not isinstance(debut, datetime),
                project_id=await _dossier_de_la_conversation(fil, session)))
            dits.append(pris.removeprefix(". ") + "." if pris else None)
    else:
        clair = changements._jour(changements._en_date(debut)) + (f" à {heure_en_clair(debut)}" if isinstance(debut, datetime) else "")
    if (fin if isinstance(fin, datetime) else datetime.combine(fin, time.max)) < datetime.now():
        dits.append("Cette date est déjà passée.")
    if a_savoir := " ".join(filter(None, dits)):
        arguments["a_savoir"] = a_savoir
    return " Sur la carte : " + changements._donnees(clair + (f" ; à savoir : {a_savoir}" if a_savoir else "")) + " Dis la même date."


def moment(nom: str, arguments: dict[str, Any]) -> tuple[str, ...] | None:
    """Ce qui distingue deux créations d'agenda : Zoé mardi et Paul mercredi font deux cartes, le même appel redit une seule."""
    if nom == "create_calendar_event" and arguments.get("start"):
        from app.services.workspace_tools import normaliser_arguments_agenda

        return nom, str(normaliser_arguments_agenda(arguments).get("start"))
    if nom == "programmer":
        lu = dict(arguments)
        mettre_en_forme(nom, lu)
        return nom, *(str(lu.get(champ) or "") for champ in ("type", "date", "heure", "jours", "destinataire"))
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
            echeance = datetime.fromisoformat(demande.due_date.replace("Z", "")).replace(tzinfo=None)
        except ValueError:
            return "l’échéance s’écrit AAAA-MM-JJ, ou AAAA-MM-JJTHH:MM avec une heure."
        from app.services.workspace_tools import annee_oubliee

        return _deja_loin(echeance) if annee_oubliee(echeance) else None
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
    from app.services.workspace_tools import (
        _instant_dit,
        _journees_entieres,
        a_l_heure_du_poste,
        annee_oubliee,
    )

    en_trop = ", ".join(sorted(cle for cle, v in arguments.items() if not cle.startswith("_") and cle not in _CHAMPS_DU_RENDEZ_VOUS
                               and v not in (None, "", [], {}, False)))
    inconnus = f" Champ inconnu : {en_trop}." if en_trop else ""
    if manque := [mot for cle, mot in (("summary", "le titre (summary)"), ("start", "le début (start)"), ("end", "la fin (end)")) if not arguments.get(cle)]:
        return "il manque " + " et ".join(manque) + "." + inconnus
    maintenant = datetime.now().astimezone()
    try:
        debut, fin = (_instant_dit(str(arguments[cle]), maintenant) for cle in ("start", "end"))
    except ValueError:
        return "le début et la fin s’écrivent AAAA-MM-JJTHH:MM:SS." + inconnus
    if en_trop:
        return (f"champ que THÉRÈSE ne sait pas poser : {en_trop}. Un rendez-vous a un début et une fin à l’heure du poste, il ne se répète "
                "pas ; un rappel avant l’heure se pose à part, avec programmer. Rappelle l’outil sans ce champ, pour la première date ou celles que la personne a données, "
                "et dis-lui ce qui n’est pas fait.")
    if fin <= debut and _journees_entieres(*(a_l_heure_du_poste(h).replace(tzinfo=None) for h in (debut, fin))) is None:
        return "la fin du rendez-vous doit venir après son début."
    return _deja_loin(a_l_heure_du_poste(debut)) if annee_oubliee(fin) else None


def _deja_loin(quand: datetime) -> str:
    from app.services.civil_time import jour_en_clair

    return f"le {jour_en_clair(quand)} {quand.year} est passé depuis longtemps : vérifie l’année."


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
