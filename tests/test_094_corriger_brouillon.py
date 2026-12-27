"""j-factures-001. Le même brouillon, de la conversation au PDF, sans émission."""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from app.models.database import get_session_context
from app.models.entities import Contact, Invoice
from app.models.schemas import CreateInvoiceRequest, UpdateInvoiceRequest
from app.routers import invoices
from app.services import changements
from app.services.tool_capabilities import capacites_outils
from app.services.tool_selection import domaines_demandes
from app.services.user_profile import UserProfile
from pypdf import PdfReader
from sqlmodel import select

from tests.test_092_relance_annoncee_sans_outil import _jouer, flux_texte
from tests.test_093_changer_depuis_la_conversation import OUTIL, confirmer, outils, preparer, ranger

DEMANDE = "Ajoute 10 % de remise"
POSE = {"description": "Pose", "unit_price_ht": 100, "quantity": 2, "tva_rate": 10}
BOIS = {"description": "Bois", "unit_price_ht": 50, "quantity": 4, "tva_rate": 20}


async def brouillon(quoi="devis", nom="Vidal", lignes=None, **options):
    (contact,) = await ranger(Contact(first_name="Zoé", last_name=nom, address="2 rue des Essais"))
    async with get_session_context() as session:
        return await invoices.create_invoice(CreateInvoiceRequest(
            document_type=quoi, contact_id=contact, lines=lignes or [POSE, BOIS],
            notes="Livraison sur place", **options), session)


async def lire(identifiant):
    async with get_session_context() as session:
        return await invoices.get_invoice(identifiant, session)


async def pdf(identifiant):
    async with get_session_context() as session:
        fichier = await invoices.generate_invoice_pdf(identifiant, session)
    return " ".join(" ".join(page.extract_text() for page in PdfReader(fichier["pdf_path"]).pages).split())


def remise(piece, pourcent=10):
    return dict(quoi=piece.document_type, geste="modifier", cible=piece.invoice_number, remise_pourcent=pourcent)


def test_la_suite_de_la_conversation_garde_le_bon_outil():
    for phrase in (DEMANDE, "Mets-lui 5 % de moins"):
        assert "changement" in domaines_demandes([SimpleNamespace(role="user", content=phrase)])
    dites = capacites_outils(["create_invoice", "search_invoices", OUTIL])
    assert "remise_pourcent" in dites and "nouveau brouillon complet" not in dites


@pytest.mark.parametrize("quoi", ["devis", "facture"])
async def test_la_remise_va_de_la_carte_au_meme_brouillon_et_au_pdf(client, monkeypatch, tmp_path, quoi):
    monkeypatch.setattr(invoices, "_get_invoice_output_dir", AsyncMock(return_value=str(tmp_path)))
    monkeypatch.setattr(invoices, "get_cached_profile", lambda: UserProfile(
        name="Ada Fictive", legal_form="EI", address="1 rue des Essais", siret="73282932000074"))
    piece = await brouillon(quoi)
    avant = await pdf(piece.id)
    assert "460,00" in avant
    appels, cartes, _ = await _jouer(client, monkeypatch, DEMANDE, [
        outils((OUTIL, remise(piece))), flux_texte("Tu peux vérifier la remise.")])
    assert set(cartes) == {OUTIL}
    outil = next(o["function"] for o in appels[0]["tools"] if o["function"]["name"] == OUTIL)
    proprietes = outil["parameters"]["properties"]
    assert quoi in proprietes["quoi"]["enum"] and "remise_pourcent" in proprietes
    carte = cartes[OUTIL]["confirmation"]
    affichage = carte["arguments"]
    assert "Vidal" in affichage["element"] and "PROV-" not in str(affichage)
    assert "460,00" in affichage["avant"]
    assert all(s in affichage["apres"] for s in ("414,00", "360,00", "54,00", "10 %", "20 %", "Pose", "Bois"))
    assert not any(cle.startswith("_") for cle in affichage)
    assert (await lire(piece.id)).total_ttc == 460
    reponse = await client.post("/api/chat/confirm-tool", json={
        "confirmation_id": carte["confirmation_id"], "approved": True, "conversation_id": cartes[OUTIL]["conversation_id"]})
    assert reponse.status_code == 200 and "414,00" in reponse.json()["result"]
    async with get_session_context() as session:
        assert (await session.execute(select(Invoice.id))).scalars().all() == [piece.id]
    apres = await lire(piece.id)
    assert (apres.invoice_number, apres.contact_id, apres.status, apres.notes, apres.due_date) == (
        piece.invoice_number, piece.contact_id, "draft", piece.notes, piece.due_date)
    assert (apres.subtotal_ht, apres.total_tax, apres.total_ttc) == (360, 54, 414)
    assert sorted((ligne.tva_rate, ligne.total_ttc) for ligne in apres.lines) == [(10, 198), (20, 216)]
    texte = await pdf(piece.id)
    assert "414,00" in texte and "460,00" not in texte and "remise" in texte.lower()


