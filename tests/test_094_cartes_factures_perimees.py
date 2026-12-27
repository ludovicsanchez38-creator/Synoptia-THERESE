"""j-factures-008. Le refus reste lisible sur une carte après changement de la pièce."""

import pytest

from tests.test_092_relance_annoncee_sans_outil import _jouer, flux_texte
from tests.test_093_changer_depuis_la_conversation import OUTIL, outils
from tests.test_094_corriger_brouillon import DEMANDE, brouillon, lire, remise
from tests.test_094_paiements import paiement, verser
from tests.test_094_pdf_au_mail import accord, emettre


@pytest.mark.parametrize("operation", ["remise", "paiement"])
async def test_refus_au_clic_libere_la_base_avant_le_journal(client, monkeypatch, operation):
    piece = await brouillon("facture")
    if operation == "paiement":
        piece = await emettre(piece)
        arguments = paiement(piece, montant=50)
        message = "Elle m’a réglé 50 €."
    else:
        arguments = remise(piece)
        message = DEMANDE
    _, cartes, _ = await _jouer(client, monkeypatch, message, [
        outils((OUTIL, arguments)), flux_texte("Vérifie la carte.")])
    proposition = cartes[OUTIL]
    if operation == "paiement":
        assert (await verser(client, piece, 10)).status_code == 200
    else:
        assert (await client.put(f"/api/invoices/{piece.id}", json={"notes": "Retouche dans la liste"})).status_code == 200
    avant = await lire(piece.id)
    reponse = await accord(client, proposition["conversation_id"], proposition["confirmation"])
    assert reponse.status_code == 200, reponse.text
    assert "changé" in reponse.json()["result"]
    assert (await lire(piece.id)) == avant
    assert (await accord(client, proposition["conversation_id"], proposition["confirmation"])).status_code == 404
