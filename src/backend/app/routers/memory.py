"""
THÉRÈSE v2 - Memory Router

Endpoints for memory management (contacts, projects, search).
"""

import asyncio
import json
import logging
import time
from typing import TYPE_CHECKING, Any, Literal

from app.models.database import get_session, replier_texte_pour_recherche
from app.models.entities import Contact, Conversation, FileMetadata, Project
from app.models.schemas import (
    MESSAGE_FICHE_SANS_IDENTITE,
    ContactCreate,
    ContactResponse,
    ContactUpdate,
    MemorySearchRequest,
    MemorySearchResponse,
    MemorySearchResult,
    ProjectCreate,
    ProjectResponse,
    ProjectUpdate,
    fiche_identifiable,
)
from app.routers.memory_cards import router as memory_cards_router
from app.routers.memory_drafts import router as brouillons_router
from app.services.action_journal import clause_du_contact as clause_activites_du_contact
from app.services.audit import AuditAction, log_activity
from app.services.civil_time import date_civile_paris
from app.services.origines_documentaires import documents_par_fiche
from app.services.projet_ensemble import (
    LIMITE_MAXIMALE,
    LIMITE_PAR_DEFAUT,
    clause_contacts_ranges,
    clause_conversations,
    clause_documents,
    clause_fichiers,
    clause_livrables,
    clause_rendez_vous,
    clause_sous_dossiers,
    clause_taches,
    lire_l_ensemble,
    racine_des_depots,
)
from app.services.qdrant import get_qdrant_service
from app.services.scoring import update_contact_score
from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from sqlalchemy import ColumnElement, func, or_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import col, select

if TYPE_CHECKING:
    from datetime import datetime
logger = logging.getLogger(__name__)

router = APIRouter()
router.include_router(brouillons_router)


# Lot F : un ILIKE « e » chargeait l'annuaire, notait en Python, n'en gardait
# que 10. 200 lignes, pas plus : au-delà on avoue la troncature.
PLAFOND_ILIKE_MEMOIRE = 200


def _requete_contacts_mot_cle(query: str, plafond: int = PLAFOND_ILIKE_MEMOIRE) -> Any:
    like_pattern = f"%{query}%"
    nom_complet = func.coalesce(Contact.first_name, "").concat(" ").concat(func.coalesce(Contact.last_name, ""))
    criteres = [
        Contact.first_name.ilike(like_pattern),
        Contact.last_name.ilike(like_pattern),
        Contact.company.ilike(like_pattern),
        Contact.email.ilike(like_pattern),
        Contact.notes.ilike(like_pattern),
        func.instr(func.replier_texte(nom_complet), replier_texte_pour_recherche(query)) > 0,
    ]
    separateurs = " .+-()\u00a0\u202f"
    chiffres = query.translate(str.maketrans("", "", separateurs))
    if chiffres.isascii() and chiffres.isdigit():
        telephone: ColumnElement[str] = func.coalesce(Contact.phone, "")
        for separateur in separateurs:
            telephone = func.replace(telephone, separateur, "")
        criteres.append(telephone.contains(chiffres))
    return select(Contact).where(or_(*criteres)).limit(plafond)


def _requete_projets_mot_cle(query: str, plafond: int = PLAFOND_ILIKE_MEMOIRE) -> Any:
    like_pattern = f"%{query}%"
    return (
        select(Project)
        .where(
            (Project.name.ilike(like_pattern))
            | (Project.description.ilike(like_pattern))
            | (Project.notes.ilike(like_pattern))
        )
        .limit(plafond)
    )


# ============================================================
# Helper Functions for Embeddings
# ============================================================


def _contact_to_embedding_text(contact: Contact) -> str:
    """Build searchable text from a contact for embedding."""
    parts = [
        f"Contact: {contact.display_name}",
    ]
    if contact.company:
        parts.append(f"Entreprise: {contact.company}")
    if contact.email:
        parts.append(f"Email: {contact.email}")
    if contact.phone:
        parts.append(f"Téléphone: {contact.phone}")
    if contact.notes:
        parts.append(f"Notes: {contact.notes}")
    if contact.tags:
        tags = json.loads(contact.tags)
        if tags:
            parts.append(f"Tags: {', '.join(tags)}")
    return "\n".join(parts)


def _project_to_embedding_text(project: Project) -> str:
    """Build searchable text from a project for embedding."""
    parts = [
        f"Projet: {project.name}",
    ]
    if project.description:
        parts.append(f"Description: {project.description}")
    if project.status:
        parts.append(f"Statut: {project.status}")
    if project.budget:
        parts.append(f"Budget: {project.budget}€")
    if project.notes:
        parts.append(f"Notes: {project.notes}")
    if project.tags:
        tags = json.loads(project.tags)
        if tags:
            parts.append(f"Tags: {', '.join(tags)}")
    return "\n".join(parts)


# Les tâches asyncio ne sont retenues que par une référence forte (BUG-172).
_INDEXATIONS_DE_FICHES: set[asyncio.Task[None]] = set()
# B-1234 : demande d'arrêt lue entre deux fiches (voir arreter_les_indexations_de_fiches).
_ARRET_DES_INDEXATIONS = asyncio.Event()
# B-1283 : fiches rendues (non indexées) par un arrêt, pour les relancer si
# l'opération qui l'a demandé n'a finalement pas lieu.
_FICHES_RENDUES: list[str] = []


def indexer_fiches_en_arriere_plan(fiches: list[Contact]) -> None:
    """B-1204 : indexe des fiches importées APRÈS la réponse.

    Un vecteur prend jusqu'à 19 s sur une machine modeste (BUG-172) : indexer
    dans la requête un carnet de quelques fiches dépassait le délai client de
    30 s, l'écran annonçait un échec et une relance recréait en double les
    fiches sans courriel. Les fiches sont enregistrées, l'index suit ;
    `_embed_contact` est déjà sans effet de bord en cas d'échec.
    """
    if not fiches:
        return

    _lancer_l_indexation([fiche.id for fiche in fiches])


def reprendre_les_indexations_de_fiches(identifiants: list[str]) -> None:
    """B-1283 : relance les fiches rendues par un arrêt quand l'opération qui
    l'avait demandé n'a pas lieu (plafond expiré, annulation) ; sinon ces
    fiches, bien enregistrées, restaient hors de l'index pour de bon."""
    if identifiants:
        _lancer_l_indexation(list(identifiants))


def _lancer_l_indexation(identifiants: list[str]) -> None:
    tache = asyncio.create_task(_indexer_des_fiches(identifiants))
    _INDEXATIONS_DE_FICHES.add(tache)
    tache.add_done_callback(_INDEXATIONS_DE_FICHES.discard)


async def _indexer_des_fiches(identifiants: list[str]) -> None:
    echecs = tentees = 0
    try:
        for position, identifiant in enumerate(identifiants):
            if _ARRET_DES_INDEXATIONS.is_set():
                # B-1283 : rendues, pas jetées.
                _FICHES_RENDUES.extend(identifiants[position:])
                return
            tentees += 1
            try:
                await _indexer_une_fiche(identifiant)
            except Exception:
                # B-1239 : une fiche en erreur ne fait plus mourir la tâche
                # en silence ; les suivantes sont indexées. B-1258 : une
                # panne qui se répète ne laisse qu'une trace, puis un décompte.
                echecs += 1
                if echecs == 1:
                    logger.warning(
                        "Indexation de fond de la fiche %s en échec", identifiant, exc_info=True
                    )
                else:
                    logger.debug("Indexation de fond de la fiche %s en échec", identifiant)
    finally:
        if echecs > 1:
            logger.warning(
                # B-1279 : sur les fiches TENTÉES ; un arrêt laisse les autres de côté.
                "Indexation de fond : %d fiches sur %d en échec", echecs, tentees
            )

