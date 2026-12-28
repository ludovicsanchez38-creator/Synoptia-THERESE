"""j-factures-003. Un versement solde tout ou partie d'une seule facture émise."""

import json
from datetime import date, datetime, timedelta
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace

import pytest
from app.models.database import get_session_context
from app.models.entities import Contact, Conversation, Invoice, Project
from app.models.schemas import UpdateInvoiceRequest
from app.routers import invoices
from app.services import changements
from app.services.tool_capabilities import capacites_outils
from app.services.tool_selection import domaines_demandes
from app.services.workspace_tools import execute_workspace_tool
from pypdf import PdfReader

from tests.test_092_relance_annoncee_sans_outil import _jouer, flux_texte
from tests.test_093_changer_depuis_la_conversation import OUTIL, confirmer, outils, preparer, ranger
from tests.test_094_pdf_au_mail import accord, boite, creer, lire, proposer, url  # noqa: F401

AUJOURDHUI = date.today()
MOIS_DERNIER = AUJOURDHUI.replace(day=1) - timedelta(days=1)


async def emettre(devise="EUR", echue=False):
    piece = await creer()
    async with get_session_context() as session:
        facture = await invoices.update_invoice(piece.id, UpdateInvoiceRequest(status="sent", currency=devise), session)
        if echue:
            ancienne = await session.get(Invoice, piece.id)
            ancienne.issue_date = datetime.now() - timedelta(days=100)
            ancienne.sent_at = ancienne.issue_date
            ancienne.due_date = datetime.now() - timedelta(days=60)
            await session.commit()
        return facture


def paiement(piece, **options):
    return {"geste": "modifier", "quoi": "paiement", "cible": piece.invoice_number, **options}


async def interroger(outil="search_invoices", **options):
    async with get_session_context() as session:
        return await execute_workspace_tool(outil, options, session)


async def verser(client, piece, montant, reste=460, jour=AUJOURDHUI):
    return await client.patch(f"/api/invoices/{piece.id}/mark-paid", json={
        "montant": montant, "reste_attendu": reste, "payment_date": jour.isoformat()})


def test_une_phrase_sans_le_mot_facture_suffit():
    for phrase in ("Elle m'a payé", "Il m’a réglé 500 €", "Reçu son virement de 50 €"):
        assert {"factures", "changement"} <= domaines_demandes([SimpleNamespace(role="user", content=phrase)])
    texte = capacites_outils(["search_invoices", OUTIL])
    assert "quoi=paiement" in texte and "montant" in texte and "ne s'enregistre pas" not in texte
    assert "quoi=paiement" not in capacites_outils(["search_invoices"])


async def test_de_la_phrase_a_la_carte_puis_au_solde(client, monkeypatch):
    facture = await emettre()
    demande = f"Elle m’a réglé 120,35 € le {MOIS_DERNIER:%d/%m/%Y}."
    appels, cartes, _ = await _jouer(client, monkeypatch, demande, [
        outils((OUTIL, paiement(facture, montant=120.35, date=MOIS_DERNIER.isoformat()))), flux_texte("Vérifie le paiement.")])
    assert set(cartes) == {OUTIL}
    outil = next(o["function"] for o in appels[0]["tools"] if o["function"]["name"] == OUTIL)
    proprietes = outil["parameters"]["properties"]
    assert "paiement" in proprietes["quoi"]["enum"] and "montant" in proprietes
    fil, carte = cartes[OUTIL]["conversation_id"], cartes[OUTIL]["confirmation"]
    affichage = carte["arguments"]
    assert "Vidal" in affichage["element"] and facture.invoice_number in affichage["element"]
    assert "460,00" in affichage["avant"]
    assert all(texte in affichage["apres"] for texte in ("120,35", "339,65", f"{MOIS_DERNIER:%d/%m/%Y}"))
    assert not any(cle.startswith("_") for cle in affichage)
    assert (await lire(facture.id)).status == "sent"
    recu = await accord(client, fil, carte)
    assert "339,65" in recu.json()["result"]
    await accord(client, fil, carte)
    apres = await lire(facture.id)
    assert (apres.status, apres.reste_du, apres.montant_regle, apres.payment_date) == ("partial", 339.65, 120.35, None)
    assert (apres.total_ttc, apres.total_tax, apres.lines, apres.invoice_number) == (460, 60, facture.lines, facture.invoice_number)
    suite = await preparer(**paiement(facture, cible="Mme Vidal"))
    assert "339,65" in suite["apres"] and "0,00" in suite["apres"] and f"{AUJOURDHUI:%d/%m/%Y}" in suite["apres"]
    assert (await confirmer(suite))["success"]
    soldee = await lire(facture.id)
    assert (soldee.status, soldee.reste_du, soldee.montant_regle) == ("paid", 0, 460)
    assert soldee.payment_date.startswith(AUJOURDHUI.isoformat())
    assert json.loads(await interroger("invoice_totals"))["encours_ttc"] == 0
    with pytest.raises(changements.Refus, match="déjà"):
        await preparer(**paiement(facture))


