"""j-factures-005. La somme facturée, taux par taux, doit retrouver le devis au centime."""

import asyncio
import importlib.util
import sqlite3
from contextlib import closing
from decimal import Decimal
from pathlib import Path

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from app.models.database import completer_le_schema_094
from app.services.releve_facturation import tva_par_taux
from app.services.tool_capabilities import capacites_outils
from sqlalchemy import create_engine

from tests.test_093_devis_converti_par_la_conversation import _demander
from tests.test_094_corriger_brouillon import BOIS, POSE, brouillon, lire, pdf
from tests.test_094_pdf_au_mail import accord, boite, emettre, proposer  # noqa: F401
from tests.test_094_pdf_au_mail import creer as creer_avec_mail

RACINE = "/api/invoices"
AVANCE = [dict(POSE, description="Acompte pose", quantity=1, unit_price_ht=60),
          dict(BOIS, description="Acompte bois", quantity=1, unit_price_ht=60)]


async def creer(client, devis, lignes=None, **options):
    rep = await client.post(RACINE, json={
        "contact_id": devis.contact_id, "document_type": "facture", "lines": lignes or AVANCE,
        "acompte_sur": devis.invoice_number, "currency": devis.currency,
        "tva_applicable": devis.tva_applicable, **options,
    })
    assert rep.status_code == 200, rep.text
    return await lire(rep.json()["id"])


async def convertir(client, devis, **options):
    return await client.post(f"{RACINE}/{devis.id}/convert-to-invoice", json=options)


async def solde(client, devis):
    apercu = (await client.get(f"{RACINE}/{devis.id}")).json()["solde"]
    assert apercu and not apercu.get("erreur"), apercu
    rep = await convertir(client, devis, solde_attendu=apercu["empreinte"])
    assert rep.status_code == 200, rep.text
    return await lire(rep.json()["id"])


async def carte_solde(client, monkeypatch, devis, **champs):
    appels, carte, _ = await _demander(client, monkeypatch, "Facture le solde", {
        "document_type": "facture", "solde_devis": devis.invoice_number, **champs})
    assert carte and "solde_devis" in str(appels[0]["tools"])
    return carte["conversation_id"], carte["confirmation"]


async def test_facture_le_solde_de_la_carte_au_papier(client, boite, monkeypatch):  # noqa: F811
    devis = await brouillon()
    avance = await emettre(await creer(client, devis))
    fil, carte = await carte_solde(client, monkeypatch, devis)
    args = carte["arguments"]
    assert args["solde_devis"] == devis.invoice_number and args["contact_id"] == devis.contact_id
    assert avance.invoice_number in str(args) and "Vidal" in str(args)
    assert [ligne["total_ttc"] for ligne in args["lines"]] == [220, 240, -66, -72]
    assert (await lire(devis.id)).status == "draft"
    assert len((await client.get(RACINE)).json()) == 2
    retour = await accord(client, fil, carte)
    assert "322,00" in retour.text and avance.invoice_number in retour.text
    assert (await lire(devis.id)).status == "converted"
    finale, = [p for p in (await client.get(RACINE)).json() if p["converted_from_id"] == devis.id]
    assert finale["status"] == "draft" and finale["invoice_number"].startswith("PROV-")
    assert finale["acomptes_deduits"] == [avance.id]
    facture = await emettre(await lire(finale["id"]))
    assert (facture.subtotal_ht, facture.total_tax, facture.total_ttc) == (280, 42, 322)
    assert tva_par_taux([facture, avance]) == tva_par_taux([devis])
    assert tva_par_taux([facture]) == {10: (140, 14), 20: (140, 28)}
    texte = await pdf(facture.id)
    for attendu in ("Pose", "Bois", "Acompte", avance.invoice_number, devis.invoice_number,
                    "322,00", "280,00", "42,00", "14,00", "28,00", "-66,00", "-72,00"):
        assert attendu in texte, texte
    assert (await lire(avance.id)).total_ttc == 138
    boite.send_message.assert_not_called()


