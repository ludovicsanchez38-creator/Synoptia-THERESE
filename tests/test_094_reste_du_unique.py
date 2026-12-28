"""Relecture du 28/12/2026, A1. Un avoir émis diminue ce que le client doit, et tout le monde dit le même reste :
la fiche, la liste, l'accueil, la semaine, les notifications, le papier, les relances et la conversation."""
import json

import pytest
from app.models.entities import Invoice, Notification
from app.services import notification_service, reglements, relances_factures
from sqlmodel import select

from tests.argent_094 import horloge
from tests.argent_094.gestes import (
    R,
    carte,
    changements,
    client_fictif,
    creer,
    emettre,
    get_session_context,
    ligne,
    lire,
    oui,
    outil,
    payer,
    pdf,
    poste,
)


@pytest.fixture
def atelier(client, monkeypatch, tmp_path):
    poste(monkeypatch, tmp_path)
    return client


async def facture_et_avoir(client, ht_de_l_avoir, *, verse=None):
    fiche = await client_fictif()
    facture = await emettre(client, await creer(client, fiche, lignes=[ligne("Chauffe-eau posé")]))
    if verse:
        assert (await payer(client, facture, verse)).status_code == 200
    avoir = await emettre(client, await creer(client, fiche, "avoir", [ligne("Geste commercial", prix=ht_de_l_avoir)], converted_from_id=facture["id"]))
    return facture, avoir


async def encours():
    return json.loads(await outil("invoice_totals"))


async def en_retard_a_l_accueil(client):
    return [(p["invoice_number"], p["total_ttc"]) for p in (await client.get("/api/dashboard/today")).json()["overdue_invoices"]]


async def test_le_meme_reste_partout(atelier):
    facture, avoir = await facture_et_avoir(atelier, 200.0)
    vue = await lire(atelier, facture)
    assert (vue["status"], vue["reste_du"], vue["avoirs_deduits"], vue["montant_regle"]) == ("sent", 960, 240, 0)
    papier = await pdf(atelier, facture)
    assert "Avoir déduit -240,00 €" in papier and "Reste dû 960,00 €" in papier and "Total TTC 1 200,00 €" in papier
    totaux = await encours()
    assert totaux["encours_ttc"] == 960 and totaux["nombre_avoirs"] == 0
    assert (await lire(atelier, avoir))["a_rembourser"] == 0
    assert totaux["documents"][0]["avoirs_deduits"] == 240 and totaux["par_client"][0]["reste_du_ttc"] == 960
    texte = await outil("search_invoices", query=facture["invoice_number"])
    assert "avoirs déduits : 240.00 EUR, reste dû : 960.00 EUR" in texte
    horloge.regler(2027, 1, 22)
    semaine = (await atelier.get("/api/dashboard/semaine")).json()["a_venir"]
    assert [e["titre"] for e in semaine if e["kind"] == "facture"] == [f"À encaisser : {facture['invoice_number']}, Zoé Vidal (960,00 €)"]
    horloge.regler(2027, 2, 10)
    assert await en_retard_a_l_accueil(atelier) == [(facture["invoice_number"], 960)]
    totaux = await encours()
    assert totaux["retard_par_devise"] == {"EUR": 960} and totaux["retard_ttc"] == totaux["encours_ttc"]
    assert "reste dû 960.00 EUR" in await outil("search_invoices", document_type="facture", statut="en_retard")


