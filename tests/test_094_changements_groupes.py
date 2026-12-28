"""j-factures-009. De la demande du loueur à une seule carte, puis au même devis."""

from io import BytesIO
from unittest.mock import AsyncMock

import pytest
from app.models.database import get_session_context
from app.models.entities import Contact, Invoice
from app.models.schemas import CreateInvoiceRequest, UpdateInvoiceRequest
from app.routers import invoices
from app.services import changements
from app.services.user_profile import UserProfile
from pypdf import PdfReader
from sqlmodel import select

from tests.test_092_relance_annoncee_sans_outil import _jouer, flux_texte
from tests.test_093_changer_depuis_la_conversation import OUTIL, confirmer, outils, preparer, ranger
from tests.test_094_corriger_brouillon import BOIS, POSE, brouillon, lire, pdf
from tests.test_094_pdf_au_mail import accord, boite, url  # noqa: F401

DEMANDE = "Le devis des vélos au mois pour l'Hôtel des Caloges : mets-en 8 au lieu de 6 et retire la livraison"
VELOS = {"description": "Vélo électrique, le mois", "quantity": 6, "unit_price_ht": 310, "tva_rate": 20}
PORT = {"description": "Livraison à Étretat", "quantity": 1, "unit_price_ht": 60, "tva_rate": 20}
HUIT = {"ligne": "Vélo électrique, le mois", "quantity": 8}
SANS_PORT = {"operation_ligne": "retirer", "ligne": "livraison"}
CLIENT = "d.hauchecorne@hotel-caloges.test"


async def devis_du_loueur():
    (identifiant,) = await ranger(Contact(first_name="Delphine", last_name="Hauchecorne", company="Hôtel des Caloges",
                                         address="4 rue des Pêcheurs, 76790 Étretat", email=CLIENT))
    async with get_session_context() as session:
        return await invoices.create_invoice(CreateInvoiceRequest(
            document_type="devis", contact_id=identifiant, lines=[VELOS, PORT]), session)


def cible(piece):
    return {"geste": "modifier", "quoi": piece.document_type, "cible": piece.invoice_number}


@pytest.mark.parametrize("forme", ["ensemble", "deux appels", "deux tours"])
async def test_une_seule_carte_jusqu_au_papier(client, monkeypatch, tmp_path, forme):
    monkeypatch.setattr(invoices, "_get_invoice_output_dir", AsyncMock(return_value=str(tmp_path)))
    monkeypatch.setattr(invoices, "get_cached_profile", lambda: UserProfile(
        name="Ada Fictive", legal_form="EI", address="1 rue des Essais", siret="73282932000074"))
    piece = await devis_du_loueur()
    commun = cible(piece)
    premier = (OUTIL, commun | HUIT)
    second = (OUTIL, commun | SANS_PORT)
    flux = {
        "ensemble": [outils((OUTIL, commun | {"operations": [HUIT, SANS_PORT]}))],
        "deux appels": [outils(premier, second)],
        "deux tours": [outils(premier), outils(second)],
    }
    appels, cartes, _ = await _jouer(client, monkeypatch, DEMANDE, [
        *flux[forme], flux_texte("Vérifie le devis avant de confirmer.")])
    assert set(cartes) == {OUTIL}
    fil = cartes[OUTIL]["conversation_id"]
    carte = cartes[OUTIL]["confirmation"]
    apercu = carte["arguments"]
    assert "2 304,00" in " ".join(apercu["avant"].split()) and "Livraison à Étretat" in apercu["avant"]
    assert "2 976,00" in " ".join(apercu["apres"].split()) and "livraison" not in apercu["apres"].lower()
    assert "8 × 310,00" in apercu["apres"] and "496,00" in apercu["apres"]
    assert "2 976,00" in " ".join(appels[-1]["messages"][-1]["content"].split())
    assert not any(cle.startswith("_") for cle in apercu)
    attente = (await client.get(f"/api/chat/conversations/{fil}/confirmations")).json()["confirmations"]
    assert len(attente) == 1 and attente[0]["arguments"] == apercu
    assert (await lire(piece.id)).total_ttc == 2304
    reponse = await client.post("/api/chat/confirm-tool", json={
        "confirmation_id": carte["confirmation_id"], "approved": True, "conversation_id": fil})
    assert reponse.status_code == 200 and "2 976,00" in " ".join(reponse.json()["result"].split())
    async with get_session_context() as session:
        assert (await session.execute(select(Invoice.id))).scalars().all() == [piece.id]
    apres = await lire(piece.id)
    assert (apres.status, apres.invoice_number, apres.subtotal_ht, apres.total_tax, apres.total_ttc) == (
        "draft", piece.invoice_number, 2480, 496, 2976)
    assert [(ligne.description, ligne.quantity) for ligne in apres.lines] == [("Vélo électrique, le mois", 8)]
    papier = await pdf(piece.id)
    assert "2 976,00" in papier and "livraison" not in papier.lower()