async def test_la_conversation_lie_l_acompte_sans_convertir(client, monkeypatch):
    devis = await brouillon()
    _, carte, _ = await _demander(client, monkeypatch, "Facture 30 % d’acompte sur ce devis", {
        "document_type": "facture", "devis_origine": devis.invoice_number, "lines": AVANCE})
    args = carte["confirmation"]["arguments"]
    assert "devis_origine" not in args and args["acompte_sur"] == devis.invoice_number
    assert args["contact_id"] == devis.contact_id
    await accord(client, carte["conversation_id"], carte["confirmation"])
    facture, = [p for p in (await client.get(RACINE)).json() if p["document_type"] == "facture"]
    assert facture["acompte_sur_id"] == devis.id and facture["converted_from_id"] is None
    assert (await lire(devis.id)).status == "draft"
    assert (await convertir(client, devis)).status_code == 409
    await emettre(await lire(facture["id"]))
    assert (await solde(client, devis)).total_ttc == 322


async def test_le_moteur_reprend_ses_lignes_meme_si_le_modele_se_trompe(client, monkeypatch):
    devis = await brouillon()
    await emettre(await creer(client, devis))
    _, carte, _ = await _demander(client, monkeypatch, "Fais la facture du solde", {
        "document_type": "facture", "devis_origine": devis.invoice_number,
        "lines": [dict(POSE, description="Solde supposé", unit_price_ht=5000)]})
    args = carte["confirmation"]["arguments"]
    assert "5000" not in str(args["lines"]) and sum(ligne["total_ttc"] for ligne in args["lines"]) == 322
    assert "solde_devis" in capacites_outils(["create_invoice"])


@pytest.mark.parametrize("voie", ["convert", "convert-to-invoice", "conversation"])
async def test_ne_jamais_refacturer_la_totalite(client, monkeypatch, voie):
    devis = await brouillon()
    await emettre(await creer(client, devis))
    if voie == "conversation":
        appels, carte, _ = await _demander(client, monkeypatch, "Convertis le devis", {
            "document_type": "facture", "devis_origine": devis.invoice_number, "lines": [POSE, BOIS]})
        assert not carte and "solde" in str(appels[-1])
    else:
        rep = await client.post(f"{RACINE}/{devis.id}/{voie}", json={"target_type": "facture"})
        assert rep.status_code == 409 and "solde" in rep.text
    assert len((await client.get(RACINE)).json()) == 2


@pytest.mark.parametrize("sans_tva", [False, True])
async def test_deux_acomptes_arrondis_et_devise(client, sans_tva):
    ligne = dict(POSE, quantity=1, unit_price_ht=10.05)
    devis = await brouillon(lignes=[ligne], currency="CHF", tva_applicable=not sans_tva)
    avances = [await emettre(await creer(client, devis, [dict(ligne, description="Acompte", unit_price_ht=p)]))
               for p in (1.05, 2.05)]
    facture = await solde(client, devis)
    assert facture.currency == "CHF" and facture.subtotal_ht == 6.95
    assert Decimal(str(facture.total_ttc)) == Decimal(str(devis.total_ttc)) - sum(Decimal(str(a.total_ttc)) for a in avances)
    assert tva_par_taux([facture, *avances]) == tva_par_taux([devis])
    assert all(a.invoice_number in str(facture.lines) for a in avances)


@pytest.mark.parametrize("cause", ["sans acompte", "brouillon", "devis absent", "autre client", "numéro contradictoire"])
async def test_aucun_solde_par_supposition(client, monkeypatch, cause):
    devis = await brouillon()
    autre = await brouillon()
    if cause != "sans acompte":
        avance = await creer(client, devis)
        if cause != "brouillon":
            await emettre(avance)
    demande = "Facture le solde" + (" sur " + autre.invoice_number if cause == "numéro contradictoire" else "")
    arguments = {"document_type": "facture", "solde_devis": "DEV-0000-404" if cause == "devis absent" else devis.invoice_number}
    if cause == "autre client":
        arguments["contact_id"] = autre.contact_id
    _, carte, _ = await _demander(client, monkeypatch, demande, {**arguments, "lines": [POSE]})
    assert not carte
    assert (await lire(devis.id)).status == "draft"


async def test_la_carte_perime_si_un_autre_acompte_est_emis(client, monkeypatch):
    devis = await brouillon()
    await emettre(await creer(client, devis))
    fil, carte = await carte_solde(client, monkeypatch, devis)
    await emettre(await creer(client, devis))
    rep = await accord(client, fil, carte)
    assert "changé" in rep.text and (await lire(devis.id)).status == "draft"
    assert len((await client.get(RACINE)).json()) == 3


