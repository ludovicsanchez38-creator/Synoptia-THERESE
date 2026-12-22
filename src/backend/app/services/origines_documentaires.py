"""Écrire après avoir lu un document, en gardant l'origine (0.93, décisions du 17/12).

« Fais-moi le devis à partir de mes notes » était refusé : la fiche créée
aurait perdu la trace du document, et sa copie serait repartie vers le
fournisseur après le retrait de l'accord « documents ». L'écriture s'ouvre
parce que les deux garanties tiennent maintenant :

1. la personne valide un à un les champs de la carte, qui nomme le document
   (`champs_a_valider`) ;
2. l'origine est écrite dans la même transaction que la fiche (écouteur
   `after_insert`), et la fiche ne se relit vers un modèle en ligne que sous
   l'accord « documents » de ce fournisseur.

Un document que rien ne nomme (ancien fil sans pièce jointe) ne donne pas
d'origine à garder : l'écriture reste fermée. Un extrait retrouvé par la
mémoire porte, lui, le nom de son fichier.

La relecture se ferme à un seul endroit, la session de base : une requête
lancée pour un modèle sans cet accord ne voit pas ces fiches (`masquer`). Une
fiche lue avec l'accord rend la suite de la conversation documentaire
(`contexte_a_marquer`), pour que ce qui en est recopié garde son origine.

Une origine seulement « inconnue » reste fermée aussi, comme avant.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any

from app.models.entities import (
    CalendarEvent,
    Contact,
    Invoice,
    Message,
    OrigineDocumentaire,
    Programmation,
    Project,
    Task,
)
from sqlalchemy import event, insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import ORMExecuteState, Session, with_loader_criteria
from sqlmodel import col, select

TYPES: dict[type[Any], str] = {
    Contact: "contact", Project: "project", Task: "task", Invoice: "invoice", CalendarEvent: "event",
    Programmation: "programmation",
}

#: Clé des données d'un message : documents d'origine des fiches reprises.
DOCUMENTS_DU_MESSAGE = "documents_d_origine"

#: Vrai pendant le tour d'un modèle qui n'a pas l'accord « documents ».
_masquees: ContextVar[bool] = ContextVar("therese_fiches_documentaires_masquees", default=False)
#: Conversation et documents dont vient l'écriture en cours.
_ecriture: ContextVar[tuple[str | None, str] | None] = ContextVar("therese_ecriture_documentaire", default=None)
#: Fiches lues pendant le tour, pour marquer la suite si l'une est documentaire.
_lues: ContextVar[set[tuple[str, str]] | None] = ContextVar("therese_fiches_lues", default=None)
#: Documents d'origine des fiches lues pendant le tour.
_documents: ContextVar[list[str] | None] = ContextVar("therese_documents_du_tour", default=None)
#: Vrai quand la personne a déjà lu, dans cette réponse, que des fiches manquent.
_avis_donne: ContextVar[bool] = ContextVar("therese_avis_fiches_masquees", default=False)


# --- Relire ------------------------------------------------------------------------------


def _sans_les_documentaires() -> list[Any]:
    return [
        with_loader_criteria(
            classe,
            col(classe.id).not_in(select(OrigineDocumentaire.entity_id).where(OrigineDocumentaire.entity_type == genre)),
            include_aliases=True,
        )
        for classe, genre in TYPES.items()
    ]


@event.listens_for(Session, "do_orm_execute")
def _filtrer_la_lecture(etat: ORMExecuteState) -> None:
    if _masquees.get() and etat.is_select and not etat.is_column_load:
        etat.statement = etat.statement.options(*_sans_les_documentaires())


def masquer_sans_accord(config: Any) -> bool:
    """À poser au début de tout travail dont les lectures partent vers un
    modèle. Vrai si les fiches documentaires sont masquées ; une destination
    illisible les masque aussi."""
    return masquer(not _accord(config))


def _accord(config: Any) -> bool:
    from app.services.memory_card_context import documents_autorises

    try:
        return config is not None and bool(documents_autorises(config, None))
    except Exception:  # noqa: BLE001 - fermé par défaut
        return False


def masquer(actif: bool) -> bool:
    _masquees.set(actif)
    _lues.set(set())
    _documents.set([])
    _avis_donne.set(False)
    return actif


def fiches_masquees() -> bool:
    return _masquees.get()


async def ids_documentaires(session: AsyncSession, genre: str, ids: Iterable[str] | None = None) -> set[str]:
    requete = select(OrigineDocumentaire.entity_id).where(OrigineDocumentaire.entity_type == genre)
    if ids is not None:
        voulus = list(ids)
        if not voulus:
            return set()
        requete = requete.where(col(OrigineDocumentaire.entity_id).in_(voulus))
    return set((await session.execute(requete)).scalars().all())


def noter_lecture(genre: str, ids: Iterable[str | None]) -> None:
    """Les fiches qu'un outil vient de rendre au modèle."""
    if (lues := _lues.get()) is not None:
        lues.update((genre, identifiant) for identifiant in ids if identifiant)


