"""j-factures-023. Une pièce à vérifier ne fait pas perdre les autres ni leurs soldes."""

import json
from datetime import datetime

import pytest
from app.models.database import get_session_context
from app.models.entities import Invoice

from tests.test_094_paiements import boite, emettre, interroger, verser  # noqa: F401


async def retour_ancienne_version(client):
    piece = await emettre()
    partiel = await verser(client, piece, 120.35)
    assert partiel.json()["reste_du"] == 339.65
    async with get_session_context() as session:
        facture = await session.get(Invoice, piece.id)
        facture.status = "paid"
        facture.payment_date = datetime.now()
        await session.commit()
    return piece


async def test_retour_de_093_la_liste_et_le_detail_disent_le_desaccord(client):
    saine = await emettre()
    assert (await verser(client, saine, 130.01)).status_code == 200
    piece = await retour_ancienne_version(client)
    liste = await client.get("/api/invoices/")
    assert liste.status_code == 200, liste.text
    douteuse, autre = liste.json()
    assert autre["id"] == saine.id and autre["reste_du"] == 329.99 and autre["montant_regle"] == 130.01
    assert not autre.get("anomalie")
    assert douteuse["id"] == piece.id and douteuse["total_ttc"] == 460
    assert "payée" in douteuse["anomalie"] and "versements" in douteuse["anomalie"]
    assert douteuse["reste_du"] is None and douteuse["montant_regle"] is None
    assert not douteuse["versements"] and not douteuse["payment_date"]
    assert (await client.get(f"/api/invoices/{piece.id}")).json() == douteuse
    assert (await client.get("/api/invoices", params={"status": "paid"})).json() == [douteuse]
    assert (await client.get("/api/invoices", params={"skip": 1, "limit": 1})).json() == [autre]
    assert (await verser(client, piece, 339.65, reste=339.65)).status_code == 409
    async with get_session_context() as session:
        base = await session.get(Invoice, piece.id)
        assert base.status == "paid" and base.payment_date
        assert json.loads(base.versements)[0][1] == 12035


@pytest.mark.parametrize("statut,journal,lien", [
    ("partial", None, None), ("partial", "{illisible", None),
    ("partial", '[["2026-01-03", 47000]]', None), ("sent", '[["2026-01-03", 10000]]', None),
    ("sent", None, "sans devis"),
])
async def test_pas_de_solde_de_secours_ni_de_paiement_sur_une_facture_a_verifier(client, statut, journal, lien):
    piece = await emettre()
    async with get_session_context() as session:
        facture = await session.get(Invoice, piece.id)
        facture.status, facture.versements, facture.solde_devis = statut, journal, lien
        await session.commit()
    liste = await client.get("/api/invoices/")
    assert liste.status_code == 200
    seule, = liste.json()
    assert seule["anomalie"] and seule["id"] == piece.id
    assert seule["reste_du"] is None and seule["montant_regle"] is None
    assert (await verser(client, piece, 1)).status_code == 409
    assert (await client.patch(f"/api/invoices/{piece.id}/mark-paid", json={})).status_code == 409
    async with get_session_context() as session:
        base = await session.get(Invoice, piece.id)
        assert (base.status, base.versements, base.solde_devis) == (statut, journal, lien)


async def test_la_recherche_du_fil_liste_les_autres_sans_annonce_de_paiement_incertain(client):
    doute = await retour_ancienne_version(client)
    saine = await emettre()
    for champs in ({}, {"date_de": "paiement"}, {"query": doute.invoice_number}):
        texte = await interroger(**champs)
        assert doute.invoice_number in texte and "à vérifier" in texte.lower()
        assert "Encaissé net" not in texte and "120.35" not in texte and "339.65" not in texte
        if not champs:
            assert saine.invoice_number in texte
    detail = await interroger(query=saine.invoice_number)
    assert saine.invoice_number in detail and doute.invoice_number not in detail


async def test_pas_de_total_presente_comme_complet_si_un_reglement_est_incertain(client):
    doute = await retour_ancienne_version(client)
    await emettre()
    total = await interroger("invoice_totals")
    assert doute.invoice_number in total and "à vérifier" in total.lower()
    assert "encours_ttc" not in total


