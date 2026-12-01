"""Calque local de l'Agenda, indépendant des fournisseurs de rendez-vous."""

from datetime import date, datetime, time
from typing import Literal

from app.models.database import get_session
from app.models.entities import Contact, EmailFollowUp, EmailMessage, Task
from app.services.relances import contacts_avec_relance
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import col, select

router = APIRouter()


class EcheanceAgenda(BaseModel):
    type: Literal["tache", "relance-email", "relance-contact"]
    id: str
    titre: str
    jour: date
    terminee: bool = False


@router.get("/echeances")
async def lire_les_echeances(
    debut: date,
    fin: date,
    session: AsyncSession = Depends(get_session),
) -> list[EcheanceAgenda]:
    """Lire les échéances et relances du premier jour au dernier, fin exclue."""
    if not 0 < (fin - debut).days <= 42:
        raise HTTPException(status_code=422, detail="Choisis une période de 1 à 42 jours.")

    premier_minuit = datetime.combine(debut, time.min)
    dernier_minuit = datetime.combine(fin, time.min)
    taches = await session.execute(
        select(Task.id, Task.title, Task.due_date, Task.status)
        .where(
            col(Task.due_date) >= premier_minuit,
            col(Task.due_date) < dernier_minuit,
            col(Task.status) != "cancelled",
        )
    )
    relances = await session.execute(
        select(EmailFollowUp.id, EmailFollowUp.due_date, EmailFollowUp.status, EmailMessage.subject)
        .outerjoin(EmailMessage, col(EmailMessage.id) == col(EmailFollowUp.email_message_id))
        .where(
            col(EmailFollowUp.due_date) >= debut.isoformat(),
            col(EmailFollowUp.due_date) < fin.isoformat(),
            col(EmailFollowUp.status) != "cancelled",
        )
    )
    contacts = await session.execute(
        contacts_avec_relance().where(
            col(Contact.next_follow_up) >= premier_minuit,
            col(Contact.next_follow_up) < dernier_minuit,
        )
    )

    echeances = [
        EcheanceAgenda(
            type="tache", id=id_tache, titre=titre, jour=jour.date(), terminee=statut == "done",
        )
        for id_tache, titre, jour, statut in taches
        if jour is not None
    ]
    for id_relance, valeur, statut, sujet in relances:
        # Quelques anciennes relances d'e-mail portent encore une heure après le jour civil.
        try:
            jour_civil = date.fromisoformat(valeur[:10])
        except ValueError:
            continue
        echeances.append(EcheanceAgenda(
            type="relance-email", id=id_relance, titre=sujet or "E-mail sans objet",
            jour=jour_civil, terminee=statut == "done",
        ))
    echeances.extend(
        EcheanceAgenda(
            type="relance-contact", id=contact.id, titre=contact.display_name, jour=contact.next_follow_up.date(),
        )
        for contact in contacts.scalars()
        if contact.next_follow_up is not None
    )
    return sorted(echeances, key=lambda entree: (entree.jour, entree.type, entree.titre.casefold(), entree.id))
