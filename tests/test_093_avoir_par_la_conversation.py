"""0.93 (chasse) : « fais un avoir de 100 € à Mme Delmas sur sa facture ».

THÉRÈSE répondait que le module ne savait pas le faire et proposait un Word ou un PDF à la place : un avoir sans
numéro ni lien avec la facture corrigée. Données inventées.
"""

import pytest

from tests.test_092_relance_annoncee_sans_outil import _jouer, flux_texte
from tests.test_093_devis_du_nouveau_client import _confirmer, _outils

DEMANDE = "Fais un avoir de 100 € HT à Mme Delmas sur sa facture de décembre."
CLIENT = {"first_name": "Hélène", "last_name": "Delmas", "address": "7 rue Grande, 04100 Manosque"}


async def _facture(client, *, emise=True, prix=500):
    contact = (await client.post("/api/memory/contacts", json=CLIENT)).json()
    piece = (await client.post("/api/invoices", json={"contact_id": contact["id"], "document_type": "facture", "lines": [
        {"description": "Luminaires", "quantity": 1, "unit_price_ht": prix, "tva_rate": 20}]})).json()
    if emise:
        piece = (await client.put(f"/api/invoices/{piece['id']}", json={"status": "sent"})).json()
    return piece


def _avoir(reference, prix=100, **plus):
    return {"document_type": "avoir", "facture_origine": reference, "tva_applicable": True,
            "lines": [{"description": "Geste commercial", "quantity": 1, "unit_price_ht": prix, "tva_rate": 20}], **plus}


async def _avoirs(client):
    return [p for p in (await client.get("/api/invoices")).json() if p["document_type"] == "avoir"]


@pytest.mark.parametrize("prix", [100, -100])
async def test_l_avoir_se_prepare_et_cite_sa_facture(client, monkeypatch, prix):
    facture = await _facture(client)
    _, cartes, _ = await _jouer(client, monkeypatch, DEMANDE, [_outils(("create_invoice", _avoir(facture["invoice_number"].lower(), prix))), flux_texte("Prêt.")])
    carte = cartes["create_invoice"]
    vus = carte["confirmation"]["arguments"]
    assert vus["facture_origine"] == facture["invoice_number"] and vus["_contact_ecran"] == "Hélène Delmas"
    assert await _avoirs(client) == [], "rien sans l'accord"
    recu = await _confirmer(client, carte["confirmation"], carte["conversation_id"])
    assert "Brouillon d’avoir créé" in str(recu)
    avoir, = await _avoirs(client)
    assert (avoir["status"], avoir["total_ttc"], avoir["converted_from_id"], avoir["contact_id"]) == ("draft", 120.0, facture["id"], facture["contact_id"])
    emis = await client.put(f"/api/invoices/{avoir['id']}", json={"status": "sent"})
    assert emis.status_code == 200 and emis.json()["invoice_number"].startswith("FACT-")


@pytest.mark.parametrize("cas", ["sans-reference", "inconnue", "brouillon", "trop"])
async def test_un_avoir_impossible_n_a_pas_de_carte(client, monkeypatch, cas):
    facture = await _facture(client, emise=cas != "brouillon")
    arguments = {"sans-reference": _avoir(""), "inconnue": _avoir("FACT-2020-999"), "brouillon": _avoir(facture["invoice_number"]),
                 "trop": _avoir(facture["invoice_number"], 600)}[cas]
    appels, cartes, _ = await _jouer(client, monkeypatch, DEMANDE, [_outils(("create_invoice", arguments)), flux_texte("Voici ce qui manque.")])
    assert not cartes
    dit = {"sans-reference": "facture_origine", "inconnue": "pas une facture émise", "brouillon": "pas une facture émise", "trop": "reste à corriger"}[cas]
    assert dit in str(appels[-1]), "le modèle sait pourquoi"


async def test_un_client_invente_n_a_pas_de_carte(client, monkeypatch):
    _, cartes, _ = await _jouer(client, monkeypatch, "Fais une facture de 100 € à Mme Delmas", [
        _outils(("create_invoice", {**_avoir("x"), "document_type": "facture", "contact_id": "delmas"})), flux_texte("Je cherche sa fiche.")])
    assert not cartes


async def test_le_recu_d_une_facture_dit_quand_vient_son_numero(client, monkeypatch):
    contact = (await client.post("/api/memory/contacts", json=CLIENT)).json()
    _, cartes, _ = await _jouer(client, monkeypatch, "Fais une facture de 100 € à Mme Delmas", [
        _outils(("create_invoice", {**_avoir("x"), "document_type": "facture", "contact_id": contact["id"]})), flux_texte("Prêt.")])
    recu = await _confirmer(client, cartes["create_invoice"]["confirmation"], cartes["create_invoice"]["conversation_id"])
    assert "prend son numéro quand tu la passes à « Envoyée »" in str(recu)