async def _indexer_une_fiche(identifiant: str) -> None:
    from app.models.database import get_session_context

    # B-1222 : l'état de la base fait foi, pas l'instantané de
    # l'import. Une fiche supprimée entre-temps n'est pas réindexée,
    # et une fiche modifiée l'est dans son état courant.
    async with get_session_context() as session:
        fiche = await session.get(Contact, identifiant)
    if fiche is None:
        return
    await _embed_contact(fiche)
    async with get_session_context() as session:
        encore_la = await session.get(Contact, identifiant)
    if encore_la is None:
        # Supprimée PENDANT le calcul du vecteur : on le retire.
        await _delete_embedding(identifiant)


async def arreter_les_indexations_de_fiches() -> list[str]:
    """B-1222 : avant une purge ou une restauration, les indexations de fond
    en cours sont arrêtées et attendues ; sinon elles réécrivaient dans Qdrant
    des fiches que la purge venait d'effacer.

    B-1283 : rend les fiches laissées en route. Si l'appelant renonce ensuite
    à son opération, il les relance (`reprendre_les_indexations_de_fiches`) ;
    si cet arrêt est lui-même annulé, il les relance seul."""
    # B-1234 : ANNULER ne suffit pas. Le vecteur se calcule et s'écrit dans
    # un fil (asyncio.to_thread) que l'annulation n'arrête pas : il écrivait
    # dans la collection recréée après la purge. On demande l'arrêt entre
    # deux fiches, puis on ATTEND la fin de la fiche en vol, fil compris.
    _ARRET_DES_INDEXATIONS.set()
    try:
        taches = list(_INDEXATIONS_DE_FICHES)
        if taches:
            # B-1270 : `asyncio.wait` n'annule pas ce qu'il attend ; un gather
            # annulé annulait la fiche en vol, dont le fil écrivait quand même.
            await asyncio.wait(taches)
    except BaseException:
        # Annulé : l'opération n'aura pas lieu, rien ne doit rester en route.
        # Les tâches relancées ne démarrent qu'après le finally (drapeau levé).
        reprendre_les_indexations_de_fiches(_vider_les_fiches_rendues())
        raise
    finally:
        _ARRET_DES_INDEXATIONS.clear()
    return _vider_les_fiches_rendues()


def _vider_les_fiches_rendues() -> list[str]:
    rendues = list(_FICHES_RENDUES)
    _FICHES_RENDUES.clear()
    return rendues


async def _embed_contact(contact: Contact) -> None:
    """Add or update contact embedding in Qdrant."""
    try:
        qdrant = get_qdrant_service()
        # Delete existing embedding first
        await qdrant.async_delete_by_entity(contact.id)
        # Add new embedding
        text = _contact_to_embedding_text(contact)
        await qdrant.async_add_memory(
            text=text,
            memory_type="contact",
            entity_id=contact.id,
            metadata={
                "name": contact.display_name,
                "company": contact.company,
                "email": contact.email,
                # 0.43 : sans périmètre dans le payload, l'embedding d'un
                # contact de projet remontait dans le contexte de TOUTES les
                # conversations — la cloison SQL de `read_contact` était
                # contournée par le RAG.
                "scope": contact.scope or "global",
                "scope_id": contact.scope_id,
            },
        )
        logger.debug(f"Embedded contact {contact.id}")
    except Exception as e:
        logger.warning(f"Failed to embed contact {contact.id}: {e}")


async def _embed_project(project: Project) -> None:
    """Add or update project embedding in Qdrant."""
    try:
        qdrant = get_qdrant_service()
        # Delete existing embedding first
        await qdrant.async_delete_by_entity(project.id)
        # Add new embedding
        text = _project_to_embedding_text(project)
        await qdrant.async_add_memory(
            text=text,
            memory_type="project",
            entity_id=project.id,
            metadata={
                "name": project.name,
                "status": project.status,
                "budget": project.budget,
                "scope": project.scope or "global",
                "scope_id": project.scope_id,
            },
        )
        logger.debug(f"Embedded project {project.id}")
    except Exception as e:
        logger.warning(f"Failed to embed project {project.id}: {e}")


async def _delete_embedding(entity_id: str) -> None:
    """Delete embedding from Qdrant."""
    try:
        qdrant = get_qdrant_service()
        await qdrant.async_delete_by_entity(entity_id)
        logger.debug(f"Deleted embedding for {entity_id}")
    except Exception as e:
        logger.warning(f"Failed to delete embedding {entity_id}: {e}")


async def _purger_le_depot_du_dossier(project_id: str) -> bool:
    """Retire du DISQUE le dépôt THÉRÈSE d'un dossier supprimé.

    B-021 : la suppression comptait ses fichiers (`cascade_deleted["files"]`)
    en ne retirant que les lignes SQLite. Les octets restaient dans
    `<data_dir>/projects/<id>/files/`, invisibles de l'interface et
    indéracinables.

    Périmètre STRICT, et c'est tout le correctif : seul le dossier de dépôt de
    THÉRÈSE part. `FileMetadata.scope == "project"` couvre aussi les fichiers
    indexés SUR PLACE depuis la racine de synchronisation de l'utilisateur -
    effacer d'après la table détruirait ses propres documents. On efface donc
    d'après un chemin que l'application a elle-même construit, jamais d'après
    un chemin qu'elle a seulement lu.

    La base est déjà commitée quand on arrive ici. Le résultat indique si le
    dépôt a bien disparu, pour permettre à l'appelant de signaler un reste.
    """
    import asyncio
    import shutil

    try:
        # P-148 : la même racine que celle qui distingue, dans la route
        # d'ensemble, les fichiers déposés des fichiers indexés sur place.
        racine = racine_des_depots()
        # Un identifiant qui contient un séparateur n'est pas un identifiant :
        # `a/../b` se RÉSOUT dans la racine, sur le dépôt d'un autre dossier.
        # Le contrôle porte donc sur la forme AVANT la résolution, et le
        # `is_relative_to` qui suit ferme le reste (chaîne vide, « .. » nu).
        if "/" in project_id or "\\" in project_id:
            logger.warning(
                "Purge disque refusée : identifiant de dossier porteur d'un "
                "séparateur de chemin (%r)",
                project_id,
            )
            return False
        depot = (racine / project_id).resolve()
        if depot == racine or not depot.is_relative_to(racine):
            logger.warning(
                "Purge disque refusée pour un identifiant de dossier suspect : %r",
                project_id,
            )
            return False
        if depot.exists():
            # Leçon D5 (27/08) : le travail DISQUE ne reste pas sur la boucle
            # d'événements. Un dépôt volumineux, ou une racine sur un volume
            # réseau qui se réveille, gèlerait toute l'application.
            await asyncio.to_thread(shutil.rmtree, depot)
            if depot.exists():
                logger.error("Le dépôt disque du dossier %s existe encore", project_id)
                return False
            logger.info("Dépôt disque du dossier %s retiré : %s", project_id, depot)
        return True
    except Exception:
        logger.exception("Purge disque du dossier %s en échec", project_id)
        return False


