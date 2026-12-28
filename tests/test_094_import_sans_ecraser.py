"""Importer son fichier de clients ne remplace personne par quelqu'un d'autre.

Relecture du 28/12/2026 : Anne et Paul Martin, une adresse mail pour deux. Paul écrasait Anne, et la facture
d'Anne passait à son nom, sous un bilan « 2 mis à jour ». Données inventées.
"""

import csv
import io
import random
from datetime import datetime
from types import SimpleNamespace

import pytest
from app.models.entities import Contact, Invoice
from app.services.crm_import import CRMImportService
from app.services.import_clients import rapprocher, sans_appauvrir
from app.services.memory_tools import _find_existing_contact
from sqlmodel import select

CHAMPS = ("first_name", "last_name", "company", "email", "phone", "address")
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
    bilan, fiches = await importer(db_session, lilas, roses, entete=entete)
    assert (bilan.created, bilan.updated, bilan.skipped, bilan.errors) == (0, 2, 0, [])
    assert {f.company: f.phone for f in fiches.values()} == {"Résidence Les Lilas": "04 92 00 00 01", "Résidence Les Roses": "04 92 00 00 02"}


async def test_un_homonyme_n_efface_pas_l_autre(db_session):
    await ranger_fiches(db_session, Contact(id="jean", first_name="Jean", last_name="Martin", phone="06 11 11 11 11", address="1 rue Haute, 04100 Manosque"))
    volx = ["Jean", "Martin", "", "06 22 22 22 22", "2 chemin Bas", "04130", "Volx"]
    bilan, fiches = await importer(db_session, volx)
    assert len(fiches) == 2 and fiches["jean"].phone == "06 11 11 11 11" and "autre téléphone" in bilan.errors[0].message
    bilan, fiches = await importer(db_session, volx)
    assert len(fiches) == 2 and (bilan.created, bilan.updated) == (0, 1), "réimporté, il ne se double pas"


@pytest.mark.parametrize("ligne", [
    ["JEAN", "MARTIN", "", "0611111111", "1 rue Haute", "04100", "MANOSQUE"], ["Martin", "Jean", "", "+33 6 11 11 11 11", "", "", ""],
    ["Jean", "Martin", "", "06 11 11 11 11", "1 r. Haute", "", ""], ["", "Martin", "", "06 11 11 11 11", "", "", "Manosque"],
])
async def test_la_meme_personne_se_complete(db_session, ligne):
    """En capitales, colonnes inversées, rue abrégée, ville seule : une fiche, et ce qu'elle savait déjà reste entier."""
    await ranger_fiches(db_session, Contact(id="jean", first_name="Jean", last_name="Martin", phone="06 11 11 11 11", address="1 rue Haute, 04100 Manosque"))
    bilan, fiches = await importer(db_session, ligne)
    assert list(fiches) == ["jean"] and (bilan.created, bilan.updated, bilan.errors) == (0, 1, [])
    assert fiches["jean"].first_name.title() == "Jean" and fiches["jean"].address.lower() == "1 rue haute, 04100 manosque"


