"""Une suggestion garde sa boîte et le compte d’envoi jusqu’à la validation."""

from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from app.models.entities import EmailAccount, EmailMessage
from app.routers import email as routeur_courrier
from app.services.email.base_provider import EmailMessageDTO
from sqlmodel import select


@pytest.mark.asyncio
async def test_apercu_explique_deux_boites_sans_appliquer_les_suggestions(client, db_session, monkeypatch):
    messages = [
        ('atelier@example.test', 'Urgent, arrêt de pompe'),
        ('commercial@example.test', 'Information sur le catalogue'),
    ]
    comptes = [EmailAccount(email=adresse, provider='imap') for adresse, _ in messages]
    db_session.add_all(comptes)
    await db_session.commit()

    fournisseurs = {}
    for adresse, sujet in messages:
        message = EmailMessageDTO(
            id='INBOX::42', subject=sujet, from_email='client@example.test',
            date=datetime(2026, 11, 30, 8, tzinfo=UTC), labels=['INBOX'],
        )
        fournisseurs[adresse] = SimpleNamespace(
            list_messages=AsyncMock(return_value=([message], None)),
            get_message=AsyncMock(),
            send_message=AsyncMock(),
        )
    monkeypatch.setattr(
        routeur_courrier, 'get_email_provider', lambda **options: fournisseurs[options['email_address']],
    )

    resultat = await client.get('/api/email/tri-multi-boites', params=[
        ('account_id', compte.id) for compte in comptes
    ])
    assert resultat.status_code == 200
    boites = resultat.json()['boites']
    assert {boite['account_id'] for boite in boites} == {compte.id for compte in comptes}
    attendus = {adresse: sujet for adresse, sujet in messages}
    for boite in boites:
        compte = next(compte for compte in comptes if compte.id == boite['account_id'])
        [suggestion] = boite['suggestions']
        assert suggestion['message_id'] == 'INBOX::42'
        assert suggestion['sujet'] == attendus[compte.email]
        assert suggestion['raison'].strip()
        assert suggestion['compte_envoi'] == {'account_id': compte.id, 'email': compte.email}
    for fournisseur in fournisseurs.values():
        fournisseur.list_messages.assert_awaited_once()
        fournisseur.get_message.assert_not_awaited()
        fournisseur.send_message.assert_not_awaited()
    assert (await db_session.execute(select(EmailMessage))).scalars().all() == []
