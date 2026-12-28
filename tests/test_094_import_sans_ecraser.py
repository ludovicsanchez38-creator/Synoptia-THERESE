"""Importer son fichier de clients ne remplace personne par quelqu'un d'autre.

Relecture du 28/12/2026 : Anne et Paul Martin, une adresse mail pour deux. Paul écrasait Anne, et la facture
d'Anne passait à son nom, sous un bilan « 2 mis à jour ». Données inventées.
"""

import csv
import io
from datetime import datetime

import pytest
from app.models.entities import Contact, Invoice
from app.services.crm_import import CRMImportService
from app.services.import_clients import rapprocher
from app.services.memory_tools import _find_existing_contact
from sqlmodel import select

ENTETE = ["Prénom", "Nom", "Mail", "Portable", "Adresse", "CP", "Ville"]
ANNE = ["Anne", "Martin", "famille.martin@exemple.test", "06 11 11 11 11", "1 rue Haute", "04100", "Manosque"]
PAUL = ["Paul", "Martin", "famille.martin@exemple.test", "06 22 22 22 22", "1 rue Haute", "04100", "Manosque"]


async def importer(session, *lignes, entete=ENTETE):
    tampon = io.StringIO()
    csv.writer(tampon, delimiter=";").writerows([entete, *lignes])
    bilan = await CRMImportService(session).import_contacts(tampon.getvalue().encode("utf-8-sig"), filename="clients.csv")
    session.expire_all()
    fiches = (await session.execute(select(Contact))).scalars().all()
    return bilan, {f.id: f for f in fiches}


async def ranger_fiches(session, *fiches):
    session.add_all(fiches)
    await session.commit()


@pytest.mark.parametrize("lignes", [(ANNE, PAUL), (PAUL, ANNE), (PAUL,)])
async def test_un_couple_reste_deux_personnes(db_session, lignes):
    await ranger_fiches(db_session, Contact(id="anne", first_name="Anne", last_name="Martin", email="Famille.Martin@exemple.test", phone="06 11 11 11 11"),
                        Invoice(invoice_number="FACT-2026-004", contact_id="anne", document_type="facture", status="sent", due_date=datetime(2027, 1, 31)))
    bilan, fiches = await importer(db_session, *lignes)
    assert (fiches["anne"].first_name, fiches["anne"].phone) == ("Anne", "06 11 11 11 11"), "sa facture reste à son nom"
    assert sorted(f.first_name for f in fiches.values()) == ["Anne", "Paul"] and bilan.created == 1
    assert "Paul Martin a sa propre fiche" in bilan.errors[0].message and "Anne Martin" in bilan.errors[0].message
    bilan, fiches = await importer(db_session, *lignes)
    assert len(fiches) == 2 and (bilan.created, bilan.updated, bilan.errors) == (0, len(lignes), [])


async def test_deux_immeubles_chez_le_meme_syndic(db_session):
    entete = ["Client", "Mail", "Portable", "Ville"]
    lilas, roses = ["Résidence Les Lilas", "gestion@syndic.test", "04 92 00 00 01", "Manosque"], ["Résidence Les Roses", "gestion@syndic.test", "04 92 00 00 02", "Volx"]
    assert (await importer(db_session, lilas, roses, entete=entete))[0].created == 2
    bilan, fiches = await importer(db_session, lilas, [*roses[:2], "04 92 99 99 99", "Volx"], entete=entete)
    assert (bilan.created, bilan.updated, bilan.skipped) == (0, 2, 0)
    assert {f.company: f.phone for f in fiches.values()} == {"Résidence Les Lilas": "04 92 00 00 01", "Résidence Les Roses": "04 92 99 99 99"}


async def test_un_homonyme_n_efface_pas_l_autre(db_session):
    await ranger_fiches(db_session, Contact(id="jean", first_name="Jean", last_name="Martin", phone="06 11 11 11 11", address="1 rue Haute, 04100 Manosque"))
    volx = ["Jean", "Martin", "", "06 22 22 22 22", "2 chemin Bas", "04130", "Volx"]
    bilan, fiches = await importer(db_session, volx)
    assert len(fiches) == 2 and fiches["jean"].phone == "06 11 11 11 11" and "autre téléphone" in bilan.errors[0].message
    bilan, fiches = await importer(db_session, volx)
    assert len(fiches) == 2 and (bilan.created, bilan.updated) == (0, 1), "réimporté, il ne se double pas"


