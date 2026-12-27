"""Une carte pour renommer un projet ou le terminer, sans changer ses tâches."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any

from app.models.entities import Conversation, Project
from app.models.schemas import ProjectUpdate
from app.services.memory_cards import normaliser
from sqlalchemy import text
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import col, select

if TYPE_CHECKING:
    from app.services.changements import _Carte

_ETATS = {"active": "en cours", "on_hold": "en pause", "completed": "terminé", "cancelled": "annulé"}


async def _dossier(session: AsyncSession, fil: str | None) -> str | None:
    from app.services.changements import Refus

    if not fil:
        return None
    conversation = await session.get(Conversation, fil, populate_existing=True)
    if conversation is None or (conversation.memory_scope == "project" and not conversation.project_id):
        raise Refus("Le dossier de cette conversation est introuvable. Aucun changement.")
    return str(conversation.project_id) if conversation.project_id else None


def _carte(projet: Project, geste: str, titre: str | None, fil: str | None, dossier: str | None) -> _Carte:
    from app.services.changements import Refus, _Carte

    cible = {"id": projet.id, "version": projet.updated_at.replace(tzinfo=None).isoformat(), "fil": fil, "dossier": dossier}
    element = f"Projet « {projet.name} »"
    if geste == "terminer":
        if projet.status not in ("active", "on_hold"):
            raise Refus(f"{element} est déjà {_ETATS.get(projet.status, 'clos')}. Aucun changement.")
        if titre:
            raise Refus("Pour renommer aussi le projet, prépare une autre carte avec modifier et le nouveau titre.")
        return _Carte(element, cible, avant=_ETATS[projet.status], apres="terminé",
                      a_savoir=["Les tâches du projet gardent leur état."], valeurs={"status": "completed"})
    if geste != "modifier":
        raise Refus("Un projet peut être renommé ou terminé. Aucune suppression.")
    if not titre:
        raise Refus("Quel nouveau nom donner au projet ? Indique-le dans titre.")
    if titre == projet.name:
        raise Refus("Ce projet porte déjà ce nom. Aucun changement.")
    return _Carte(element, cible, avant=projet.name, apres=titre, valeurs={"name": titre})


def _mots_du_projet(texte: str) -> set[str]:
    # Les lettres seules comptent dans « Chantier des Lilas A » et « Lilas B ».
    nom = re.sub(r"\b[ld]['’]", "", normaliser(texte))
    return set(re.findall(r"[^\W_]+", nom)) - {
        "le", "la", "les", "de", "du", "des", "mon", "ma", "ce", "projet", "dossier", "chantier",
    }


async def preparer(arguments: dict[str, Any], geste: str, session: AsyncSession, perimetre: Any) -> _Carte:
    from app.services.changements import Refus, _departager, _Element, _nouveau_texte

    fil = perimetre.conversation_id
    dossier = await _dossier(session, fil)
    if perimetre.scope == "project":
        if not perimetre.scope_id or (dossier and dossier != perimetre.scope_id):
            raise Refus("Dossier introuvable. Aucun changement.")
        dossier = perimetre.scope_id

    # Comme la liste des projets, un fil rattaché ne voit que son dossier.
    requete = select(Project.id, Project.name, Project.status)
    if dossier:
        requete = requete.where(Project.id == dossier)
    projets = await session.execute(requete.order_by(col(Project.updated_at).desc()))
    elements = [_Element(id_, nom, _ETATS.get(etat, ""), None, None) for id_, nom, etat in projets]
    cible = _nouveau_texte(arguments, "cible") or ""
    trouves = [e for e in elements if e.identifiant == cible]
    if dossier and normaliser(cible) in {"ce projet", "ce dossier", "ce chantier", "projet actuel"}:
        trouves = elements
    if not trouves and cible:
        trouves = [e for e in elements if normaliser(e.nom) == normaliser(cible)]
    if not trouves:
        # « Chantier des Lilas » ne désigne pas le seul autre chantier du dossier.
        mots = _mots_du_projet(cible)
        if mots:
            trouves = [e for e in elements if mots <= _mots_du_projet(e.nom)]
    choix = _departager(elements, trouves, ("Aucun projet", "Plusieurs projets"), "project")
    projet = await session.get(Project, choix.identifiant, populate_existing=True)
    if projet is None or projet.name != choix.nom:
        raise Refus("La liste des projets a changé. Vérifie le nom avant de réessayer.")
    return _carte(projet, geste, _nouveau_texte(arguments, "titre"), fil, dossier)


async def faire(geste: str, cible: dict[str, Any], valeurs: dict[str, Any], carte: dict[str, Any], session: AsyncSession) -> str:
    from app.routers import memory
    from app.services.changements import _A_CHANGE, Refus, _nouveau_texte

    # Réserver l’écriture avant de relire la carte, puis passer par la même
    # modification que le panneau Projets, avec son index et son journal.
    try:
        await session.execute(text("BEGIN IMMEDIATE"))
    except OperationalError as erreur:
        if "database is locked" not in str(erreur.orig).lower():
            raise
        raise Refus("La liste des projets est occupée. Réessaie dans quelques secondes.") from erreur

    fil, dossier = cible.get("fil"), cible.get("dossier")
    if (fil and await _dossier(session, fil) != dossier) or (dossier and dossier != cible.get("id")):
        raise Refus("Le dossier de cette conversation a changé. Aucun projet modifié.")
    projet = await session.get(Project, cible.get("id"), populate_existing=True)
    if projet is None:
        raise Refus("Ce projet n’existe plus. Aucun changement.")
    if projet.updated_at.replace(tzinfo=None).isoformat() != cible.get("version"):
        raise Refus(f"{carte['element']} {_A_CHANGE}")
    attendu = _carte(projet, geste, _nouveau_texte(valeurs, "name"), fil, dossier)
    if (attendu.element, attendu.avant, attendu.apres, attendu.valeurs) != (
        carte.get("element"), carte.get("avant"), carte.get("apres"), valeurs
    ):
        raise Refus("Le projet ne correspond plus à la carte. Vérifie une nouvelle carte.")
    await memory.update_project(projet.id, ProjectUpdate(**attendu.valeurs), session)
    return f"{attendu.element} terminé." if geste == "terminer" else f"{attendu.element} renommé « {attendu.apres} »."
