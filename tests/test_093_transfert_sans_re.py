"""0.93, vu à l'écran : le second transfert du même mail à la comptable partait sous « Re: Transfert : Relance facture ».

Un transfert n'est pas une réponse, même quand cette personne a déjà reçu le même. Adresses inventées."""
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock

import pytest
from app.services import workspace_tools as wt
from app.services.email.base_provider import EmailMessageDTO


@pytest.mark.parametrize("demande,objet", [
    ("Transfère le mail du fournisseur à ma comptable", "Transfert : Relance facture 4471"),
    ("Fais suivre ça à la comptable", "Relance facture 4471"),
])
async def test_un_transfert_garde_son_objet(monkeypatch, demande, objet):
    deja = EmailMessageDTO(id="Sent::1", subject="Transfert : Relance facture 4471", from_email="moi@exemple.test", to_emails=["compta@exemple.test"],
                           message_id="<t@exemple.test>", date=datetime.now(UTC))
    fournisseur = MagicMock()
    fournisseur.lire_en_tetes_suivi = AsyncMock(return_value=([], [deja], False))
    monkeypatch.setattr(wt, "_get_email_provider", AsyncMock(return_value=(fournisseur, None)))
    assert (await wt.reprendre_l_objet({"to": "compta@exemple.test", "subject": objet, "body": "…"}, demande, None))["subject"] == objet
