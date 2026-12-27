"""j-factures-004. Coordonnées d'exemple du registre SWIFT, aucune banque appelée."""

import importlib.util
import sqlite3
from contextlib import closing
from io import BytesIO
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from app.models.database import completer_le_schema_094, get_session_context
from app.models.entities import Invoice
from app.models.schemas import UserProfileUpdate
from app.routers import invoices
from app.services import user_profile
from app.services.encryption import is_value_encrypted
from pypdf import PdfReader
from sqlalchemy import create_engine

from tests.test_094_corriger_brouillon import pdf
from tests.test_094_logo_pdf import _image
from tests.test_094_paiements import interroger, verser
from tests.test_094_pdf_au_mail import (  # noqa: F401
    accord,
    boite,
    creer,
    emettre,
    lire,
    proposer,
    url,
)

PROFIL = "/api/config/profile"
IDENTITE = {"name": "Inès Exemple", "address": "Lyon", "siret": "99988877900009", "legal_form": "EI"}
FR = "FR1420041010050500013M02606"
PAPIER = "FR14 2004 1010 0505 0001 3M02 606"
BE = "BE68539007547034"


async def enregistrer(client, **champs):
    reponse = await client.post(PROFIL, json={**IDENTITE, **champs})
    assert reponse.status_code == 200
    return reponse.json()


async def test_saisie_relecture_import_et_retrait_explicite(client, tmp_path, caplog):
    saisie = "  fr14\u00a02004\u202f1010 0505 0001 3m02 606\n"
    assert (await enregistrer(client, iban=saisie))["iban"] == FR
    user_profile.set_cached_profile(None)
    assert (await client.get(PROFIL)).json()["iban"] == FR
    profil = user_profile.get_cached_profile()
    assert FR not in profil.format_for_llm() + profil.format_brief() + repr(profil) + repr(UserProfileUpdate(name="Inès", iban=FR))
    assert (await enregistrer(client, nickname="Nina"))["iban"] == FR
    fichier = tmp_path / "THERESE.md"
    fichier.write_text("**Owner** : Inès Exemple\n", encoding="utf-8")
    async with get_session_context() as session:
        assert (await user_profile.import_from_claude_md(session, str(fichier))).iban == FR
    assert (await enregistrer(client, iban=BE))["iban"] == BE
    assert not (await enregistrer(client, iban=""))["iban"]
    user_profile.set_cached_profile(None)
    assert not (await client.get(PROFIL)).json()["iban"]
    assert FR not in caplog.text and BE not in caplog.text


@pytest.mark.parametrize("saisie", [
    FR[:-1] + "7", FR[:-1], FR + "0", FR + "!", "RIB " + PAPIER, FR.replace("M", "Μ"),
    FR.replace("0", "０"), "FR1A" + FR[4:], "FR14-2004-1010-0505-0001-3M02-606", " " * 3,
    "ZZ20" + FR[4:], "FR14" + "0" * 800, "DE89370400440532013001",
], ids=["cle", "court", "long", "suffixe", "prefixe", "lettre-grecque", "chiffre-large", "entete",
        "tirets", "espaces-seuls", "pays", "collage", "allemand"])
async def test_un_refus_ne_renvoie_aucune_coordonnee_et_ne_change_rien(client, saisie, caplog):
    avant = await enregistrer(client, iban=BE)
    refus = await client.post(PROFIL, json={"name": "Autre", "iban": saisie})
    assert refus.status_code == 400
    assert "IBAN" in refus.json()["message"] and saisie not in refus.text
    assert all(saisie not in message and BE not in message for message in caplog.messages)
    assert (await client.get(PROFIL)).json() == avant


@pytest.mark.parametrize("genre", ["facture", "devis", "avoir"])
async def test_le_pdf_et_ses_donnees_limitent_le_compte_aux_factures(client, monkeypatch, tmp_path, genre):
    monkeypatch.setattr(invoices, "_get_invoice_output_dir", AsyncMock(return_value=str(tmp_path)))
    await enregistrer(client, iban=FR, logo=_image("navy"))
    origine = await emettre(await creer()) if genre == "avoir" else None
    if origine:
        reponse = await client.post(f"/api/invoices/{origine.id}/convert", json={"target_type": "avoir"})
        assert reponse.status_code == 200, reponse.text
        identifiant = reponse.json()["id"]
    else:
        identifiant = (await creer(genre)).id
    user_profile.set_cached_profile(None)
    texte = await pdf(identifiant)
    async with get_session_context() as session:
        piece = await invoices._get_invoice_with_lines(session, identifiant)
        donnees = await invoices._donnees_du_pdf(session, piece)
    if genre == "facture":
        assert texte.count(PAPIER) == 1 and "Règlement" in texte
        assert donnees["user_profile"]["iban"] == FR
        assert all(mot in texte for mot in ("460,00", "TVA à 10,0 % 20,00", "TVA à 20,0 % 40,00"))
        assert len(PdfReader(next(tmp_path.glob("*.pdf"))).pages[0].images) == 1
    else:
        assert "IBAN" not in texte and PAPIER not in texte
        assert FR not in repr(donnees) and "iban" not in donnees["user_profile"]