async def _nettoyer_et_supprimer_projet(
    session: AsyncSession, project: Project
) -> dict[str, int]:
    """Supprime un dossier sans conserver de référence sur son identifiant.

    Qdrant passe avant SQLite et ses erreurs remontent. Après l'incident du
    30/08, supprimer la ligne tout en servant encore ses fragments serait un
    faux succès plus grave qu'une suppression refusée.

    P-148 : chaque famille est lue par la clause de `projet_ensemble`, la même
    que celle de la route d'ensemble. La confirmation annonce ainsi le compte
    que cette fonction exécute (et qu'elle rend dans son rapport).
    """
    from app.models.entities import CalendarEvent, Deliverable, Document, Task
    from app.services.project_sync_service import retirer_racine

    project_id = project.id
    files = (
        await session.execute(select(FileMetadata).where(clause_fichiers(project_id)))
    ).scalars().all()

    qdrant = get_qdrant_service()
    # Un fragment dont la ligne SQLite a déjà disparu n'est pas énumérable
    # ci-dessus. La purge du périmètre ferme ce résidu avant que le dossier ne
    # disparaisse ; l'échec remonte et laisse toute la base intacte.
    await qdrant.async_delete_by_scope("project", project_id)
    for file in files:
        await qdrant.async_delete_by_entity(file.id)
    await qdrant.async_delete_by_entity(project_id)

    # La racine vit dans une transaction dédiée avec ses propres verrous. Elle
    # est détachée avant le commit métier pour qu'un dossier supprimé ne bloque
    # jamais la réutilisation du même chemin après redémarrage.
    await retirer_racine(project_id)

    for file in files:
        await session.delete(file)

    conversations = (
        await session.execute(select(Conversation).where(clause_conversations(project_id)))
    ).scalars().all()
    for conversation in conversations:
        conversation.project_id = None
        conversation.memory_scope = "global"
        session.add(conversation)

    documents = (
        await session.execute(select(Document).where(clause_documents(project_id)))
    ).scalars().all()
    for document in documents:
        document.project_id = None
        session.add(document)

    events = (
        await session.execute(select(CalendarEvent).where(clause_rendez_vous(project_id)))
    ).scalars().all()
    for event in events:
        event.project_id = None
        session.add(event)

    # B-1503 : contacts et sous-dossiers rangés dans le dossier repassent au
    # périmètre général, comme les conversations. Cloisonnés sur un
    # identifiant mort, ils ne remontaient plus dans aucune conversation ; leur
    # vecteur, effacé plus haut avec ceux du dossier, est recréé ici.
    contacts_ranges = (
        await session.execute(select(Contact).where(clause_contacts_ranges(project_id)))
    ).scalars().all()
    sous_dossiers = (
        await session.execute(select(Project).where(clause_sous_dossiers(project_id)))
    ).scalars().all()
    for element in (*contacts_ranges, *sous_dossiers):
        element.scope = "global"
        element.scope_id = None
        session.add(element)
    for fiche in contacts_ranges:
        await _embed_contact(fiche)
    for dossier in sous_dossiers:
        await _embed_project(dossier)

    # B-179 : `Project.tasks` et `Project.deliverables` portent
    # `cascade_delete=True`. Ces deux familles disparaissent donc avec le
    # dossier, sans que le rapport les ait jamais nommées : on lisait une liste
    # qui se donnait pour exhaustive en perdant des tâches. Le comptage passe
    # par une requête et JAMAIS par `project.tasks` : lire la collection ici
    # déclencherait un chargement paresseux hors du greenlet asyncio.
    taches = (
        await session.execute(select(Task).where(clause_taches(project_id)))
    ).scalars().all()
    livrables = (
        await session.execute(select(Deliverable).where(clause_livrables(project_id)))
    ).scalars().all()

    from app.models.entities import Activity
    from app.services.action_journal import effacer_activites
    nombre_activites = await effacer_activites(session, col(Activity.project_id) == project_id)
    from app.services.memory_cards import effacer_liees
    fiches_effacees = await effacer_liees(session, project_id=project_id)
    await session.delete(project)
    return {
        "memory_cards": fiches_effacees,
        "activities": nombre_activites,
        "files": len(files),
        "conversations_detachees": len(conversations),
        "documents_detaches": len(documents),
        "evenements_detaches": len(events),
        "contacts_rendus_au_general": len(contacts_ranges),
        "sous_dossiers_rendus_au_general": len(sous_dossiers),
        "taches_supprimees": len(taches),
        "livrables_supprimes": len(livrables),
    }


# ============================================================
# Search Endpoints
# ============================================================


