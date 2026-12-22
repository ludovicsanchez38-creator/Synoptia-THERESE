"""Un nom de champ presque juste, écrit par le modèle (0.93, Plateau).

« Préviens-moi s'il ne répond pas d'ici mercredi » : le modèle a rempli
`preven_sans_reponse_le` au lieu de `prevenir_sans_reponse_le`. L'outil l'a
ignoré sans un mot, le mail est parti, la réponse annonçait l'alerte, et aucune
n'était posée. Le champ inconnu rejoint le champ de l'outil qui lui ressemble,
quand un seul lui ressemble et qu'il est encore vide.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable
from difflib import get_close_matches
from typing import Any

logger = logging.getLogger(__name__)
#: `contact` ne devient pas `contact_id`, `first_name` pas `last_name`.
_RESSEMBLANCE = 0.86


def redresser_les_champs(arguments: dict[str, Any], champs: Iterable[str]) -> dict[str, Any]:
    connus = list(champs)
    if not connus:
        return arguments
    redresses = dict(arguments)
    for cle in [c for c in arguments if c not in connus and not c.startswith("_")]:
        libres = [c for c in connus if c not in redresses]
        proches = get_close_matches(cle, libres, n=2, cutoff=_RESSEMBLANCE)
        if len(proches) == 1:
            logger.info("Champ d'outil redressé : %s lu comme %s", cle, proches[0])
            redresses[proches[0]] = redresses.pop(cle)
    return redresses


def champs_d_un_outil(outils: Iterable[dict[str, Any]], nom: str) -> list[str]:
    """Les champs que l'outil déclare. Un outil de connecteur garde ses noms tels quels."""
    if "__" in nom:
        return []
    for outil in outils:
        fonction = outil.get("function") or {}
        if fonction.get("name") == nom:
            return list((fonction.get("parameters") or {}).get("properties") or {})
    return []