async def test_une_facture_emise_se_corrige_par_avoir(client):
    piece = await brouillon("facture")
    async with get_session_context() as session:
        emise = await invoices.update_invoice(piece.id, UpdateInvoiceRequest(status="sent"), session)
    with pytest.raises(changements.Refus, match="avoir"):
        await preparer(**remise(emise))
    assert (await lire(piece.id)).total_ttc == 460


async def test_sous_le_meme_numero_un_autre_prix_invalide_la_carte(client):
    piece = await brouillon()
    carte = await preparer(**remise(piece))
    async with get_session_context() as session:
        await invoices.update_invoice(piece.id, UpdateInvoiceRequest(lines=[BOIS]), session)
    recu = await confirmer(carte)
    assert not recu["success"] and "changé" in recu["message"]
    assert (await lire(piece.id)).total_ttc == 240


async def test_le_recu_du_fil_distingue_deux_devis_du_meme_client(client, monkeypatch):
    ancien = await brouillon()
    creation = {"contact_id": ancien.contact_id, "document_type": "devis", "lines": [POSE]}
    _, cartes, _ = await _jouer(client, monkeypatch, "Prépare le devis de pose, 2 h à 100 € HT, TVA 10 %", [
        outils(("create_invoice", creation)), flux_texte("Vérifie ton devis.")])
    carte = cartes["create_invoice"]
    fil = carte["conversation_id"]
    reponse = await client.post("/api/chat/confirm-tool", json={
        "confirmation_id": carte["confirmation"]["confirmation_id"], "approved": True, "conversation_id": fil})
    assert reponse.status_code == 200 and "créé" in reponse.json()["result"]
    async with get_session_context() as session:
        suite = await changements.preparer({**remise(ancien), "cible": "ce_brouillon"}, session, fil)
    assert suite["_cible"]["id"] != ancien.id and "198,00" in suite["apres"]
    assert (await confirmer(suite))["success"]
    assert (await lire(ancien.id)).total_ttc == 460
    assert (await lire(suite["_cible"]["id"])).total_ttc == 198
    with pytest.raises(changements.Refus, match="fil"):
        await preparer(**{**remise(ancien), "cible": "ce_brouillon"})


async def test_un_appel_de_creation_par_erreur_ne_propose_pas_de_double(client, monkeypatch):
    piece = await brouillon()
    creation = {"contact_id": piece.contact_id, "document_type": "devis", "lines": [POSE, BOIS]}
    _, cartes, _ = await _jouer(client, monkeypatch, DEMANDE, [
        outils(("create_invoice", creation)), outils((OUTIL, remise(piece))), flux_texte("Vérifie ton devis.")])
    assert set(cartes) == {OUTIL}
    assert (await lire(piece.id)).total_ttc == 460


