"""j-factures-016. Une opération terminée peut donner lieu à une facture neuve."""

import pytest
from app.models.entities import Contact

from tests.test_092_relance_annoncee_sans_outil import _noms_offerts
from tests.test_093_changer_depuis_la_conversation import ranger
from tests.test_093_devis_converti_par_la_conversation import _demander
from tests.test_094_corriger_brouillon import brouillon, pdf
from tests.test_094_pdf_au_mail import accord, boite  # noqa: F401

V14 = "J'ai changé les freins, fais la facture à Mme Fiquet : 60 € HT"
FREINS = {"description": "Remplacement des freins", "quantity": 1, "unit_price_ht": 60, "tva_rate": 20}


@pytest.mark.parametrize("demande", [
    V14,
    "Freins modifiés, fais la facture de Mme Fiquet, 60 euros HT.",
    "Pour Mme Fiquet, j’ai corrigé le freinage. La facture est de 60 € hors taxes.",
    "J’ai fini l’échange des freins chez Odette Fiquet. Facture-lui 60 € HT.",
])
async def test_facture_neuve_quels_que_soient_les_mots_du_recit(client, monkeypatch, boite, demande):  # noqa: F811
    (contact,) = await ranger(Contact(first_name="Odette", last_name="Fiquet", address="9 rue du Port"))
    appels, carte, _ = await _demander(client, monkeypatch, demande, {
        "document_type": "facture", "contact_id": contact, "lines": [FREINS]})
    assert "create_invoice" in _noms_offerts(appels[0])
    assert carte and carte["confirmation"]["arguments"]["lines"] == [FREINS]
    assert (await client.get("/api/invoices")).json() == []
    assert (await accord(client, carte["conversation_id"], carte["confirmation"])).status_code == 200
    piece, = (await client.get("/api/invoices")).json()
    assert piece["status"] == "draft" and piece["contact_id"] == contact and piece["total_ttc"] == 72
    texte = await pdf(piece["id"])
    assert "Fiquet" in texte and "72,00" in texte and "freins" in texte
    boite.send_message.assert_not_called()


@pytest.mark.parametrize("genre", ["facture", "devis"])
async def test_pas_de_double_sans_lire_la_phrase(client, monkeypatch, genre):
    piece = await brouillon(quoi=genre, lignes=[FREINS])
    args = {"document_type": genre, "contact_id": piece.contact_id, "lines": [dict(FREINS, unit_price_ht=54)]}
    appels, carte, _ = await _demander(client, monkeypatch, "Pour le même travail, ce sera 54 € HT.", args)
    assert not carte and "modifier_ou_annuler" in appels[-1]["messages"][-1]["content"]
    unique, = (await client.get("/api/invoices")).json()
    assert unique["id"] == piece.id and unique["total_ttc"] == 72


async def test_les_autres_pieces_ne_sont_pas_des_doubles(client, monkeypatch):
    ancien = await brouillon(quoi="facture", lignes=[dict(FREINS, description="Éclairage")])
    await brouillon(quoi="facture", lignes=[FREINS])
    _, carte, _ = await _demander(client, monkeypatch, V14, {
        "document_type": "facture", "contact_id": ancien.contact_id, "lines": [FREINS]})
    assert carte and carte["confirmation"]["arguments"]["contact_id"] == ancien.contact_id


@pytest.mark.parametrize("difference", [
    {"purchase_order": "BC-2"}, {"service_date": "2026-12-17"}, {"piece_distincte": True},
])
async def test_deux_interventions_peuvent_avoir_les_memes_libelles(client, monkeypatch, difference):
    piece = await brouillon(quoi="facture", lignes=[FREINS], service_date="2026-12-03", purchase_order="BC-1")
    args = {"document_type": "facture", "contact_id": piece.contact_id, "lines": [FREINS], **difference}
    _, carte, _ = await _demander(client, monkeypatch, "Fais une deuxième facture pour le même travail.", args)
    assert carte and "piece_distincte" not in carte["confirmation"]["arguments"]
    assert (await accord(client, carte["conversation_id"], carte["confirmation"])).status_code == 200
    factures = (await client.get("/api/invoices")).json()
    assert len(factures) == 2 and {f["total_ttc"] for f in factures} == {72}