async def test_les_rangs_restent_ceux_du_brouillon_initial(client):
    piece = await brouillon("facture", lignes=[PORT, POSE, BOIS])
    carte = await preparer(**cible(piece), operations=[
        {"ligne": "1", "operation_ligne": "retirer"},
        {"ligne": "2", "quantity": 4},
        {"ligne": "3", "unit_price_ht": 30},
        {"operation_ligne": "ajouter", "description": "Finition", "quantity": 1, "unit_price_ttc": 9.99, "tva_rate": 20},
    ])
    assert "593,99" in carte["apres"] and (await confirmer(carte))["success"]
    assert [(ligne.description, ligne.total_ttc) for ligne in (await lire(piece.id)).lines] == [
        ("Pose", 440), ("Bois", 144), ("Finition", 9.99)]


@pytest.mark.parametrize("suite", [
    {"ligne": "Bois", "unit_price_ht": -1},
    {"ligne": "Pose", "operation_ligne": "retirer"},
    {"ligne": "1", "quantity": 5},
    {"ligne": "Autre", "operation_ligne": "retirer"},
    {"ligne": "Bois", "quantite": 7},
    {"quoi": "facture", "ligne": "Bois", "quantity": 7},
    "Bois",
])
async def test_une_erreur_ne_propose_jamais_une_partie_des_changements(client, suite):
    piece = await brouillon()
    with pytest.raises(changements.Refus):
        await preparer(**cible(piece), operations=[{"ligne": "Pose", "quantity": 3}, suite])
    assert (await lire(piece.id)).total_ttc == 460


async def test_la_premiere_correction_reste_si_la_seconde_est_invalide(client, monkeypatch):
    """Elle avait été dite préparée : la retirer sans un mot perdait « 8 au lieu de 6 ». La carte dit ce qui manque."""
    piece = await brouillon(lignes=[VELOS, PORT])
    appels, cartes, _ = await _jouer(client, monkeypatch, DEMANDE, [
        outils((OUTIL, cible(piece) | HUIT)),
        outils((OUTIL, cible(piece) | {"ligne": "Introuvable", "operation_ligne": "retirer"})),
        flux_texte("Précise la ligne.")])
    apercu = cartes[OUTIL]["confirmation"]["arguments"]
    assert "8 × 310,00" in apercu["apres"] and "Livraison à Étretat" in apercu["apres"]
    assert "autre correction" in apercu["a_savoir"]
    assert "reste sur sa carte" in appels[-1]["messages"][-1]["content"]
    assert (await lire(piece.id)).total_ttc == 2304


@pytest.mark.parametrize("rate", [
    {"ligne": "Introuvable", "operation_ligne": "retirer"}, {"ligne": "livraison", "operation_ligne": "retirer", "motif": "trop cher"},
    {"due_date": "31/01/2027"},
])
@pytest.mark.parametrize("ensemble", [True, False], ids=["même tour", "deux tours"])
async def test_la_reprise_du_modele_porte_toutes_les_corrections(client, monkeypatch, rate, ensemble):
    piece = await brouillon(lignes=[VELOS, PORT])
    un, deux = (OUTIL, cible(piece) | HUIT), (OUTIL, cible(piece) | rate)
    debut = [outils(un, deux)] if ensemble else [outils(un), outils(deux)]
    _, cartes, _ = await _jouer(client, monkeypatch, DEMANDE, [
        *debut, outils((OUTIL, cible(piece) | SANS_PORT)), flux_texte("Les deux changements attendent ton accord.")])
    carte = cartes[OUTIL]["confirmation"]
    assert "a_savoir" not in carte["arguments"]
    assert "8 × 310,00" in carte["arguments"]["apres"] and "livraison" not in carte["arguments"]["apres"].lower()
    assert (await accord(client, cartes[OUTIL]["conversation_id"], carte)).json()["status"] == "executed"
    assert (await lire(piece.id)).total_ttc == 2976