async def test_pas_de_facture_affichee_acquittee_ni_de_relance_sur_un_paiement_incertain(
    client, boite,  # noqa: F811
):
    from app.services import changements

    from tests.test_093_changer_depuis_la_conversation import preparer
    from tests.test_094_paiements import paiement

    doute = await retour_ancienne_version(client)
    chemin = f"/api/invoices/{doute.id}"
    assert (await client.get(chemin + "/pdf")).status_code == 409
    assert (await client.put(chemin, json={"status": "sent"})).status_code == 409
    with pytest.raises(changements.Refus, match="versements"):
        await preparer(**paiement(doute))
    boite.send_message.assert_not_called()

    from app.models.entities import Conversation
    from app.services import pdf_au_mail, relances_factures

    from tests.test_093_changer_depuis_la_conversation import ranger
    from tests.test_094_pdf_au_mail import CLIENT, MESSAGE, MOI

    fil, = await ranger(Conversation(title="Factures de Zoé"))
    autre = await emettre()
    async with get_session_context() as session:
        facture = await session.get(Invoice, autre.id)
        facture.contact_id = doute.contact_id
        await session.commit()

        relance = {"to": CLIENT, "subject": "Règlement", "body": "Il manque 460 €."}
        for piece in (doute, autre):
            numero = piece.invoice_number
            mail = dict(MESSAGE, piece_facturation=numero,
                        _confirmation_destination={"account_id": "atelier", "account": MOI})
            rappel = dict(relance, relance_facture=numero)
            demande = f"Envoie la facture {numero} à Zoé."
            if piece is doute:
                with pytest.raises(changements.Refus, match="versements"):
                    await pdf_au_mail.preparer(mail, session, fil, demande)
                with pytest.raises(changements.Refus, match="versements"):
                    await relances_factures.preparer(rappel, session, fil, "Écris à Zoé.")
            else:
                await pdf_au_mail.preparer(mail, session, fil, demande)
                assert mail[pdf_au_mail.PRIVE].nom.startswith(numero)
                await relances_factures.preparer(rappel, session, fil, "Écris à Zoé.")
                assert rappel[relances_factures.GARDE].facture == autre.id
    boite.send_message.assert_not_called()


async def test_une_facture_a_verifier_ne_masque_pas_les_autres_echeances(client):
    from datetime import timedelta

    proche, autre = await emettre(), await emettre()
    doute, echue = await emettre(echue=True), await emettre(echue=True)
    async with get_session_context() as session:
        for piece in (proche, autre, doute, echue):
            facture = await session.get(Invoice, piece.id)
            if piece in (proche, autre):
                facture.due_date = datetime.now() + timedelta(days=2)
            if piece in (proche, doute):
                facture.status = "partial"
                facture.versements = None
        await session.commit()

    semaine = (await client.get("/api/dashboard/semaine")).json()
    assert "semaine" not in semaine["indisponibles"]
    assert "encaisse" in semaine["indisponibles"] and not semaine["encaisse_du_mois"]
    titres = {p["id"]: p["titre"] for p in semaine["a_venir"]}
    assert "vérifier" in titres[proche.id] and "460" not in titres[proche.id]
    assert "460,00" in titres[autre.id]
    jour = (await client.get("/api/dashboard/today")).json()
    assert [p["id"] for p in jour["overdue_invoices"]] == [echue.id]
    assert "factures" in jour["indisponibles"]


@pytest.mark.parametrize("demande", [
    "Montre-moi toute la liste de mes factures.",
    "Mes factures, je voudrais les revoir toutes.",
    "J’ai rouvert mon dossier. J’en suis où des factures ?",
    "Tu me ressors les factures de Zoé ?",
])
async def test_le_fil_recoit_la_liste_et_le_doute_ensemble(client, monkeypatch, demande):
    from tests.test_092_relance_annoncee_sans_outil import _jouer, _noms_offerts, flux_texte
    from tests.test_093_changer_depuis_la_conversation import outils

    piece = await retour_ancienne_version(client)
    saine = await emettre()
    appels, cartes, _ = await _jouer(client, monkeypatch, demande, [
        outils(("search_invoices", {})), flux_texte("Voici les deux pièces.")])
    assert "search_invoices" in _noms_offerts(appels[0])
    assert not cartes
    ligne = next(m["content"] for m in appels[1]["messages"] if m["role"] == "tool")
    assert piece.invoice_number in ligne and saine.invoice_number in ligne
    assert "à vérifier" in ligne and "Encaissement" not in ligne