@router.post("/search", response_model=MemorySearchResponse)
async def search_memory(
    request: MemorySearchRequest,
    session: AsyncSession = Depends(get_session),
):
    """
    Search across all memory entities.

    Combines keyword search with semantic search (Qdrant) for hybrid results.
    """
    start_time = time.time()
    results_map: dict[str, MemorySearchResult] = {}

    query_lower = request.query.lower()

    # La base SQL fait autorité sur l'appartenance des fichiers, y compris si
    # un ancien fragment vectoriel porte encore un périmètre périmé.
    scope = request.scope or "global"
    scope_id = request.scope_id if scope == "project" else None
    conversation_id = None
    if request.scope and request.conversation_id:
        conversation = await session.get(Conversation, request.conversation_id)
        if conversation and (
            (scope == "project" and scope_id and conversation.project_id == scope_id)
            or (scope == "global" and not conversation.project_id)
        ):
            conversation_id = conversation.id
    fichiers_visibles = [FileMetadata.scope == "global"]
    if scope == "project" and scope_id:
        fichiers_visibles.append((FileMetadata.scope == "project") & (FileMetadata.scope_id == scope_id))
    if conversation_id:
        fichiers_visibles.append(
            (FileMetadata.scope == "conversation") & (FileMetadata.scope_id == conversation_id)
        )
    cloison_fichiers = or_(*fichiers_visibles) & FileMetadata.scope_provisoire.is_(False)

    # Map entity_types to Qdrant memory_types
    memory_types = None
    if request.entity_types:
        memory_types = request.entity_types

    # ============================================================
    # Phase 1: Semantic Search (Qdrant)
    # ============================================================
    try:
        qdrant = get_qdrant_service()
        semantic_results = await qdrant.async_search(
            query=request.query,
            memory_types=memory_types,
            limit=request.limit * 2,  # Get more to merge with keyword results
            score_threshold=0.5,  # Lower threshold for semantic
            **({"scope": scope, "scope_id": scope_id, "conversation_id": conversation_id}
               if memory_types == ["file"] else {}),
        ) if request.include_semantic else []

        # Lot F : un SELECT par hit. On groupe par type, une requête chacun.
        ids_contact = [
            hit.get("entity_id")
            for hit in semantic_results
            if hit.get("entity_id") and hit.get("type") == "contact"
        ]
        ids_projet = [
            hit.get("entity_id")
            for hit in semantic_results
            if hit.get("entity_id") and hit.get("type") == "project"
        ]
        contacts_par_id: dict[str, Contact] = {}
        if ids_contact:
            charge = await session.execute(
                select(Contact).where(Contact.id.in_(ids_contact))
            )
            contacts_par_id = {c.id: c for c in charge.scalars().all()}
        projets_par_id: dict[str, Project] = {}
        if ids_projet:
            charge = await session.execute(
                select(Project).where(Project.id.in_(ids_projet))
            )
            projets_par_id = {p.id: p for p in charge.scalars().all()}

        ids_fichiers = [hit.get("entity_id") for hit in semantic_results
                        if hit.get("type") == "file" and hit.get("entity_id")]
        fichiers_par_id: dict[str, FileMetadata] = {}
        if ids_fichiers:
            fichiers_semantiques = await session.execute(select(FileMetadata).where(
                col(FileMetadata.id).in_(ids_fichiers), cloison_fichiers
            ))
            fichiers_par_id = {f.id: f for f in fichiers_semantiques.scalars().all()}

        for hit in semantic_results:
            entity_id = hit.get("entity_id")
            if not entity_id:
                continue
            entity_type = hit.get("type", "")
            if request.entity_types and entity_type not in request.entity_types:
                continue
            if entity_id in results_map and results_map[entity_id].score >= hit.get("score", 0.0):
                continue
            title = ""
            content = ""
            metadata: dict[str, Any] = {}

            if entity_type == "contact":
                contact = contacts_par_id.get(entity_id)
                if contact:
                    title = contact.display_name
                    content = contact.notes or ""
                    metadata = {"company": contact.company, "email": contact.email}

            elif entity_type == "project":
                project = projets_par_id.get(entity_id)
                if project:
                    title = project.name
                    content = project.description or ""
                    metadata = {"status": project.status, "budget": project.budget}

            elif entity_type == "file":
                fichier = fichiers_par_id.get(entity_id)
                if fichier:
                    title = fichier.name
                    content = hit.get("text") or ""
                    metadata = {"path": fichier.path, "extension": fichier.extension}

            if title:
                results_map[entity_id] = MemorySearchResult(
                    id=entity_id,
                    entity_type=entity_type,
                    title=title,
                    content=content,
                    score=hit.get("score", 0.0),
                    metadata=metadata,
                )

    except Exception as e:
        logger.warning(f"Semantic search failed, falling back to keyword: {e}")

    # ============================================================
    # Phase 2: Keyword Search (fallback/complement)
    # ============================================================

    # Search contacts - filtrage SQL ILIKE au lieu de charger tout en mémoire
    ilike_tronque = False
    if not request.entity_types or "contact" in request.entity_types:
        contact_stmt = _requete_contacts_mot_cle(request.query)
        contact_results = await session.execute(contact_stmt)
        contacts_ilike = list(contact_results.scalars().all())
        if len(contacts_ilike) >= PLAFOND_ILIKE_MEMOIRE:
            ilike_tronque = True
        cherchee = replier_texte_pour_recherche(request.query).strip()
        for contact in contacts_ilike:
            # 0.93 (Plateau, passe 7) : « Véronique Turrel » tapée en entier sortait derrière cinquante Véronique et autres Turrel, puis
            # du résultat. Avec trois cents fiches, l'écran disait « Aucun contact ne correspond » à une cliente qui est au carnet.
            litteral = bool(cherchee) and any(cherchee in replier_texte_pour_recherche(x) for x in (
                f"{contact.first_name or ''} {contact.last_name or ''}", contact.company or "", contact.email or ""))
            if contact.id in results_map:
                if litteral:
                    results_map[contact.id].score = 1.0
                continue  # Already found via semantic

            searchable = " ".join(
                filter(
                    None,
                    [
                        contact.first_name,
                        contact.last_name,
                        contact.company,
                        contact.email,
                        contact.notes,
                    ],
                )
            ).lower()

            score = searchable.count(query_lower) / max(len(searchable.split()), 1)
            results_map[contact.id] = MemorySearchResult(
                id=contact.id,
                entity_type="contact",
                title=contact.display_name,
                content=contact.notes or "",
                score=1.0 if litteral else min(score * 0.8, 0.8),  # Cap keyword results below semantic
                metadata={"company": contact.company, "email": contact.email},
            )

    # Search projects - filtrage SQL ILIKE au lieu de charger tout en mémoire
    if not request.entity_types or "project" in request.entity_types:
        project_stmt = _requete_projets_mot_cle(request.query)
        project_results = await session.execute(project_stmt)
        projets_ilike = list(project_results.scalars().all())
        if len(projets_ilike) >= PLAFOND_ILIKE_MEMOIRE:
            ilike_tronque = True
        for project in projets_ilike:
            if project.id in results_map:
                continue  # Already found via semantic

            searchable = " ".join(
                filter(None, [project.name, project.description, project.notes])
            ).lower()

            if query_lower in searchable:
                score = searchable.count(query_lower) / max(len(searchable.split()), 1)
                results_map[project.id] = MemorySearchResult(
                    id=project.id,
                    entity_type="project",
                    title=project.name,
                    content=project.description or "",
                    score=min(score * 0.8, 0.8),  # Cap keyword results below semantic
                    metadata={"status": project.status, "budget": project.budget},
                )

    # Un mot exact de l'index doit précéder les rapprochements sémantiques.
    fichiers_exacts: set[str] = set()
    if not request.entity_types or "file" in request.entity_types:
        try:
            fragments = await get_qdrant_service().async_rechercher_contenu_fichiers(
                request.query, PLAFOND_ILIKE_MEMOIRE, scope=scope,
                scope_id=scope_id, conversation_id=conversation_id,
            )
            ilike_tronque |= len(fragments) >= PLAFOND_ILIKE_MEMOIRE
            textes = {f["entity_id"]: f["text"] for f in fragments}
            if textes:
                charge = await session.execute(select(FileMetadata).where(
                    col(FileMetadata.id).in_(textes), cloison_fichiers
                ))
                for fichier in charge.scalars().all():
                    fichiers_exacts.add(fichier.id)
                    results_map[fichier.id] = MemorySearchResult(
                        id=fichier.id, entity_type="file", title=fichier.name,
                        content=textes[fichier.id], score=1.0,
                        metadata={"path": fichier.path, "extension": fichier.extension},
                    )
        except Exception as erreur:
            logger.warning("Recherche littérale dans l'index indisponible : %s", erreur)

        # Sans index, le nom reste consultable.
        fichiers_mot_cle = await session.execute(select(FileMetadata).where(
            col(FileMetadata.name).ilike(f"%{request.query}%"), cloison_fichiers
        ).limit(PLAFOND_ILIKE_MEMOIRE))
        fichiers = list(fichiers_mot_cle.scalars().all())
        ilike_tronque |= len(fichiers) >= PLAFOND_ILIKE_MEMOIRE
        for fichier_nom in fichiers:
            if fichier_nom.id not in results_map:
                results_map[fichier_nom.id] = MemorySearchResult(id=fichier_nom.id, entity_type="file",
                    title=fichier_nom.name, content="", score=0.4,
                    metadata={"path": fichier_nom.path, "extension": fichier_nom.extension})

    # Sort by score and limit
    results = sorted(results_map.values(), key=lambda x: (x.id in fichiers_exacts, x.score), reverse=True)
    total = len(results)
    results = results[: request.limit]

    search_time_ms = (time.time() - start_time) * 1000

    return MemorySearchResponse(
        query=request.query,
        results=results,
        total=total,
        search_time_ms=search_time_ms,
        truncated=ilike_tronque or total > request.limit,
    )


# ============================================================
# Contact Endpoints
# ============================================================