async def test_deux_clics_un_seul_solde_et_reprise_apres_abandon(client):
    devis = await brouillon()
    avance = await emettre(await creer(client, devis))
    pieces = (await client.get(RACINE)).json()
    apercu = next(p for p in pieces if p["id"] == devis.id)["solde"]
    assert apercu["total_ttc"] == 322 and avance.invoice_number in str(apercu)
    async def clic():
        return await convertir(client, devis, solde_attendu=apercu["empreinte"])
    resultats = await asyncio.gather(clic(), clic())
    assert sorted(rep.status_code for rep in resultats) == [200, 400]
    facture = next(rep.json() for rep in resultats if rep.status_code == 200)
    assert (await client.put(f"{RACINE}/{facture['id']}", json={"lines": [POSE]})).status_code == 409
    assert (await client.delete(f"{RACINE}/{devis.id}")).status_code == 409
    assert (await client.delete(f"{RACINE}/{facture['id']}")).status_code == 200
    assert (await lire(devis.id)).status == "draft"
    assert (await solde(client, devis)).total_ttc == 322


@pytest.mark.parametrize("voie", ["statut", "paiement", "mail"])
async def test_un_avoir_apres_la_carte_empeche_l_emission_du_mauvais_total(client, boite, monkeypatch, voie):  # noqa: F811
    devis = await creer_avec_mail("devis")
    avance = await emettre(await creer(client, devis))
    facture = await solde(client, devis)
    if voie == "mail":
        fil, carte = await proposer(client, monkeypatch, facture)
    avoir = (await client.post(f"{RACINE}/{avance.id}/convert", json={"target_type": "avoir"})).json()
    await emettre(await lire(avoir["id"]))
    if voie == "statut":
        rep = await client.put(f"{RACINE}/{facture.id}", json={"status": "sent"})
        assert rep.status_code == 409
    elif voie == "paiement":
        rep = await client.patch(f"{RACINE}/{facture.id}/mark-paid", json={})
        assert rep.status_code == 409
    else:
        await accord(client, fil, carte)
        boite.send_message.assert_not_called()
    assert (await lire(facture.id)).invoice_number.startswith("PROV-")


def test_migration_sans_attribution_retroactive(tmp_path):
    fichier = Path(__file__).parents[1] / "src/backend/alembic/versions/c094solde.py"
    spec = importlib.util.spec_from_file_location("c094solde", fichier)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    for chemin in ("poste", "alembic"):
        moteur = create_engine(f"sqlite:///{tmp_path / chemin}")
        with moteur.begin() as conn:
            conn.exec_driver_sql("CREATE TABLE invoices (id TEXT PRIMARY KEY, versements TEXT)")
            conn.exec_driver_sql("INSERT INTO invoices VALUES ('ancienne', '[]')")
        if chemin == "poste":
            with closing(sqlite3.connect(tmp_path / chemin)) as base:
                completer_le_schema_094(base)
                completer_le_schema_094(base)
        with moteur.begin() as conn, Operations.context(MigrationContext.configure(conn)):
            migration.upgrade()
            migration.upgrade()
            assert conn.exec_driver_sql("SELECT id, versements, acompte_sur_id, solde_devis FROM invoices").all() == [
                ("ancienne", "[]", None, None)]
            conn.exec_driver_sql("UPDATE invoices SET acompte_sur_id = 'dev'")
            with pytest.raises(RuntimeError):
                migration.downgrade()
            conn.exec_driver_sql("UPDATE invoices SET acompte_sur_id = NULL")
            migration.downgrade()
            assert conn.exec_driver_sql("SELECT * FROM invoices").first()[:2] == ("ancienne", "[]")
        moteur.dispose()


async def test_un_paiement_partiel_de_l_acompte_ne_change_pas_le_montant_facture(client, monkeypatch):
    from app.models.database import get_session_context
    from app.services.workspace_tools import _search_invoices

    devis = await creer_avec_mail("devis")
    avance = await emettre(await creer(client, devis))
    rep = await client.patch(f"{RACINE}/{avance.id}/mark-paid", json={"montant": 98, "reste_attendu": 138})
    assert rep.status_code == 200 and rep.json()["reste_du"] == 40
    async with get_session_context() as session:
        lu = await _search_invoices({"query": avance.invoice_number}, session)
    assert devis.invoice_number in lu and "40.00" in lu
    fil, carte = await carte_solde(client, monkeypatch, devis)
    assert "40,00" in str(carte["arguments"]) and "encaisser" in str(carte["arguments"])
    assert (await accord(client, fil, carte, False)).json()["status"] == "cancelled"
    finale = await emettre(await solde(client, devis))
    assert finale.reste_du == 322 and (await lire(avance.id)).reste_du == 40