async def test_elle_m_a_paye_sans_montant_carte_refusee(client, monkeypatch):
    piece = await emettre()
    _, cartes, _ = await _jouer(client, monkeypatch, "Elle m'a payé", [
        outils((OUTIL, paiement(piece))), flux_texte("À confirmer.")])
    proposition = cartes[OUTIL]
    assert "460,00" in proposition["confirmation"]["arguments"]["apres"]
    await accord(client, proposition["conversation_id"], proposition["confirmation"], False)
    assert (await lire(piece.id)).status == "sent"


@pytest.mark.parametrize("arguments", [{}, {"montant": 150}, {"montant": 50, "date": "2025-01-03"}])
async def test_pas_de_solde_ni_de_montant_ou_date_inventes(client, monkeypatch, arguments):
    piece = await emettre()
    _, cartes, _ = await _jouer(client, monkeypatch, "Elle m’a réglé 50 € aujourd’hui", [
        outils((OUTIL, paiement(piece, **arguments))), flux_texte("Vérifie le montant.")])
    assert not cartes
    assert (await lire(piece.id)).status == "sent"


async def test_deux_cartes_une_seule_ecriture_et_aucun_ecrasement(client):
    piece = await emettre()
    un = await preparer(**paiement(piece, montant=10.01))
    deux = await preparer(**paiement(piece, montant=10.01))
    assert (await confirmer(un))["success"]
    assert not (await confirmer(deux))["success"]
    assert (await verser(client, piece, 10.01)).status_code == 409
    for etat in ("sent", "draft", "overdue", "paid", "cancelled"):
        assert (await client.put(f"/api/invoices/{piece.id}", json={"status": etat})).status_code == 409
    assert (await lire(piece.id)).reste_du == 449.99
    assert (await client.delete(f"/api/invoices/{piece.id}")).status_code == 409


async def test_piece_ambigue_ou_d_un_autre_dossier(client):
    piece, autre = await emettre(), await emettre()
    with pytest.raises(changements.Refus, match="Plusieurs"):
        await preparer(**paiement(piece, cible="Vidal"))
    projet, = await ranger(Project(name="Cuisine", contact_id=piece.contact_id))
    fil, = await ranger(Conversation(title="Cuisine", project_id=projet))
    async with get_session_context() as session:
        with pytest.raises(changements.Refus):
            await changements.preparer(paiement(autre), session, fil, "project", projet)
        carte = await changements.preparer(paiement(piece), session, fil, "project", projet)
        (await session.get(Project, projet)).contact_id = autre.contact_id
        await session.commit()
    assert not (await confirmer(carte))["success"]
    assert (await lire(piece.id)).status == "sent"


@pytest.mark.parametrize("genre", ["facture", "devis", "avoir"])
async def test_pas_d_emission_par_un_versement(client, genre):
    piece = await creer(genre)
    with pytest.raises(changements.Refus):
        await preparer(**paiement(piece, montant=35))
    assert (await verser(client, piece, 35)).status_code in (400, 409, 422)
    apres = await lire(piece.id)
    assert (apres.status, apres.invoice_number) == ("draft", piece.invoice_number)


@pytest.mark.parametrize("montant", [True, 0, -0.01, 0.001, 460.01, "NaN", "1e2", None, ""])
async def test_montant_invalide_ou_superieur_au_reste(client, montant):
    piece = await emettre()
    assert (await verser(client, piece, montant)).status_code in (400, 409, 422)
    with pytest.raises(changements.Refus):
        await preparer(**paiement(piece, montant=montant))
    assert (await lire(piece.id)).status == "sent"


