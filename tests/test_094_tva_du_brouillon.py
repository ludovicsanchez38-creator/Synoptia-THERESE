"""j-factures-011. Une TVA impossible se corrige avant la première carte."""

import pytest
from app.models.entities import Contact
from app.services import brouillon_facture, changements

from tests.test_092_relance_annoncee_sans_outil import _jouer, _noms_offerts, flux_texte
from tests.test_093_changer_depuis_la_conversation import outils, preparer, ranger
from tests.test_094_corriger_brouillon import brouillon, pdf
from tests.test_094_pdf_au_mail import accord, boite  # noqa: F401

F14 = "renée du ciné club ma passé comande par mail, fé lui le devi"
COUSSIN = {"description": "Grand coussin de sol", "quantity": 2, "unit_price_ht": 45, "tva_rate": 20}
COMMANDE = [
    {"description": "Galette de chaise", "quantity": 24, "unit_price_ht": 32, "tva_rate": 20},
    COUSSIN,
    {"description": "Livraison offerte", "quantity": 1, "unit_price_ht": 0, "tva_rate": 20},
]


@pytest.mark.parametrize("demande", [
    F14,
    "Chiffre la commande que Renée du ciné-club m’a envoyée par courriel, je veux un devis.",
    "Le mail du ciné-club donne les quantités. Dresse le devis à Renée Fropier.",
    "devi pr renée, reprend son mail avec les galettes et les coussins du ciné club",
])
async def test_la_seule_carte_est_celle_du_second_appel(client, monkeypatch, boite, demande):  # noqa: F811
    (contact,) = await ranger(Contact(first_name="Renée", last_name="Fropier", address="2 rue du Pont"))
    devis = dict(document_type="devis", contact_id=contact, lines=COMMANDE)
    erreur = dict(devis, lines=[COMMANDE[0], dict(COUSSIN, tva_rate=45), COMMANDE[2]])
    appels, cartes, _ = await _jouer(client, monkeypatch, demande, [
        outils(("create_invoice", erreur)), outils(("create_invoice", devis)), flux_texte("Vérifie le devis.")])
    assert "create_invoice" in _noms_offerts(appels[0])
    refus = appels[1]["messages"][-1]["content"]
    assert all(mot in refus for mot in ("TVA", "45", "Grand coussin", "rappelle create_invoice")), refus
    note = appels[-1]["messages"][-1]["content"]
    assert "1029.60 TTC" in note and "juste et complète" not in note
    assert set(cartes) == {"create_invoice"}
    fil = cartes["create_invoice"]["conversation_id"]
    carte = cartes["create_invoice"]["confirmation"]
    assert carte["arguments"]["lines"] == COMMANDE
    attente = (await client.get(f"/api/chat/conversations/{fil}/confirmations")).json()["confirmations"]
    assert [c["confirmation_id"] for c in attente] == [carte["confirmation_id"]]
    assert (await client.get("/api/invoices")).json() == []
    assert (await accord(client, fil, carte)).status_code == 200
    piece, = (await client.get("/api/invoices")).json()
    assert (piece["subtotal_ht"], piece["total_tax"], piece["total_ttc"]) == (858, 171.6, 1029.6)
    texte = await pdf(piece["id"])
    assert "1 029,60" in texte and "1 052,10" not in texte
    boite.send_message.assert_not_called()


@pytest.mark.parametrize("taux", [45, 99, 0.2, 5.51, "20,0000001", "17 %", "1e-4", True, None, "NaN"])
def test_un_taux_inconnu_ne_devient_jamais_un_autre_taux(taux):
    _, motif = brouillon_facture.preparer({"document_type": "facture", "lines": [dict(COUSSIN, tva_rate=taux)]})
    assert motif and "TVA" in motif and "Grand coussin" in motif


@pytest.mark.parametrize("taux", [0, "0,9 %", "1,05", 1.75, 2.1, 5.5, 8.5, 10, 13, 20])
def test_un_taux_francais_reste_exact(taux):
    prets, motif = brouillon_facture.preparer({"document_type": "devis", "lines": [dict(COUSSIN, tva_rate=taux)]})
    assert motif is None and prets["lines"][0]["tva_rate"] == float(str(taux).replace(",", ".").strip(" %"))


@pytest.mark.parametrize("op", [{"ligne": 1, "tva_rate": 45}, dict(COUSSIN, operation_ligne="ajouter", tva_rate=45)])
async def test_meme_controle_sur_une_correction(client, op):
    piece = await brouillon()
    with pytest.raises(changements.Refus, match="TVA"):
        await preparer(quoi="devis", geste="modifier", cible=piece.invoice_number, **op)


async def test_les_centiemes_du_taux_restent_sur_le_papier(client, boite):  # noqa: F811
    piece = await brouillon(lignes=[dict(COUSSIN, tva_rate=taux, unit_price_ht=100) for taux in (1.05, 1.75)])
    texte = await pdf(piece.id)
    assert piece.total_ttc == 405.6
    assert "1,05%" in texte and "1,75%" in texte and "TVA à 1,05 %" in texte and "TVA à 1,75 %" in texte


async def test_une_remise_ne_reconduit_pas_un_ancien_taux_impossible(client):
    piece = await brouillon(lignes=[dict(COUSSIN, tva_rate=45)])
    with pytest.raises(changements.Refus, match="TVA"):
        await preparer(quoi="devis", geste="modifier", cible=piece.invoice_number, remise_pourcent=10)
    carte = await preparer(quoi="devis", geste="modifier", cible=piece.invoice_number, ligne=1, tva_rate=20)
    assert "108,00" in carte["apres"]


async def test_pas_de_solde_sur_un_devis_avec_un_taux_impossible(client, monkeypatch, boite):  # noqa: F811
    from tests.test_093_devis_converti_par_la_conversation import _demander
    from tests.test_094_pdf_au_mail import emettre
    from tests.test_094_solde_devis import creer

    devis = await brouillon(lignes=[COUSSIN, dict(COMMANDE[0], tva_rate=45)])
    await emettre(await creer(client, devis, [dict(COUSSIN, description="Acompte", quantity=1)]))
    appels, carte, _ = await _demander(client, monkeypatch, "Facture le solde", {
        "document_type": "facture", "solde_devis": devis.invoice_number})
    assert not carte and "TVA" in appels[-1]["messages"][-1]["content"]
