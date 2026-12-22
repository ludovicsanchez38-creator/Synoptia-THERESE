"""0.93 (Plateau, passe 8) : la liste des pièces nommait la personne, jamais l'entreprise facturée. Données inventées."""
import pytest


@pytest.mark.parametrize(("societe", "attendue"), [("La Table du Port", "La Table du Port"), (None, None)])
async def test_la_piece_porte_l_entreprise(client, societe, attendue):
    r = await client.post("/api/memory/contacts", json={"first_name": "Sylvie", "last_name": "Lorin", **({"company": societe} if societe else {})})
    piece = await client.post("/api/invoices", json={"contact_id": r.json()["id"], "document_type": "devis", "lines": [{"description": "Rosé", "quantity": 1, "unit_price_ht": 7, "tva_rate": 20}]})
    assert piece.status_code in (200, 201), piece.text
    lue = (await client.get(f"/api/invoices/{piece.json()['id']}")).json()
    assert lue["contact_name"] == "Sylvie Lorin" and lue["contact_company"] == attendue
