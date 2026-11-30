"""Le lien de la liste conserve la ligne de brouillon choisie."""

from datetime import datetime

import pytest
from app.models import database
from app.models.entities import EmailAccount, EmailMessage
from app.services.email_cache import cle_cache_par_compte


@pytest.mark.asyncio
@pytest.mark.parametrize("historique_est_brouillon", [True, False])
async def test_le_lien_historique_ne_change_pas_de_ligne(client, historique_est_brouillon):
    compte = "imap-revue"
    uid = "4208"
    qualifiee = cle_cache_par_compte(compte, uid)
    date = datetime(2026, 11, 30)
    async with database.get_session_context() as session:
        session.add(EmailAccount(id=compte, email="revue@example.invalid", provider="imap"))
        await session.flush()
        for identifiant, texte, brouillon in (
            (uid, "Texte historique", historique_est_brouillon),
            (qualifiee, "Texte de la copie", True),
        ):
            session.add(EmailMessage(
                id=identifiant, thread_id=uid, account_id=compte, subject=texte, body_plain=texte,
                from_email="fictif@example.invalid", to_emails="[]", date=date, internal_date=date,
                labels='["DRAFT"]' if brouillon else '["SENT"]', is_draft=brouillon,
            ))
        await session.commit()

    route = "/api/memory/drafts/email/"
    copie = await client.get(route + qualifiee, params={"account_id": compte})
    assert (copie.status_code, copie.json().get("body_plain")) == (200, "Texte de la copie")
    lien = await client.get(route + uid)
    if historique_est_brouillon:
        liste = await client.get("/api/memory/drafts")
        item = next(item for item in liste.json()["items"] if item["id"] == uid)
        selection = await client.get(route + item["id"], params={"account_id": item["account_id"]})
        assert (selection.status_code, selection.json().get("body_plain")) == (200, "Texte historique")
        assert (lien.status_code, lien.json().get("body_plain")) == (200, "Texte historique")
    else:
        assert lien.status_code == 404