@pytest.mark.parametrize("voie", ["statut", "paiement"])
async def test_iban_fige_meme_si_le_premier_pdf_attend(client, monkeypatch, tmp_path, voie):
    monkeypatch.setattr(invoices, "_get_invoice_output_dir", AsyncMock(return_value=str(tmp_path)))
    await enregistrer(client, iban=FR)
    piece = await creer()
    if voie == "statut":
        await emettre(piece)
    else:
        assert (await client.patch(f"/api/invoices/{piece.id}/mark-paid", json={})).status_code == 200
    await enregistrer(client, iban=BE)
    async with get_session_context() as session:
        facture = await session.get(Invoice, piece.id)
        assert is_value_encrypted(facture.iban_emission)
        assert FR not in repr(facture) and "iban_emission" not in facture.model_dump()
    assert "iban" not in (await client.get(f"/api/invoices/{piece.id}")).text
    assert FR not in str(await interroger())
    assert PAPIER in await pdf(piece.id)
    assert "BE68 5390 0754 7034" in await pdf((await creer()).id)


@pytest.mark.parametrize("archive", [False, True])
async def test_aucun_ajout_retroactif_sur_une_facture_sans_iban(client, monkeypatch, tmp_path, archive):
    monkeypatch.setattr(invoices, "_get_invoice_output_dir", AsyncMock(return_value=str(tmp_path)))
    await enregistrer(client)
    facture = await emettre(await creer())
    if archive:
        assert "IBAN" not in await pdf(facture.id)
    await enregistrer(client, iban=FR)
    assert (await verser(client, facture, 100)).status_code == 200
    texte = await pdf(facture.id)
    assert "IBAN" not in texte and "360,00" in texte


async def test_au_clic_un_changement_bloque_puis_le_pdf_accepte_reste_identique(client, boite, monkeypatch, tmp_path):  # noqa: F811
    monkeypatch.setattr(invoices, "get_cached_profile", user_profile.get_cached_profile)
    await enregistrer(client, iban=BE, logo=_image("navy"))
    facture = await creer()
    fil, carte = await proposer(client, monkeypatch, facture)
    await enregistrer(client, iban=FR)
    assert "Aucun mail envoyé" in (await accord(client, fil, carte)).json()["result"]
    assert (await lire(facture.id)).status == "draft"
    boite.send_message.assert_not_called()
    fil, carte = await proposer(client, monkeypatch, facture)
    assert FR not in str(carte) and PAPIER not in str(carte)
    apercu = (await client.get(url(fil, carte))).content
    assert PAPIER in PdfReader(BytesIO(apercu)).pages[0].extract_text()
    retour = await accord(client, fil, carte)
    assert FR not in retour.text and PAPIER not in retour.text
    assert boite.send_message.await_args.args[0].attachments[0][1] == apercu
    archive = tmp_path / carte["arguments"]["_piece_ecran"]["nom"]
    await enregistrer(client, iban="")
    assert (await verser(client, facture, 120.35)).status_code == 200
    edition = await pdf(facture.id)
    assert "339,65" in edition and PAPIER in edition and "460,00" in edition
    assert archive.read_bytes() == apercu
    preuve = invoices._preuve_pdf(archive).read_text(encoding="utf-8")
    assert FR not in preuve and PAPIER not in preuve


def test_la_migration_ne_devine_aucun_compte_pour_les_anciennes_factures(tmp_path):
    fichier = Path(__file__).parents[1] / "src/backend/alembic/versions/c094iban.py"
    spec = importlib.util.spec_from_file_location("c094iban", fichier)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    base = tmp_path / "ancienne.db"
    moteur = create_engine(f"sqlite:///{base}")
    try:
        with moteur.begin() as conn, Operations.context(MigrationContext.configure(conn)):
            conn.exec_driver_sql("CREATE TABLE invoices (id TEXT PRIMARY KEY, versements TEXT)")
            conn.exec_driver_sql("INSERT INTO invoices VALUES ('ancienne', '[]')")
            migration.upgrade()
            migration.upgrade()
            assert conn.exec_driver_sql("SELECT id, versements, iban_emission FROM invoices").all() == [("ancienne", "[]", None)]
            conn.exec_driver_sql("UPDATE invoices SET iban_emission = 'copie'")
            with pytest.raises(RuntimeError, match="IBAN"):
                migration.downgrade()
            conn.exec_driver_sql("UPDATE invoices SET iban_emission = NULL")
            migration.downgrade()
            assert conn.exec_driver_sql("SELECT * FROM invoices").all() == [("ancienne", "[]")]
        with closing(sqlite3.connect(base)) as ancien:
            completer_le_schema_094(ancien)
            completer_le_schema_094(ancien)
            assert ancien.execute("SELECT id, versements, iban_emission FROM invoices").fetchall() == [("ancienne", "[]", None)]
    finally:
        moteur.dispose()

