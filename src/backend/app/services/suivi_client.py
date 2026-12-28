"""Ce que THÉRÈSE a produit pour un client (0.93, décision du 17/12).

« Qu'a-t-on fait pour Delmas ? » répondait « rien n'a été produit » : la fiche
ne portait que ses coordonnées, ses prestations et ses notes. Le projet, la
tâche, le devis et le Word créés pour lui existaient, sans que rien ne les
relie à la question.

Le suivi se lit avec les cloisons de la fiche : un dossier ne montre pas les
documents d'un autre, et le nom d'un fichier tiré d'une pièce jointe ne
repart pas vers le modèle, il est seulement compté.
"""

from __future__ import annotations

import json
import re
import unicodedata
from typing import Any

from app.models.entities import Contact, Conversation, Invoice, Message, Project, Task
from app.services.origines_documentaires import noter_lecture
from sqlalchemy import or_
from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

_PAR_GENRE = 10
_MESSAGES_RELUS = 400
_STATUTS_DE_TACHE = {"todo": "à faire", "in_progress": "en cours", "done": "terminée", "cancelled": "annulée"}
_STATUTS_DE_PIECE = {"draft": "brouillon", "sent": "envoyée", "paid": "payée", "overdue": "en retard", "cancelled": "annulée",
                     "accepted": "accepté", "refused": "refusé", "expired": "expiré", "converted": "converti en facture"}
_STATUTS_DE_PROJET = {"active": "en cours", "completed": "terminé", "on_hold": "en pause", "cancelled": "annulé"}

CONSIGNE_DU_SUIVI = (
    " realisations liste ce qui a ete cree dans l'application pour cette personne : projets, taches, devis, "
    "factures et documents. Pour « qu'a-t-on fait pour elle ? », reponds avec realisations, etat_courant et les "
    "traces datees. Ne dis que rien n'a ete produit QUE si les trois sont vides. Un projet au rattachement "
    "« par le nom » est une supposition : dis-le."
)


def _plat(texte: str | None) -> str:
    # L'apostrophe courbe d'un Mac disparaissait : « d’Hauteville » devenait « dhauteville », et rien n'avait été fait pour elle.
    plat = unicodedata.normalize("NFKD", (texte or "").replace("’", "'")).encode("ascii", "ignore").decode().lower()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", plat).split())


def _noms_du_contact(contact: Contact) -> list[str]:
    """Le nom de famille et l'entreprise, s'ils désignent quelqu'un : « Roy »
    ou « SAS » dans un titre ne prouverait rien."""
    noms = [_plat(contact.last_name), _plat(contact.company)]
    return [n for n in noms if len(n) >= 4]


def _parle_de(texte: str, noms: list[str]) -> bool:
    plat = f" {_plat(texte)} "
    return any(f" {nom} " in plat for nom in noms)


def _jour(instant: Any) -> str | None:
    from app.services.civil_time import heure_locale

    locale = heure_locale(instant) if instant is not None else None
    return locale.date().isoformat() if locale else None