async def test_sur_une_ligne_prix_quantite_ajout_retrait_et_remise(client):
    piece = await brouillon(nom="Rivière")
    commun = {"quoi": "devis", "cible": "Mme Riviere", "geste": "modifier"}
    carte = await preparer(**commun, ligne="Pose", quantity=3, unit_price_ht=110)
    assert "3 × 110,00" in carte["apres"] and "603,00" in carte["apres"]
    assert (await confirmer(carte))["success"]
    carte = await preparer(**commun, operation_ligne="ajouter", description="Transport", quantity=1, unit_price_ttc=9.99, tva_rate=20)
    assert "612,99" in carte["apres"] and (await confirmer(carte))["success"]
    carte = await preparer(**commun, ligne="Pose", remise_pourcent="7,5 %")
    assert "585,77" in carte["apres"] and (await confirmer(carte))["success"]
    carte = await preparer(**commun, ligne="Bois", operation_ligne="retirer")
    assert "Bois" in carte["avant"] and "Bois" not in carte["apres"] and (await confirmer(carte))["success"]
    resultat = await lire(piece.id)
    assert resultat.total_ttc == 345.77
    assert [(ligne.quantity, ligne.tva_rate, ligne.total_ttc) for ligne in resultat.lines] == [(3, 10, 335.78), (1, 20, 9.99)]


async def test_sur_des_prix_ttc_le_centime_revient_a_la_bonne_ligne(client):
    from app.services import brouillon_facture

    prets, refus = brouillon_facture.preparer({"document_type": "devis", "lines": [
        {"description": "Néons", "quantity": 6, "unit_price_ttc": 48, "tva_rate": 10},
        {"description": "Pose", "unit_price_ttc": 120, "tva_rate": 10}]})
    assert not refus
    piece = await brouillon(lignes=prets["lines"])
    carte = await preparer(**remise(piece, 5))
    assert "387,60" in carte["apres"] and (await confirmer(carte))["success"]
    assert (await lire(piece.id)).total_ttc == 387.60


async def test_franchise_devise_et_centime_indivisible(client):
    piece = await brouillon("facture", lignes=[
        {**POSE, "quantity": 1, "unit_price_ht": 10.05, "tva_rate": 0},
        {**BOIS, "quantity": 1, "unit_price_ht": 10.05, "tva_rate": 0},
    ], tva_applicable=False, currency="CHF")
    carte = await preparer(**remise(piece))
    assert "18,09" in carte["apres"] and "sans TVA" in carte["apres"]
    assert "CHF" in carte["apres"] and "€" not in carte["apres"]
    assert (await confirmer(carte))["success"]
    resultat = await lire(piece.id)
    assert (resultat.subtotal_ht, resultat.total_tax, resultat.total_ttc) == (18.09, 0, 18.09)
    assert [ligne.total_ttc for ligne in resultat.lines] == [9.04, 9.05]


async def test_ne_choisit_ni_client_ni_ligne_au_hasard(client):
    piece = await brouillon(lignes=[POSE, POSE])
    await brouillon()
    with pytest.raises(changements.Refus, match="Plusieurs"):
        await preparer(**{**remise(piece), "cible": "Vidal"})
    with pytest.raises(changements.Refus, match="introuvable"):
        await preparer(**{**remise(piece), "cible": piece.invoice_number[:-1]})
    with pytest.raises(changements.Refus, match="ambigu"):
        await preparer(**remise(piece), ligne="Pose")
    for taux in (-10, 0, 101, "NaN", "10 euros", True):
        with pytest.raises(changements.Refus, match="pourcentage"):
            await preparer(**remise(piece, taux))
    with pytest.raises(changements.Refus, match="remise"):
        await preparer(**remise(piece), unit_price_ht=90)
    with pytest.raises(changements.Refus):
        await preparer(quoi="devis", geste="modifier", cible=piece.invoice_number, ligne="1", unit_price_ht=-25)
    assert (await lire(piece.id)).total_ttc == 440