async def test_date_invalide_ou_future(client):
    piece = await emettre()
    for jour in ("2026-02-31", (AUJOURDHUI + timedelta(days=1)).isoformat()):
        with pytest.raises(changements.Refus):
            await preparer(**paiement(piece, date=jour))
        assert (await client.patch(f"/api/invoices/{piece.id}/mark-paid", json={
            "payment_date": jour, "montant": 10, "reste_attendu": 460})).status_code in (400, 422)
    assert (await lire(piece.id)).status == "sent"


async def test_encours_recherche_relance_et_accueil_ne_reclament_que_le_reste(client):
    piece = await emettre(echue=True)
    retour = await verser(client, piece, 100.01, jour=MOIS_DERNIER)
    assert retour.status_code == 200 and retour.json()["status"] == "partial"
    suivant = await verser(client, piece, 59.99, reste=359.99)
    assert suivant.json()["reste_du"] == 300 and suivant.json()["en_retard"]
    assert (await verser(client, piece, 300.01, reste=300)).status_code in (400, 409, 422)
    for statut in ("partial", "overdue"):
        liste = await client.get("/api/invoices/", params={"status": statut})
        assert [f["id"] for f in liste.json()] == [piece.id]
    for statut in ("en_retard", "envoye", "partiel"):
        detail = await interroger(statut=statut)
        assert "partiellement payée" in detail and "reste dû" in detail and "300.00 EUR" in detail
        assert piece.invoice_number in detail and "460.00 EUR TTC" in detail
        ligne = next(texte for texte in detail.splitlines() if "à relancer" in texte)
        assert "300.00 EUR" in ligne and "460.00" not in ligne
    encours = json.loads(await interroger("invoice_totals"))
    assert encours["retard_ttc"] == encours["encours_ttc"] == encours["documents"][0]["montant_ttc"] == 300
    assert encours["par_client"][0]["reste_du_ttc"] == 300
    assert (await client.get("/api/dashboard/today")).json()["overdue_invoices"][0]["total_ttc"] == 300
    assert (await client.get("/api/dashboard/semaine")).json()["encaisse_du_mois"] == {"EUR": 59.99}
    assert (await verser(client, piece, 300, reste=300)).json()["status"] == "paid"
    assert (await client.get("/api/dashboard/today")).json()["overdue_invoices"] == []
    assert (await client.get("/api/dashboard/semaine")).json()["encaisse_du_mois"] == {"EUR": 359.99}
    for jour, montant in ((MOIS_DERNIER, "100.01"), (AUJOURDHUI, "359.99")):
        texte = await interroger(date_de="paiement", du=jour.isoformat(), au=jour.isoformat())
        assert f"Encaissé net : {montant} EUR" in texte
    assert "460.00 EUR TTC" in await interroger(document_type="facture")


async def test_devises_et_avoir_non_rembourse_deduit_une_seule_fois(client):
    eur, usd = await emettre(), await emettre("USD")
    assert (await verser(client, eur, 100)).status_code == 200
    assert (await verser(client, usd, 20)).status_code == 200
    async with get_session_context() as session:
        session.add(Invoice(contact_id=eur.contact_id, converted_from_id=eur.id, invoice_number="FACT-AVOIR", status="sent",
                            document_type="avoir", total_ttc=30, due_date=datetime.now()))
        await session.commit()
    encours = json.loads(await interroger("invoice_totals"))
    assert encours["encours_ttc"] is None and encours["encours_par_devise"] == {"EUR": 330, "USD": 440}
    # L'avoir émis est déjà déduit du reste : le paiement se prépare pour ce qui reste vraiment dû.
    carte = await preparer(**paiement(eur))
    assert "330,00" in carte["apres"] and "Avoir déduit" in carte["avant"]
    assert "USD" in (await preparer(**paiement(usd)))["apres"]


