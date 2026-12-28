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


async def test_un_nom_seul_ne_se_double_pas(db_session):
    """Un tableur tenu à la main : « Nom ; Téléphone », rien d'autre. Chaque import ajoutait tout le monde une fois de plus."""
    lignes = [["Rolland", "06 11 11 11 11"], ["Mme Chabaud", "06 22 22 22 22"]]
    for _ in range(3):
        bilan, fiches = await importer(db_session, *lignes, entete=["Nom", "Téléphone"])
    assert len(fiches) == 2 and (bilan.created, bilan.updated) == (0, 2)


async def test_deux_personnes_ne_se_disputent_pas_la_fiche_de_l_entreprise(db_session):
    """Le carnet n'a que l'entreprise ; le fichier porte son gérant et sa comptable, à la même adresse."""
    await ranger_fiches(db_session, Contact(id="lilas", company="Les Lilas", email="contact@lilas.test"))
    entete = ["Société", "Prénom", "Nom", "Mail"]
    _, fiches = await importer(db_session, ["Les Lilas", "Luc", "Martin", "contact@lilas.test"], ["Les Lilas", "Eva", "Durand", "contact@lilas.test"], entete=entete)
    assert sorted(f.last_name for f in fiches.values()) == ["Durand", "Martin"] and fiches["lilas"].last_name == "Martin"


async def test_la_meme_personne_sur_deux_lignes_garde_une_fiche(db_session):
    await ranger_fiches(db_session, Contact(id="anne", first_name="Anne", last_name="Martin", email="anne@exemple.test"))
    _, fiches = await importer(db_session, ["Anne", "Martin", "anne@exemple.test", "06 11 11 11 11", "", "", ""], ["Anne", "Martin", "anne@exemple.test", "", "1 rue Haute", "", ""])
    assert list(fiches) == ["anne"] and (fiches["anne"].phone, fiches["anne"].address) == ("06 11 11 11 11", "1 rue Haute")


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


def test_mille_carnets_au_hasard():
    """Après l'import, chaque personne d'avant est encore là, chaque ligne a sa fiche, et réimporter n'ajoute rien. Graine 94."""
    import random
    from types import SimpleNamespace

    from app.services.import_clients import _identite

    tirage = random.Random(94)
    champs = ("first_name", "last_name", "company", "email", "phone", "address")

    def ligne():
        prenom, nom = tirage.choice(["Anne", "Paul", "Jean", "Marie", ""]), tirage.choice(["Martin", "Durand", "Roy", "Blanc"])
        societe = tirage.choice(["", "", "Les Lilas", "Les Roses"])
        if societe and tirage.random() < 0.5:
            prenom = nom = ""
        return {"first_name": prenom, "last_name": nom, "company": societe, "email": tirage.choice(["", "", "famille@x.test", "contact@x.test", "anne@x.test"]),
                "phone": tirage.choice(["", "0611111111", "0622222222", "0633333333"]), "address": tirage.choice(["", "1 rue Haute", "2 chemin Bas"])}

    def fiche(rang, lu):
        nom = " ".join(filter(None, (lu["first_name"], lu["last_name"]))) or lu["company"]
        return SimpleNamespace(id=f"f{rang}", notes=None, display_name=nom, **{c: lu[c] or None for c in champs})

    def importer_en_memoire(carnet, lignes):
        crees, dits, laissees = 0, [], 0
        rapproches = rapprocher(lignes, list(carnet))
        # Une fiche ne reçoit jamais deux personnes différentes du même fichier.
        for contact in carnet:
            siennes = {_identite(lu) for lu, (trouvees, _) in zip(lignes, rapproches, strict=True) if [c.id for c in trouvees] == [contact.id]}
            assert len(siennes) <= 1, (contact, siennes)
        for lu, (trouvees, note) in zip(lignes, rapproches, strict=True):
            dits += [note] if note else []
            if len(trouvees) > 1:
                laissees += 1
            elif trouvees:
                for champ in champs:
                    if lu[champ]:
                        setattr(trouvees[0], champ, lu[champ])
            else:
                crees += 1
                carnet.append(fiche(len(carnet), lu))
        return crees, dits, laissees

    perdus, doubles = [], []
    for essai in range(1000):
        carnet = [fiche(rang, ligne()) for rang in range(tirage.randrange(0, 4))]
        avant = [(c, _identite(c)) for c in carnet]
        lignes = [ligne() for _ in range(tirage.randrange(1, 5))]
        _, dits, _ = importer_en_memoire(carnet, lignes)
        for contact, (personne, _) in avant:
            maintenant = _identite(contact)[0]
            if personne and maintenant and not (personne <= maintenant or maintenant <= personne) and not any("s’appelle maintenant" in d for d in dits):
                perdus.append((essai, sorted(personne), sorted(maintenant)))
        if len({tuple(lu.values()) for lu in lignes}) == len(lignes) and (crees := importer_en_memoire(carnet, lignes)[0]):
            doubles.append((essai, crees, lignes))
    assert not perdus, f"{len(perdus)} : {perdus[:4]}"
    assert not doubles, f"{len(doubles)} : {doubles[:2]}"