async def test_accord_apres_emission_et_double_clic_sont_sans_effet(client):
    piece = await brouillon("facture")
    carte = await preparer(**remise(piece))
    assert (await confirmer(carte))["success"]
    assert not (await confirmer(carte))["success"]
    # La seconde carte est une autre correction valable. Un cumul de remises est refusé dès la préparation.
    seconde = await preparer(quoi="facture", geste="modifier", cible=piece.invoice_number,
                             operation_ligne="ajouter", description="Livraison", quantity=1, unit_price_ht=20, tva_rate=20)
    assert "438,00" in seconde["apres"]
    async with get_session_context() as session:
        emise = await invoices.update_invoice(piece.id, UpdateInvoiceRequest(status="sent"), session)
    recu = await confirmer(seconde)
    assert not recu["success"] and "avoir" in recu["message"]
    apres = await lire(piece.id)
    assert (apres.invoice_number, apres.total_ttc, apres.status) == (emise.invoice_number, 414, "sent")


async def test_le_client_du_dossier_est_reverifie_a_l_accord(client):
    from app.models.entities import Conversation, Project

    piece = await brouillon()
    autre = await brouillon(nom="Roux")
    (projet,) = await ranger(Project(name="Réparation", contact_id=piece.contact_id))
    (fil,) = await ranger(Conversation(project_id=projet, memory_scope="project"))
    async with get_session_context() as session:
        with pytest.raises(changements.Refus, match="introuvable"):
            await changements.preparer(remise(autre), session, fil, "project", projet)
        carte = await changements.preparer(remise(piece), session, fil, "project", projet)
        dossier = await session.get(Project, projet)
        dossier.contact_id = autre.contact_id
        await session.commit()
    recu = await confirmer(carte)
    assert not recu["success"] and "accessible" in recu["message"]
    assert (await lire(piece.id)).total_ttc == 460


async def test_un_morceau_de_nom_ou_de_rang_ne_choisit_pas_une_autre_piece(client):
    piece = await brouillon(nom="Martineau", lignes=[{**POSE, "description": "Pose 10"}])
    with pytest.raises(changements.Refus, match="introuvable"):
        await preparer(**{**remise(piece), "cible": "Martin"})
    with pytest.raises(changements.Refus, match="introuvable"):
        await preparer(**remise(piece), ligne="10")


async def test_corriger_apres_une_remise_ne_l_applique_pas_deux_fois(client):
    piece = await brouillon()
    assert (await confirmer(await preparer(**remise(piece))))["success"]
    with pytest.raises(changements.Refus, match="déjà"):
        await preparer(**remise(piece, 5))
    with pytest.raises(changements.Refus, match="déjà"):
        await preparer(quoi="devis", geste="modifier", cible=piece.invoice_number, ligne="Pose", quantity=4)
    assert (await lire(piece.id)).total_ttc == 414


async def test_refuser_la_carte_du_fil_ne_change_rien(client, monkeypatch):
    piece = await brouillon()
    _, cartes, _ = await _jouer(client, monkeypatch, DEMANDE, [
        outils((OUTIL, remise(piece))), flux_texte("Vérifie ton devis.")])
    carte = cartes[OUTIL]
    fil = carte["conversation_id"]
    reprise = (await client.get(f"/api/chat/conversations/{fil}/confirmations")).json()["confirmations"]
    assert len(reprise) == 1 and reprise[0]["arguments"] == carte["confirmation"]["arguments"]
    reponse = await client.post("/api/chat/confirm-tool", json={
        "confirmation_id": carte["confirmation"]["confirmation_id"], "approved": False, "conversation_id": fil})
    assert reponse.status_code == 200 and (await lire(piece.id)).total_ttc == 460
    assert (await client.get(f"/api/chat/conversations/{fil}/confirmations")).json()["confirmations"] == []


async def test_un_devis_envoye_reste_fige_meme_si_son_statut_a_ete_repris(client):
    piece = await brouillon()
    async with get_session_context() as session:
        await invoices.update_invoice(piece.id, UpdateInvoiceRequest(status="sent"), session)
        await invoices.update_invoice(piece.id, UpdateInvoiceRequest(status="draft"), session)
    with pytest.raises(changements.Refus, match="plus un brouillon"):
        await preparer(**remise(piece))
