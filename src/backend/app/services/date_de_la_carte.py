"""La date qu'une carte propose est-elle celle que la personne a dite ?

« Mets Zoé mardi à 14 h » : le modèle calcule la date, et se trompe parfois d'un jour, d'une semaine ou, en fin d'année, d'un an.
La carte disait bien « mercredi 6 janvier 2027 », personne ne le voyait. Quand les mots de la personne désignent un jour et que
la carte en porte un autre, le modèle le relit une fois. S'il insiste, la carte le dit et la personne tranche.

Sans jour dans la phrase, ou avec un repère que ce module ne sait pas compter (« la veille de », « dans deux mois »), aucun avis."""

import logging
import re
from datetime import date, datetime, time, timedelta
from typing import Any

from app.services import civil_time
from app.services.civil_time import _JOURS, _MOIS, jour_en_clair
from app.services.dates_du_mail import MARQUE, jours_dits
from app.services.memory_cards import normaliser

logger = logging.getLogger(__name__)
_JOURS_DITS, _MOIS_DITS = "|".join(_JOURS), "|".join(normaliser(m) for m in _MOIS)
#: Ces mots déplacent la date (« la veille de mardi »), en nomment une autre (« le lundi de Pâques »), une suite (« un mardi sur
#: deux ») ou un délai (« d'ici vendredi, trouve-moi une heure ») : rien à en conclure.
_SANS_AVIS = re.compile(
    r"\b(?:mois|ans?|annees?|trimestre|veille|lendemain|surlendemain|avant|apres(?! (?:midi|demain))|ici|a partir|sur deux|tou(?:s|tes) les|chaque"
    rf"|semaine (?:de |d')?(?:{_MOIS_DITS})|(?:{_JOURS_DITS}) (?:gras|saint|de (?!la semaine)))\b")
#: « Le premier me va », « au premier créneau libre » ne parlent pas du 1er du mois.
_LE_PREMIER = re.compile(rf"\b(?:le|au|du) premier\b(?! (?:{_MOIS_DITS}))")
_NUMERO_DE_VOIE = re.compile(
    r"\b(?:au|du|le)\s+\d{1,4}\s+(?:(?:bis|ter)\s+)?(?:rue|avenue|boulevard|bd|chemin|impasse|allee|route|quai|place)\b")


def _murale(texte: str) -> datetime:
    from app.services.workspace_tools import _instant_dit

    dite: datetime = civil_time.a_l_heure_du_poste(_instant_dit(texte, datetime.now().astimezone())).replace(tzinfo=None)
    return dite


def moment_de_la_carte(nom: str, arguments: dict[str, Any]) -> tuple[datetime | date, datetime | date] | None:
    """Début et fin, en heure du poste ; des dates pour des journées entières. None sans date, ou si le changement garde le même jour."""
    from app.services import changements
    from app.services.workspace_tools import _journees_entieres

    debut: datetime | date
    fin: datetime | date
    try:
        if nom == "create_calendar_event":
            de, a = _murale(str(arguments["start"])), _murale(str(arguments["end"]))
            return _journees_entieres(de, a) or (de, a)
        if nom == "programmer":
            jour = date.fromisoformat(str(arguments["date"]))
            if arguments.get("type") != "rappel":
                return jour, jour
            quand = datetime.combine(jour, time.fromisoformat(str(arguments["heure"])))
            return quand, quand
        if nom == "create_task":
            quand = datetime.fromisoformat(str(arguments["due_date"]))
            return (quand.date(), quand.date()) if quand.time() == time.min else (quand, quand)
        if nom == changements.OUTIL:
            valeurs, cible = arguments["_valeurs"], arguments["_cible"]
            if "start_datetime" in valeurs or "start_date" in valeurs:
                debut = _murale(valeurs["start_datetime"]) if "start_datetime" in valeurs else date.fromisoformat(valeurs["start_date"])
                fin = _murale(valeurs["end_datetime"]) if "end_datetime" in valeurs else date.fromisoformat(valeurs["end_date"])
                return None if debut.isoformat()[:10] == str(cible.get("debut"))[:10] else (debut, fin)
            if "le" in valeurs:
                quand = datetime.combine(date.fromisoformat(valeurs["le"]), time.fromisoformat(valeurs["heure"]))
                return None if str(cible.get("version")).startswith(valeurs["le"]) else (quand, quand)
            quand = datetime.fromisoformat(valeurs["due_date"])
            return quand, quand
    except (KeyError, TypeError, ValueError):
        pass
    return None


