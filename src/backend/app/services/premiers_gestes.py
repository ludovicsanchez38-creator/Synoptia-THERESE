"""Demandes simples exécutées sur le poste, sans appel au modèle."""

import re

_RAPPEL_HORAIRE = re.compile(
    r"^(?:rappelle[- ]moi|(?:peux[- ]tu|tu peux) me rappeler)"
    r"(?:\s+(?:demain|aujourd[’']hui|ce soir|le \d{1,2} [a-zéû]+(?: \d{4})?))?"
    r"\s+[àa]\s+(?:[01]?\d|2[0-3])(?:\s*h(?:\s*[0-5]\d)?|:[0-5]\d)\b"
    r"(?:[ .?!,;].*)?$",
    re.IGNORECASE,
)

REPONSE_RAPPEL = (
    "Je ne sais pas encore sonner à l’heure dite. "
    "Veux-tu que je prépare une tâche avec une échéance ?"
)


def demande_de_rappel_horaire(message: str) -> bool:
    return _RAPPEL_HORAIRE.fullmatch(message.strip()) is not None


_BRIEFING_RECURRENCE = re.compile(
    r"^(?:(?:peux[- ]tu|tu peux)\s+)?(?:programm\w*|planifi\w*|automatis\w*)"
    r"\s+(?:ce|mon|un|le)\s+briefing\s+"
    r"(?:tous les (?:matins|soirs|jours)|chaque (?:matin|soir|jour|semaine)|"
    r"quotidiennement|hebdomadairement)\b[^.!?\n]*[.!?]?$",
    re.IGNORECASE,
)

REPONSE_BRIEFING_RECURRENCE = (
    "Je ne peux pas générer ce briefing automatiquement à intervalles réguliers. "
    "Je peux le préparer à la demande dans cette conversation."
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