#: Le nom de la fiche déjà là, sa coordonnée, les colonnes, la ligne, combien de fiches ensuite, ce que le bilan dit.
DANS_LE_DOUTE = [
    ({"last_name": "Martin", "phone": "06 11 11 11 11"}, ["Nom", "Téléphone"], ["Martin", "06 22 22 22 22"], 2, "autre téléphone"),
    ({"last_name": "Martin", "phone": "06 11 11 11 11"}, ["Client", "Téléphone"], ["Mme Martin", "06 22 22 22 22"], 2, "autre téléphone"),
    ({"last_name": "Martin", "phone": "06 11 11 11 11", "address": "Manosque"}, ["Nom", "Téléphone", "Ville"], ["Martin", "06 22 22 22 22", "Manosque"], 2, "autre téléphone"),
    ({"last_name": "Roux", "address": "1 rue Haute, 04100 Manosque"}, ["Nom", "Adresse"], ["Roux", "11 rue Haute, 04100 Manosque"], 2, "autre adresse"),
    ({"last_name": "Martin", "phone": "06 11 11 11 11"}, ["Nom", "Mail"], ["Martin", "martin@exemple.test"], 2, "rien d’autre que le nom"),
    ({"first_name": "Vincent", "last_name": "Thomas", "phone": "06 11 11 11 11"}, ["Prénom", "Nom", "Téléphone"], ["Thomas", "Vincent", "06 22 22 22 22"], 2, "autre téléphone"),
    ({"first_name": "Jean", "last_name": "Martin", "phone": "06 11 11 11 11", "address": "1 rue Haute"}, ["Prénom", "Nom", "Téléphone", "Adresse"], ["Jean", "Martin", "06 22 22 22 22", "1 rue Haute"], 2, "autre téléphone"),
    ({"first_name": "Jean", "last_name": "Martin", "phone": "06 11 11 11 11", "address": "1 rue Haute"}, ["Prénom", "Nom", "Téléphone", "Adresse"], ["Jean", "Martin", "06 11 11 11 11", "2 chemin Bas"], 2, "autre adresse"),
    ({"company": "Résidence Les Roses", "email": "gestion@syndic.test", "phone": "04 92 00 00 02"}, ["Société", "Mail", "Téléphone"], ["Résidence Les Roses", "gestion@syndic.test", "04 92 99 99 99"], 2, "autre téléphone"),
    ({"first_name": "Marie", "last_name": "Blanc", "email": "contact@cabinet.test"}, ["Prénom", "Nom", "Mail"], ["Marie", "Noir", "contact@cabinet.test"], 2, "aussi l’adresse de Marie Blanc"),
    ({"first_name": "Anne", "last_name": "Martin", "phone": "04 92 11 11 11"}, ["Prénom", "Nom", "Téléphone"], ["Paul", "Martin", "04 92 11 11 11"], 2, "aussi le téléphone d’Anne Martin"),
    # Rien ne contredit : une seule fiche, et ce qui n'est pas sûr se lit.
    ({"first_name": "Jean", "last_name": "Martin", "phone": "06 11 11 11 11"}, ["Prénom", "Nom", "Mail"], ["Jean", "Martin", "jean@exemple.test"], 1, "sur le nom seul"),
    ({"last_name": "Martin", "phone": "04 92 11 11 11"}, ["Prénom", "Nom", "Téléphone"], ["Anne", "Martin", "04 92 11 11 11"], 1, "Martin s’appelle maintenant Anne Martin : même téléphone"),
    ({"first_name": "J.", "last_name": "Martin", "email": "jean.martin@exemple.test"}, ["Prénom", "Nom", "Mail"], ["Jean", "Martin", "jean.martin@exemple.test"], 1, "s’appelle maintenant Jean Martin"),
    ({"company": "Garage Mistral", "email": "contact@mistral.test"}, ["Société", "Mail"], ["SARL Garage Mistral", "contact@mistral.test"], 1, ""),
    ({"first_name": "Paul", "last_name": "Giraud", "email": "contact@mistral.test"}, ["Société", "Mail"], ["Garage Mistral", "contact@mistral.test"], 1, ""),
    ({"first_name": "Paul", "last_name": "Giraud", "email": "gestion@syndic.test"}, ["Société", "Mail"], ["Résidence Les Lilas", "gestion@syndic.test"], 1, "partagent gestion@syndic.test"),
    ({"first_name": "Jo", "last_name": "Martin", "email": "famille@exemple.test"}, ["Prénom", "Nom", "Mail"], ["Joseph", "Martin", "famille@exemple.test"], 1, "s’appelle maintenant Joseph Martin"),
    ({"company": "Les Pins", "phone": "04 92 11 11 11"}, ["Société", "Mail"], ["SCI Les Pins", "gestion@pins.test"], 2, "rien d’autre que le nom"),
    # Deux noms incompatibles à la même adresse : deux fiches, et le bilan le dit.
    ({"first_name": "Jean", "last_name": "Martin", "email": "famille@exemple.test"}, ["Prénom", "Nom", "Mail"], ["Jeanne", "Martin", "famille@exemple.test"], 2, "aussi l’adresse de Jean Martin"),
    ({"company": "SCI Les Pins", "email": "gestion@pins.test"}, ["Société", "Mail"], ["SARL Les Pins", "gestion@pins.test"], 2, "aussi l’adresse de SCI Les Pins"),
    # Sa propre boîte dit que c'est elle : le numéro corrigé dans le tableur se corrige, et le bilan garde l'ancien.
    ({"first_name": "Anne", "last_name": "Roy", "email": "anne.roy@exemple.test", "phone": "06 11 11 11 11"}, ["Prénom", "Nom", "Mail", "Téléphone"], ["Anne", "Roy", "anne.roy@exemple.test", "06 22 22 22 22"], 1,
     "Anne Roy : 06 11 11 11 11 remplacé par 06 22 22 22 22"),
]


