"""j-factures-012. Le solde reprend les données du devis, sans inventer la pose."""

import pytest

from tests.test_093_devis_converti_par_la_conversation import _demander
from tests.test_094_corriger_brouillon import brouillon, pdf
from tests.test_094_pdf_au_mail import accord, boite, emettre  # noqa: F401
from tests.test_094_solde_devis import creer

N4 = "La banquette d'angle est posée à l'Agence Pervenche, facture-leur le solde"
LIGNE = {"description": "Banquette d’angle", "quantity": 1, "unit_price_ht": 2750, "tva_rate": 20}


@pytest.mark.parametrize("demande", [
    N4,
    "Chez Pervenche, ils ont leur banquette. Prépare la facture en déduisant ce que j’ai déjà facturé.",
    "Reste à facturer pour la banquette de l’agence Pervenche, tu me sors le solde ?",
    "Pervenche a sa banquette, la pose est finie. Fais la dernière facture après l’acompte.",
])
@pytest.mark.parametrize("date_devis", [None, "2026-12-10"])
async def test_seule_la_date_du_devis_se_retrouve_sur_le_solde(client, monkeypatch, boite, demande, date_devis):  # noqa: F811
    devis = await brouillon(nom="Pervenche", lignes=[LIGNE], service_date=date_devis)
    avance = await emettre(await creer(client, devis, [dict(LIGNE, description="Acompte", unit_price_ht=1100)]))
    appels, carte, _ = await _demander(client, monkeypatch, demande, {
        "document_type": "facture", "solde_devis": devis.invoice_number, "service_date": "2026-12-27"})
    proposition = carte["confirmation"]
    assert proposition["arguments"].get("service_date") == date_devis
    note = appels[-1]["messages"][-1]["content"].lower()
    assert "1 980,00" in " ".join(note.split()) and "2026-12-27" not in note
    if date_devis:
        assert date_devis in note and "reprise du devis" in note
    else:
        assert "aucune date de prestation" in note and "n’annonce" in note
    assert (await accord(client, carte["conversation_id"], proposition)).status_code == 200
    piece, = [p for p in (await client.get("/api/invoices")).json() if p["converted_from_id"] == devis.id]
    assert piece["total_ttc"] == 1980 and (piece["service_date"] or "")[:10] == (date_devis or "")
    texte = await pdf(piece["id"])
    assert "1 980,00" in texte and avance.invoice_number in texte
    assert ("10/12/2026" in texte) == bool(date_devis)
    assert ("Date de livraison ou prestation" in texte) == bool(date_devis)
    boite.send_message.assert_not_called()