async def test_deux_versements_deux_editions_pdf_et_une_archive_intacte(client, boite, monkeypatch):  # noqa: F811
    piece = await emettre()
    async with get_session_context() as session:
        original = Path((await invoices.generate_invoice_pdf(piece.id, session))["pdf_path"])
    contenu = original.read_bytes()
    for donne, avant, reste in ((100, 460, "360,00"), (60, 360, "300,00")):
        assert (await verser(client, piece, donne, avant)).status_code == 200
        async with get_session_context() as session:
            edition = Path((await invoices.generate_invoice_pdf(piece.id, session))["pdf_path"])
        texte = " ".join(PdfReader(edition).pages[0].extract_text().split())
        assert "Partiellement payée" in texte and f"Reste dû {reste}" in texte and "460,00" in texte
        fil, carte = await proposer(client, monkeypatch, piece)
        joint = (await client.get(url(fil, carte))).content
        assert joint == edition.read_bytes()
        assert reste in PdfReader(BytesIO(joint)).pages[0].extract_text()
        assert original.read_bytes() == contenu
        await accord(client, fil, carte, False)
    assert (await verser(client, piece, 300, 300)).status_code == 200
    async with get_session_context() as session:
        payee = Path((await invoices.generate_invoice_pdf(piece.id, session))["pdf_path"])
    texte = PdfReader(payee).pages[0].extract_text()
    assert "Payée" in texte and "Partiellement" not in texte and "Reste dû" not in texte
    assert original.read_bytes() == contenu
    boite.send_message.assert_not_called()


def test_migration_repetee_ne_cree_pas_de_faux_versement(tmp_path):
    import importlib.util
    import sqlite3
    from contextlib import closing

    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from app.models.database import completer_le_schema_094
    from sqlalchemy import create_engine

    fichier = Path(__file__).parents[1] / "src/backend/alembic/versions/c094reglements.py"
    spec = importlib.util.spec_from_file_location("c094reglements", fichier)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    base = tmp_path / "ancienne.db"
    moteur = create_engine(f"sqlite:///{base}")
    try:
        with moteur.begin() as conn, Operations.context(MigrationContext.configure(conn)):
            conn.exec_driver_sql("CREATE TABLE invoices (id TEXT PRIMARY KEY, status TEXT, payment_date TIMESTAMP)")
            conn.exec_driver_sql("INSERT INTO invoices VALUES ('ancienne', 'paid', '2026-03-21')")
            migration.upgrade()
            migration.upgrade()
            assert conn.exec_driver_sql("SELECT status, payment_date, versements FROM invoices").all() == [("paid", "2026-03-21", None)]
            migration.downgrade()
            assert conn.exec_driver_sql("SELECT * FROM invoices").all() == [("ancienne", "paid", "2026-03-21")]
        with closing(sqlite3.connect(base)) as ancien:
            completer_le_schema_094(ancien)
            completer_le_schema_094(ancien)
            assert ancien.execute("SELECT status, payment_date, versements FROM invoices").fetchall() == [("paid", "2026-03-21", None)]
    finally:
        moteur.dispose()


async def carte_relance(client, monkeypatch, piece, montant, *, reference=True, joindre=False):
    sujet = "Rappel de paiement" + (f" {piece.invoice_number}" if reference else "")
    mail = {"to": "zoe@exemple.test", "subject": sujet, "body": f"Bonjour, il reste {montant} € TTC à régler."}
    if joindre:
        mail["piece_facturation"] = piece.invoice_number
    _, cartes, _ = await _jouer(client, monkeypatch, "Relance Zoé pour sa facture.", [
        outils(("send_email", mail)), flux_texte("Vérifie le rappel.")])
    return cartes.get("send_email")


@pytest.mark.parametrize("reference", [True, False])
async def test_ne_jamais_relancer_du_total_ou_apres_reglement(client, boite, monkeypatch, reference):  # noqa: F811
    piece = await emettre(echue=True)
    assert (await verser(client, piece, 120.35)).status_code == 200
    assert not await carte_relance(client, monkeypatch, piece, "460,00", reference=reference)
    carte = await carte_relance(client, monkeypatch, piece, "339,65", reference=reference)
    assert carte
    assert (await verser(client, piece, 339.65, 339.65)).status_code == 200
    retour = await accord(client, carte["conversation_id"], carte["confirmation"])
    assert "Aucun mail envoyé" in retour.json()["result"]
    boite.send_message.assert_not_called()