@pytest.mark.parametrize(("connue", "entete", "ligne", "combien", "dit"), DANS_LE_DOUTE)
async def test_dans_le_doute_deux_fiches_plutot_qu_une_perdue(db_session, connue, entete, ligne, combien, dit):
    """« Nom ; Téléphone » : le second Martin de la feuille remplaçait le premier, sans un mot."""
    await ranger_fiches(db_session, Contact(id="connue", **connue))
    bilan, fiches = await importer(db_session, ligne, entete=entete)
    messages = " ".join(e.message for e in bilan.errors)
    assert len(fiches) == combien and dit in messages and bool(dit) is bool(messages), (messages, len(fiches))
    if combien == 2:
        assert {champ: getattr(fiches["connue"], champ) for champ in connue} == connue
    encore, fiches = await importer(db_session, ligne, entete=entete)
    assert len(fiches) == combien and (encore.created, encore.updated, encore.errors) == (0, 1, []), "réimporter n'ajoute rien et ne redit rien"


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


async def test_une_ville_seule_ne_se_double_pas(db_session):
    """« Nom ; Ville » : la même ville ne prouve rien, mais la même ligne, si. Même après avoir complété la fiche dans THÉRÈSE."""
    lignes = [["Martin", "Manosque"], ["Roux", "Volx"]]
    await importer(db_session, *lignes, entete=["Nom", "Ville"])
    martin = (await db_session.execute(select(Contact).where(Contact.last_name == "Martin"))).scalar_one()
    martin.phone = "06 11 11 11 11"
    await db_session.commit()
    for _ in range(2):
        bilan, fiches = await importer(db_session, *lignes, entete=["Nom", "Ville"])
        assert len(fiches) == 2 and (bilan.created, bilan.updated, bilan.errors) == (0, 2, [])


async def test_ce_que_la_fiche_savait_ne_se_perd_pas(db_session):
    """Le second numéro noté, la forme juridique, la rue, la note écrite à la main : une ligne plus pauvre ne les remplace pas."""
    await ranger_fiches(db_session, Contact(id="g", company="SARL Garage Mistral", phone="06 11 11 11 11", email="contact@mistral.test", address="1 rue Haute, 04100 Manosque",
                                            notes="Laisser les clés au bureau\nAutre téléphone : 06 22 22 22 22"))
    entete = ["Société", "Mail", "Téléphone", "Ville", "Observations"]
    for _ in range(2):
        bilan, fiches = await importer(db_session, ["Garage Mistral", "contact@mistral.test", "06 22 22 22 22", "Manosque", "Passer vendredi"], entete=entete)
        lu = fiches["g"]
        assert (len(fiches), lu.company, lu.phone, lu.address) == (1, "SARL Garage Mistral", "06 11 11 11 11", "1 rue Haute, 04100 Manosque") and not bilan.errors
        assert lu.notes == "Laisser les clés au bureau\nAutre téléphone : 06 22 22 22 22\nPasser vendredi"


async def test_deux_lignes_ne_prennent_pas_la_meme_fiche(db_session):
    fiche = Contact(id="martin", last_name="Martin", email="martin@exemple.test")
    exacte, autre = {"last_name": "Martin", "email": "martin@exemple.test"}, {"first_name": "Basile", "last_name": "Martin", "email": "martin@exemple.test"}
    (justes, _), (restantes, note) = rapprocher([exacte, autre], [fiche])
    assert justes == [fiche] and restantes == [] and "Basile Martin a sa propre fiche" in note


@pytest.mark.parametrize(("prenom", "nom", "trouvee"), [("Paul", "Martin", False), ("Anne", "Martin", True), ("Ane", "Martin", True), ("A", "Martin", True),
                                                          ("", "Martin", True), ("Anne", "Martin-Roy", True), ("Anne Marie", "Martin", True)])
async def test_depuis_la_conversation_aussi(db_session, prenom, nom, trouvee):
    """« Crée la fiche de Paul Martin », même adresse que sa femme : son devis partait sur la fiche d'Anne."""
    await ranger_fiches(db_session, Contact(id="anne", first_name="Anne", last_name="Martin", email="famille.martin@exemple.test"))
    existante = await _find_existing_contact(db_session, prenom, nom, "famille.martin@exemple.test", scope="global")
    assert (isinstance(existante, Contact) and existante.id == "anne") is trouvee


