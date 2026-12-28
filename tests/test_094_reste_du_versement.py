"""j-factures-018. Deux valeurs qui s’additionnent peuvent quand même être interverties."""

import pytest

from tests.test_092_relance_annoncee_sans_outil import _jouer, flux_texte
from tests.test_093_changer_depuis_la_conversation import OUTIL, outils
from tests.test_094_corriger_brouillon import brouillon, lire, pdf
from tests.test_094_paiements import paiement
from tests.test_094_pdf_au_mail import accord, boite, emettre  # noqa: F401


@pytest.mark.parametrize("demande,versement,reste", [
    ("J’ai encaissé 400 € du camping. Il reste 608 € à payer.", 400, 608),
    ("Il reste 608 € à payer. J’ai encaissé 400 € du camping.", 400, 608),
    ("Le camping vient de me régler 400,50 €. Il doit encore 607,50 €.", 400.50, 607.50),
    ("Reste dû : 608 €. Le virement de 400 € est bien là.", 400, 608),
    ("Quatre cents euros arrivés, il doit encore me payer six cent huit euros.", 400, 608),
    ("Du camping, 605,80 € restent à payer après le virement reçu de 402,20 €.", 402.20, 605.80),
    ("Les 608 € ont été encaissés, il reste 400 €.", 608, 400),
])
@pytest.mark.parametrize("inverse", [True, False])
async def test_chaque_montant_a_sa_place(client, monkeypatch, boite, demande, versement, reste, inverse):  # noqa: F811
    facture = await emettre(await brouillon(quoi="facture", lignes=[
        dict(quantity=1, description="Location", unit_price_ht=840, tva_rate=20)]))
    geste = paiement(facture, montant=reste if inverse else versement)
    _, cartes, _ = await _jouer(client, monkeypatch, demande, [
        outils((OUTIL, geste)), flux_texte("Vérifie le montant.")])
    assert (await lire(facture.id)).status == "sent"
    boite.send_message.assert_not_called()
    if inverse:
        assert not cartes
        return
    carte = cartes[OUTIL]["confirmation"]
    apres = carte["arguments"]["apres"]
    verse, du = (f"{n:.2f}".replace(".", ",") for n in (versement, reste))
    assert apres.endswith(f": {verse}\u00a0€\nPartiellement payée · Reste dû {du}\u00a0€")
    assert (await accord(client, cartes[OUTIL]["conversation_id"], carte)).status_code == 200
    piece = await lire(facture.id)
    assert (piece.montant_regle, piece.reste_du, piece.status) == (versement, reste, "partial")
    assert len(piece.versements) == 1
    papier = await pdf(facture.id)
    assert verse in papier and du in papier
    boite.send_message.assert_not_called()