async def test_la_cliente_paie_le_net_et_plus_rien_n_est_reclame(atelier):
    facture, avoir = await facture_et_avoir(atelier, 200.0)
    paiement = await carte(quoi="paiement", geste="modifier", cible=facture["invoice_number"], montant=960)
    assert "Avoir déduit" in paiement["avant"] and "Payée" in paiement["apres"]
    assert (await oui(paiement))["success"]
    horloge.regler(2027, 2, 10)
    vue = await lire(atelier, facture)
    assert (vue["status"], vue["reste_du"], vue["montant_regle"], vue["payment_date"][:10]) == ("paid", 0, 960, "2026-12-28")
    assert await en_retard_a_l_accueil(atelier) == [] and (await encours())["encours_ttc"] == 0
    with pytest.raises(changements.Refus, match="déjà payée"):
        await carte(quoi="paiement", geste="modifier", cible=facture["invoice_number"], montant=240)
    # Marquer l'avoir « Remboursé » ne fait ni remonter l'encours, ni sortir de l'argent qui n'est pas sorti.
    assert (await atelier.patch(f"{R}/{avoir['id']}/mark-paid", json={"payment_date": "2027-02-10"})).status_code == 200
    assert (await encours())["encours_ttc"] == 0
    assert "Encaissé net : 960.00 EUR" in await outil("search_invoices", document_type="facture", date_de="paiement", du="2026-12-01", au="2027-03-31")


async def test_payee_en_un_clic_apres_un_avoir_n_encaisse_que_le_reste(atelier):
    facture, _ = await facture_et_avoir(atelier, 200.0)
    rep = await atelier.patch(f"{R}/{facture['id']}/mark-paid", json={"payment_date": "2026-12-28"})
    assert rep.status_code == 200 and rep.json()["montant_regle"] == 960 and rep.json()["status"] == "paid"
    assert (await atelier.get("/api/dashboard/semaine")).json()["encaisse_du_mois"] == {"EUR": 960}


@pytest.mark.parametrize("verse,statut", [(None, "cancelled"), (1000.0, "paid")])
async def test_soldee_par_l_avoir_elle_sort_des_impayes(atelier, verse, statut):
    """« Pour l'annuler, émets un avoir », dit l'application. La personne le fait."""
    facture, _ = await facture_et_avoir(atelier, 1000.0 if verse is None else 500 / 3, verse=verse)
    horloge.regler(2027, 3, 15)
    vue = await lire(atelier, facture)
    assert (vue["status"], vue["reste_du"], vue["en_retard"]) == (statut, 0, False)
    assert await en_retard_a_l_accueil(atelier) == [] and (await encours())["encours_ttc"] == 0
    async with get_session_context() as session:
        assert await notification_service._check_overdue_invoices(session) == 0
        assert not (await session.execute(select(Notification))).scalars().all()
    for filtre in ("sent", "overdue", "partial", "paid", "cancelled"):
        trouvees = [p["id"] for p in (await atelier.get(R, params={"status": filtre, "document_type": "facture"})).json()]
        assert (facture["id"] in trouvees) == (filtre == statut), filtre
    for demande, attendue in (("en_attente", False), ("en_retard", False), ("envoye", False), ("paye", statut == "paid"), ("annule", statut == "cancelled")):
        assert (facture["invoice_number"] in await outil("search_invoices", document_type="facture", statut=demande)) == attendue, demande
    if statut == "cancelled":
        assert "annulée par avoir" in await outil("search_invoices", query=facture["invoice_number"])
        assert "Annulée" in await pdf(atelier, facture)
    with pytest.raises(changements.Refus):
        await carte(quoi="paiement", geste="modifier", cible=facture["invoice_number"])


async def test_avoir_apres_le_paiement_l_argent_revient_au_client(atelier):
    facture, avoir = await facture_et_avoir(atelier, 200.0, verse=1200.0)
    totaux = await encours()
    assert totaux["du_au_client_par_devise"] == {"EUR": 240} and totaux["encours_ttc"] is None
    assert {p["id"]: p["a_rembourser"] for p in (await atelier.get(R)).json()} == {facture["id"]: None, avoir["id"]: 240}
    vue = await lire(atelier, facture)
    assert (vue["status"], vue["montant_regle"], vue["avoirs_deduits"], vue["reste_du"]) == ("paid", 1200, 240, 0)
    papier = await pdf(atelier, facture)
    assert "Avoir déduit -240,00 €" in papier and "Déjà réglé 1 200,00 €" in papier and "Trop réglé 240,00 €" in papier
    assert (await atelier.patch(f"{R}/{avoir['id']}/mark-paid", json={"payment_date": "2026-12-28"})).status_code == 200
    assert (await encours())["encours_ttc"] == 0
    assert "960.00 EUR TTC (800.00 HT, TVA 160.00)" in await outil(
        "search_invoices", document_type="facture", date_de="paiement", du="2026-12-01", au="2026-12-31")


