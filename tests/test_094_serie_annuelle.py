"""j-factures-021. Un numéro de départ par année civile de Paris, sur la carte et en base."""

import json
from datetime import UTC, datetime

import pytest
from app.models.database import get_session_context
from app.models.entities import Invoice
from app.routers import invoices
from app.services import civil_time, invoice_status

from tests.test_094_paiements import interroger
from tests.test_094_pdf_au_mail import accord, creer, emettre, lire
from tests.test_094_premier_numero import ANNEE, carte_numero, choisir, etat, numero


def horloge(monkeypatch, instant):
    class Horloge(datetime):
        @classmethod
        def now(cls, tz=None):
            return instant.astimezone(tz) if tz else instant.replace(tzinfo=None)

    monkeypatch.setattr(invoices, "datetime", Horloge)
    monkeypatch.setattr(civil_time, "datetime", Horloge)
    monkeypatch.setattr(invoice_status, "datetime", Horloge)


@pytest.mark.parametrize("avec_emission", [False, True])
async def test_minuit_a_paris_rouvre_un_seul_choix_sans_oublier_le_premier(client, monkeypatch, avec_emission):
    veille = datetime(ANNEE, 12, 31, 22, 59, tzinfo=UTC)
    horloge(monkeypatch, veille)
    assert (await choisir(client)).status_code == 200
    if avec_emission:
        ancienne = await emettre(await creer())
        assert ancienne.invoice_number == numero(42)
    assert not (await etat(client))["choix_possible"]
    horloge(monkeypatch, veille.replace(hour=23, minute=0))
    an = ANNEE + 1
    serie = await etat(client)
    assert serie["premiere_emission"] and serie["choix_possible"]
    assert serie["prochain"] == f"FACT-{an}-001"
    assert (await choisir(client, 17)).status_code == 409
    assert (await choisir(client, 17, an)).status_code == 200
    assert (await choisir(client, 18, an)).status_code == 409
    assert (await emettre(await creer())).invoice_number == f"FACT-{an}-017"
    assert (await emettre(await creer())).invoice_number == f"FACT-{an}-018"
    if avec_emission:
        assert (await lire(ancienne.id)).invoice_number == numero(42)
    horloge(monkeypatch, veille)
    assert not (await etat(client))["choix_possible"]
    assert (await etat(client))["prochain"] == numero(43 if avec_emission else 42)


@pytest.mark.parametrize("genre,statut,ref", [
    ("facture", "paid", "IMPORT-1"), ("avoir", "cancelled", "AV-2019-001"),
    ("facture", "sent", "FACT-2019-042"), ("facture", "draft", "PROV-archive"),
])
async def test_la_date_imprimee_des_pieces_anciennes_libere_la_nouvelle_annee(client, genre, statut, ref):
    piece = await creer()
    async with get_session_context() as session:
        archive = await session.get(Invoice, piece.id)
        archive.issue_date = datetime(2019, 1, 3)
        archive.invoice_number = ref
        archive.document_type = genre
        archive.status = statut
        archive.sent_at = datetime(2019, 1, 4)
        await session.commit()
    assert (await choisir(client)).status_code == 200
    assert (await emettre(await creer())).invoice_number == numero(42)
    assert (await lire(piece.id)).invoice_number == ref


async def test_carte_de_decembre_refusee_en_janvier(client, monkeypatch):
    demande = f"Commence mes factures au numéro 42 pour {ANNEE}."
    proposition = await carte_numero(client, monkeypatch, demande)
    assert proposition
    carte = proposition["confirmation"]
    assert str(ANNEE) in carte["arguments"]["a_savoir"]
    assert json.loads(await interroger(numerotation=True))["annee"] == ANNEE
    horloge(monkeypatch, datetime(ANNEE, 12, 31, 23, 0, tzinfo=UTC))
    resultat = await accord(client, proposition["conversation_id"], carte)
    assert "année a changé" in resultat.json()["result"]
    assert (await etat(client))["choix_possible"]
    assert not await carte_numero(client, monkeypatch, demande)
    assert (await emettre(await creer())).invoice_number == f"FACT-{ANNEE + 1}-001"
    assert (await choisir(client, 42, ANNEE + 1)).status_code == 409


