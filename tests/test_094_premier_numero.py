"""j-factures-006. Reprendre la série en cours une seule fois avant la première émission."""

import asyncio
import importlib.util
import json
from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from app.models.database import completer_le_schema_094, get_session_context
from app.models.entities import Invoice
from app.routers import invoices
from app.services.civil_time import date_civile_paris
from app.services.tool_capabilities import capacites_outils
from app.services.tool_selection import domaines_demandes
from pypdf import PdfReader
from sqlalchemy import create_engine

from tests.test_092_relance_annoncee_sans_outil import _jouer, flux_texte
from tests.test_093_changer_depuis_la_conversation import OUTIL, outils
from tests.test_094_paiements import interroger
from tests.test_094_pdf_au_mail import (  # noqa: F401
    accord,
    boite,
    creer,
    emettre,
    lire,
    proposer,
    url,
)
from tests.test_p160_serie_commune import _cree, _emet

ANNEE = date_civile_paris(datetime.now(UTC)).year
CHOIX = "/api/invoices/billing/premier-numero"
DEMANDE = "Je change de logiciel. Commence mes factures au numéro 42."


def numero(rang):
    return f"FACT-{ANNEE}-{rang:03d}"


async def choisir(client, rang=42, annee=ANNEE):
    return await client.post(CHOIX, json={"annee": annee, "rang": rang})


async def etat(client):
    return (await client.get("/api/invoices/billing/profile-status")).json()["numerotation"]


async def test_provisoire_devis_et_abandon_ne_prennent_aucun_rang(client):
    piece = await creer()
    autre = await creer()
    annulee = await client.put(f"/api/invoices/{autre.id}", json={"status": "cancelled"})
    assert annulee.json()["invoice_number"].startswith("PROV-")
    assert (await emettre(await creer("devis"))).invoice_number == f"DEV-{ANNEE}-001"
    assert (await etat(client))["choix_possible"]
    assert (await choisir(client, 999)).status_code == 200
    assert (await etat(client))["prochain"] == numero(999)
    assert not (await etat(client))["choix_possible"]
    assert (await choisir(client, 8)).status_code == 409
    assert (await lire(piece.id)).invoice_number == piece.invoice_number
    assert (await creer("devis")).invoice_number == f"DEV-{ANNEE}-002"
    assert (await emettre(piece)).invoice_number == numero(999)
    avoir = await _cree(client, piece.contact_id, "avoir", piece.id)
    assert (await _emet(client, avoir, paiement=True))["invoice_number"] == numero(1000)
    assert (await emettre(await creer())).invoice_number == numero(1001)
    assert (await choisir(client)).status_code == 409


@pytest.mark.parametrize("rang", [0, -1, 1.5, True, "12", None, 1_000_000_000])
async def test_choix_invalide_ne_verrouille_rien(client, rang):
    assert (await choisir(client, rang)).status_code == 422
    assert (await choisir(client, annee=ANNEE - 1)).status_code == 409
    assert (await choisir(client)).status_code == 200


@pytest.mark.parametrize("statut,genre,ref", [
    ("sent", "facture", "FACT-2019-031"), ("paid", "facture", "IMPORT-1"),
    ("cancelled", "avoir", "AV-2019-004"), ("partial", "facture", "IMP-22"),
    ("draft", "facture", "PROV-ancien"),
])
async def test_historique_meme_ancien_ou_sans_numero_standard(client, statut, genre, ref):
    piece = await creer()
    async with get_session_context() as session:
        ancienne = await session.get(Invoice, piece.id)
        ancienne.invoice_number = ref
        ancienne.status = statut
        if statut == "partial":
            ancienne.versements = json.dumps([["2019-01-03", 1200]])
        ancienne.document_type = genre
        ancienne.sent_at = datetime(2019, 1, 3) if statut == "draft" else None
        await session.commit()
    assert (await choisir(client)).status_code == 409
    assert not (await etat(client))["choix_possible"]
    assert (await lire(piece.id)).invoice_number == ref
    assert (await emettre(await creer())).invoice_number == numero(1)