def _jour(quand: datetime | date) -> date:
    return quand.date() if isinstance(quand, datetime) else quand


def _nommer(jour: date) -> str:
    return f"{jour_en_clair(jour)} {jour.year}"


def _jour_deplace(arguments: dict[str, Any]) -> date | None:
    """« Le rendez-vous du 7, décale-le à vendredi » : le vendredi qui vient, ou celui qui suit le rendez-vous déplacé."""
    cible = arguments.get("_cible") or {}
    try:
        return date.fromisoformat(str(cible.get("debut") or cible.get("version") or "")[:10])
    except ValueError:
        return None


def annee_a_verifier(nom: str, arguments: dict[str, Any], demande: str) -> str | None:
    """Une intervention ancienne explicitement datée peut être consignée après coup."""
    from app.services.workspace_tools import annee_oubliee

    if nom not in ("create_task", "create_calendar_event") or not (moment := moment_de_la_carte(nom, arguments)):
        return None
    debut, fin = moment
    if not annee_oubliee(fin if isinstance(fin, datetime) else datetime.combine(fin, time.max)):
        return None
    # Sans année, jours_dits ne remonte qu'à trente jours. Ici la date a plus de soixante jours.
    if _jour(debut) in jours_dits(demande, date.today()):
        return None
    return f"le {_nommer(_jour(debut))} est passé depuis longtemps : vérifie l’année."


def date_douteuse(nom: str, arguments: dict[str, Any], demande: str) -> tuple[str, list[str]] | None:
    """(la date de la carte, ce que la personne a dit), ou None quand tout concorde ou que rien ne permet d'en juger."""
    try:
        return _comparer(nom, arguments, demande)
    except Exception:  # noqa: BLE001 - un contrôle en panne ne retire ni cette carte ni les autres
        logger.warning("Date de la carte non comparée : %s", nom, exc_info=True)
        return None


def _comparer(nom: str, arguments: dict[str, Any], demande: str) -> tuple[str, list[str]] | None:
    moment = moment_de_la_carte(nom, arguments)
    texte = _LE_PREMIER.sub("", " ".join(normaliser(demande).replace("-", " ").split()))
    if moment is None or _SANS_AVIS.search(texte):
        return None
    aujourd_hui = date.today()
    propre = _NUMERO_DE_VOIE.sub(" ", _LE_PREMIER.sub("", normaliser(demande)))
    dits = jours_dits(propre, aujourd_hui)
    if not dits:
        return None
    if depart := _jour_deplace(arguments):
        dits |= jours_dits(propre, depart)
    premier, dernier = _jour(moment[0]), _jour(moment[1])
    if re.search(r"\bentre\b", texte) and min(dits) <= premier <= max(dits):
        return None  # « Un créneau entre mardi et vendredi. »
    a_venir = [_nommer(j) for j in sorted(dits) if j >= aujourd_hui][:4]
    if premier not in dits:
        return _nommer(premier), a_venir
    # « En congés du 11 au 15 », et la carte s'arrête au 14 : le dernier jour dit est compris. « Je reprends le 18 » n'en est pas un.
    suivant = dernier + timedelta(days=1)
    if (dernier not in dits and not isinstance(moment[1], datetime) and suivant in dits
            and re.search(rf"\bau (?:(?:{_JOURS_DITS}) )?0?{suivant.day}(?:er)?\b", texte)):
        return f"fin le {_nommer(dernier)}", [_nommer(suivant)]
    return None


def pour_le_modele(nom: str, doute: tuple[str, list[str]]) -> str:
    dit = f" Elle parle de : {', '.join(doute[1])}." if doute[1] else ""
    return (f"{MARQUE} : {doute[0]}. La demande ne dit pas cette date.{dit} Aucune carte n’est encore posée. Rappelle tout de suite {nom}, "
            "avec la date que la personne a dite, ou la même si tu en es sûre. Pour des journées entières, end est le dernier jour, à T23:59:00.")


def pour_la_carte(doute: tuple[str, list[str]]) -> str:
    dit = f"tu parlais de : {', '.join(doute[1])}" if len(doute[1]) == 1 else "je ne retrouve pas cette date dans ta demande"
    return f"À vérifier : {doute[0]}, {dit}."