@pytest.mark.parametrize("demarrage", [False, True])
def test_migration_des_choix_uniques_et_retour_protege(tmp_path, demarrage):
    import importlib.util
    from pathlib import Path

    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from app.models.database import completer_le_schema_094
    from sqlalchemy import create_engine
    from sqlalchemy.exc import IntegrityError

    moteur = create_engine(f"sqlite:///{tmp_path / 'series.db'}")
    try:
        with moteur.begin() as conn, Operations.context(MigrationContext.configure(conn)):
            requete = conn.exec_driver_sql
            modules = []
            for nom in ("c094numero", "c094annee"):
                fichier = Path(__file__).parents[1] / f"src/backend/alembic/versions/{nom}.py"
                spec = importlib.util.spec_from_file_location(nom, fichier)
                module = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(module)
                modules.append(module)
            initiale, annuelle = modules
            initiale.upgrade()
            requete("INSERT INTO debut_facturation (id, annee, rang) VALUES (1, 2026, 42)")
            if demarrage:
                completer_le_schema_094(conn.connection)
            else:
                annuelle.upgrade()
            assert requete("SELECT annee, rang FROM series_facturation").all() == [(2026, 42)]
            requete("INSERT INTO series_facturation (annee, rang) VALUES (2027, 17)")
            annuelle.upgrade()
            completer_le_schema_094(conn.connection)
            with pytest.raises(IntegrityError):
                requete("INSERT INTO series_facturation (annee, rang) VALUES (2026, 43)")
            with pytest.raises(RuntimeError, match="choix"):
                annuelle.downgrade()
            assert requete("SELECT annee, rang FROM series_facturation ORDER BY annee").all() == [(2026, 42), (2027, 17)]
    finally:
        moteur.dispose()


@pytest.mark.parametrize("demande", [
    "Je change de logiciel. Commence mes factures au numéro 42.",
    f"Pour {ANNEE}, la série de mes factures s’ouvre au 042.",
    f"Reprends la suite de l’ancien logiciel à FACT-{ANNEE}-042 pour la facturation.",
    f"42, voilà le départ à donner à mes factures en {ANNEE}.",
])
async def test_meme_carte_datee_apres_une_annee_deja_facturee(client, monkeypatch, demande):
    horloge(monkeypatch, datetime(ANNEE - 1, 6, 1, tzinfo=UTC))
    assert (await choisir(client, 13, ANNEE - 1)).status_code == 200
    ancienne = await emettre(await creer())
    horloge(monkeypatch, datetime(ANNEE, 1, 1, tzinfo=UTC))
    proposition = await carte_numero(client, monkeypatch, demande)
    assert proposition
    carte = proposition["confirmation"]
    assert f"Choix définitif pour {ANNEE}" in carte["arguments"]["a_savoir"]
    assert carte["arguments"]["apres"] == numero(42)
    assert (await etat(client))["choix_possible"]
    await accord(client, proposition["conversation_id"], carte)
    assert (await emettre(await creer())).invoice_number == numero(42)
    assert (await lire(ancienne.id)).invoice_number == f"FACT-{ANNEE - 1}-013"


@pytest.mark.parametrize("demande", [
    f"Commence les factures à 42 en {ANNEE + 1}.",
    f"Premier numéro de facture FACT-{ANNEE - 1}-042.",
    f"Commence mes factures au numéro 42,50 en {ANNEE}.",
    f"Premier numéro de facture en {ANNEE}, 42 € de livraison.",
])
async def test_le_numero_ne_vient_pas_d_une_autre_annee_ni_d_un_prix(client, monkeypatch, demande):
    assert not await carte_numero(client, monkeypatch, demande)
    assert (await etat(client))["choix_possible"]


@pytest.mark.parametrize("demande", [
    "Ma dernière facture portait le numéro 42.",
    "Ne commence surtout pas mes factures au numéro 42.",
    "Mon premier numéro de facture est déjà pris, le dernier était le 42.",
    "Facture 42 CHF de transport.",
])
async def test_un_ancien_numero_un_refus_ou_un_prix_ne_fixe_pas_la_serie(client, monkeypatch, demande):
    assert not await carte_numero(client, monkeypatch, demande)
    assert (await etat(client))["choix_possible"]


async def test_le_recit_ne_fixe_pas_le_rang_de_la_nouvelle_serie(client, monkeypatch):
    demande = f"Je n’ai pas gardé l’ancien outil. Pour {ANNEE}, ouvre la série des factures à 42."
    proposition = await carte_numero(client, monkeypatch, demande)
    assert proposition["confirmation"]["arguments"]["apres"] == numero(42)
    assert (await etat(client))["choix_possible"]