@pytest.mark.parametrize(("pays", "compte"), [
    ("FR", "A0041010050500013M02606"), ("FR", "20041010050500013M0260B"),
    ("BE", "53900754703A"), ("DE", "37040044053201300"), ("XX", "539007547034"),
])
async def test_meme_avec_une_cle_juste_le_format_national_est_requis(client, pays, compte):
    chiffres = "".join(str(int(c, 36)) for c in compte + pays + "00")
    valeur = pays + f"{98 - int(chiffres) % 97:02}" + compte
    reponse = await client.post(PROFIL, json={**IDENTITE, "iban": valeur})
    assert reponse.status_code == 400
    assert valeur not in reponse.text and "IBAN" in reponse.text


async def test_le_devis_au_mail_ne_depend_pas_du_compte(client, boite, monkeypatch):  # noqa: F811
    monkeypatch.setattr(invoices, "get_cached_profile", user_profile.get_cached_profile)
    await enregistrer(client, iban=FR)
    devis = await creer("devis")
    fil, carte = await proposer(client, monkeypatch, devis)
    apercu = (await client.get(url(fil, carte))).content
    texte = PdfReader(BytesIO(apercu)).pages[0].extract_text()
    assert "IBAN" not in texte and PAPIER not in texte
    await enregistrer(client, iban=BE)
    assert "E-mail envoyé" in (await accord(client, fil, carte)).json()["result"]
    assert boite.send_message.await_args.args[0].attachments[0][1] == apercu


async def test_un_compte_fige_illisible_ne_cede_pas_la_place_au_nouveau(client, monkeypatch, tmp_path):
    monkeypatch.setattr(invoices, "_get_invoice_output_dir", AsyncMock(return_value=str(tmp_path)))
    await enregistrer(client, iban=FR)
    facture = await emettre(await creer())
    await enregistrer(client, iban=BE)
    async with get_session_context() as session:
        emise = await session.get(Invoice, facture.id)
        emise.iban_emission = "illisible"
        await session.commit()
    reponse = await client.get(f"/api/invoices/{facture.id}/pdf")
    assert reponse.status_code == 409 and "IBAN" in reponse.text
    assert FR not in reponse.text and BE not in reponse.text
    assert not list(tmp_path.glob("*.pdf"))


async def test_un_cache_ancien_ne_dicte_pas_le_compte_du_mail(client, boite, monkeypatch):  # noqa: F811
    monkeypatch.setattr(invoices, "get_cached_profile", user_profile.get_cached_profile)
    await enregistrer(client, iban=BE)
    ancien = user_profile.get_cached_profile()
    piece = await creer()
    fil, carte = await proposer(client, monkeypatch, piece)
    await enregistrer(client, iban=FR)
    user_profile.set_cached_profile(ancien)
    assert "Aucun mail envoyé" in (await accord(client, fil, carte)).json()["result"]
    assert (await lire(piece.id)).status == "draft"
    boite.send_message.assert_not_called()
    user_profile.set_cached_profile(ancien)
    assert PAPIER in await pdf(piece.id)


async def test_deux_taux_un_versement_et_le_compte_tiennent_sur_la_facture_courte(client, monkeypatch, tmp_path):
    monkeypatch.setattr(invoices, "_get_invoice_output_dir", AsyncMock(return_value=str(tmp_path)))
    await enregistrer(client, iban=FR, logo=_image("navy"))
    piece = await emettre(await creer())
    assert (await verser(client, piece, 120.35)).status_code == 200
    reponse = await client.get(f"/api/invoices/{piece.id}/pdf")
    pages = PdfReader(reponse.json()["pdf_path"]).pages
    assert len(pages) == 1
    texte = " ".join(pages[0].extract_text().split())
    assert all(mot in texte for mot in (PAPIER, "Reste dû 339,65", "CONDITIONS DE PAIEMENT", "Mentions légales"))
