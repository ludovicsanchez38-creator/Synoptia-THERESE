"""0.93 : « Relance-le », sur un mail envoyé dix jours plus tôt, ouvrait une conversation neuve.

La personne relancée ne retrouvait pas le devis dont on lui parlait. La relance reprend l'objet du
mail envoyé et part dans son fil ; un autre sujet ouvre toujours le sien. Adresses inventées."""
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest
from app.services import workspace_tools as wt
from app.services.email.base_provider import EmailMessageDTO

ENVOI = EmailMessageDTO(id="Sent::1", subject="Devis éclairage atelier", from_email="moi@exemple.test", to_emails=["paolo@exemple.test"],
                        message_id="<d@exemple.test>", date=datetime.now(UTC) - timedelta(days=9))


@pytest.mark.parametrize("demande,objet,attendu", [
    ("Relance-le", "Relance – Devis éclairage atelier", "Re: Devis éclairage atelier"),
    ("Relance M. Rossi pour son devis", "Votre devis éclairage atelier", "Re: Devis éclairage atelier"),
    ("Demande à M. Rossi s'il a lu mon devis", "Devis éclairage atelier : votre avis", "Re: Devis éclairage atelier"),
    # Un autre sujet ouvre une conversation neuve.
    ("Relance M. Rossi pour sa facture", "Facture impayée", "Facture impayée"),
    ("Écris à M. Rossi que je passe demain", "Passage demain", "Passage demain"),
    ("Relance-le avec l'objet Devis éclairage atelier, suite", "Devis éclairage atelier, suite", "Devis éclairage atelier, suite")])
async def test_une_relance_suit_le_mail_envoye(monkeypatch, demande, objet, attendu):
    fournisseur = MagicMock()
    fournisseur.lire_en_tetes_suivi = AsyncMock(return_value=([], [ENVOI], False))
    monkeypatch.setattr(wt, "_get_email_provider", AsyncMock(return_value=(fournisseur, None)))
    rendu = await wt.reprendre_l_objet({"to": "paolo@exemple.test", "subject": objet, "body": "Bonjour"}, demande, None)
    assert rendu["subject"] == attendu
