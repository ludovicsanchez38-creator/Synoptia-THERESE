"""0.93 (chasse) : importer le fichier de clients qu'une entreprise a vraiment.

Export d'un logiciel de devis, d'Outlook, tableur tenu à la main avec un titre au-dessus : seuls le nom et le
prénom passaient, et réimporter doublait les fiches. Données inventées.
"""

import csv
import io

import openpyxl
import pytest
from app.models.entities import Contact
from app.services.crm_import import CRMImportService
from sqlmodel import select

LOGICIEL = [
    ["Code client", "Raison sociale", "Civilité", "Nom", "Prénom", "Adresse 1", "Adresse 2", "Code postal", "Ville", "Tél. fixe", "Portable",
     "Adresse mail", "Adresse de livraison", "Observations"],
    ["C001", "SARL Teyssier", "M.", "Teyssier", "Alain", "9 place du Marché", "", "04300", "Forcalquier", "04 92 00 11 22", "06 11 22 33 44",
     "contact@teyssier.test", "ZA Nord", ""],
    ["C002", "", "Mme", "Lafont", "Odile", "12 rue Haute", "Bât. B", "04100", "Manosque", "", "06 55 44 33 22", "", "", "Portail vert"],
    ["C003", "SCI du Verdon", "", "", "", "ZA Les Iscles", "", "4700", "Oraison", "492001133", "", "", "", ""],
]


def _csv(lignes, separateur=";", encodage="cp1252"):
    tampon = io.StringIO()
    csv.writer(tampon, delimiter=separateur).writerows(lignes)
    return tampon.getvalue().encode(encodage)


async def _importer(session, contenu, nom="clients.csv"):
    bilan = await CRMImportService(session).import_contacts(contenu, filename=nom)
    fiches = (await session.execute(select(Contact))).scalars().all()
    return bilan, {fiche.last_name or fiche.company: fiche for fiche in fiches}


async def test_l_export_d_un_logiciel_passe_en_entier(db_session):
    bilan, fiches = await _importer(db_session, _csv(LOGICIEL))
    assert (bilan.created, bilan.skipped, bilan.errors) == (3, 0, [])
    alain, odile, sci = fiches["Teyssier"], fiches["Lafont"], fiches["SCI du Verdon"]
    assert (alain.company, alain.address, alain.email) == ("SARL Teyssier", "9 place du Marché, 04300 Forcalquier", "contact@teyssier.test")
    assert alain.phone == "04 92 00 11 22" and "06 11 22 33 44" in alain.notes, "le second téléphone ne se perd pas"
    assert (odile.first_name, odile.address, odile.phone, odile.notes) == ("Odile", "12 rue Haute, Bât. B, 04100 Manosque", "06 55 44 33 22", "Portail vert\nCode client : C002\nCivilité : Mme")
    assert (sci.address, sci.phone) == ("ZA Les Iscles, 04700 Oraison", "04 92 00 11 33"), "les zéros perdus par le tableur reviennent"


async def test_un_classeur_titre_et_ses_nombres(db_session):
    classeur = openpyxl.Workbook()
    for ligne in (["MES CLIENTS 2026"], [], ["Client", "Contact", "Adresse", "CP", "Ville", "Téléphone", "Mail"],
                  ["Garage Mistral", "Paul Giraud", "3 route de Sisteron", 4200, "Sisteron", 492112233, "paul@garage.test"],
                  ["Mme Chabaud", None, "8 rue des Lices", 4100, "Manosque", 612345678, None]):
        classeur.active.append(ligne)
    tampon = io.BytesIO()
    classeur.save(tampon)
    apercu = await CRMImportService(db_session).preview_contacts(tampon.getvalue(), filename="clients.xlsx")
    assert apercu.can_import and apercu.total_rows == 2
    assert apercu.column_mapping["CP"] == apercu.column_mapping["Ville"] == "address" and apercu.column_mapping["Mail"] == "email"
    bilan, fiches = await _importer(db_session, tampon.getvalue(), "clients.xlsx")
    assert bilan.created == 2
    assert (fiches["Paul Giraud"].company, fiches["Paul Giraud"].address) == ("Garage Mistral", "3 route de Sisteron, 04200 Sisteron")
    assert (fiches["Chabaud"].company, fiches["Chabaud"].phone) == (None, "06 12 34 56 78")


async def test_l_export_d_outlook(db_session):
    contenu = _csv([["Prénom", "Nom de famille", "Société", "Adresse de messagerie", "Téléphone mobile", "Rue (bureau)", "Code postal (bureau)", "Ville (bureau)"],
                    ["Inès", "Marchal", "Marchal Peinture", "ines@marchal.test", "+33 6 12 00 00 01", "5 impasse des Oliviers", "04100", "Manosque"]], ",", "utf-8-sig")
    _, fiches = await _importer(db_session, contenu)
    ines = fiches["Marchal"]
    assert (ines.first_name, ines.company, ines.email, ines.phone, ines.address) == (
        "Inès", "Marchal Peinture", "ines@marchal.test", "+33 6 12 00 00 01", "5 impasse des Oliviers, 04100 Manosque")


async def test_reimporter_complete_les_fiches_au_lieu_de_les_doubler(db_session):
    await _importer(db_session, _csv(LOGICIEL))
    corrige = [LOGICIEL[0], *[list(ligne) for ligne in LOGICIEL[1:]]]
    corrige[2][11] = "odile@lafont.test"
    corrige[1][5] = ""
    bilan, fiches = await _importer(db_session, _csv(corrige))
    assert (bilan.created, bilan.updated) == (0, 3) and len(fiches) == 3
    assert fiches["Lafont"].email == "odile@lafont.test"
    assert fiches["SCI du Verdon"].address == "ZA Les Iscles, 04700 Oraison"


async def test_deux_homonymes_du_meme_fichier_restent_deux_clients(db_session):
    lignes = [["Nom", "Prénom", "Ville", "Adresse"], ["Martin", "Jean", "Manosque", "1 rue A"], ["Martin", "Jean", "Volx", "2 rue B"]]
    bilan, _ = await _importer(db_session, _csv(lignes))
    assert bilan.created == 2
    bilan, _ = await _importer(db_session, _csv(lignes))
    # 0.94 : chacun se reconnaît à son adresse, au lieu d'être laissé de côté.
    assert (bilan.created, bilan.updated, bilan.skipped, bilan.errors) == (0, 2, 0, [])
    bilan, _ = await _importer(db_session, _csv([["Nom", "Prénom", "Mail"], ["Martin", "Jean", "jean@exemple.test"]]))
    assert (bilan.created, bilan.updated, bilan.skipped) == (0, 0, 1) and "Plusieurs fiches" in bilan.errors[0].message


@pytest.mark.parametrize("entete", ["Fax", "Site internet", "SIRET", "Code client", "Adresse de livraison", "Montant"])
async def test_ce_qui_n_est_pas_une_coordonnee_reste_dans_les_notes(db_session, entete):
    apercu = await CRMImportService(db_session).preview_contacts(_csv([["Nom", entete], ["Rolland", "x"]]), filename="c.csv")
    assert apercu.column_mapping[entete] == "notes"
    assert apercu.sample_rows == [{"last_name": "Rolland", "notes": f"{entete} : x"}]
