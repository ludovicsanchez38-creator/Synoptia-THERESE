"""0.93 (chasse) : « convertis le devis DEV-2026-004 en facture ».

La facture naissait, juste, à côté d'un devis resté « Accepté » : l'écran proposait de le facturer une seconde fois.
La date des travaux partait en note alors que la pièce a un champ pour elle. Données inventées.
"""

import pytest

from tests.test_092_relance_annoncee_sans_outil import _jouer, flux_texte
from tests.test_093_devis_du_nouveau_client import FICHE, _confirmer, _outils

LIGNES = [{"description": "Pose de prises", "quantity": 6, "unit_price_ht": 45, "tva_rate": 10},
          {"description": "Interphone", "quantity": 1, "unit_price_ht": 560, "tva_rate": 20}]


async def _devis(client, statut="accepted"):
    contact = (await client.post("/api/memory/contacts", json=FICHE)).json()
    devis = (await client.post("/api/invoices", json={"contact_id": contact["id"], "document_type": "devis", "lines": LIGNES})).json()
    await client.patch(f"/api/invoices/{devis['id']}/devis-status", json={"status": statut})
    return devis


async def _demander(client, monkeypatch, demande, arguments):
    appels, cartes, texte = await _jouer(client, monkeypatch, demande, [_outils(("create_invoice", arguments)), flux_texte("Prêt.")])
    return appels, cartes.get("create_invoice"), texte


async def _statut(client, piece):
    return (await client.get(f"/api/invoices/{piece['id']}")).json()["status"]


async def test_le_devis_facture_en_entier_passe_a_converti(client, monkeypatch):
    devis = await _devis(client)
    _, carte, _ = await _demander(client, monkeypatch, "Convertis le devis en facture", {
        "document_type": "facture", "devis_origine": devis["invoice_number"].lower(), "lines": LIGNES})
    assert carte["confirmation"]["arguments"]["devis_origine"] == devis["invoice_number"]
    assert await _statut(client, devis) == "accepted", "rien ne change sans l'accord"
    recu = await _confirmer(client, carte["confirmation"], carte["conversation_id"])
    assert f"Le devis {devis['invoice_number']} est marqué « Converti »" in str(recu)
    facture, = [p for p in (await client.get("/api/invoices")).json() if p["document_type"] == "facture"]
    assert (facture["converted_from_id"], facture["total_ttc"], facture["contact_id"]) == (devis["id"], devis["total_ttc"], devis["contact_id"])
    assert await _statut(client, devis) == "converted"
    assert (await client.post(f"/api/invoices/{devis['id']}/convert-to-invoice")).status_code == 400, "plus de seconde facture"


async def test_un_acompte_laisse_le_devis_a_facturer(client, monkeypatch):
    devis = await _devis(client)
    _, carte, _ = await _demander(client, monkeypatch, "Fais une facture d'acompte de 30 % sur le devis", {
        "document_type": "facture", "devis_origine": devis["invoice_number"], "contact_id": devis["contact_id"],
        "lines": [{"description": "Acompte de 30 %", "quantity": 1, "unit_price_ht": 249, "tva_rate": 20}]})
    assert "devis_origine" not in carte["confirmation"]["arguments"]
    await _confirmer(client, carte["confirmation"], carte["conversation_id"])
    assert await _statut(client, devis) == "accepted"


@pytest.mark.parametrize(("statut", "dit"), [("converted", "déjà converti"), ("cancelled", "annulé")])
async def test_un_devis_deja_facture_ne_l_est_pas_deux_fois(client, monkeypatch, statut, dit):
    devis = await _devis(client, statut)
    appels, carte, _ = await _demander(client, monkeypatch, "Convertis le devis en facture", {
        "document_type": "facture", "devis_origine": devis["invoice_number"], "lines": LIGNES})
    assert carte is None and dit in str(appels[-1])


async def test_la_date_des_travaux_et_le_bon_de_commande_ont_leur_case(client, monkeypatch):
    contact = (await client.post("/api/memory/contacts", json=FICHE)).json()
    _, carte, _ = await _demander(client, monkeypatch, "Facture pour Mme Rolland, travaux du 15 décembre, bon de commande 4512", {
        "document_type": "facture", "contact_id": contact["id"], "lines": LIGNES, "service_date": "2026-12-15", "purchase_order": "4512"})
    await _confirmer(client, carte["confirmation"], carte["conversation_id"])
    facture, = (await client.get("/api/invoices")).json()
    assert facture["service_date"].startswith("2026-12-15") and facture["purchase_order"] == "4512"


@pytest.mark.parametrize(("motif", "demande"), [("Câblage, autoliquidation de la TVA par le preneur", False), ("Câblage", True)])
async def test_le_motif_deja_ecrit_ne_se_redemande_pas(client, monkeypatch, motif, demande):
    contact = (await client.post("/api/memory/contacts", json=FICHE)).json()
    _, carte, _ = await _demander(client, monkeypatch, "Facture en sous-traitance pour Mme Rolland", {
        "document_type": "facture", "contact_id": contact["id"], "tva_applicable": False,
        "lines": [{"description": motif, "quantity": 1, "unit_price_ht": 1800, "tva_rate": 0}]})
    recu = str(await _confirmer(client, carte["confirmation"], carte["conversation_id"]))
    assert ("mention légale" in recu) == demande
