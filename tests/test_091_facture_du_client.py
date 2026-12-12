"""Contrat de B-1865 quand la liste des factures tarde à arriver."""

import pytest


async def piece(client, contact, genre, montant, **autres):
    retour = await client.post(
        "/api/invoices/",
        json={
            "contact_id": contact,
            "document_type": genre,
            "lines": [
                {"description": "Montage", "quantity": 1, "unit_price_ht": montant, "tva_rate": 0}
            ],
            **autres,
        },
    )
    assert retour.status_code in {200, 201}
    assert retour.json()["total_ttc"] == montant
    return "/api/invoices/" + retour.json()["id"]


@pytest.mark.parametrize("retard", [False, True])
async def test_facture_du_client_de_l_avoir(client, retard):
    async def contact(prenom, nom, adresse):
        fiche = await client.post(
            "/api/memory/contacts",
            json={"first_name": prenom, "last_name": nom, "address": adresse},
        )
        return fiche.json()["id"]

    jean = await contact("Jean", "Exemple", "1 rue A")
    marie = await contact("Marie", "Essai", "2 rue B")
    sources = []
    for qui in (jean, marie):
        url = await piece(client, qui, "facture", 120)
        emission = await client.put(url, json={"status": "sent"})
        assert emission.status_code == 200
        sources.append(emission.json()["id"])
    avoir = await piece(client, jean, "avoir", 120)
    edition = await client.put(
        avoir, json={"contact_id": marie, "converted_from_id": sources[0 if retard else 1]}
    )
    if retard and edition.status_code in (400, 409, 422):
        relue = (await client.get(avoir)).json()
        assert relue["contact_id"] == jean and relue["status"] == "draft"
        assert relue["invoice_number"].startswith("PROV-")
        return
    assert edition.status_code == 200
    emis = await client.put(avoir, json={"status": "sent"})
    piece_relue = (await client.get(avoir)).json()
    assert piece_relue["contact_id"] == marie
    assert piece_relue["status"] == ("draft" if retard else "sent"), (
        emis.status_code,
        piece_relue["status"],
        piece_relue["converted_from_id"] == sources[0],
        piece_relue["invoice_number"].startswith("PROV-"),
    )
