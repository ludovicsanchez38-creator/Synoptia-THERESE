"""L'émission d'un avoir tient compte des avoirs déjà émis sur la même facture."""

import pytest
from httpx import AsyncClient


@pytest.mark.parametrize("voie", ["statut", "remboursement", "nouveau_montant"])
async def test_cumul_avoirs_a_un_centime_pres(client: AsyncClient, voie: str):
    fiche = await client.post("/api/memory/contacts", json={
        "first_name": "Lina", "last_name": "Exemple", "address": "3 rue Fictive, Lyon",
    })

    def lignes(montant: float) -> list[dict]:
        return [{"description": "Montage", "quantity": 1, "unit_price_ht": montant, "tva_rate": 0}]

    async def piece(montant: float, origine: str | None = None) -> str:
        retour = await client.post("/api/invoices/", json={
            "contact_id": fiche.json()["id"],
            "document_type": "avoir" if origine else "facture",
            "converted_from_id": origine,
            "lines": lignes(montant),
        })
        assert retour.status_code == 200 and retour.json()["total_ttc"] == montant
        return "/api/invoices/" + retour.json()["id"]

    facture = await piece(100)
    emise = await client.put(facture, json={"status": "sent"})
    assert emise.status_code == 200
    origine = emise.json()["id"]
    premier = await piece(60.01, origine)
    autre = await piece(39.99 if voie == "nouveau_montant" else 40, origine)
    # Deux brouillons ne réservent rien. L'avoir remboursé reste à déduire.
    assert (await client.patch(premier + "/mark-paid", json={})).status_code == 200
    avant = (await client.get(autre)).json()
    if voie == "remboursement":
        retour = await client.patch(autre + "/mark-paid", json={})
    else:
        changements = {"lines": lignes(40)} if voie == "nouveau_montant" else {}
        retour = await client.put(autre, json={"status": "sent", **changements})
    assert retour.status_code == 409
    assert "avoirs" in retour.json()["message"].lower()
    apres = (await client.get(autre)).json()
    assert apres["status"] == "draft"
    assert apres["invoice_number"] == avant["invoice_number"]
    assert apres["total_ttc"] == avant["total_ttc"]

    corrige = await client.put(autre, json={"status": "sent", "lines": lignes(39.99)})
    assert corrige.status_code == 200
    assert corrige.json()["total_ttc"] == 39.99
    assert (await client.patch(autre + "/mark-paid", json={})).status_code == 200
    seconde = await piece(100)
    facture_bis = await client.put(seconde, json={"status": "sent"})
    distinct = await piece(100, facture_bis.json()["id"])
    assert (await client.put(distinct, json={"status": "sent"})).status_code == 200