async def test_un_brouillon_herite_ne_prime_pas_sur_la_reprise(client):
    piece = await creer()
    async with get_session_context() as session:
        ancienne = await session.get(Invoice, piece.id)
        ancienne.invoice_number = numero(9)
        await session.commit()
    assert (await choisir(client, 8)).status_code == 409
    assert (await choisir(client)).status_code == 200
    assert (await emettre(piece)).invoice_number == numero(42)


async def test_deux_choix_en_concurrence_un_seul_depart(client):
    reponses = await asyncio.gather(choisir(client, 32), choisir(client, 79))
    assert sorted(r.status_code for r in reponses) == [200, 409]
    rang = 32 if reponses[0].status_code == 200 else 79
    assert (await etat(client))["prochain"] == numero(rang)
    assert (await emettre(await creer())).invoice_number == numero(rang)


async def test_un_choix_ne_vaut_que_pour_son_annee(client):
    assert (await choisir(client)).status_code == 200
    async with get_session_context() as session:
        suivant = datetime(ANNEE, 12, 31, 23, 1, tzinfo=UTC)
        assert await invoices._generate_invoice_number(session, emission=suivant) == f"FACT-{ANNEE + 1}-001"


@pytest.mark.parametrize("voie", ["paiement", "statut"])
async def test_carte_de_statut_perimee_ne_consomme_rien(client, voie):
    piece = await creer()
    chemin = f"/api/invoices/{piece.id}"

    async def confirmer(rang):
        if voie == "paiement":
            return await client.patch(chemin + "/mark-paid", json={"numero_attendu": numero(rang)})
        return await client.put(chemin, json={"status": "sent", "numero_attendu": numero(rang)})

    assert (await choisir(client)).status_code == 200
    assert (await confirmer(1)).status_code == 409
    assert (await lire(piece.id)).status == "draft"
    assert (await lire(piece.id)).invoice_number == piece.invoice_number
    assert (await confirmer(42)).json()["invoice_number"] == numero(42)
    assert (await confirmer(42)).status_code == 409


async def test_ancienne_carte_du_mail_invalidee_puis_meme_numero_sur_le_papier(
    client, boite, monkeypatch, tmp_path,  # noqa: F811
):
    piece = await creer()
    fil, carte = await proposer(client, monkeypatch, piece)
    assert carte["arguments"]["_piece_ecran"]["nom"] == numero(1) + ".pdf"
    assert (await choisir(client)).status_code == 200
    assert "Aucun mail envoyé" in (await accord(client, fil, carte)).json()["result"]
    assert (await lire(piece.id)).status == "draft"
    boite.send_message.assert_not_called()
    fil, carte = await proposer(client, monkeypatch, piece)
    nom = numero(42) + ".pdf"
    assert carte["arguments"]["_piece_ecran"]["nom"] == nom
    papier = (await client.get(url(fil, carte))).content
    assert numero(42) in PdfReader(BytesIO(papier)).pages[0].extract_text()
    assert nom in (await accord(client, fil, carte)).json()["result"]
    assert (await lire(piece.id)).invoice_number == numero(42)
    assert (tmp_path / nom).read_bytes() == papier
    assert boite.send_message.await_args.args[0].attachments == [(nom, papier, "application/pdf")]


async def carte_numero(client, monkeypatch, demande=DEMANDE, rang=42):
    arguments = {"quoi": "facture", "geste": "modifier", "cible": "numerotation", "premier_numero": rang}
    _, cartes, _ = await _jouer(client, monkeypatch, demande, [
        outils((OUTIL, arguments)), flux_texte("Vérifie le premier numéro.")])
    return cartes.get(OUTIL)


async def test_de_la_demande_a_la_carte_puis_a_la_premiere_facture(client, monkeypatch):
    assert {"factures", "changement"} <= domaines_demandes([SimpleNamespace(role="user", content=DEMANDE)])
    texte = capacites_outils([OUTIL, "create_invoice", "search_invoices"])
    assert "aucun réglage ne permet" not in texte and "premier_numero" in texte
    avant = json.loads(await interroger(numerotation=True))
    assert avant["choix_possible"] and avant["prochain"] == numero(1)
    for accepter in (False, True):
        proposition = await carte_numero(client, monkeypatch)
        carte = proposition["confirmation"]
        vue = carte["arguments"]
        assert numero(1) in vue["avant"] and numero(42) in vue["apres"]
        assert "définitif" in vue["a_savoir"] and "aucune facture" in vue["a_savoir"].lower()
        assert (await etat(client))["choix_possible"]
        await accord(client, proposition["conversation_id"], carte, accepter)
        assert not (await client.get("/api/invoices")).json()
    apres = json.loads(await interroger(numerotation=True))
    assert not apres["choix_possible"] and apres["prochain"] == numero(42)
    assert (await emettre(await creer())).invoice_number == numero(42)
    assert not await carte_numero(client, monkeypatch)


