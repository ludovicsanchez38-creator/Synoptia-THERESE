"""Rattacher un projet à la fiche créée au même tour (0.93, décision du 17/12).

« Je sors de chez Paul Ferrier, il veut une formation » prépare deux cartes, la
fiche et le projet. Le projet partait sans client : « qu'a-t-on fait pour
Ferrier ? » l'oubliait. Les deux cartes restent ensemble, dans l'ordre que la
personne veut : le projet rejoint la fiche au second des deux oui.

Le lien vient du modèle (`lier_au_contact_en_attente`, comme pour la tâche) ou
du nom de famille ou de l'entreprise écrits dans le projet. Il se lit sur la
carte ; sans fiche créée, le projet se crée quand même et le reçu le dit.
"""

import json
import re
import unicodedata
from datetime import UTC, datetime
from typing import Any

from app.models.entities import Contact, Project
from app.services.tool_confirmations import cartes_soeurs, tour_de_l_accord
from sqlalchemy.ext.asyncio import AsyncSession

#: Sur la carte du projet : la fiche attendue, puis son identifiant après le oui.
FICHE_ATTENDUE = "_fiche_attendue"
CONTACT = "_contact_id"
#: Sur la carte de la fiche : les projets confirmés avant elle.
PROJETS_EN_ATTENTE = "_projets_en_attente"
_CLES_DU_MOTEUR = (FICHE_ATTENDUE, CONTACT, PROJETS_EN_ATTENTE)


def _mots(texte: Any) -> str:
    sans_accents = unicodedata.normalize("NFKD", texte if isinstance(texte, str) else "")
    lettres = "".join(c for c in sans_accents if not unicodedata.combining(c)).casefold()
    return f" {' '.join(re.findall(r'[a-z0-9]+', lettres))} "


def _identite(fiche: dict[str, Any]) -> str:
    return "|".join(_mots(fiche.get(champ)).strip() for champ in ("first_name", "last_name", "company", "email"))


def _nom(fiche: dict[str, Any]) -> str:
    """Le nom tel que la fiche l'affichera."""
    champs = {c: str(fiche.get(c) or "").strip() or None for c in ("first_name", "last_name", "company", "email")}
    nom: str = Contact(**champs).display_name
    return nom


def _est_cite(fiche: dict[str, Any], projet: dict[str, Any]) -> bool:
    texte = _mots(projet.get("name")) + _mots(projet.get("description"))
    return any(len(mot) >= 5 and mot in texte for mot in (_mots(fiche.get("last_name")), _mots(fiche.get("company"))))


def fiche_du_projet(projet: dict[str, Any], fiches: list[dict[str, Any]]) -> dict[str, Any] | None:
    """La fiche de ce tour que le projet concerne ; None au moindre doute."""
    citees = [fiche for fiche in fiches if _est_cite(fiche, projet)]
    if len(citees) == 1:
        return citees[0]
    return fiches[0] if len(fiches) == 1 and projet.get("lier_au_contact_en_attente") is True else None


def preparer_la_carte(carte: dict[str, Any], fiche: dict[str, Any] | None, existante: str | None) -> str:
    """Pose le lien sur la carte du projet ; rend ce que le modèle doit savoir."""
    carte.pop("contact_name", None)
    carte.pop("lier_au_contact_en_attente", None)
    oublier_les_cles_du_moteur(carte)
    if fiche is None:
        return ""
    carte["contact_name"] = _nom(fiche)
    connu = json.loads(existante).get("contact_id") if existante else None
    if connu:
        carte[CONTACT] = connu
        return f" Ce projet sera rattaché à la fiche de {carte['contact_name']}."
    carte[FICHE_ATTENDUE] = _identite(fiche)
    return f" Ce projet sera rattaché à {carte['contact_name']} une fois les deux cartes confirmées."


def oublier_les_cles_du_moteur(arguments: dict[str, Any]) -> None:
    """Un modèle ne choisit pas la fiche : ces clés ne viennent que d'ici."""
    for cle in _CLES_DU_MOTEUR:
        arguments.pop(cle, None)


def _reussite(resultat: str) -> dict[str, Any] | None:
    try:
        recu = json.loads(resultat)
    except (TypeError, ValueError):
        return None
    return recu if isinstance(recu, dict) and recu.get("success") is True and not recu.get("error") else None


async def apres_la_fiche(
    session: AsyncSession, fiche: dict[str, Any], resultat: str, conversation_id: str | None,
) -> str:
    """Le oui sur la fiche : les projets de ce tour la rejoignent."""
    recu = _reussite(resultat)
    if recu is None or not isinstance(contact_id := recu.get("contact_id"), str):
        return ""
    identite = _identite(fiche)
    for _, outil, carte in cartes_soeurs(conversation_id, tour_de_l_accord()):
        if outil == "create_project" and carte.get(FICHE_ATTENDUE) == identite:
            carte[CONTACT] = contact_id
    noms = []
    for projet_id in fiche.get(PROJETS_EN_ATTENTE) or []:
        projet = await session.get(Project, projet_id, populate_existing=True)
        if projet is not None and projet.contact_id is None:
            projet.contact_id = contact_id
            projet.updated_at = datetime.now(UTC)
            session.add(projet)
            noms.append(f"« {projet.name} »")
    if not noms:
        return ""
    await session.commit()
    return (f" Le projet {noms[0]} lui est rattaché." if len(noms) == 1
            else f" Les projets {', '.join(noms)} lui sont rattachés.")


def apres_le_projet(carte: dict[str, Any], resultat: str, conversation_id: str | None) -> str:
    """Le oui sur le projet : rattaché, ou en attente de la fiche."""
    recu = _reussite(resultat)
    if recu is None or recu.get("already_existed") or not (carte.get(CONTACT) or carte.get(FICHE_ATTENDUE)):
        return ""
    nom = carte.get("contact_name")
    if recu.get("contact_id"):
        return f" Il est rattaché à {nom}."
    if not carte.get(CONTACT):
        for _, outil, fiche in cartes_soeurs(conversation_id, tour_de_l_accord()):
            if outil == "create_contact" and _identite(fiche) == carte[FICHE_ATTENDUE]:
                fiche.setdefault(PROJETS_EN_ATTENTE, []).append(recu["project_id"])
                return f" Il sera rattaché à {nom} quand sa fiche sera créée."
    return " Aucun contact ne lui est rattaché."
