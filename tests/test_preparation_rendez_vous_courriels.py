"""Historique de préparation et courriels explicitement rattachés au CRM."""

from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from app.models import database
from app.models.entities import Activity, Contact, EmailAccount, EmailMessage
from app.routers import email as routeur_courrier
from app.services.email.base_provider import EmailMessageDTO


def _courriel(identifiant, compte, fiche, sujet, jour, *, brouillon=False):
    return EmailMessage(
        id=identifiant,
        thread_id=identifiant,
        account_id=compte.id,
        subject=sujet,
        snippet="Le plan de la bride est joint.",
        from_email=fiche.email,
        to_emails='["atelier@example.test"]',
        date=jour,
        internal_date=jour,
        labels='["DRAFT"]' if brouillon else '["INBOX"]',
        is_draft=brouillon,
    )


@pytest.mark.asyncio
async def test_preparation_inclut_les_courriels_rattaches_a_la_fiche(client):
    fiche = Contact(first_name="Camille", email="camille@example.test")
    autre_fiche = Contact(first_name="Paul")
    compte = EmailAccount(email="atelier@example.test")
    appel = Activity(
        contact_id=fiche.id,
        type="call",
        title="Appel de cadrage",
        created_at=datetime(2026, 11, 25, 9, tzinfo=UTC),
    )
    jour_courriel = datetime(2026, 11, 26, 13, tzinfo=UTC)

    async with database.AsyncSessionLocal() as session:
        session.add_all([fiche, autre_fiche, compte])
        await session.flush()
        session.add_all([
            appel,
            _courriel("plan", compte, fiche, "Plan de la bride", jour_courriel),
            _courriel("brouillon", compte, fiche, "Brouillon du devis", jour_courriel, brouillon=True),
            _courriel("autre-fiche", compte, fiche, "Dossier d’un autre client", jour_courriel),
            _courriel("non-rattache", compte, fiche, "Courriel sans rattachement", jour_courriel),
        ])
        await session.commit()

    rattachements = [
        ("plan", fiche.id),
        ("brouillon", fiche.id),
        ("autre-fiche", autre_fiche.id),
    ]
    for message_id, contact_id in rattachements:
        reponse = await client.put(
            f"/api/email/messages/{message_id}/link-contact?account_id={compte.id}",
            json={"contact_id": contact_id},
        )
        assert reponse.status_code == 200

    reponse = await client.get(f"/api/crm/contacts/{fiche.id}/preparation-rendez-vous")
    assert reponse.status_code == 200
    historique = reponse.json()["historique"]
    assert [(ligne["type"], ligne["titre"], ligne["date"]) for ligne in historique] == [
        ("email", "Plan de la bride", "2026-11-26"),
        ("call", "Appel de cadrage", "2026-11-25"),
    ]
    assert historique[0]["extrait"] == "Le plan de la bride est joint."


@pytest.mark.asyncio
async def test_preparation_melange_les_echanges_recents_et_isole_les_boites_imap(client, monkeypatch):
    adresse = "camille@example.test"
    fiche = Contact(first_name="Camille", email=adresse)
    autre = Contact(first_name="Paul", email=adresse)
    compte = EmailAccount(email="atelier@example.test", provider="imap")
    autre_compte = EmailAccount(email="commercial@example.test", provider="imap")
    identifiant_distant = "INBOX::42"

    async with database.AsyncSessionLocal() as session:
        session.add_all([fiche, autre, compte, autre_compte])
        await session.flush()
        session.add_all(
            Activity(
                contact_id=fiche.id, type="call", title=f"Appel du {jour}",
                created_at=datetime(2026, 11, jour, 11, tzinfo=UTC),
            )
            for jour in (21, 22, 23, 24, 25)
        )
        await session.commit()

    messages = [
        (compte, fiche, "Courriel de Camille", 26),
        (autre_compte, autre, "Courriel de Paul", 27),
    ]
    fournisseurs = {}
    monkeypatch.setattr(routeur_courrier, "_provider_imap", lambda compte: fournisseurs[compte.id])
    route_message = f"/api/email/messages/{identifiant_distant}"
    for compte_lie, fiche_liee, sujet, jour in messages:
        dto = EmailMessageDTO(
            id=identifiant_distant, subject=sujet, from_email=adresse,
            date=datetime(2026, 11, jour, 13, tzinfo=UTC), labels=["INBOX"],
        )
        fournisseurs[compte_lie.id] = SimpleNamespace(get_message=AsyncMock(return_value=dto))
        parametres = {"account_id": compte_lie.id}
        lecture = await client.get(route_message, params=parametres)
        assert lecture.status_code == 200
        assert lecture.json()["subject"] == sujet
        reponse = await client.put(
            f"{route_message}/link-contact",
            params=parametres,
            json={"contact_id": fiche_liee.id},
        )
        assert reponse.status_code == 200

    reponse = await client.get(f"/api/crm/contacts/{fiche.id}/preparation-rendez-vous")
    assert reponse.status_code == 200
    preparation = reponse.json()
    assert [ligne["titre"] for ligne in preparation["historique"]] == [
        "Courriel de Camille", "Appel du 25", "Appel du 24", "Appel du 23", "Appel du 22",
    ]
    assert preparation["historique_complet"] is False