def _contact_to_response(contact: Contact) -> ContactResponse:
    """Convertit Contact entity en ContactResponse schema avec CRM fields."""
    return ContactResponse(
        id=contact.id,
        first_name=contact.first_name,
        last_name=contact.last_name,
        company=contact.company,
        email=contact.email,
        phone=contact.phone,
        address=contact.address,
        notes=contact.notes,
        tags=json.loads(contact.tags) if contact.tags else None,
        # CRM fields (Phase 5)
        stage=contact.stage,
        score=contact.score,
        source=contact.source,
        last_interaction=contact.last_interaction,
        next_follow_up=contact.next_follow_up,
        # Scope (L6)
        scope=contact.scope,
        scope_id=contact.scope_id,
        # RGPD fields (Phase 6)
        rgpd_base_legale=contact.rgpd_base_legale,
        rgpd_date_collecte=contact.rgpd_date_collecte,
        rgpd_date_expiration=contact.rgpd_date_expiration,
        rgpd_consentement=contact.rgpd_consentement,
        created_at=contact.created_at,
        updated_at=contact.updated_at,
    )


@router.get("/origines/{genre}/{identifiant}")
async def origine_de_la_fiche(
    genre: Literal["contact", "project", "task", "invoice", "event"], identifiant: str,
    session: AsyncSession = Depends(get_session),
) -> dict[str, list[str]]:
    """0.93 : les documents dont cette fiche a été tirée ; aucun pour une fiche ordinaire."""
    return {"documents": (await documents_par_fiche(session, genre, [identifiant])).get(identifiant, [])}


@router.get("/contacts", response_model=list[ContactResponse])
async def list_contacts(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    scope: Literal["global", "project", "conversation"] | None = Query(default=None),
    scope_id: str | None = Query(default=None),
    include_global: bool = Query(default=True),
    has_source: bool | None = Query(default=None),
    session: AsyncSession = Depends(get_session),
):
    """List all contacts with optional scope and source filter."""
    query = select(Contact).order_by(Contact.updated_at.desc())

    # Filter by source presence (CRM doublons fix)
    if has_source is True:
        query = query.where(Contact.source.isnot(None))
    elif has_source is False:
        query = query.where(Contact.source.is_(None))

    # Apply scope filter (E3-05)
    if scope:
        if include_global:
            query = query.where(
                ((Contact.scope == scope) & (Contact.scope_id == scope_id))
                | (Contact.scope == "global") | Contact.scope.is_(None)
            )
        else:
            query = query.where(
                (Contact.scope == scope) & (Contact.scope_id == scope_id)
            )

    result = await session.execute(query.offset(offset).limit(limit))
    contacts = result.scalars().all()

    return [_contact_to_response(c) for c in contacts]


@router.post("/contacts", response_model=ContactResponse)
async def create_contact(
    request: ContactCreate,
    session: AsyncSession = Depends(get_session),
):
    """Create a new contact."""
    contact = Contact(
        first_name=request.first_name,
        last_name=request.last_name,
        company=request.company,
        email=request.email,
        phone=request.phone,
        # B2 : l'adresse était DÉCLARÉE par le schéma et jetée ici. L'artisan
        # l'envoyait, elle revenait vide — et un devis sans adresse ne s'envoie
        # pas.
        address=request.address,
        notes=request.notes,
        tags=json.dumps(request.tags) if request.tags else None,
        # CRM fields (Phase 5)
        stage=request.stage,
        source=request.source,
        next_follow_up=request.next_follow_up,
        # Scope (L6) : rattachement conversation/projet (defaut global si non fourni)
        scope="project" if request.scope == "project" and request.scope_id else "global",
        scope_id=request.scope_id if request.scope == "project" else None,
    )
    session.add(contact)
    await session.commit()
    await session.refresh(contact)

    # Auto-embed to Qdrant for semantic search
    await _embed_contact(contact)

    # Calculate initial score (Phase 5 CRM)
    from datetime import UTC, datetime
    contact.last_interaction = datetime.now(UTC)
    await update_contact_score(session, contact, reason="initial_creation")
    await session.commit()
    await session.refresh(contact)

    # Audit log (US-SEC-05)
    await log_activity(
        session,
        AuditAction.CONTACT_CREATED,
        resource_type="contact",
        resource_id=contact.id,
        details=json.dumps({"name": contact.display_name, "stage": contact.stage, "score": contact.score}),
    )

    logger.info(f"Contact created: {contact.id} with stage={contact.stage}, score={contact.score}")

    return _contact_to_response(contact)



# ============================================================
# Import / Export Contacts (VCF)
# ============================================================


@router.post("/contacts/import")
async def import_vcf_contacts(
    file: UploadFile = File(..., description="Fichier .vcf (VCard)"),
    update_existing: bool = Query(True, description="Mettre à jour les contacts existants (même e-mail, sinon mêmes prénom et nom)"),
    session: AsyncSession = Depends(get_session),
):
    """Importe des contacts depuis un fichier VCard (.vcf).

    B-1381 : même import que le Pipeline (`/api/crm/import/vcf`), par
    `services/import_vcard.py` : une règle de doublon, un bilan.
    """
    from app.services.import_vcard import ImportRefuse, importer_des_vcard

    contenu = await file.read()
    try:
        return await importer_des_vcard(session, file.filename, contenu, mettre_a_jour=update_existing)
    except ImportRefuse as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.get("/contacts/export")
async def export_vcf_contacts(
    session: AsyncSession = Depends(get_session),
):
    """
    Exporte tous les contacts au format VCard (.vcf).
    """
    import vobject
    from fastapi.responses import Response as RawResponse

    result = await session.execute(select(Contact).order_by(Contact.last_name, Contact.first_name))
    contacts = result.scalars().all()

    vcf_parts: list[str] = []

    for c in contacts:
        vcard = vobject.vCard()

        n = vcard.add("n")
        n.value = vobject.vcard.Name(family=c.last_name or "", given=c.first_name or "")

        fn = vcard.add("fn")
        fn.value = c.display_name

        if c.company:
            org = vcard.add("org")
            org.value = [c.company]

        if c.email:
            email_prop = vcard.add("email")
            email_prop.value = c.email
            email_prop.type_param = "INTERNET"

        if c.phone:
            tel = vcard.add("tel")
            tel.value = c.phone
            tel.type_param = "CELL"

        if c.address:
            adr = vcard.add("adr")
            adr.value = vobject.vcard.Address(street=c.address)

        if c.notes:
            note = vcard.add("note")
            note.value = c.notes

        # B-1389 : les étiquettes partent dans CATEGORIES, la propriété vCard
        # standard ; elles disparaissaient du fichier sans le dire.
        from app.services.crm_utils import etiquettes_lues

        etiquettes = etiquettes_lues(c.tags)
        if etiquettes:
            categories = vcard.add("categories")
            categories.value = etiquettes

        vcf_parts.append(vcard.serialize())

    vcf_content = "\n".join(vcf_parts)

    return RawResponse(
        content=vcf_content.encode("utf-8"),
        media_type="text/vcard",
        headers={
            "Content-Disposition": "attachment; filename=therese-contacts.vcf",
        },
    )