@pytest.mark.parametrize("demande", [DEMANDE.replace("42", "43"), "Facture 42 € de livraison.",
                                      "Quel est le numéro de la facture 42 ?", "Ne commence pas mes factures au numéro 42."])
async def test_aucun_numero_invente_ou_pris_pour_un_prix(client, monkeypatch, demande):
    assert not await carte_numero(client, monkeypatch, demande)
    assert (await etat(client))["choix_possible"]


async def test_une_emission_entre_carte_et_clic_garde_sa_serie(client, monkeypatch):
    proposition = await carte_numero(client, monkeypatch)
    assert proposition
    assert (await emettre(await creer())).invoice_number == numero(1)
    retour = await accord(client, proposition["conversation_id"], proposition["confirmation"])
    assert retour.status_code == 200, retour.text
    assert "déjà" in retour.json()["result"]
    assert (await emettre(await creer())).invoice_number == numero(2)


def test_migration_et_demarrage_conservent_le_choix(tmp_path):
    fichier = Path(__file__).parents[1] / "src/backend/alembic/versions/c094numero.py"
    spec = importlib.util.spec_from_file_location("c094numero", fichier)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    moteur = create_engine(f"sqlite:///{tmp_path / 'depart.db'}")
    try:
        with moteur.begin() as conn, Operations.context(MigrationContext.configure(conn)):
            module.upgrade()
            module.downgrade()
            completer_le_schema_094(conn.connection)
            module.upgrade()
            conn.exec_driver_sql("INSERT INTO debut_facturation (id, annee, rang) VALUES (1, 2026, 42)")
            module.upgrade()
            with pytest.raises(RuntimeError, match="choix"):
                module.downgrade()
            assert conn.exec_driver_sql("SELECT annee, rang FROM debut_facturation").all() == [(2026, 42)]
    finally:
        moteur.dispose()


@pytest.mark.parametrize("demande", [
    "Commence une facture à 42 euros pour Estelle.",
    "Démarre ma facture à 42 € pour la pose.",
    "Ma première facture pour Noé, 42 € au forfait.",
    # Relecture du 28/12 : ces phrases interdisaient toute pièce, la garde lisait les mots et non les champs.
    "Fais les deux factures du chantier qui a commencé lundi : Zoé 42 €, Paul 30 €",
    "Prépare les factures du début du mois, 42 € pour Zoé",
    "C’est la première facture de Zoé, elle me donnera son numéro de TVA, 42 €",
])
async def test_la_creation_d_une_facture_reste_possible(demande):
    from app.services.brouillon_facture import preparer_dans_le_fil

    piece = {"document_type": "facture", "lines": [{"description": "Pose", "quantity": 1, "unit_price_ttc": 42, "tva_rate": 20}]}
    prets, refus = await preparer_dans_le_fil(piece, None, demande, None)
    assert refus is None and prets["lines"]
    for champ in ("premier_numero", "invoice_number"):
        assert "premier numéro" in (await preparer_dans_le_fil({**piece, champ: 42}, None, demande, None))[1]


@pytest.mark.parametrize("demande", [
    "Mets le premier numéro de facture à 42.",
    "Mes factures doivent commencer à 42.",
    "Commence la numérotation des factures à 42.",
    "Je veux démarrer à 42 pour mes factures.",
    f"Ma première facture doit porter le numéro FACT-{ANNEE}-042.",
])
async def test_un_choix_explicite_donne_la_meme_carte(client, monkeypatch, demande):
    proposition = await carte_numero(client, monkeypatch, demande)
    assert proposition
    carte = proposition["confirmation"]
    assert carte["arguments"]["apres"] == numero(42)
    await accord(client, proposition["conversation_id"], carte, False)
    assert (await etat(client))["choix_possible"]