async def test_la_relance_avec_la_piece_reclame_le_reste_pas_le_ttc_initial(client, boite, monkeypatch):  # noqa: F811
    piece = await emettre(echue=True)
    assert (await verser(client, piece, 120.35)).status_code == 200
    carte = await carte_relance(client, monkeypatch, piece, "339,65", joindre=True)
    assert carte
    await accord(client, carte["conversation_id"], carte["confirmation"])
    boite.send_message.assert_awaited_once()
    envoi = boite.send_message.await_args.args[0]
    assert "339,65" in envoi.body
    texte = PdfReader(BytesIO(envoi.attachments[0][1])).pages[0].extract_text()
    assert "339,65" in texte and "460,00" in texte


@pytest.mark.parametrize("demande,arguments", [
    ("Elle m'a réglé 120 euros", {"montant": 220}),
    ("Elle m'a réglé 120 $", {"montant": 120}),
    ("Elle m’a réglé un acompte de 120", {}),
    ("Elle m'a versé cinq cents euros", {}),
    ("Elle m’a payé 10 %", {"montant": 10}),
    ("Elle m'a payé 90 € et 10 €", {"montant": 90}),
    ("Elle m’a réglé 10 €", {"montant": 10, "date": "2021-11-05"}),
    ("Elle m’a payé la FACT-2019-001", {}),
    ("Elle m’a réglé le 02/02/2025", {"date": "2025-02-01"}),
    ("Elle m’a payé le 2025-02-02", {}),
    ("Elle m’a réglé 80 €", {"amount": 80}),
    ("Elle ne m’a pas payé", {}),
])
async def test_la_demande_et_la_carte_ne_peuvent_pas_se_contredire(client, monkeypatch, demande, arguments):
    piece = await emettre()
    _, cartes, _ = await _jouer(client, monkeypatch, demande, [
        outils((OUTIL, paiement(piece, **arguments))), flux_texte("Vérifie la demande.")])
    assert not cartes
    assert (await lire(piece.id)).status == "sent"


async def test_trois_centimes_le_meme_jour_puis_un_solde_anterieur(client):
    piece = await emettre(echue=True)
    for reste in (460, 459.99, 459.98):
        assert (await verser(client, piece, 0.01, reste)).status_code == 200
    assert (await verser(client, piece, 459.97, 459.97, MOIS_DERNIER)).status_code == 200
    apres = await lire(piece.id)
    assert apres.payment_date.startswith(AUJOURDHUI.isoformat())
    assert [v.montant for v in apres.versements] == [0.01, 0.01, 0.01, 459.97]
    assert (await client.get("/api/dashboard/semaine")).json()["encaisse_du_mois"] == {"EUR": 0.03}


async def test_le_premier_pdf_est_deja_partiel(client, boite):  # noqa: F811
    piece = await emettre()
    assert (await verser(client, piece, 120.35)).status_code == 200
    async with get_session_context() as session:
        initial = Path((await invoices.generate_invoice_pdf(piece.id, session))["pdf_path"])
    contenu = initial.read_bytes()
    assert "339,65" in PdfReader(initial).pages[0].extract_text()
    assert (await verser(client, piece, 8.67, 339.65)).status_code == 200
    async with get_session_context() as session:
        suivant = Path((await invoices.generate_invoice_pdf(piece.id, session))["pdf_path"])
    assert "330,98" in PdfReader(suivant).pages[0].extract_text()
    assert initial.read_bytes() == contenu


@pytest.mark.parametrize("changement", [
    {"to": "autre@exemple.test"},
    {"to": ["zoe@exemple.test"], "body": "Il vous reste 460 € à payer."},
    {"body": "Il vous reste <b>460</b>&nbsp;€ à payer.", "is_html": True},
    {"subject": "Votre facture", "body": "Merci de régler 460 euros."},
    {"subject": "Relance facture FACT-2001-9988", "body": "Merci de régler 460 euros."},
    {"body": "Il vous reste 339,65 USD à payer."},
])
async def test_verifier_la_facture_et_son_destinataire_avant_la_relance(client, boite, monkeypatch, changement):  # noqa: F811
    piece = await emettre(echue=True)
    assert (await verser(client, piece, 120.35)).status_code == 200
    mail = {"to": "zoe@exemple.test", "subject": f"Rappel de paiement {piece.invoice_number}",
            "body": "Bonjour, il reste 339,65 € TTC à régler.", **changement}
    _, cartes, _ = await _jouer(client, monkeypatch, "Écris à Zoé.", [
        outils(("send_email", mail)), flux_texte("Vérifie le rappel.")])
    assert not cartes
    boite.send_message.assert_not_called()


