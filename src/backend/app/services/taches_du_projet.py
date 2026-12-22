"""Rattacher les tâches au projet demandé dans la même phrase (0.93, Plateau, passe 3).

« Crée un projet Vélos à l'hôtel avec trois tâches » créait les quatre, sans
lien : la fiche du projet n'en montrait aucune. Le nom du projet se lit sur la
carte de chaque tâche. Les cartes se confirment dans l'ordre que la personne
veut : celle qui passe en second fait le lien.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

from app.models.entities import Project, Task
from app.services.tool_confirmations import cartes_soeurs, tour_de_l_accord, tour_du_fil
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select

#: Sur la carte d'une tâche : le projet du même tour.
PROJET = "project_name"
#: Sur la carte du projet : les tâches confirmées avant lui.
TACHES_EN_ATTENTE = "_taches_en_attente"


def _cle(nom: Any) -> str:
    return " ".join(str(nom or "").replace("’", "'").casefold().split())


async def projet_de_la_tache(
    session: Any, projets_du_tour: list[dict[str, Any]], demande: str, conversation_id: str | None,
) -> str | None:
    """Le projet préparé à ce tour, sinon celui de ce fil que la demande nomme. None au moindre doute."""
    noms = [nom for p in projets_du_tour if (nom := str(p.get("name") or "").strip())]
    # Le modèle prépare parfois le projet d'abord, ses tâches ensuite : le projet attend déjà en carte.
    noms = noms or [nom for _, outil, carte in cartes_soeurs(conversation_id, tour_du_fil(conversation_id))
                    if outil == "create_project" and (nom := str(carte.get("name") or "").strip())]
    if noms:
        return noms[0] if len(noms) == 1 else None
    if not conversation_id or not isinstance(session, AsyncSession):
        return None
    du_fil = (await session.execute(select(Project.name).where(
        Project.scope == "conversation", Project.scope_id == conversation_id))).scalars().all()
    cites = [nom for nom in du_fil if _cle(nom) and _cle(nom) in _cle(demande)]
    return cites[0] if len(cites) == 1 else None


async def projet_du_fil(session: AsyncSession, nom: Any, conversation_id: str | None) -> str | None:
    """L'identifiant du projet de ce nom dans ce fil, s'il n'y en a qu'un."""
    if not _cle(nom) or not conversation_id:
        return None
    trouves = [i for i, n in (await session.execute(select(Project.id, Project.name).where(
        Project.scope == "conversation", Project.scope_id == conversation_id))).all() if _cle(n) == _cle(nom)]
    return str(trouves[0]) if len(trouves) == 1 else None


def _reussite(resultat: str) -> dict[str, Any] | None:
    try:
        recu = json.loads(resultat)
    except (TypeError, ValueError):
        return None
    return recu if isinstance(recu, dict) and recu.get("success") is True else None


async def apres_la_tache(session: AsyncSession, carte: dict[str, Any], resultat: str, conversation_id: str | None) -> str:
    """Le oui sur la tâche : rattachée au projet, ou en attente du sien."""
    recu = _reussite(resultat)
    if recu is None or not carte.get(PROJET) or not isinstance(tache_id := recu.get("task_id"), str):
        return ""
    if projet := await projet_du_fil(session, carte[PROJET], conversation_id):
        return f" Elle est dans le projet {carte[PROJET]}." if await _rattacher(session, [tache_id], projet) else ""
    for _, outil, attendu in cartes_soeurs(conversation_id, tour_de_l_accord()):
        if outil == "create_project" and _cle(attendu.get("name")) == _cle(carte[PROJET]):
            attendu.setdefault(TACHES_EN_ATTENTE, []).append(tache_id)
            return f" Elle rejoindra le projet {carte[PROJET]} quand il sera créé."
    return ""


async def apres_le_projet(session: AsyncSession, carte: dict[str, Any], resultat: str) -> str:
    """Le oui sur le projet : les tâches déjà confirmées le rejoignent."""
    recu = _reussite(resultat)
    if recu is None or not carte.get(TACHES_EN_ATTENTE) or not isinstance(projet_id := recu.get("project_id"), str):
        return ""
    nombre = await _rattacher(session, carte[TACHES_EN_ATTENTE], projet_id)
    return "" if not nombre else " La tâche déjà créée le rejoint." if nombre == 1 else f" Les {nombre} tâches déjà créées le rejoignent."


async def _rattacher(session: AsyncSession, taches: list[str], projet_id: str) -> int:
    nombre = 0
    for identifiant in taches:
        tache = await session.get(Task, identifiant, populate_existing=True)
        if tache is not None and tache.project_id is None:
            tache.project_id, tache.updated_at = projet_id, datetime.now(UTC)
            session.add(tache)
            nombre += 1
    if nombre:
        await session.commit()
    return nombre