@pytest.mark.parametrize("phrase", [
    "L’hôtel viendra les chercher et en prend huit finalement. Peux-tu mettre son devis à jour ?",
    "Sur le devis des Caloges, la course saute et on compte deux vélos de plus.",
    "devi otel des caloge 8 vélo, le trajet c eux ki sen charge",
])
async def test_meme_carte_avec_les_mots_de_la_personne(client, monkeypatch, phrase):
    piece = await devis_du_loueur()
    commun = cible(piece)
    appels, cartes, _ = await _jouer(client, monkeypatch, phrase, [
        outils((OUTIL, commun | SANS_PORT)),
        outils((OUTIL, commun | {"cible": piece.id, **HUIT})),
        flux_texte("Vérifie le devis.")])
    schema = next(o["function"] for o in appels[0]["tools"] if o["function"]["name"] == OUTIL)
    assert schema["parameters"]["properties"]["operations"]["type"] == "array"
    apres = cartes[OUTIL]["confirmation"]["arguments"]["apres"]
    assert " ".join(apres.split()).startswith("2 976,00 € TTC") and "livraison" not in apres.lower()
    assert (await lire(piece.id)).total_ttc == 2304


async def test_remise_sur_le_nouveau_total_et_une_seule_fois(client):
    piece = await brouillon(lignes=[VELOS, PORT])
    carte = await preparer(**cible(piece), operations=[{"remise_pourcent": 10}, HUIT, SANS_PORT])
    assert " ".join(carte["apres"].split()).startswith("2 678,40 € TTC")
    assert (await confirmer(carte))["success"]
    assert not (await confirmer(carte))["success"]
    assert (await lire(piece.id)).total_ttc == 2678.40


async def test_refus_ou_carte_perimee_ne_change_aucune_ligne(client, monkeypatch):
    piece = await brouillon(lignes=[VELOS, PORT])
    lot = cible(piece) | {"operations": [HUIT, SANS_PORT]}
    _, cartes, _ = await _jouer(client, monkeypatch, DEMANDE, [outils((OUTIL, lot)), flux_texte("Vérifie.")])
    carte = cartes[OUTIL]
    await accord(client, carte["conversation_id"], carte["confirmation"], oui=False)
    assert (await lire(piece.id)).total_ttc == 2304
    perimee = await preparer(**lot)
    async with get_session_context() as session:
        await invoices.update_invoice(piece.id, UpdateInvoiceRequest(lines=[POSE, PORT]), session)
    assert not (await confirmer(perimee))["success"]
    assert (await lire(piece.id)).total_ttc == 292


def test_la_provenance_vaut_aussi_pour_les_descriptions_imbriquees():
    from app.services.changements_factures import texte_venu_d_ailleurs

    lot = {"quoi": "devis", "geste": "modifier", "operations": [HUIT, {"ligne": "2", "description": "Reprise du parquet"}]}
    assert texte_venu_d_ailleurs(lot, DEMANDE)
    assert not texte_venu_d_ailleurs(lot, "Renomme la deuxième ligne « Reprise du parquet »")