async def test_deux_factures_ouvertes_ne_pas_deviner_laquelle_relancer(client, boite, monkeypatch):  # noqa: F811
    piece = await emettre(echue=True)
    await emettre(echue=True)
    assert (await verser(client, piece, 120.35)).status_code == 200
    assert not await carte_relance(client, monkeypatch, piece, "339,65", reference=False)
    carte = await carte_relance(client, monkeypatch, piece, "339,65")
    assert carte and "_solde_relance" not in str(carte)
    await accord(client, carte["conversation_id"], carte["confirmation"])
    boite.send_message.assert_awaited_once()


@pytest.mark.parametrize("demande,arguments", [
    ("Elle m'a payé", {"montant": 15}),
    ("Elle m'a payé 15", {"montant": 25}),
    ("Elle m'a payé le 2 décembre 2025", {"date": "2025-12-03"}),
    ("Elle m'a payé le 2 décembre 2025", {}),
    ("Elle m'a réglé hier 120", {}),
    ("Elle ne m’a rien versé", {}),
    ("Elle m’a payé 1 200,50 €", {"montant": 200.50}),
])
async def test_ambiguite_sur_le_jour_ou_la_somme(client, monkeypatch, demande, arguments):
    piece = await emettre()
    _, cartes, _ = await _jouer(client, monkeypatch, demande, [
        outils((OUTIL, paiement(piece, **arguments))), flux_texte("Vérifie le paiement.")])
    assert not cartes


async def test_montant_sans_devise_et_date_en_francais(client, monkeypatch):
    piece = await emettre()
    _, cartes, _ = await _jouer(client, monkeypatch, "Elle m'a payé 200,50 le 2 décembre 2025.", [
        outils((OUTIL, paiement(piece, montant=200.50, date="2025-12-02"))), flux_texte("Vérifie le paiement.")])
    suite = cartes[OUTIL]["confirmation"]["arguments"]["apres"]
    assert "200,50" in suite and "259,50" in suite and "02/12/2025" in suite


async def test_une_adresse_modifiee_arrete_la_relance(client, boite, monkeypatch):  # noqa: F811
    piece = await emettre(echue=True)
    carte = await carte_relance(client, monkeypatch, piece, "460")
    async with get_session_context() as session:
        fiche = await session.get(Contact, piece.contact_id)
        fiche.email = "ailleurs@exemple.test"
        await session.commit()
    retour = await accord(client, carte["conversation_id"], carte["confirmation"])
    assert "Aucun mail envoyé" in retour.json()["result"]
    boite.send_message.assert_not_called()


async def test_un_pdf_solde_ne_peut_pas_relancer_l_autre_facture(client, boite, monkeypatch):  # noqa: F811
    piece = await emettre(echue=True)
    assert (await verser(client, piece, 460)).status_code == 200
    await emettre(echue=True)
    assert not await carte_relance(client, monkeypatch, piece, "460", reference=False, joindre=True)
    boite.send_message.assert_not_called()


async def test_une_relance_est_reverifiee_apres_lecture_du_fil(client, boite, monkeypatch):  # noqa: F811
    from app.services import workspace_tools

    piece = await emettre(echue=True)
    carte = await carte_relance(client, monkeypatch, piece, "460")

    async def lire_le_fil(*args):
        from app.models.schemas import MarkPaidRequest

        async with get_session_context() as session:
            await invoices.mark_invoice_paid(piece.id, MarkPaidRequest(montant=100, reste_attendu=460), session)

    monkeypatch.setattr(workspace_tools, "_message_auquel_repondre", lire_le_fil)
    retour = await accord(client, carte["conversation_id"], carte["confirmation"])
    assert (await lire(piece.id)).reste_du == 360
    assert "Aucun mail envoyé" in retour.json()["result"]
    boite.send_message.assert_not_called()