def nommer_un_document(nom: Any) -> None:
    """Le fichier dont un extrait, retrouvé par la mémoire, part vers le modèle."""
    if (documents := _documents.get()) is not None and isinstance(nom, str) and nom and nom not in documents:
        documents.append(nom)


async def contexte_a_marquer(session: Any) -> bool:
    """Une fiche documentaire a-t-elle été rendue au modèle depuis le dernier appel ?"""
    lues, documents = _lues.get(), _documents.get()
    if not lues or documents is None or not isinstance(session, AsyncSession):
        return False
    par_genre: dict[str, list[str]] = {}
    for genre, identifiant in sorted(lues):
        par_genre.setdefault(genre, []).append(identifiant)
    lues.clear()
    trouves = False
    for genre, ids in par_genre.items():
        for debut in range(0, len(ids), 400):
            for noms in (await session.execute(select(OrigineDocumentaire.documents).where(
                OrigineDocumentaire.entity_type == genre,
                col(OrigineDocumentaire.entity_id).in_(ids[debut:debut + 400]),
            ))).scalars().all():
                trouves = True
                documents += [nom for nom in json.loads(noms) if nom not in documents]
    return trouves


async def documents_par_fiche(session: AsyncSession, genre: str, ids: list[str]) -> dict[str, list[str]]:
    """Pour l'écran : les documents d'origine de ces fiches, s'il y en a."""
    trouves: dict[str, list[str]] = {}
    for debut in range(0, len(ids), 400):
        for identifiant, noms in (await session.execute(
            select(OrigineDocumentaire.entity_id, OrigineDocumentaire.documents).where(
                OrigineDocumentaire.entity_type == genre,
                col(OrigineDocumentaire.entity_id).in_(ids[debut:debut + 400]))
        )).all():
            trouves[identifiant] = json.loads(noms)
    return trouves


def documents_du_tour() -> list[str]:
    return list(_documents.get() or [])


async def documents_du_fil(session: Any, conversation_id: str | None) -> list[str]:
    """Les documents que ce fil peut nommer : pièces jointes, et documents
    d'origine des fiches qui y ont été relues."""
    # Les fiches rapportées par la mémoire, avant tout outil, se nomment ici aussi.
    await contexte_a_marquer(session)
    noms = documents_du_tour()
    if not conversation_id or not isinstance(session, AsyncSession):
        return noms
    bruts = (await session.execute(
        select(Message.extra_data).where(Message.conversation_id == conversation_id, col(Message.extra_data).is_not(None))
        .order_by(col(Message.created_at).desc(), col(Message.id).desc()).limit(200)
    )).scalars().all()
    for brut in bruts:
        try:
            donnees = json.loads(brut or "{}")
        except ValueError:
            continue
        if not isinstance(donnees, dict):
            continue
        joints = [piece.get("name") for piece in donnees.get("attachments") or [] if isinstance(piece, dict)]
        for nom in [*joints, *(donnees.get(DOCUMENTS_DU_MESSAGE) or [])]:
            if isinstance(nom, str) and nom and nom not in noms:
                noms.append(nom)
    return noms


def noter_les_documents(message: Message) -> None:
    """La réponse qui reprend une fiche tirée d'un document garde le nom du
    document : la suite du fil saura le dire."""
    if not (noms := documents_du_tour()):
        return
    try:
        donnees = json.loads(message.extra_data or "{}")
    except ValueError:
        return
    if isinstance(donnees, dict):
        message.extra_data = json.dumps({**donnees, DOCUMENTS_DU_MESSAGE: noms}, ensure_ascii=False)


_NOMS_DES_FICHES = {
    "contact": ("contact créé", "contacts créés"), "task": ("tâche créée", "tâches créées"),
    "invoice": ("devis ou facture créé", "devis ou factures créés"),
    "event": ("rendez-vous créé", "rendez-vous créés"),
}
#: Les fiches que chaque outil de lecture rend au modèle.
LECTURES = {
    "read_contact": "contact", "list_tasks": "task", "search_invoices": "invoice", "invoice_totals": "invoice",
    "list_calendar_events": "event",
}


async def note_des_fiches_masquees(session: Any, outil: str) -> str | None:
    """Ce que la liste rendue ne montre pas, sans rien en révéler : un total
    ou une absence ne doit pas se lire comme complet."""
    genre = LECTURES.get(outil)
    if genre is None or not fiches_masquees() or not isinstance(session, AsyncSession):
        return None
    nombre = len(await ids_documentaires(session, genre))
    if not nombre:
        return None
    nom = _NOMS_DES_FICHES[genre][nombre > 1]
    return (f"RÉSULTAT INCOMPLET : {nombre} {nom} à partir d'un document ne figure{'nt' if nombre > 1 else ''} pas ici, "
            "parce que l'utilisateur n'a pas donné son accord pour envoyer des documents à ce fournisseur. N'écris pas "
            "qu'il n'existe rien : commence ta réponse par cette limite, et dis qu'il voit ces fiches dans "
            "l'application.")