@pytest.mark.parametrize("ligne", [
    ["Jean", "Martin", "", "06 11 11 11 11", "2 chemin Bas", "04130", "Volx"], ["Jean", "Martin", "jean@exemple.test", "", "", "", ""],
    ["JEAN", "MARTIN", "", "0611111111", "1 rue Haute", "04100", "MANOSQUE"], ["Martin", "Jean", "", "+33 6 11 11 11 11", "", "", ""],
])
async def test_la_meme_personne_se_complete(db_session, ligne):
    """Il a déménagé, le tableur écrit en capitales, ou les colonnes sont inversées : une seule fiche."""
    await ranger_fiches(db_session, Contact(id="jean", first_name="Jean", last_name="Martin", phone="06 11 11 11 11", address="1 rue Haute, 04100 Manosque"))
    bilan, fiches = await importer(db_session, ligne)
    assert list(fiches) == ["jean"] and (bilan.created, bilan.updated, bilan.errors) == (0, 1, [])


@pytest.mark.parametrize("nom", ["Delorme", "Dupont"])
async def test_un_nom_corrige_se_corrige_et_se_dit(db_session, nom):
    """La faute de frappe, ou le mariage : même prénom, même adresse. Une seule fiche, et le bilan le dit."""
    await ranger_fiches(db_session, Contact(id="anne", first_name="Anne", last_name="Delrome", email="anne@exemple.test"))
    bilan, fiches = await importer(db_session, ["Anne", nom, "anne@exemple.test", "", "", "", ""])
    assert list(fiches) == ["anne"] and fiches["anne"].last_name == nom
    assert f"Anne Delrome s’appelle maintenant Anne {nom}" in bilan.errors[0].message


async def test_deux_collegues_de_meme_prenom_restent_deux(db_session):
    await ranger_fiches(db_session, Contact(id="blanc", first_name="Marie", last_name="Blanc", email="contact@cabinet.test"))
    lignes = [["Marie", nom, "contact@cabinet.test", "", "", "", ""] for nom in ("Noir", "Blanc")]
    _, fiches = await importer(db_session, *lignes)
    assert fiches["blanc"].last_name == "Blanc" and sorted(f.last_name for f in fiches.values()) == ["Blanc", "Noir"]


async def test_l_entreprise_deja_la_recoit_sa_personne(db_session):
    await ranger_fiches(db_session, Contact(id="garage", company="Garage Mistral", email="contact@mistral.test"))
    _, fiches = await importer(db_session, ["Paul", "Giraud", "contact@mistral.test", "", "", "", ""])
    assert list(fiches) == ["garage"] and fiches["garage"].last_name == "Giraud" and fiches["garage"].company == "Garage Mistral"


async def test_deux_lignes_ne_prennent_pas_la_meme_fiche(db_session):
    fiche = Contact(id="martin", last_name="Martin", email="martin@exemple.test")
    exacte, autre = {"last_name": "Martin", "email": "martin@exemple.test"}, {"first_name": "Léo", "last_name": "Martin", "email": "martin@exemple.test"}
    (justes, _), (restantes, note) = rapprocher([exacte, autre], [fiche])
    assert justes == [fiche] and restantes == [] and "Léo Martin a sa propre fiche" in note


@pytest.mark.parametrize(("prenom", "nom", "trouvee"), [("Paul", "Martin", False), ("Anne", "Martin", True), ("Ane", "Martin", True), ("A", "Martin", True),
                                                          ("", "Martin", True), ("Anne", "Martin-Roy", True), ("Anne Marie", "Martin", True)])
async def test_depuis_la_conversation_aussi(db_session, prenom, nom, trouvee):
    """« Crée la fiche de Paul Martin », même adresse que sa femme : son devis partait sur la fiche d'Anne."""
    await ranger_fiches(db_session, Contact(id="anne", first_name="Anne", last_name="Martin", email="famille.martin@exemple.test"))
    existante = await _find_existing_contact(db_session, prenom, nom, "famille.martin@exemple.test", scope="global")
    assert (isinstance(existante, Contact) and existante.id == "anne") is trouvee
