"""0.93 (Plateau, passe 10) : « si rien de la médiathèque lundi, dis-le-moi », dit après un mot à tous ses clients.

L'alerte ne relisait que les huit derniers envois et répondait « aucun mail envoyé ces trente derniers jours ». Données inventées."""
import json
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest
from app.models.database import get_session_context
from app.models.entities import EmailAccount
from app.routers import email
from app.services.civil_time import date_civile_paris
from app.services.email.base_provider import EmailMessageDTO
from app.services.workspace_tools import execute_workspace_tool

COMPTE, MEDIATHEQUE = "atelier@example.test", "mediatheque@example.test"


@pytest.fixture
async def boite(client, monkeypatch):
    async with get_session_context() as session:
        session.add(EmailAccount(id="atelier", email=COMPTE, provider="imap", imap_host="i.test", smtp_host="s.test"))
    vers = [*(f"client{n}@example.test" for n in range(12)), MEDIATHEQUE]
    envois = [EmailMessageDTO(id=f"Sent::{n}", subject="Atelier terre" if x == MEDIATHEQUE else "Fermeture", from_email=COMPTE, to_emails=[x],
                              date=datetime.now(UTC) - timedelta(hours=n), message_id=f"<{n}@example.test>") for n, x in enumerate(vers)]
    fournisseur = MagicMock()
    fournisseur.lire_en_tetes_suivi = AsyncMock(side_effect=lambda limite, depuis: ([], envois[:limite], len(envois) > limite))
    monkeypatch.setattr(email, "_provider_pieces_recues", AsyncMock(return_value=fournisseur))
    return fournisseur


async def _alerter():
    async with get_session_context() as session:
        demande = {"type": "alerte_sans_reponse", "destinataire": MEDIATHEQUE, "date": (date_civile_paris() + timedelta(days=4)).isoformat()}
        return json.loads(await execute_workspace_tool("programmer", demande, session))


async def test_la_question_posee_avant_un_mot_a_tous_est_surveillee(client, boite):
    recu = await _alerter()
    assert recu["success"] and "« Atelier terre »" in recu["message"]
    assert [s["echeance"] for s in (await client.get("/api/email/suivis")).json()]


async def test_une_boite_illisible_ne_dit_pas_que_rien_n_est_parti(client, boite):
    boite.lire_en_tetes_suivi.side_effect = TimeoutError
    recu = await _alerter()
    assert not recu["success"] and "pas pu lire" in recu["message"] and "aucun mail" not in recu["message"]