async def realisations(
    contact: Contact, session: AsyncSession, *, scope: str | None, scope_id: str | None, conversation_id: str | None,
) -> dict[str, Any]:
    """Les projets, tâches, pièces et documents de ce contact, visibles d'ici."""
    from app.services.memory_tools import _cloison_projets

    noms = _noms_du_contact(contact)
    lisibles = select(Project.id)
    lisibles = _cloison_projets(lisibles, scope, scope_id, conversation_id)
    if scope != "project":
        # Décision de Ludo du 22/12 : un projet né en discutant se nomme partout,
        # sauf dans une conversation rattachée à un autre projet.
        lisibles = lisibles.union(select(Project.id).where(Project.scope == "conversation"))
    visibles = (await session.execute(
        select(Project).where(col(Project.id).in_(lisibles)).order_by(col(Project.created_at).desc()).limit(300)
    )).scalars().all()
    projets = [p for p in visibles if p.contact_id == contact.id or (p.contact_id is None and _parle_de(p.name, noms))]
    ids = [p.id for p in projets if p.contact_id == contact.id]
    rendu: dict[str, Any] = {}
    noter_lecture("project", [p.id for p in projets[:_PAR_GENRE]])
    if projets:
        rendu["projets"] = [
            {"nom": p.name, "statut": _STATUTS_DE_PROJET.get(p.status, p.status), "cree_le": _jour(p.created_at),
             **({} if p.contact_id else {"rattachement": "par le nom"})}
            for p in projets[:_PAR_GENRE]
        ]
    # Depuis la conversation d'un autre projet, celui-ci se compte, sans son
    # nom : « aucun projet » serait faux, et la personne sait où regarder.
    ailleurs = (await session.execute(
        select(Project.id).where(Project.contact_id == contact.id, Project.scope == "conversation",
                                 col(Project.id).not_in({p.id for p in visibles}))
    )).scalars().all()
    if ailleurs:
        rendu["projets_nes_dans_d_autres_conversations"] = (
            f"{len(ailleurs)} : dis qu'ils existent ; leur nom se lit dans la rubrique Projets")
    taches = (await session.execute(
        select(Task).where(or_(Task.contact_id == contact.id, col(Task.project_id).in_(ids)))
        .order_by(col(Task.created_at).desc()).limit(5 * _PAR_GENRE)
    )).scalars().all()
    # Une tâche rangée dans un dossier qui ne se voit pas d'ici ne se voit pas non plus.
    dossiers_visibles = {p.id for p in visibles}
    taches = [t for t in taches if t.project_id is None or t.project_id in dossiers_visibles][:_PAR_GENRE]
    noter_lecture("task", [t.id for t in taches])
    if taches:
        rendu["taches"] = [
            {"titre": t.title, "statut": _STATUTS_DE_TACHE.get(t.status, t.status), "echeance": _jour(t.due_date),
             "creee_le": _jour(t.created_at)} for t in taches
        ]
    pieces = (await session.execute(
        select(Invoice).where(Invoice.contact_id == contact.id).order_by(col(Invoice.issue_date).desc()).limit(_PAR_GENRE)
    )).scalars().all()
    noter_lecture("invoice", [f.id for f in pieces])
    if pieces:
        from app.services.reglements import avoirs_emis, reste_du
        from app.services.releve_facturation import libelle_de_la_piece

        rendu["devis_et_factures"] = [
            {"numero": f.invoice_number, "type": f.document_type, "total_ttc": f"{f.total_ttc:.2f} {f.currency}",
             "statut": libelle_de_la_piece(f).lower() if f.envoi_non_confirme or f.status == "partial" or avoirs_emis(f)
             else _STATUTS_DE_PIECE.get(f.status, f.status),
             **({"reste_du": f"{reste_du(f):.2f} {f.currency}"} if f.status == "partial" or avoirs_emis(f) else {}),
             "date": _jour(f.issue_date)} for f in pieces
        ]
    documents, autres = await _documents(session, noms, ids, scope, scope_id, conversation_id)
    if documents:
        rendu["documents"] = documents[:_PAR_GENRE]
    if autres:
        rendu["documents_issus_de_pieces_jointes"] = (
            f"{autres} : créés à partir d'un document, leur nom ne se lit que dans leur conversation")
    return rendu


async def _documents(
    session: AsyncSession, noms: list[str], projets: list[str], scope: str | None, scope_id: str | None,
    conversation_id: str | None,
) -> tuple[list[dict[str, Any]], int]:
    """Les fichiers créés dont la conversation est celle d'un projet du contact,
    ou dont le nom ou le contenu le cite."""
    from app.services.provenance_documents import provenance

    requete = (
        select(Message, Conversation)
        .join(Conversation, col(Conversation.id) == col(Message.conversation_id))
        .where(Message.role == "assistant", col(Message.extra_data).contains('"skill_files"'))
        .order_by(col(Message.created_at).desc()).limit(_MESSAGES_RELUS)
    )
    # Même cloison que la fiche : d'un dossier on voit ce dossier ; hors d'un
    # dossier, on ne voit pas ce qui a été fait dedans.
    ouvertes = or_(col(Conversation.memory_scope).is_(None), col(Conversation.memory_scope) != "project")
    if scope == "project" and scope_id:
        requete = requete.where(or_(col(Conversation.project_id) == scope_id, col(Conversation.id) == conversation_id))
    else:
        requete = requete.where(ouvertes)
    documents: list[dict[str, Any]] = []
    autres = 0
    vus: set[str] = set()
    for message, conversation in (await session.execute(requete)).all():
        try:
            donnees = json.loads(message.extra_data or "{}")
        except (TypeError, ValueError):
            continue
        fichiers = donnees.get("skill_files") if isinstance(donnees, dict) else None
        if not isinstance(fichiers, list):
            continue
        contenu = donnees.get("contenu_de_l_appel")
        du_projet = conversation.project_id in projets
        for fichier in fichiers:
            nom = fichier.get("file_name") if isinstance(fichier, dict) else None
            if not isinstance(nom, str) or nom in vus:
                continue
            if not du_projet and not _parle_de(nom, noms) and not _parle_de(contenu if isinstance(contenu, str) else "", noms):
                continue
            vus.add(nom)
            if provenance(message) != "sans_document":
                autres += 1
                continue
            documents.append({
                "fichier": re.sub(r"_[0-9a-f]{8}(?=\.\w+$)", "", nom), "cree_le": _jour(message.created_at),
                "conversation": conversation.title,
            })
    return documents, autres