@pytest.mark.parametrize("suite", [
    "C'est bon comme ça. Delphine Hauchecorne attend le document dans sa boîte mail",
    "Tu peux faire suivre ce devis par mail à l’hôtel.",
    "Fais parvenir la nouvelle version du devis à Delphine par courrier électronique.",
    "c bon envoi lui le devi en pdf par mail",
])
async def test_la_demande_suivante_joint_le_devis_qui_vient_de_changer(client, monkeypatch, boite, suite):  # noqa: F811
    piece = await devis_du_loueur()
    _, cartes, _ = await _jouer(client, monkeypatch, DEMANDE, [
        outils((OUTIL, cible(piece) | HUIT)), outils((OUTIL, cible(piece) | SANS_PORT)), flux_texte("Vérifie le devis.")])
    fil = cartes[OUTIL]["conversation_id"]
    assert (await accord(client, fil, cartes[OUTIL]["confirmation"])).status_code == 200
    envoyer = client.post

    async def dans_le_fil(chemin, **options):
        if chemin == "/api/chat/send":
            options["json"]["conversation_id"] = fil
        return await envoyer(chemin, **options)

    monkeypatch.setattr(client, "post", dans_le_fil)
    mail = {"to": "client", "piece_facturation": "ce_brouillon", "subject": "Votre devis",
            "body": "Bonjour, voici le devis pour les huit vélos, soit 2 976,00 € TTC."}
    _, cartes, _ = await _jouer(client, monkeypatch, suite, [
        outils(("send_email", mail)), flux_texte("Vérifie le mail et le PDF.")])
    assert set(cartes) == {"send_email"}
    carte = cartes["send_email"]["confirmation"]
    contenu = (await client.get(url(fil, carte))).content
    texte = " ".join(PdfReader(BytesIO(contenu)).pages[0].extract_text().split())
    assert piece.invoice_number in texte and "2 976,00" in texte and "livraison" not in texte.lower()
    boite.send_message.assert_not_called()
    assert (await lire(piece.id)).status == "draft"
    assert (await accord(client, fil, carte)).status_code == 200
    boite.send_message.assert_awaited_once()
    parti = boite.send_message.await_args.args[0]
    assert parti.to == [CLIENT] and parti.attachments[0][1] == contenu
    assert (await lire(piece.id)).status == "sent"


async def test_deux_brouillons_deux_cartes_et_aucun_ajout_en_double(client, monkeypatch):
    un = await brouillon(nom="Morel")
    deux = await brouillon(nom="Vidal")
    ajout = {"operation_ligne": "ajouter", "description": "Bâche", "quantity": 1, "unit_price_ht": 5, "tva_rate": 20}
    _, cartes, _ = await _jouer(client, monkeypatch, "Ajoute la bâche à 5 € HT aux deux devis et retire le bois chez Morel.", [
        outils((OUTIL, cible(un) | ajout), (OUTIL, cible(deux) | ajout)),
        outils((OUTIL, cible(un) | {"operations": [ajout, {"ligne": "Bois", "operation_ligne": "retirer"}]})),
        flux_texte("Vérifie les deux devis.")])
    fil = cartes[OUTIL]["conversation_id"]
    attente = (await client.get(f"/api/chat/conversations/{fil}/confirmations")).json()["confirmations"]
    assert len(attente) == 2
    for carte in attente:
        apres = carte["arguments"]["apres"]
        assert apres.count("Bâche") == 1
        assert apres.startswith("226,00" if "Morel" in carte["arguments"]["element"] else "466,00")
    assert (await lire(un.id)).total_ttc == (await lire(deux.id)).total_ttc == 460


@pytest.mark.parametrize("operations", [
    [],
    [{"operation_ligne": "retirer", "ligne": "1"}, {"operation_ligne": "retirer", "ligne": "2"}],
    [{"remise_pourcent": 5}, {"remise_pourcent": 10, "ligne": "Bois"}],
    [{"ligne": "Pose", "unit_price_ht": 15}, {"ligne": "1", "unit_price_ttc": 10}],
    [{"ligne": "Pose", "unit_price_ttc": False}, {"ligne": "Bois", "quantity": 3}],
    [{"ligne": "Pose", "unit_price_ttc": None, "quantity": 5}, {"ligne": "Bois", "quantity": 3}],
])
async def test_montants_invalides_ou_contradictoires(client, operations):
    piece = await brouillon()
    with pytest.raises(changements.Refus):
        await preparer(**cible(piece), operations=operations)
    assert (await lire(piece.id)).total_ttc == 460
