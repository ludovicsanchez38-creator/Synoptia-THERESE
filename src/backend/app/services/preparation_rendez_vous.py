"""Fiche de préparation en lecture seule, à partir des liens locaux du CRM."""

from datetime import date

from app.models.entities import Activity, Contact, Document, EmailMessage, FileMetadata, Project
from app.services.notes_crm import jour_chronologique_activite
from fastapi import HTTPException
from pydantic import BaseModel
from sqlalchemy import and_, case, func, literal, null, or_
from sqlalchemy import select as selection_sql
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.selectable import CTE
from sqlmodel import col

LIMITE_PAR_RUBRIQUE = 5


class ContactDePreparation(BaseModel):
    personne: str | None
    entreprise: str | None
    email: str | None
    telephone: str | None
    adresse: str | None
    notes: str | None


class EchangeDePreparation(BaseModel):
    id: str
    type: str
    titre: str
    date: date
    extrait: str | None
    prochaine_etape: str | None


class DocumentDePreparation(BaseModel):
    id: str
    titre: str
    dossier: str | None


class PreparationRendezVous(BaseModel):
    contact: ContactDePreparation
    historique: list[EchangeDePreparation]
    historique_complet: bool
    documents: list[DocumentDePreparation]
    documents_complets: bool


def _extrait(texte: str | None, limite: int) -> str | None:
    ligne = " ".join((texte or "").split())
    if len(ligne) > limite:
        return ligne[:limite - 1].rstrip() + "…"
    return ligne or None


def _dossiers_de_la_fiche(contact: Contact) -> CTE:
    """Suit les liens explicites et leurs sous-dossiers dans le même périmètre."""
    association = col(Project.contact_id)
    meme_contact = or_(association.is_(None), association == contact.id)
    dossier_de_rangement = contact.scope_id if contact.scope == "project" else None
    dossiers = selection_sql(col(Project.id), col(Project.name)).where(
        or_(association == contact.id, and_(col(Project.id) == dossier_de_rangement, meme_contact)),
    ).cte("dossiers_de_la_fiche", recursive=True)
    return dossiers.union(
        selection_sql(col(Project.id), col(Project.name))
        .join(dossiers, col(Project.scope_id) == dossiers.c.id)
        .where(col(Project.scope) == "project", meme_contact),
    )


async def _lire_historique(
    session: AsyncSession, fiche_id: str, dossiers: CTE,
) -> list[EchangeDePreparation]:
    contact = col(Activity.contact_id)
    projet = col(Activity.project_id)
    extra = case((func.json_valid(col(Activity.extra_data)), col(Activity.extra_data)), else_="{}")
    jour = jour_chronologique_activite()
    etape = case((
        and_(
            col(Activity.type) == "note",
            jour == func.json_extract(extra, "$.note_datee.date_metier"),
            func.json_type(extra, "$.note_datee.prochaines_etapes[0]") == "text",
        ),
        func.json_extract(extra, "$.note_datee.prochaines_etapes[0]"),
    ))
    activites = selection_sql(
        ("activite:" + col(Activity.id)).label("id"),
        col(Activity.type).label("type"),
        col(Activity.title).label("titre"),
        col(Activity.description).label("extrait"),
        jour.label("jour"),
        etape.label("prochaine_etape"),
        col(Activity.created_at).label("instant"),
    ).where(
        col(Activity.type).in_(("email", "call", "meeting", "note")),
        col(Activity.statut) == "en_vigueur",
        or_(contact == fiche_id, and_(contact.is_(None), projet.in_(selection_sql(dossiers.c.id)))),
    )
    courriels = selection_sql(
        "courriel:" + col(EmailMessage.id),
        literal("email"),
        col(EmailMessage.subject),
        col(EmailMessage.snippet),
        func.date(col(EmailMessage.date)),
        null(),
        col(EmailMessage.date),
    ).where(
        col(EmailMessage.contact_id) == fiche_id,
        col(EmailMessage.is_draft).is_(False),
    )
    historique = activites.union_all(courriels).subquery()
    lignes = await session.execute(
        selection_sql(
            historique.c.id, historique.c.type, historique.c.titre,
            historique.c.extrait, historique.c.jour, historique.c.prochaine_etape,
        )
        .order_by(historique.c.jour.desc(), historique.c.instant.desc(), historique.c.id)
        .limit(LIMITE_PAR_RUBRIQUE + 1),
    )
    return [
        EchangeDePreparation(
            id=identifiant, type=type_echange, titre=_extrait(titre, 120) or "Sans titre",
            date=date.fromisoformat(jour_echange),
            extrait=_extrait(description, 200),
            prochaine_etape=_extrait(prochaine_etape, 120),
        )
        for identifiant, type_echange, titre, description, jour_echange, prochaine_etape in lignes
    ]


async def _lire_documents(
    session: AsyncSession, fiche_id: str, dossiers: CTE,
) -> list[DocumentDePreparation]:
    fichiers = selection_sql(
        ("fichier:" + col(FileMetadata.id)).label("id"), col(FileMetadata.name).label("titre"),
        dossiers.c.name.label("dossier"), col(FileMetadata.updated_at).label("modifie"),
    ).outerjoin(dossiers, and_(
        col(FileMetadata.scope) == "project", col(FileMetadata.scope_id) == dossiers.c.id,
    )).where(
        col(FileMetadata.scope_provisoire).is_(False),
        or_(dossiers.c.id.is_not(None), and_(
            col(FileMetadata.scope) == "contact", col(FileMetadata.scope_id) == fiche_id,
        )),
    )
    contact_document = col(Document.contact_id)
    atelier = selection_sql(
        ("document:" + col(Document.id)).label("id"), col(Document.title).label("titre"),
        dossiers.c.name.label("dossier"), col(Document.updated_at).label("modifie"),
    ).outerjoin(dossiers, col(Document.project_id) == dossiers.c.id).where(
        or_(contact_document == fiche_id, and_(contact_document.is_(None), dossiers.c.id.is_not(None))),
    )
    documents = fichiers.union_all(atelier).subquery()
    lignes = await session.execute(
        selection_sql(documents.c.id, documents.c.titre, documents.c.dossier)
        .order_by(documents.c.modifie.desc(), documents.c.id)
        .limit(LIMITE_PAR_RUBRIQUE + 1),
    )
    return [
        DocumentDePreparation(id=identifiant, titre=titre, dossier=dossier)
        for identifiant, titre, dossier in lignes
    ]


async def lire_preparation_rendez_vous(session: AsyncSession, fiche_id: str) -> PreparationRendezVous:
    fiche = await session.get(Contact, fiche_id)
    if fiche is None:
        raise HTTPException(404, "Fiche CRM introuvable.")

    dossiers = _dossiers_de_la_fiche(fiche)
    historique = await _lire_historique(session, fiche.id, dossiers)
    documents = await _lire_documents(session, fiche.id, dossiers)
    return PreparationRendezVous(
        contact=ContactDePreparation(
            personne=" ".join(partie for partie in (fiche.first_name, fiche.last_name) if partie) or None,
            entreprise=fiche.company, email=fiche.email, telephone=fiche.phone,
            adresse=fiche.address, notes=_extrait(fiche.notes, 300),
        ),
        historique=historique[:LIMITE_PAR_RUBRIQUE],
        historique_complet=len(historique) <= LIMITE_PAR_RUBRIQUE,
        documents=documents[:LIMITE_PAR_RUBRIQUE],
        documents_complets=len(documents) <= LIMITE_PAR_RUBRIQUE,
    )
