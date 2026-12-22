"""Demandes simples exécutées sur le poste, sans appel au modèle."""

import re

_RAPPEL_HORAIRE = re.compile(
    r"^(?:rappelle[- ]moi|(?:peux[- ]tu|tu peux) me rappeler)"
    r"(?:\s+(?:demain|aujourd[’']hui|ce soir|le \d{1,2} [a-zéû]+(?: \d{4})?))?"
    r"\s+[àa]\s+(?P<heure>(?:[01]?\d|2[0-3])(?:\s*h(?:\s*[0-5]\d)?|:[0-5]\d))\b"
    r"(?:[ .?!,;].*)?$",
    re.IGNORECASE,
)

REPONSE_RAPPEL = (
    "Ce rappel s’affichera dans THÉRÈSE à l’heure dite, ou à la prochaine ouverture si elle est fermée. "
    "Le texte et l’heure se vérifient ci-dessous."
)


#: « … de sortir la Clio, et réponds à M. Untel que c'est bon » : un ordre donné à THÉRÈSE, pas la suite du rappel.
#: « Rappelle-moi de préparer le devis et d'appeler Yvan » ne donne aucun ordre : ses verbes sont à l'infinitif.
_AUTRE_ORDRE = re.compile(
    r"(?:[,;.!?]\s*(?:(?:et|puis|ensuite|aussi|après|au passage)\s+)*|\s(?:et|puis|ensuite)\s+(?:(?:puis|ensuite|aussi|au passage)\s+)*)"
    r"(?:réponds?|repond|écri[st]|ecris|envoi(?:e|es)|dis|préviens|previens|prépare|prepare|crée|cree|fais|ajoute|note|relance|transfère|transfere|"
    r"cherche|résume|resume|bloque|déplace|deplace|annule|supprime|mets)[- ]"
    r"(?!de frais\b)",
    re.IGNORECASE,
)


def demande_de_rappel_horaire(message: str) -> bool:
    """La phrase entière est un rappel. Avec un second ordre, elle part au modèle, qui a l'outil du rappel et ceux du reste."""
    trouve = _RAPPEL_HORAIRE.fullmatch(message.strip())
    if trouve is None:
        return False
    reste = message.strip()[trouve.end("heure"):]
    # « Rappelle-moi à 9 h : appelle Yvan, envoie le devis » : la note elle-même est à l'impératif.
    return re.match(r"\s*,?\s*(?:de\s|d[’']|que\s)", reste) is None or _AUTRE_ORDRE.search(reste) is None


_BRIEFING_RECURRENCE = re.compile(
    r"^(?:(?:peux[- ]tu|tu peux)\s+)?(?:programm\w*|planifi\w*|automatis\w*)"
    r"\s+(?:ce|mon|un|le)\s+briefing\s+"
    r"(?:tous les (?:matins|soirs|jours)|chaque (?:matin|soir|jour|semaine)|"
    r"quotidiennement|hebdomadairement)\b[^.!?\n]*[.!?]?$",
    re.IGNORECASE,
)

def demande_de_briefing_recurrent(message: str) -> bool:
    return _BRIEFING_RECURRENCE.fullmatch(message.strip()) is not None


_SAUVEGARDE_CONSIGNES_PROJET = re.compile(
    r"(?:Souhaites-tu les enregistrer[ \t]*\?[ \t]*:?[ \t]*)?"
    r"(?:oui,[ \t]*)?(?:"
    r"enregistre-les dans la mémoire du projet"
    r"|enregistre (?:ces|les) consignes dans (?:la mémoire du projet|(?:ce|le) projet"
    r'(?: existant)?(?: [«“"][^«»“”"\r\n]+[»”"])?)'
    r")"
    r"[.!]?(?:[ \t]+ne crée pas de nouveau projet[.!]?)?"
    r"(?:\nQuel projet[ \t]*\?[ \t]*:?[ \t]*Rattacher à «[^«»\r\n]+»[.!]?)?",
    re.IGNORECASE,
)

REPONSE_CONSIGNES_PROJET = (
    "Je ne peux pas enregistrer de consignes dans la fiche d’un projet. "
    "Les consignes restent dans cette conversation."
)


def demande_de_sauvegarde_des_consignes(message: str) -> bool:
    return _SAUVEGARDE_CONSIGNES_PROJET.fullmatch(message.strip()) is not None