def _foyers(tirage):
    """De vraies personnes : un fixe, une boîte et une adresse par foyer, des pères et fils, des homonymes, des noms qui se retournent."""
    gens = []
    for foyer in range(tirage.randrange(1, 5)):
        nom, rue = tirage.choice(["Martin", "Martin", "Durand", "Thomas", "Vincent"]), f"{foyer + 1} rue Haute, 04100 Manosque"
        for _ in range(tirage.choice([1, 1, 2, 3])):
            n, prenom = len(gens), tirage.choice(["Jean", "Paul", "Anne", "Vincent", "Thomas"])
            gens.append({"first_name": prenom, "last_name": nom, "company": "", "address": tirage.choice([rue, rue, ""]),
                         "email": tirage.choice([f"famille{foyer}@x.test", *2 * [f"{prenom.lower()}{n}@x.test"], ""]),
                         "phone": tirage.choice([f"04 92 00 00 {foyer:02d}", *2 * [f"06 11 11 11 {n:02d}"], ""])})
    if tirage.random() < 0.3:
        gens += [{"first_name": "", "last_name": "", "company": f"Résidence {lieu}", "email": "gestion@syndic.test", "phone": "04 92 55 55 55",
                  "address": f"{n} chemin Bas, 04130 Volx"} for n, lieu in enumerate(("Les Lilas", "Les Roses"), 1)]
    return gens


def _carnet_et_fichier(tirage):
    """Le carnet en connaît une partie, avec des trous et d'anciennes coordonnées ; le fichier n'a pas toutes les colonnes."""
    carnet, lignes, retourne = [], [], tirage.random() < 0.15
    colonnes = {c for c in CHAMPS if c in ("last_name", "company") or tirage.random() < 0.7}
    for n, vrai in enumerate(_foyers(tirage)):
        if tirage.random() < 0.6:
            connu = {c: v if c in ("last_name", "company") or tirage.random() < 0.75 else "" for c, v in vrai.items()}
            if connu["phone"] and tirage.random() < 0.1:
                connu["phone"] = f"06 99 99 99 {n:02d}"
            if connu["address"] and tirage.random() < 0.1:
                connu["address"] = f"{n + 1} place Vieille, 04000 Digne"
            carnet.append((n, connu))
        if tirage.random() < 0.7:
            ligne = {c: v if c in colonnes and (c in ("last_name", "company") or tirage.random() < 0.9) else "" for c, v in vrai.items()}
            if retourne and ligne["first_name"]:
                ligne["first_name"], ligne["last_name"] = ligne["last_name"], ligne["first_name"]
            lignes.append((n, ligne))
    tirage.shuffle(lignes)
    return carnet, lignes, retourne


def test_mille_carnets_au_hasard():
    """Personne ne prend la place d'une autre, un doublon se lit dans le bilan, et réimporter n'ajoute rien. Graine 94."""
    tirage = random.Random(94)

    def fiche(rang, lu):
        nom = " ".join(filter(None, (lu["first_name"], lu["last_name"]))) or lu["company"]
        return SimpleNamespace(id=f"f{rang}", notes=None, display_name=nom, **{c: lu[c] or None for c in CHAMPS})

    def importer_en_memoire(contacts, lignes):
        for lu, (trouvees, note) in zip(lignes, rapprocher(lignes, list(contacts)), strict=True):
            if len(trouvees) > 1:
                yield lu, None, {}, "Plusieurs fiches"
                continue
            avant = {c: getattr(trouvees[0], c) or "" for c in CHAMPS} if trouvees else {}
            if trouvees:
                for champ, valeur in sans_appauvrir({c: v for c, v in lu.items() if v}, trouvees[0]).items():
                    setattr(trouvees[0], champ, valeur)
            else:
                contacts.append(fiche(len(contacts), lu))
            yield lu, trouvees[0] if trouvees else contacts[-1], avant, note

    perdus, muets, doubles = [], [], []
    for _ in range(1000):
        carnet, lignes, retourne = _carnet_et_fichier(tirage)
        contacts = [fiche(rang, connu) for rang, (_, connu) in enumerate(carnet)]
        a_qui = {contact.id: n for contact, (n, _) in zip(contacts, carnet, strict=True)}
        for (n, _), (lu, contact, avant, note) in zip(lignes, importer_en_memoire(contacts, [lu for _, lu in lignes]), strict=True):
            if avant:
                remplaces = [c for c in ("email", "phone", "address") if avant[c] and avant[c] != getattr(contact, c)]
                if remplaces and (a_qui[contact.id] != n or not note):
                    perdus.append((avant, lu, note))
            elif contact and n in a_qui.values() and not note and not retourne:
                muets.append((lu, [connu for _, connu in carnet]))
        nombre = len(contacts)
        list(importer_en_memoire(contacts, [lu for _, lu in lignes]))
        if len(contacts) > nombre:
            doubles.append(lignes)
    assert not perdus, f"{len(perdus)} : {perdus[:3]}"
    assert not muets, f"{len(muets)} : {muets[:3]}"
    assert not doubles, f"{len(doubles)} : {doubles[:2]}"