async def test_devis_ancien_un_acompte_qui_nomme_exactement_son_devis(client):
    devis = await brouillon()
    autre = await brouillon()
    cite = dict(POSE, description=f"Acompte sur {devis.invoice_number}", quantity=1, unit_price_ht=60)
    avance = await emettre(await creer(client, devis, [cite], acompte_sur=None))
    await emettre(await creer(client, autre, [cite], acompte_sur=None))
    await emettre(await creer(client, devis, [dict(cite, description=cite["description"] + "0")], acompte_sur=None))
    avance = await lire(avance.id)
    assert not avance.acompte_sur_id
    facture = await solde(client, devis)
    assert facture.total_ttc == 394 and facture.acomptes_deduits == [avance.id]
    assert (await lire(avance.id)).model_dump() == avance.model_dump()


@pytest.mark.usefixtures("boite")
async def test_avoir_partiel_deduit_au_bon_taux_et_cite_sur_le_papier(client):
    devis = await brouillon()
    avance = await emettre(await creer(client, devis))
    avoir = await emettre(await creer(client, devis, [dict(AVANCE[1], unit_price_ht=10)], document_type="avoir",
                                      converted_from_id=avance.id, acompte_sur=None))
    finale = await emettre(await solde(client, devis))
    assert finale.total_ttc == 334 and tva_par_taux([finale, avance, avoir]) == tva_par_taux([devis])
    assert avoir.invoice_number in await pdf(finale.id)


async def test_acompte_du_mauvais_taux_ou_de_la_mauvaise_devise_refuse_avant_la_carte(client, monkeypatch):
    devis = await brouillon()
    for champs in [{"lines": [dict(AVANCE[0], tva_rate=5.5)]}, {"currency": "USD"}, {"tva_applicable": False}]:
        arguments = {"document_type": "facture", "acompte_sur": devis.invoice_number, "contact_id": devis.contact_id, "lines": AVANCE, **champs}
        rep = await client.post(RACINE, json=arguments)
        assert rep.status_code == 409
        _, carte, _ = await _demander(client, monkeypatch, "Prépare l’acompte sur ce devis", arguments)
        assert not carte
    assert len((await client.get(RACINE)).json()) == 1


async def test_demande_de_pourcentage_repartie_sur_les_deux_taux_du_devis(client, monkeypatch):
    devis = await brouillon()
    _, carte, _ = await _demander(client, monkeypatch, "Facture 30 % d’acompte sur ce devis", {
        "document_type": "facture", "acompte_sur": devis.invoice_number, "pourcentage_acompte": 30})
    args = carte["confirmation"]["arguments"]
    assert [(ligne["unit_price_ht"], ligne["tva_rate"]) for ligne in args["lines"]] == [(60, 10), (60, 20)]
    assert all(devis.invoice_number in ligne["description"] for ligne in args["lines"])
    await accord(client, carte["conversation_id"], carte["confirmation"])
    facture, = [p for p in (await client.get(RACINE)).json() if p["document_type"] == "facture"]
    assert facture["total_ttc"] == 138 and facture["acompte_sur_id"] == devis.id


async def test_une_facture_ordinaire_avec_solde_a_trente_jours_reste_possible(client, monkeypatch):
    devis = await brouillon()
    _, carte, _ = await _demander(client, monkeypatch, "Fais une facture de pose, solde à trente jours", {
        "document_type": "facture", "contact_id": devis.contact_id, "lines": [POSE]})
    assert carte and not carte["confirmation"]["arguments"].get("solde_devis")


async def test_demande_avec_reference_dans_la_phrase_et_acompte_sans_lien_du_modele(client, monkeypatch):
    devis = await brouillon()
    _, carte, _ = await _demander(client, monkeypatch, f"Facture 30 % d’acompte sur {devis.invoice_number}", {
        "document_type": "facture", "contact_id": devis.contact_id, "lines": AVANCE})
    assert carte["confirmation"]["arguments"]["acompte_sur"] == devis.invoice_number


