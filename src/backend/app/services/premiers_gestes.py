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
