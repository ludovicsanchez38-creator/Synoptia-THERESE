"""Horloge civile commune aux écrans et relances métier."""

from datetime import UTC, date, datetime, time
from zoneinfo import ZoneInfo

PARIS = ZoneInfo("Europe/Paris")


def instant_pour_ecran(valeur: date | datetime | None) -> str | None:
    """Rend une heure murale de Paris avec son fuseau pour les écrans.

    Les événements locaux sont stockés sans fuseau. Sans décalage, un poste
    hors de Paris lirait cette heure murale comme sa propre heure locale.
    """
    if not isinstance(valeur, datetime):
        return None
    if valeur.tzinfo is None:
        valeur = valeur.replace(tzinfo=PARIS)
    return valeur.isoformat()


def a_l_heure_du_poste(instant: datetime) -> datetime:
    """`instant.astimezone()`, qui répond aussi sous Windows pour une date d'avant 1970.

    Windows refuse l'heure locale d'une date antérieure à 1970 (« [Errno 22] Invalid
    argument »), là où Linux et macOS répondent. Le décalage du jour la remplace.
    """
    try:
        return instant.astimezone()
    except (OSError, OverflowError):
        decalage = datetime.now().astimezone().tzinfo
        return instant.replace(tzinfo=decalage) if instant.tzinfo is None else instant.astimezone(decalage)


def heure_agenda_au_poste(valeur: date, *, journee: bool = False) -> date:
    """L'heure que la personne voit dans Agenda, sans décalage à recopier.

    Seuls les horaires sans fuseau de l'agenda sont des heures de Paris (B-275).
    Une journée entière garde sa date, même si le fournisseur a indiqué minuit.
    """
    if not isinstance(valeur, datetime):
        return valeur
    if journee:
        return valeur.date()
    instant = valeur if valeur.tzinfo is not None else valeur.replace(tzinfo=PARIS)
    return a_l_heure_du_poste(instant).replace(tzinfo=None)


def poste_a_l_heure_de_paris(mural: datetime) -> bool:
    """L'ordinateur marque-t-il la même heure que Paris, à cette heure murale de Paris ?

    Les décalages se comparent, pas les noms : Bruxelles ou Madrid marquent l'heure de Paris."""
    a_paris = mural.replace(tzinfo=PARIS)
    return a_l_heure_du_poste(a_paris).utcoffset() == a_paris.utcoffset()


def heure_locale(instant: datetime | None) -> datetime | None:
    """0.91 (Hélène, Karim) : un instant enregistré par THÉRÈSE (UTC, rendu sans
    fuseau par la base) ramené à l'heure locale de la machine, fuseau compris.

    Donné tel quel, « 2026-12-07T23:02 » se lisait comme une heure locale : la
    création de 0 h 02 le 8 devenait « hier soir, le 7 à 23 h 02 ».

    Ni THÉRÈSE ni une boîte mail ne datent rien d'avant 1970 : une telle valeur dit
    « date inconnue » (1900 pour un mail sans date), donc pas d'heure à montrer.
    """
    if not isinstance(instant, datetime) or instant.year < 1970:
        return None
    if instant.tzinfo is None:
        instant = instant.replace(tzinfo=UTC)
    return a_l_heure_du_poste(instant)


_JOURS = ('lundi', 'mardi', 'mercredi', 'jeudi', 'vendredi', 'samedi', 'dimanche')
_MOIS = ('janvier', 'février', 'mars', 'avril', 'mai', 'juin', 'juillet', 'août', 'septembre', 'octobre',
         'novembre', 'décembre')


def jour_en_clair(jour: date) -> str:
    """« vendredi 25 décembre », sans dépendre de la langue du système."""
    quantieme = '1er' if jour.day == 1 else str(jour.day)
    return f'{_JOURS[jour.weekday()]} {quantieme} {_MOIS[jour.month - 1]}'


def heure_en_clair(instant: datetime | time) -> str:
    """« 22 h 02 », en espaces insécables : l'heure ne se coupe pas en fin de ligne."""
    return f'{instant.hour}\u00a0h' + (f'\u00a0{instant.minute:02d}' if instant.minute else '')


def date_civile_paris(instant: datetime | None = None) -> date:
    """Retourne le jour métier à Paris pour un instant absolu."""
    valeur = instant or datetime.now(UTC)
    if valeur.tzinfo is None:
        # Une horloge naïve n'identifie aucun instant fiable. Les appelants
        # historiques la produisent en heure locale, donc on la rattache au
        # fuseau métier avant toute conversion.
        valeur = valeur.replace(tzinfo=PARIS)
    return valeur.astimezone(PARIS).date()


#: Heure de remplissage d'une échéance de relance.
#: L'écran ne collecte qu'une DATE (`input type="date"`) et écrit cette
#: constante ; les trois lecteurs backend tronquent à dix caractères. La
#: partie horaire n'est donc l'information de personne.
HEURE_DE_RELANCE = "09:00:00"


def echeance_de_relance(valeur: str) -> str:
    """Normalise une échéance de relance en jour civil Paris.

    B-062 : l'API acceptait n'importe quelle chaîne. Une relance posée à
    17 h 30 hors interface portait donc une heure que la première
    modification écrasait en 09:00, sans que rien ne l'annonce — le « report
    qui réécrit l'heure » de la fiche. Normaliser à l'entrée rend la perte
    impossible : il n'y a plus d'heure d'utilisateur à perdre.

    Lève `ValueError` (donc 422) sur une chaîne qui ne désigne aucun jour :
    avant, « la semaine prochaine » atteignait la base et n'était jamais due.
    """
    texte = valeur.strip()
    try:
        instant = datetime.fromisoformat(texte.replace("Z", "+00:00"))
    except ValueError as erreur:
        raise ValueError(
            "Une échéance de relance doit être un jour civil (AAAA-MM-JJ) "
            "ou une date-heure ISO 8601"
        ) from erreur
    return f"{date_civile_paris(instant).isoformat()}T{HEURE_DE_RELANCE}"
