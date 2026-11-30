"""Contrat à vérifier pour les anciennes références IMAP dans les écritures."""

from datetime import datetime

import pytest
from app.models import database
from app.models.entities import Contact, EmailAccount, EmailFollowUp, EmailMessage
from app.services.email_cache import cle_cache_par_compte
from sqlmodel import select


@pytest.mark.asyncio
@pytest.mark.parametrize("geste", ["relance", "contact"])
@pytest.mark.parametrize("reference", ["locale", "distante-unique", "distante-ambigue"])
async def test_resoudre_la_reference_avant_ecriture(client, geste, reference):
    uid = "4802"
    compte_historique = "imap-avant"
    compte_recent = "imap-apres"
    cle_recente = cle_cache_par_compte(compte_recent, uid)
    contact_id = "contact-recette"
    date = datetime(2026, 11, 30)
    ancienne_ligne = reference != "distante-unique"

    async with database.get_session_context() as session:
        for compte in (compte_historique, compte_recent):
            session.add(EmailAccount(id=compte, email=f"{compte}@example.invalid", provider="imap"))
        session.add(Contact(id=contact_id, first_name="Camille"))
        await session.flush()
        session.add(EmailMessage(
            id=cle_recente, thread_id=uid, account_id=compte_recent, subject="Boîte récente",
            from_email="fictif@example.invalid", to_emails="[]", labels="[]", date=date, internal_date=date,
        ))
        if ancienne_ligne:
            session.add(EmailMessage(
                id=uid, thread_id=uid, account_id=compte_historique, subject="Boîte historique",
                from_email="fictif@example.invalid", to_emails="[]", labels="[]", date=date, internal_date=date,
            ))
        await session.commit()

    identifiant = cle_recente if reference == "locale" else uid
    if geste == "relance":
        reponse = await client.post("/api/follow-ups", json={
            "email_message_id": identifiant, "due_date": "2027-02-01",
        })
    else:
        reponse = await client.put(
            f"/api/email/messages/{identifiant}/link-contact", json={"contact_id": contact_id},
        )

    attendu = [] if reference == "distante-ambigue" else [cle_recente]
    statut = 409 if reference == "distante-ambigue" else 200
    async with database.AsyncSessionLocal() as session:
        if geste == "relance":
            relances = (await session.execute(select(EmailFollowUp))).scalars().all()
            cibles = [relance.email_message_id for relance in relances]
        else:
            messages = (await session.execute(select(EmailMessage))).scalars().all()
            cibles = [message.id for message in messages if message.contact_id == contact_id]

    assert (reponse.status_code, cibles) == (statut, attendu), reponse.text