AVIS_DES_FICHES_MASQUEES = (
    "Je n’ai pas lu les fiches tirées d’un document : ton accord « documents » manque pour ce fournisseur. "
    "Tu les retrouves dans l’application.")


def avis_a_donner() -> bool:
    """Une fois par réponse. Dit par le moteur : essayé le 21/12, le modèle
    prévenu écrivait quand même « aucune trace de ce client »."""
    if _avis_donne.get():
        return False
    _avis_donne.set(True)
    return True


# --- Écrire --------------------------------------------------------------------------------


@contextmanager
def ecriture_documentaire(conversation_id: str | None, documents: Iterable[str]) -> Iterator[None]:
    """Toute fiche créée ici garde le nom de ses documents, dans la même
    transaction : si l'origine ne s'écrit pas, la fiche non plus."""
    jeton = _ecriture.set((conversation_id, json.dumps(list(documents), ensure_ascii=False)))
    try:
        yield
    finally:
        _ecriture.reset(jeton)


def en_ecriture() -> bool:
    return _ecriture.get() is not None


def _garder_l_origine(_mapper: Any, connexion: Any, cible: Any) -> None:
    if (ecriture := _ecriture.get()) is None:
        return
    conversation, documents = ecriture
    connexion.execute(insert(OrigineDocumentaire).values(
        entity_type=TYPES[type(cible)], entity_id=cible.id, conversation_id=conversation, documents=documents,
        created_at=datetime.now(UTC)))


def _oublier_l_origine(_mapper: Any, connexion: Any, cible: Any) -> None:
    table = OrigineDocumentaire.__table__
    try:
        connexion.execute(table.delete().where(table.c.entity_type == TYPES[type(cible)], table.c.entity_id == cible.id))
    except Exception as exc:
        # Une base sans cette table n'a aucune origine à oublier : la fiche se supprime quand même.
        # Lu dans le texte : l'erreur d'une base chiffrée n'a pas la même classe (`_aligner_erreurs_du_pilote`).
        if "no such table" not in str(exc):
            raise


for _classe in TYPES:
    event.listen(_classe, "after_insert", _garder_l_origine)
    event.listen(_classe, "after_delete", _oublier_l_origine)


# --- La carte champ par champ ------------------------------------------------------------------

#: Clé posée par le moteur sur la carte : les champs à valider un à un.
CHAMPS = "_champs_a_valider"
#: Clé posée par le moteur sur la carte : les noms des documents d'origine.
DOCUMENTS = "_documents_d_origine"

REFUS_CHAMPS_NON_VALIDES = (
    "Rien n’a été enregistré. Un document a servi à remplir cette carte : coche chaque champ après l’avoir "
    "vérifié, puis confirme.")


#: « Rappelle-moi lundi d'appeler Yvan » était refusé dès que la fiche d'Yvan venait d'un tableau joint.
OUTILS = frozenset({
    "create_contact", "create_project", "create_task", "create_invoice", "create_calendar_event", "programmer",
})


def ecriture_possible(session: Any, config: Any, outil: str) -> bool:
    """L'origine peut-elle être gardée, et la fiche relue ensuite ?"""
    return isinstance(session, AsyncSession) and outil in OUTILS and _accord(config)


def agenda_local(arguments: dict[str, Any]) -> bool:
    """Un agenda distant n'a pas de place pour l'origine : il reste fermé."""
    destination = arguments.get("_confirmation_destination")
    if not isinstance(destination, dict):
        return False
    return str(destination.get("provider") or "local") == "local" and not destination.get("error")


def poser_les_champs(outil: str, arguments: dict[str, Any], documents: list[str]) -> None:
    """La carte d'une écriture née d'un document se valide champ par champ."""
    if outil in OUTILS and documents and arguments.get("_provenance_documents") == "documents":
        arguments[CHAMPS] = champs_a_valider(arguments)
        arguments[DOCUMENTS] = documents


def champs_a_valider(arguments: dict[str, Any]) -> list[str]:
    """Les champs que la carte montre, une entrée par ligne de devis."""
    champs: list[str] = []
    for cle, valeur in arguments.items():
        if cle.startswith("_") or cle == "lier_au_contact_en_attente" or valeur is None or valeur == "" or valeur == []:
            continue
        if cle == "lines" and isinstance(valeur, list):
            champs += [f"lines.{rang}" for rang in range(len(valeur))]
        else:
            champs.append(cle)
    return champs


def ecriture_validee(arguments: dict[str, Any], champs_valides: Iterable[str] | None) -> bool:
    """La personne a coché tous les champs de CETTE carte."""
    attendus = arguments.get(CHAMPS)
    if (arguments.get("_provenance_documents") != "documents" or not arguments.get(DOCUMENTS)
            or not isinstance(attendus, list) or not attendus):
        return False
    return set(attendus) == set(champs_a_valider(arguments)) and set(attendus) <= set(champs_valides or ())