@router.get("/contacts/par-adresse")
async def contacts_par_adresse(
    email: str = Query(..., min_length=3, max_length=320),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """0.90, lot 4 : le nom de l'expéditeur d'un mail ouvre la fiche du client.

    Rend les fiches dont l'adresse est exactement celle-ci, sans tenir compte
    de la casse : aucune, une (la fiche s'ouvre) ou plusieurs (l'écran le dit,
    sans en choisir une au hasard). Cinq au plus, `plus` signale le reste.
    """
    adresse = email.strip().lower()
    result = await session.execute(
        select(Contact).where(func.lower(Contact.email) == adresse).order_by(col(Contact.updated_at).desc()).limit(6)
    )
    fiches = list(result.scalars().all())
    return {
        "contacts": [_contact_to_response(fiche) for fiche in fiches[:5]],
        "plus": len(fiches) > 5,
    }


@router.get("/contacts/{contact_id}", response_model=ContactResponse)
async def get_contact(
    contact_id: str,
    session: AsyncSession = Depends(get_session),
):
    """Get a specific contact."""
    result = await session.execute(select(Contact).where(Contact.id == contact_id))
    contact = result.scalar_one_or_none()

    if not contact:
        raise HTTPException(status_code=404, detail="Contact not found")

    return _contact_to_response(contact)


@router.get("/contacts/{contact_id}/fiche")
async def lire_la_fiche(
    contact_id: str,
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """La fiche selon le contrat de lecture, pour tout ce qui parle a un modele.

    `GET /contacts/{id}` rend `ContactResponse` : c'est la forme dont
    l'interface a besoin (le bloc `notes` s'y edite). Un MODELE, lui, doit
    recevoir l'etat, les traces et la consigne, sinon il affirme un resume
    perime.
    """
    from app.services.memory_tools import CONSIGNE_DE_LECTURE, fiche_selon_le_contrat

    contact = await session.get(Contact, contact_id)
    if contact is None:
        raise HTTPException(status_code=404, detail="Contact introuvable")

    fiche = await fiche_selon_le_contrat(contact, session)
    return {**fiche, "consigne": CONSIGNE_DE_LECTURE}


PLAFOND_SEANCES = 20


@router.get("/contacts/{contact_id}/seances")
async def prochaines_seances(
    contact_id: str,
    limit: int = Query(5, ge=1, le=PLAFOND_SEANCES),
    session: AsyncSession = Depends(get_session),
) -> list[dict[str, Any]]:
    """P-116 : les prochaines séances d'un contact, pour sa fiche.

    Rapprochement par l'adresse e-mail parmi les participants, comme Préparer
    (`contactsForEvent`) et le brief (`_attendee_emails`). Sans adresse sur la
    fiche, rien n'est rapproché : aucune séance n'est inventée par le nom.
    """
    from datetime import UTC, datetime

    from app.models.entities import CalendarEvent
    from app.models.schemas import CalendarEventResponse
    from app.routers.dashboard import _attendee_emails
    from sqlalchemy import and_, or_

    contact = await session.get(Contact, contact_id)
    if contact is None:
        raise HTTPException(status_code=404, detail="Contact introuvable")
    courriel = (contact.email or "").strip().lower()
    if not courriel:
        return []

    aujourd_hui = date_civile_paris()
    debut_du_jour = datetime.combine(aujourd_hui, datetime.min.time())
    motif = courriel.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    requete = select(CalendarEvent).where(
        CalendarEvent.status != "cancelled",
        func.lower(CalendarEvent.attendees).like(f"%{motif}%", escape="\\"),
        or_(
            CalendarEvent.start_datetime >= debut_du_jour,
            and_(CalendarEvent.all_day == True, CalendarEvent.start_date >= aujourd_hui.isoformat()),  # noqa: E712
        ),
    )
    candidats = (await session.execute(requete)).scalars().all()
    # Le LIKE ne sert qu'à dégrossir : « marie.helene@… » contient
    # « helene@… ». Seule une adresse identique rapproche.
    seances = [e for e in candidats if courriel in _attendee_emails(e.attendees)]

    def _debut(evenement: CalendarEvent) -> str:
        # Annotée : mypy lit les imports `app.*` comme Any (cliquet mypy).
        if evenement.start_datetime is not None:
            return str(evenement.start_datetime.isoformat())
        return str(evenement.start_date or "")

    seances.sort(key=_debut)
    return [
        CalendarEventResponse(
            id=e.id,
            calendar_id=e.calendar_id,
            summary=e.summary,
            description=e.description,
            location=e.location,
            start_datetime=e.start_datetime.isoformat() if e.start_datetime else None,
            end_datetime=e.end_datetime.isoformat() if e.end_datetime else None,
            start_date=e.start_date,
            end_date=e.end_date,
            all_day=bool(e.all_day),
            attendees=_attendee_emails(e.attendees),
            recurrence=None,
            status=e.status or "confirmed",
            synced_at=(e.synced_at or datetime.now(UTC)).isoformat(),
        ).model_dump()
        for e in seances[:limit]
    ]


MESSAGE_FICHE_MODIFIEE_AILLEURS = (
    "Cette fiche a été modifiée ailleurs depuis que tu l'as ouverte (un autre "
    "onglet, ou Thérèse depuis le chat). Rien n'a été enregistré : ferme la "
    "fiche, rouvre-la pour voir la version à jour, puis refais ta modification."
)


def _instant_utc_naif(instant: "datetime | None") -> "datetime | None":
    """B-1391 : SQLite rend des dates naïves (UTC) ; le client renvoie celle qu'il a lue."""
    from datetime import UTC

    if instant is None or instant.tzinfo is None:
        return instant
    return instant.astimezone(UTC).replace(tzinfo=None)


@router.patch("/contacts/{contact_id}", response_model=ContactResponse)
async def update_contact(
    contact_id: str,
    request: ContactUpdate,
    session: AsyncSession = Depends(get_session),
):
    """Update a contact."""
    result = await session.execute(select(Contact).where(Contact.id == contact_id))
    contact = result.scalar_one_or_none()

    if not contact:
        raise HTTPException(status_code=404, detail="Contact not found")

    # Update fields
    update_data = request.model_dump(exclude_unset=True)
    # B-1391 : le formulaire dit quelle version il a lue ; une fiche changée
    # depuis n'est pas écrasée avec des champs périmés.
    version_lue = update_data.pop("version_lue", None)
    if version_lue is not None and _instant_utc_naif(version_lue) != _instant_utc_naif(contact.updated_at):
        raise HTTPException(status_code=409, detail=MESSAGE_FICHE_MODIFIEE_AILLEURS)
    # B-313 : `stage` est NOT NULL en base. Un client qui envoie explicitement
    # null exprime l'absence de changement, comme lorsque le champ est omis ;
    # laisser None atteindre SQLite transformait une saisie tolerable en 500.
    if update_data.get("stage") is None:
        update_data.pop("stage", None)
    if "tags" in update_data:
        update_data["tags"] = json.dumps(update_data["tags"]) if update_data["tags"] else None

    # B-1163 : la règle B-171 de la création vaut aussi pour la mise à jour ;
    # un PATCH qui vidait prénom, nom, société et adresse rendait une fiche vide.
    identite = [
        update_data[champ] if champ in update_data else getattr(contact, champ)
        for champ in ("first_name", "last_name", "company", "email")
    ]
    if not fiche_identifiable(*identite):
        raise HTTPException(status_code=422, detail=MESSAGE_FICHE_SANS_IDENTITE)

    coordonnees = {champ: getattr(contact, champ) for champ in ("phone", "email", "address") if champ in update_data}
    for key, value in update_data.items():
        setattr(contact, key, value)

    from datetime import UTC, datetime

    from app.services.memory_cards import suivre_le_carnet

    contact.updated_at = datetime.now(UTC)
    contact.last_interaction = datetime.now(UTC)
    # 0.94 : la fiche mémoire qui citait l'ancien numéro le suit, sinon THÉRÈSE le redonnait.
    await suivre_le_carnet(session, contact, coordonnees)

    await session.commit()
    await session.refresh(contact)

    # Re-embed to Qdrant with updated data
    await _embed_contact(contact)

    # Recalculate score if relevant fields changed (Phase 5 CRM)
    # P0-PROD-1 : si un score est fourni explicitement dans le PATCH, il prime et
    # ne doit pas être écrasé par le recalcul automatique (override manuel).
    scoring_fields = {"email", "phone", "company", "stage", "source"}
    if "score" not in update_data and scoring_fields.intersection(update_data.keys()):
        await update_contact_score(session, contact, reason=f"update_{','.join(update_data.keys())}")
        await session.commit()
        await session.refresh(contact)
        logger.info(f"Contact {contact_id} score recalculated after update: {contact.score}")

    # Audit log (US-SEC-05)
    await log_activity(
        session,
        AuditAction.CONTACT_UPDATED,
        resource_type="contact",
        resource_id=contact.id,
        details=json.dumps({"fields_updated": list(update_data.keys()), "new_score": contact.score}),
    )

    return _contact_to_response(contact)


@router.delete("/contacts/{contact_id}")
async def delete_contact(
    contact_id: str,
    cascade: bool = Query(default=False),
    session: AsyncSession = Depends(get_session),
):
    """
    Delete a contact (E3-06 Oubli Selectif).

    Args:
        contact_id: ID of the contact to delete
        cascade: If True, also delete related projects and files
    """
    result = await session.execute(select(Contact).where(Contact.id == contact_id))
    contact = result.scalar_one_or_none()

    if not contact:
        raise HTTPException(status_code=404, detail="Contact not found")

    if cascade:
        # Ces transactions dédiées doivent précéder toute mutation métier,
        # même avec plusieurs dossiers, fiches ou tâches à effacer/détacher.
        from app.services.project_sync_service import retirer_racine
        projets_a_detacher = (await session.execute(
            select(Project).where(Project.contact_id == contact_id)
        )).scalars().all()
        for projet in projets_a_detacher:
            await retirer_racine(projet.id)

    cascade_deleted: dict[str, int] = {}
    from app.services.memory_cards import effacer_liees
    cascade_deleted["memory_cards"] = await effacer_liees(session, contact_id=contact_id)

    # Une tâche est du TRAVAIL, pas une dépendance de la fiche : le lien se
    # dénoue, la tâche reste. La supprimer ferait perdre du travail en silence,
    # et la laisser pointer sur un contact effacé serait un lien mort.
    from app.models.entities import Task

    taches_liees = (
        await session.execute(select(Task).where(Task.contact_id == contact_id))
    ).scalars().all()
    for tache in taches_liees:
        tache.contact_id = None
        session.add(tache)

    # Une prestation SANS personne n'a pas de sens : ce n'est pas du travail
    # autonome comme une tache, c'est un engagement AVEC quelqu'un.
    from app.models.entities import Prestation

    for prestation in (
        await session.execute(select(Prestation).where(Prestation.contact_id == contact_id))
    ).scalars().all():
        await session.delete(prestation)

    projets_supprimes: list[str] = []
    if cascade:
        # Delete related projects (E3-06)
        projects_result = await session.execute(
            select(Project).where(Project.contact_id == contact_id)
        )
        projects = projects_result.scalars().all()
        projets_supprimes = [project.id for project in projects]
        for project in projects:
            counts = await _nettoyer_et_supprimer_projet(session, project)
            for key, count in counts.items():
                cascade_deleted[key] = cascade_deleted.get(key, 0) + count
        cascade_deleted["projects"] = len(projects)

        # Delete scoped files
        files_result = await session.execute(
            select(FileMetadata).where(
                (FileMetadata.scope == "contact") & (FileMetadata.scope_id == contact_id)
            )
        )
        files = files_result.scalars().all()
        for file in files:
            await _delete_embedding(file.id)
            await session.delete(file)
        cascade_deleted["files"] = cascade_deleted.get("files", 0) + len(files)

    # Après le détachement des racines (transaction dédiée), prendre le verrou
    # d'écriture des traces. Le prendre avant bloquait cette transaction annexe.
    # Les traces des dossiers supprimés sont déjà comptées par leur nettoyage.
    from app.services.action_journal import effacer_activites
    cascade_deleted['activities'] = cascade_deleted.get('activities', 0) + await effacer_activites(
        session, clause_activites_du_contact(contact_id)
    )

    # Les copies locales des brouillons suivent la fiche, sans envoi distant.
    from app.models.entities import BrouillonCourrielLocal, EmailMessage
    from sqlalchemy import delete
    retires = (await session.execute(delete(EmailMessage).where(
        col(EmailMessage.contact_id) == contact_id, col(EmailMessage.is_draft).is_(True)
    ).returning(col(EmailMessage.id)))).scalars().all()
    locaux_retires = (await session.execute(delete(BrouillonCourrielLocal).where(
        col(BrouillonCourrielLocal.contact_id) == contact_id,
    ).returning(col(BrouillonCourrielLocal.id)))).scalars().all()
    cascade_deleted['email_drafts'] = len(retires) + len(locaux_retires)

    contact_name = contact.display_name
    await session.delete(contact)
    await session.commit()

    # B-1178 : comme delete_project (B-021), le dépôt disque des projets
    # supprimés en cascade part après le commit, jamais avant.
    depots_restants = []
    for project_id in projets_supprimes:
        if not await _purger_le_depot_du_dossier(project_id):
            depots_restants.append(project_id)

    # Remove from Qdrant
    await _delete_embedding(contact_id)

    # Audit log (US-SEC-05) - ne doit pas bloquer la suppression
    try:
        await log_activity(
            session,
            AuditAction.CONTACT_DELETED,
            resource_type="contact",
            resource_id=contact_id,
            details=json.dumps({"name": contact_name, "cascade": cascade, "cascade_deleted": cascade_deleted}),
        )
    except Exception as e:
        logger.warning("Audit log failed after contact delete: %s", e)

    resultat = {"deleted": not depots_restants, "id": contact_id, "cascade_deleted": cascade_deleted}
    if depots_restants:
        resultat["message"] = (
            "Le contact a été supprimé en base, mais des fichiers restent à vérifier ou à "
            "supprimer dans les dépôts des dossiers : " + ", ".join(depots_restants) + "."
        )
    return resultat


# ============================================================
# Project Endpoints
# ============================================================


@router.get("/projects", response_model=list[ProjectResponse])
async def list_projects(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    status: str | None = None,
    scope: Literal["global", "project", "conversation"] | None = Query(default=None),
    scope_id: str | None = Query(default=None),
    include_global: bool = Query(default=True),
    session: AsyncSession = Depends(get_session),
):
    """List all projects with optional scope filter (E3-05)."""
    query = select(Project).order_by(Project.updated_at.desc())

    if status:
        query = query.where(Project.status == status)

    # Apply scope filter (E3-05)
    if scope:
        if include_global:
            query = query.where(
                ((Project.scope == scope) & (Project.scope_id == scope_id))
                | (Project.scope == "global")
            )
        else:
            query = query.where(
                (Project.scope == scope) & (Project.scope_id == scope_id)
            )

    result = await session.execute(query.offset(offset).limit(limit))
    projects = result.scalars().all()

    return [
        ProjectResponse(
            id=p.id,
            name=p.name,
            description=p.description,
            contact_id=p.contact_id,
            scope=p.scope,
            scope_id=p.scope_id,
            status=p.status,
            budget=p.budget,
            notes=p.notes,
            tags=json.loads(p.tags) if p.tags else None,
            created_at=p.created_at,
            updated_at=p.updated_at,
        )
        for p in projects
    ]


@router.post("/projects", response_model=ProjectResponse)
async def create_project(
    request: ProjectCreate,
    session: AsyncSession = Depends(get_session),
):
    """Create a new project."""
    # Validate contact if provided
    if request.contact_id:
        result = await session.execute(
            select(Contact).where(Contact.id == request.contact_id)
        )
        if not result.scalar_one_or_none():
            raise HTTPException(status_code=404, detail="Contact not found")

    project = Project(
        name=request.name,
        description=request.description,
        contact_id=request.contact_id,
        status=request.status,
        budget=request.budget,
        notes=request.notes,
        tags=json.dumps(request.tags) if request.tags else None,
        # C2 : un champ de schéma que la route n'écrit pas est un contrôle mort.
        scope=request.scope,
        scope_id=request.scope_id,
    )
    session.add(project)
    await session.commit()
    await session.refresh(project)

    # Auto-embed to Qdrant for semantic search
    await _embed_project(project)

    # Audit log (US-SEC-05)
    await log_activity(
        session,
        AuditAction.PROJECT_CREATED,
        resource_type="project",
        resource_id=project.id,
        details=json.dumps({"name": project.name}),
    )

    return ProjectResponse(
        id=project.id,
        name=project.name,
        description=project.description,
        contact_id=project.contact_id,
        scope=project.scope,
        scope_id=project.scope_id,
        status=project.status,
        budget=project.budget,
        notes=project.notes,
        tags=json.loads(project.tags) if project.tags else None,
        created_at=project.created_at,
        updated_at=project.updated_at,
    )


@router.get("/projects/{project_id}", response_model=ProjectResponse)
async def get_project(
    project_id: str,
    session: AsyncSession = Depends(get_session),
):
    """Get a specific project."""
    result = await session.execute(select(Project).where(Project.id == project_id))
    project = result.scalar_one_or_none()

    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    return ProjectResponse(
        id=project.id,
        name=project.name,
        description=project.description,
        contact_id=project.contact_id,
        scope=project.scope,
        scope_id=project.scope_id,
        status=project.status,
        budget=project.budget,
        notes=project.notes,
        tags=json.loads(project.tags) if project.tags else None,
        created_at=project.created_at,
        updated_at=project.updated_at,
    )


@router.get("/projects/{project_id}/ensemble")
async def get_project_ensemble(
    project_id: str,
    limite: int = Query(default=LIMITE_PAR_DEFAUT, ge=1, le=LIMITE_MAXIMALE),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """P-148 : ce que rassemble un projet (conversations, documents, tâches,
    contacts), borné à `limite` éléments par famille, et les totaux que sa
    suppression emporterait ou détacherait.

    Lecture seule. Aucun modèle ne la lit : elle montre à l'utilisatrice ses
    propres liens, les conversations sont donc listées quel que soit leur
    périmètre documentaire.
    """
    project = await session.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    # Annoté : mypy strict, lancé sur tout `app`, lisait ce retour comme `Any`
    # (« Returning Any ») et le cliquet comptait une erreur de plus.
    ensemble: dict[str, Any] = await lire_l_ensemble(session, project, limite)
    return ensemble


@router.get("/projects/{project_id}/files")
async def list_project_files(
    project_id: str,
    limit: int = Query(default=200, ge=1, le=500),
    session: AsyncSession = Depends(get_session),
):
    """Liste les fichiers associés à un projet."""
    # Lot F : un projet crawlé au millier envoyait le millier de lignes
    # au modal, sur la boucle. On borne, et on dit si on a coupé.
    # P-148 : la clause de la route d'ensemble et de la suppression.
    filtre = clause_fichiers(project_id)
    total = (
        await session.execute(select(func.count()).select_from(FileMetadata).where(filtre))
    ).scalar() or 0
    result = await session.execute(
        select(FileMetadata).where(filtre).order_by(FileMetadata.name).limit(limit)
    )
    files = result.scalars().all()
    return {
        "files": files,
        "total": total,
        "truncated": total > len(files),
    }


@router.patch("/projects/{project_id}", response_model=ProjectResponse)
async def update_project(
    project_id: str,
    request: ProjectUpdate,
    session: AsyncSession = Depends(get_session),
):
    """Update a project."""
    result = await session.execute(select(Project).where(Project.id == project_id))
    project = result.scalar_one_or_none()

    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    # Validate contact if provided
    if request.contact_id:
        result = await session.execute(
            select(Contact).where(Contact.id == request.contact_id)
        )
        if not result.scalar_one_or_none():
            raise HTTPException(status_code=404, detail="Contact not found")

    # Update fields
    update_data = request.model_dump(exclude_unset=True)
    if "tags" in update_data:
        update_data["tags"] = json.dumps(update_data["tags"]) if update_data["tags"] else None

    for key, value in update_data.items():
        setattr(project, key, value)

    from datetime import UTC, datetime

    project.updated_at = datetime.now(UTC)

    await session.commit()
    await session.refresh(project)

    # Re-embed to Qdrant with updated data
    await _embed_project(project)

    # Audit log (US-SEC-05)
    await log_activity(
        session,
        AuditAction.PROJECT_UPDATED,
        resource_type="project",
        resource_id=project.id,
        details=json.dumps({"fields_updated": list(update_data.keys())}),
    )

    return ProjectResponse(
        id=project.id,
        name=project.name,
        description=project.description,
        contact_id=project.contact_id,
        scope=project.scope,
        scope_id=project.scope_id,
        status=project.status,
        budget=project.budget,
        notes=project.notes,
        tags=json.loads(project.tags) if project.tags else None,
        created_at=project.created_at,
        updated_at=project.updated_at,
    )


@router.delete("/projects/{project_id}")
async def delete_project(
    project_id: str,
    cascade: bool = Query(default=False),
    session: AsyncSession = Depends(get_session),
):
    """
    Delete a project (E3-06 Oubli Selectif).

    Args:
        project_id: ID of the project to delete
        cascade: If True, also delete scoped files
    """
    result = await session.execute(select(Project).where(Project.id == project_id))
    project = result.scalar_one_or_none()

    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    project_name = project.name
    # `cascade` reste accepté pour compatibilité, mais le ménage n'est plus
    # optionnel : l'interface historique ne l'envoyait jamais.
    cascade_deleted = await _nettoyer_et_supprimer_projet(session, project)
    await session.commit()

    # B-021 : après le commit, jamais avant. Les lignes ont disparu pour de
    # bon ; le dépôt disque peut suivre sans risquer de promettre un contenu
    # introuvable si la transaction avait échoué.
    depot_purge = await _purger_le_depot_du_dossier(project_id)

    # Audit log (US-SEC-05) - ne doit pas bloquer la suppression
    try:
        await log_activity(
            session,
            AuditAction.PROJECT_DELETED,
            resource_type="project",
            resource_id=project_id,
            details=json.dumps({"name": project_name, "cascade": cascade, "cascade_deleted": cascade_deleted}),
        )
    except Exception as e:
        logger.warning("Audit log failed after project delete: %s", e)

    resultat = {"deleted": depot_purge, "id": project_id, "cascade_deleted": cascade_deleted}
    if not depot_purge:
        resultat["message"] = (
            "Le projet a été supprimé en base, mais des fichiers restent à vérifier ou à "
            f"supprimer dans le dépôt du dossier : {project_id}."
        )
    return resultat


# R2 : activation du noyau avec sa garde et son écran.

router.include_router(memory_cards_router)