async def test_un_devis_refuse_ne_donne_plus_lieu_au_solde(client):
    devis = await brouillon()
    await emettre(await creer(client, devis))
    avant = (await client.get(f"{RACINE}/{devis.id}")).json()["solde"]
    rep = await client.put(f"{RACINE}/{devis.id}", json={"status": "refused"})
    assert rep.status_code == 200
    assert (await convertir(client, devis, solde_attendu=avant["empreinte"])).status_code == 409
    assert (await lire(devis.id)).status == "refused"


async def test_le_pdf_de_solde_lu_sur_la_carte_est_celui_du_mail(client, boite, monkeypatch, tmp_path):  # noqa: F811
    from io import BytesIO

    from pypdf import PdfReader

    from tests.test_094_pdf_au_mail import url

    devis = await creer_avec_mail("devis")
    avance = await emettre(await creer(client, devis))
    facture = await solde(client, devis)
    fil, carte = await proposer(client, monkeypatch, facture)
    vue = carte["arguments"]["_piece_ecran"]
    assert vue["emission"] and "322,00" in vue["montant"]
    apercu = await client.get(url(fil, carte))
    assert apercu.status_code == 200 and apercu.headers["content-type"] == "application/pdf"
    texte = " ".join(page.extract_text() for page in PdfReader(BytesIO(apercu.content)).pages)
    assert all(mot in texte for mot in (avance.invoice_number, devis.invoice_number, "322,00", "14,00", "28,00"))
    boite.send_message.assert_not_called()
    assert (await lire(facture.id)).status == "draft"
    assert (await accord(client, fil, carte)).status_code == 200
    boite.send_message.assert_awaited_once()
    assert boite.send_message.await_args.args[0].attachments == [(vue["nom"], apercu.content, "application/pdf")]
    assert (tmp_path / vue["nom"]).read_bytes() == apercu.content
    assert (await lire(facture.id)).status == "sent"


async def test_demande_d_acompte_meme_si_le_modele_recopie_les_prestations_entieres(client, monkeypatch):
    devis = await brouillon()
    _, carte, _ = await _demander(client, monkeypatch, "Facture 30 % d’acompte sur ce devis", {
        "document_type": "facture", "devis_origine": devis.invoice_number, "lines": [POSE, BOIS]})
    args = carte["confirmation"]["arguments"]
    assert args.get("acompte_sur") == devis.invoice_number and "devis_origine" not in args
    await accord(client, carte["conversation_id"], carte["confirmation"])
    facture, = [p for p in (await client.get(RACINE)).json() if p["document_type"] == "facture"]
    assert facture["total_ttc"] == 138 and facture["acompte_sur_id"] == devis.id
    assert (await lire(devis.id)).status == "draft"


async def test_revoir_le_reste_affiche_si_l_acompte_est_regle_avant_l_accord(client, monkeypatch):
    devis = await brouillon()
    avance = await emettre(await creer(client, devis))
    fil, carte = await carte_solde(client, monkeypatch, devis)
    assert "138,00" in carte["arguments"]["suivi_acomptes"]
    rep = await client.patch(f"{RACINE}/{avance.id}/mark-paid", json={"montant": 98, "reste_attendu": 138})
    assert rep.status_code == 200 and rep.json()["reste_du"] == 40
    avant = await accord(client, fil, carte)
    assert "changé" in avant.text and (await lire(devis.id)).status == "draft"
    facture = await solde(client, devis)
    assert facture.total_ttc == 322
    rep = await client.patch(f"{RACINE}/{avance.id}/mark-paid", json={"montant": 40, "reste_attendu": 40})
    assert rep.status_code == 200 and rep.json()["reste_du"] == 0
    assert (await emettre(facture)).total_ttc == 322


async def test_demande_d_acompte_sur_ce_devis_sans_reference_ne_facture_pas_les_prestations(client, monkeypatch):
    devis = await brouillon()
    appels, carte, _ = await _demander(client, monkeypatch, "Facture 30 % d’acompte sur ce devis", {
        "document_type": "facture", "contact_id": devis.contact_id, "lines": [POSE, BOIS]})
    assert not carte and "acompte_sur" in str(appels[-1])
    assert len((await client.get(RACINE)).json()) == 1