async def test_la_tva_encaissee_reste_dite_quand_l_avoir_a_ete_rembourse(atelier):
    """Payée en une fois, puis remboursée en partie : les totaux par pièce sont justes et portent la TVA par taux."""
    facture, avoir = await facture_et_avoir(atelier, 200.0)
    async with get_session_context() as session:
        piece = await session.get(Invoice, facture["id"])
        piece.status, piece.payment_date = "paid", horloge.VRAI_DT(2026, 12, 20)
        await session.commit()
    assert (await atelier.patch(f"{R}/{avoir['id']}/mark-paid", json={"payment_date": "2026-12-28"})).status_code == 200
    texte = await outil("search_invoices", document_type="facture", date_de="paiement", du="2026-12-01", au="2026-12-31")
    assert "960.00 EUR TTC (800.00 HT, TVA 160.00)" in texte and "20 % : 160.00 sur 800.00 HT" in texte


async def test_un_avoir_emis_entre_la_carte_et_le_clic_refait_la_carte(atelier):
    fiche = await client_fictif()
    facture = await emettre(atelier, await creer(atelier, fiche))
    paiement = await carte(quoi="paiement", geste="modifier", cible=facture["invoice_number"])
    await emettre(atelier, await creer(atelier, fiche, "avoir", [ligne("Geste", prix=200.0)], converted_from_id=facture["id"]))
    recu = await oui(paiement)
    assert not recu["success"] and (await lire(atelier, facture))["montant_regle"] == 0
    assert "960,00" in (await carte(quoi="paiement", geste="modifier", cible=facture["invoice_number"]))["apres"]


async def test_la_relance_reclame_le_reste_apres_avoir(atelier, monkeypatch):
    from app.models.entities import Conversation

    from tests.test_093_changer_depuis_la_conversation import ranger

    facture, _ = await facture_et_avoir(atelier, 200.0)
    (fil,) = await ranger(Conversation(title="Relance"))
    for somme, accepte in ((1200, False), (960, True)):
        mail = {"to": "zoe@exemple.test", "subject": f"Rappel {facture['invoice_number']}", "body": f"Bonjour, il reste {somme} € à régler."}
        async with get_session_context() as session:
            if accepte:
                await relances_factures.preparer(mail, session, fil, "Relance Zoé")
                assert mail[relances_factures.GARDE].reste == 96000
                await relances_factures.verifier(session, mail[relances_factures.GARDE])
            else:
                with pytest.raises(changements.Refus, match="reste dû"):
                    await relances_factures.preparer(mail, session, fil, "Relance Zoé")


async def test_les_pieces_de_la_093_gardent_leur_sens(atelier):
    """En 0.93 : une facture payée d'un clic a encaissé son TTC, une facture envoyée puis annulée par avoir est restée « envoyée »."""
    payee, _ = await facture_et_avoir(atelier, 200.0)
    annulee, _ = await facture_et_avoir(atelier, 1000.0)
    async with get_session_context() as session:
        piece = await session.get(Invoice, payee["id"])
        piece.status, piece.payment_date, piece.versements = "paid", horloge.VRAI_DT(2026, 12, 20), None
        await session.commit()
    vue = await lire(atelier, payee)
    assert (vue["status"], vue["montant_regle"], vue["reste_du"], vue["payment_date"][:10], vue["anomalie"]) == ("paid", 1200, 0, "2026-12-20", None)
    assert (await lire(atelier, annulee))["status"] == "cancelled"
    async with get_session_context() as session:
        assert (await session.get(Invoice, annulee["id"])).status == "sent", "rien n'est réécrit en base"
        assert set(await reglements.soldees_par_avoir(session)) == {annulee["id"]}
