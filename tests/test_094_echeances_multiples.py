"""Le reste dû ne dit pas quelle fraction est à réclamer aujourd’hui."""
import pytest
from app.models.database import get_session_context
from app.models.entities import Invoice

from tests.test_093_changer_depuis_la_conversation import outils
from tests.test_094_cartes_voisines import POSE, client_de, demander
from tests.test_094_paiements import carte_relance, emettre
from tests.test_094_pdf_au_mail import boite  # noqa: F401

NOTE = "Paiement en 3 fois : 30, 60 et 90 jours"


@pytest.mark.parametrize("note,plusieurs", [(NOTE, True), ("Règlement à 45 jours", False),
                                            ("Paiement en deux fois, à 30 et 60 jours", True)])
async def test_la_carte_du_brouillon_dit_la_limite(client, monkeypatch, note, plusieurs):
    facture = {"document_type": "facture", "contact_id": await client_de(), "lines": [POSE], "notes": note}
    _, (carte,), _, _ = await demander(client, monkeypatch, "Prépare la facture de Zoé", outils(("create_invoice", facture)))
    assert carte["arguments"]["notes"] == note
    assert ("une seule échéance" in str(carte["arguments"].get("_a_verifier"))) == plusieurs


async def test_la_relance_en_plusieurs_fois_avertit_sur_le_montant(client, monkeypatch, boite):  # noqa: F811
    piece = await emettre(echue=True)
    async with get_session_context() as session:
        facture = await session.get(Invoice, piece.id)
        facture.notes = NOTE
        await session.commit()
    vue = await carte_relance(client, monkeypatch, piece, "460")
    assert "montant" in vue["confirmation"]["arguments"]["a_savoir"]
    boite.send_message.assert_not_called()
