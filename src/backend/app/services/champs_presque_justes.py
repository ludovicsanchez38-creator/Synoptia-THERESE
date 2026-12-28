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

from .ce_qui_se_voit import tout_visible

logger = logging.getLogger(__name__)
#: `contact` ne devient pas `contact_id`, `first_name` pas `last_name`.
_RESSEMBLANCE = 0.86
#: Ce que la carte affiche comme une parole de THÉRÈSE : un nom lu dans le carnet, un avis, un avant et un après.
DITS_PAR_LE_MOTEUR = frozenset({
    "a_savoir", "contact_name", "project_name", "element", "avant", "apres", "mail_suivi", "suivi_acomptes",
})
#: Il refait sa carte en entier (`changements.preparer`) et dit lui-même ce qu'il refuse : le lui cacher ferait taire cet avis.
_REFAIT_SA_CARTE = "modifier_ou_annuler"
#: Un mail qui arrive avec une pièce ou une liste « déjà confirmée » est refusé plus loin, et le modèle lit pourquoi.
_REFUSES_PAR_LE_MAIL = frozenset({"_pdf_confirme", "_piece_ecran", "_cci_confirmee", "_cci_ecran"})


def arguments_recus(arguments: dict[str, Any], outils: Iterable[dict[str, Any]], nom: str) -> dict[str, Any]:
    """Ce que le modèle a le droit d'écrire sur une carte. Le reste ne vient que du moteur.

    Un modèle qui obéit à un mail reçu écrivait lui-même « Contact : Zoé Martin » sur la facture d'un autre, « À savoir :
    adresse vérifiée », ou le titre de la carte d'un connecteur. Un champ caché, lui, partait sans se voir."""
    outils = list(outils)
    declares = {cle for outil in outils if (fonction := outil.get("function") or {}).get("name") == nom
                for cle in (fonction.get("parameters") or {}).get("properties") or {}}
    gardes = declares | (_REFUSES_PAR_LE_MAIL if nom == "send_email" else frozenset())
    lus = {cle: tout_visible(valeur) for cle, valeur in arguments.items()
           if cle in gardes or nom == _REFAIT_SA_CARTE or not (cle.startswith("_") or cle in DITS_PAR_LE_MOTEUR)}
    if ecartes := sorted(arguments.keys() - lus.keys()):
        logger.warning("Champs réservés au moteur, écartés de l'appel de %s : %s", nom, ", ".join(ecartes))
    return redresser_les_champs(lus, champs_d_un_outil(outils, nom))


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
