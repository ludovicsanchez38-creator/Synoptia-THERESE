"""Un nom de champ presque juste, écrit par le modèle (0.93, Plateau).

« Préviens-moi s'il ne répond pas d'ici mercredi » : le modèle a rempli
`preven_sans_reponse_le` au lieu de `prevenir_sans_reponse_le`. L'outil l'a
ignoré sans un mot, le mail est parti, la réponse annonçait l'alerte, et aucune
n'était posée. Le champ inconnu rejoint le champ de l'outil qui lui ressemble,
quand un seul lui ressemble et qu'il est encore vide.
"""

from __future__ import annotations

import logging
import re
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


#: Les champs de texte des outils de mémoire. Un modèle y met une liste, un objet ou un nombre : la carte s'affichait, et la base
#: refusait après le oui (0.94, relecture du 28/12).
_TEXTES: dict[str, tuple[str, ...]] = {
    "create_contact": ("first_name", "last_name", "company", "email", "phone", "address", "notes"),
    "create_project": ("name", "description", "status"),
    "read_contact": ("query",), "search_files": ("query",), "read_file": ("file_id",),
    "upsert_memory_card": ("kind", "subject", "relecture", "title", "content", "reason", "contact_id", "project_id", "id"),
}
_LONGS = frozenset(("notes", "description", "content", "reason"))


def _en_texte(champ: str, valeur: Any) -> str | None:
    if valeur is None or isinstance(valeur, bool):
        return None
    if isinstance(valeur, str):
        return None if valeur.strip().casefold() in ("null", "none", "undefined") else valeur
    if isinstance(valeur, (int, float)):
        texte = str(int(valeur)) if float(valeur).is_integer() else str(valeur)
        # Un téléphone écrit comme un nombre a perdu son zéro.
        return f"0{texte}" if champ == "phone" and re.fullmatch(r"[1-9]\d{8}", texte) else texte
    if isinstance(valeur, dict):
        morceaux = [lu if champ == "address" else f"{cle} : {lu}" for cle, v in valeur.items() if (lu := _en_texte(champ, v))]
    elif isinstance(valeur, (list, tuple)):
        morceaux = [lu for v in valeur if (lu := _en_texte(champ, v))]
    else:
        return str(valeur)
    return ("\n" if champ in _LONGS else ", ").join(morceaux) or None


#: Le genre d'une fiche tel qu'un modèle l'écrit, et celui que la base connaît.
_GENRES = {"fact": "fait", "faits": "fait", "note": "fait", "info": "fait", "information": "fait", "preferences": "preference", "regle": "preference", "rule": "preference",
           "decisions": "decision", "corrections": "correction"}


def _redresser_une_fiche(fiche: dict[str, Any]) -> None:
    """« Note qu'on part sur le chêne clair » : ce que la forme refusait, la personne ne pouvait pas le corriger."""
    from app.services.memory_cards import normaliser

    if isinstance(version := fiche.get("version"), str) and version.strip().isdigit():
        fiche["version"] = int(version)  # « 3 » n'était pas 3 : « cette fiche a changé ».
    if "kind" in fiche:
        genre = normaliser(fiche["kind"]).strip()
        fiche["kind"] = _GENRES.get(genre, genre)
        if fiche["kind"] == "decision" and not fiche.get("reason", "").strip() and "id" not in fiche:
            fiche["kind"] = "fait"  # Une décision dite sans sa raison reste un fait ; la demander arrêtait la note.
    if "relecture" in fiche and fiche["relecture"] not in ("sujet", "reponses"):
        fiche["relecture"] = "sujet"  # Au doute, comme l'outil le dit.
    if len(titre := " ".join(fiche.get("title", "").split())) > 120:
        fiche["title"] = titre[:119].rsplit(" ", 1)[0] + "…"


def valeurs_en_texte(nom: str, arguments: dict[str, Any]) -> dict[str, Any]:
    """Les valeurs d'un outil de mémoire telles que sa carte les montrera et que la base les gardera."""
    champs = _TEXTES.get(nom)
    if champs is None:
        return arguments
    propres = {cle: lu for cle, valeur in arguments.items() if (lu := _en_texte(cle, valeur) if cle in champs else valeur) is not None}
    if nom == "upsert_memory_card":
        _redresser_une_fiche(propres)
    if nom == "create_contact" and (prenom := " ".join(propres.get("first_name", "").split())) and (famille := " ".join(propres.get("last_name", "").split())):
        # Le nom entier dans les deux champs, ou répété dans l'un : « Lina Roche Lina Roche ».
        if prenom.casefold() == famille.casefold() and " " in prenom:
            propres["first_name"], propres["last_name"] = prenom.split(" ", 1)
        elif prenom.casefold().endswith(f" {famille.casefold()}"):
            propres["first_name"] = prenom[:-len(famille) - 1]
        elif famille.casefold().startswith(f"{prenom.casefold()} "):
            propres["last_name"] = famille[len(prenom) + 1:]
    return propres


def champs_d_un_outil(outils: Iterable[dict[str, Any]], nom: str) -> list[str]:
    """Les champs que l'outil déclare. Un outil de connecteur garde ses noms tels quels."""
    if "__" in nom:
        return []
    for outil in outils:
        fonction = outil.get("function") or {}
        if fonction.get("name") == nom:
            return list((fonction.get("parameters") or {}).get("properties") or {})
    return []
