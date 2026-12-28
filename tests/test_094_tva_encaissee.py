"""Relecture du 28/12/2026, A11. La TVA des sommes reçues reste dite, taux par taux, quand une facture est payée en plusieurs fois."""
import pytest

from tests.argent_094.gestes import client_fictif, creer, emettre, ligne, outil, payer, poste


@pytest.fixture
def atelier(client, monkeypatch, tmp_path):
    poste(monkeypatch, tmp_path)
    return client


async def test_la_tva_des_versements_partiels(atelier):
    """TVA sur les encaissements : la moitié reçue porte la moitié de la TVA, à chaque taux."""
    fiche = await client_fictif()
    facture = await emettre(atelier, await creer(atelier, fiche, lignes=[ligne("Pose", prix=100.0, taux=10.0), ligne("Fourniture", prix=200.0, taux=20.0)]))
    assert (await payer(atelier, facture, 175.0)).status_code == 200
    texte = await outil("search_invoices", document_type="facture", date_de="paiement", du="2026-10-01", au="2026-12-31")
    assert "Encaissé net : 175.00 EUR." in texte
    assert "TVA comprise dans ces sommes, par taux : 10 % : 5.00 sur 50.00 HT ; 20 % : 20.00 sur 100.00 HT." in texte
