"""0.94, relecture du 28/12. Ce qui part au modèle parle de la bonne personne, et d'elle seule.

L'index rapproche des textes, pas des noms : avec trois cents clients, « C'est quoi un DTU ? » emportait huit téléphones,
et « Mme Roy, son adresse mail ? » partait sans Mme Roy. Un numéro corrigé par un import n'arrivait jamais à l'index : l'ancien
repartait. Personnes, numéros et adresses inventés."""

import json

import pytest
from app.models.database import get_session_context
from app.models.entities import Contact, Project
from app.routers import chat
from app.services.contacts_du_message import chercher, personnes_nommees
from app.services.memory_tools import execute_read_contact

CARNET = [
    ("Paul", "Martin", None, "12 rue des Lilas, 04100 Manosque", "Chaudière gaz."),
    ("Paul", "Martin", "Menuiserie Martin", "4 rue du Four, 04130 Volx", "Escalier en chêne."),
    ("Anne", "Martin", None, "12 rue des Lilas, 04100 Manosque", "Salle de bains."),
    ("Jean-Paul", "Martin", None, "8 rue Grande, 04150 Banon", None),
    ("Martine", "Paul", None, "3 place de la Mairie, 04700 Oraison", None),
    ("Sophie", "Martineau", None, "14 rue des Lilas, 04100 Manosque", None),
    ("Louis", "Saint-Martin", None, "21 route de Sisteron, 04190 Les Mées", "Piscine."),
    ("Zoé", "Le Goff", None, "7 chemin des Oliviers, 04300 Forcalquier", "Cuisine."),
    ("Yannick", "Legoff", None, "2 rue du Four, 04110 Reillanne", "Volets."),
    ("Marie", "d'Hauteville", None, "1 montée des Vraies-Richesses, 04100 Manosque", "Véranda."),
    ("Marie", "D’Hauterive", None, "5 rue Grande, 04860 Pierrevert", "Portail."),
    ("Claire", "Roy", "Atelier Roy", "6 avenue du Verdon, 04800 Gréoux", "Vitrine."),
    ("Claire", "Leroy", None, "16 avenue du Verdon, 04800 Gréoux", "Carrelage."),
    ("Jean", "Petit", None, "33 boulevard Bourges, 04100 Manosque", None),
    ("Jeanne", "Petitjean", None, "35 boulevard Bourges, 04100 Manosque", None),
    ("Ève", "N'Guyen", None, "11 impasse du Lavoir, 04180 Villeneuve", None),
    ("Marc", "Blanc", None, "9 rue Grande, 04100 Manosque", "Chaudière Frisquet de 2009."),
    (None, "Delorme", "SARL Fleurs du Cours", "2 place de la Mairie, 04100 Manosque", None),
]


def _nom(c):
    return " ".join(x for x in (c.first_name, c.last_name) if x)


@pytest.fixture
async def carnet(client):
    lignes = [Contact(first_name=p, last_name=n, company=s, address=a, notes=note, scope="global",
                      email=f"client{r}@exemple.test", phone=f"06 00 00 00 {r:02d}") for r, (p, n, s, a, note) in enumerate(CARNET)]
    async with get_session_context() as session:
        session.add_all(lignes)
        await session.commit()
        for ligne in lignes:
            await session.refresh(ligne)
    return lignes


class Index:
    """Un index qui rapproche n'importe qui, avec le texte du jour où il l'a appris."""

    def __init__(self, contacts, texte="Contact: ancien\nTéléphone: 04 99 99 99 99", panne=False):
        self.trouves = [{"type": "contact", "entity_id": c.id, "text": texte, "score": 0.6, "metadata": {"name": "ancien"}} for c in contacts]
        self.panne = panne

    async def async_search(self, **_):
        if self.panne:
            raise RuntimeError("index absent")
        return self.trouves


async def _part(monkeypatch, phrase, index):
    monkeypatch.setattr(chat, "get_qdrant_service", lambda: index)
    async with get_session_context() as session:
        return str(await chat._get_memory_context(phrase, session=session, inclure_fichiers=True) or "")


@pytest.mark.parametrize(("phrase", "attendus"), [
    ("C'est quoi le numéro de Zoé Le Goff ?", {"Zoé Le Goff"}),
    ("donne moi le tel de zoe le goff", {"Zoé Le Goff"}),
    ("Mme Le Goff habite où ?", {"Zoé Le Goff", "Yannick Legoff"}),
    ("l'adresse de Mme d’Hauteville stp", {"Marie d'Hauteville"}),
    ("Écris à Marie D'Hauterive", {"Marie D’Hauterive"}),
    ("Mme Roy, son adresse mail ?", {"Claire Roy"}),
    ("Relance Mme Leroy pour le carrelage", {"Claire Leroy"}),
    ("eve nguyen a payé ?", {"Ève N'Guyen"}),
    ("Fais une facture à M. Petit, 850 €", {"Jean Petit"}),
    ("Fais-moi un petit devis type", set()),
    ("Note que Mme Petitjean préfère le mercredi", {"Jeanne Petitjean"}),
    ("Jean-Paul Martin a rappelé", {"Jean-Paul Martin"}),
    ("Martine Paul veut du blanc cassé", {"Martine Paul"}),
    ("je veux du blanc cassé pour la cuisine", set()),
    ("M. Blanc veut un devis", {"Marc Blanc"}),
    ("saint martin la piscine, son tel", {"Louis Saint-Martin"}),
    ("M. St Martin a appelé", {"Louis Saint-Martin"}),
    ("M. Martin a appelé", {"Paul Martin", "Anne Martin", "Jean-Paul Martin"}),
    ("Envoie un mail à Paul Martin", {"Paul Martin"}),
    ("Appelle les Fleurs du Cours", {"Delorme"}),
    ("C'est qui, le 06.00.00.00.07 ?", {"Zoé Le Goff"}),
    ("le +33 6 00 00 00 11 a appelé deux fois", {"Claire Roy"}),
    ("Réponds à client2@exemple.test que c'est d'accord", {"Anne Martin"}),
    ("Écris à paul.martin@ailleurs.test", set()),
    ("Ajoute Paul Ferrier à mes contacts", set()),
    ("Écris à Julie Martin", set()),
    ("Rappelle-moi de sortir les poubelles", set()),
])
async def test_qui_la_demande_nomme(carnet, phrase, attendus):
    assert {_nom(c) for c in carnet if c.id in personnes_nommees(phrase, carnet)} == attendus


@pytest.mark.parametrize("phrase", ["C'est quoi un DTU ?", "Quelle différence entre un devis et une facture ?", "Merci, c'est parfait", "Prépare un mot d'excuse pour un retard", "Quel temps fait-il à Manosque ?"])
async def test_personne_n_est_nomme_personne_ne_part(carnet, monkeypatch, phrase):
    assert "exemple.test" not in await _part(monkeypatch, phrase, Index(carnet[:8]))


@pytest.mark.parametrize("panne", [False, True], ids=["autres rapprochés", "index en panne"])
async def test_la_personne_nommee_part_avec_ses_coordonnees_du_jour(carnet, monkeypatch, panne):
    roy = carnet[11]
    async with get_session_context() as session:  # Un import a changé le numéro : l'index ne l'apprend pas.
        (await session.get(Contact, roy.id)).phone = "07 11 22 33 44"
        await session.commit()
    contexte = await _part(monkeypatch, "Mme Roy, son adresse mail ?", Index([roy, *carnet[:7]], panne=panne))
    assert roy.email in contexte and "07 11 22 33 44" in contexte and roy.address in contexte
    assert "04 99 99 99 99" not in contexte, "le texte de l'index ne part plus"
    assert contexte.count("**Contact**") == 1


async def test_une_fiche_effacee_ne_revient_pas_par_l_index(carnet, monkeypatch):
    async with get_session_context() as session:
        await session.delete(await session.get(Contact, carnet[16].id))
        await session.commit()
    assert "**Contact**" not in await _part(monkeypatch, "Qui a une chaudière Frisquet ?", Index([carnet[16]]))


async def test_l_index_sert_encore_a_chercher_par_les_notes(carnet, monkeypatch):
    contexte = await _part(monkeypatch, "Qui a une chaudière Frisquet ?", Index([carnet[5], carnet[16], carnet[9]]))
    assert carnet[16].email in contexte and contexte.count("**Contact**") == 1


async def test_les_homonymes_partent_ensemble_et_le_doute_se_dit(carnet, monkeypatch):
    contexte = await _part(monkeypatch, "Envoie un mail à Paul Martin", Index([]))
    assert carnet[0].email in contexte and carnet[1].email in contexte and carnet[2].email not in contexte
    assert "Plusieurs personnes du carnet portent ce nom" in contexte and "demande laquelle" in contexte
    seule = await _part(monkeypatch, "Envoie un mail à Zoé Le Goff", Index([]))
    assert "demande laquelle" not in seule


async def test_un_prenom_inconnu_en_debut_de_phrase_se_verifie(carnet, monkeypatch):
    assert "Vérifie le prénom" in await _part(monkeypatch, "Sandrine Roy veut un devis", Index([]))


@pytest.mark.parametrize(("phrase", "attendus", "doute"), [
    ("Quel est son numéro ?", ["Paul Martin"], False),
    ("M. Martin a rappelé, note-le", ["Paul Martin"], False),
    ("Demande à Zoé Le Goff si elle le connaît", ["Zoé Le Goff", "Paul Martin"], False),
    ("C'est quoi un DTU ?", ["Paul Martin"], False),
])
async def test_dans_un_projet_son_client_est_toujours_la(carnet, monkeypatch, phrase, attendus, doute):
    from app.models.entities import Conversation

    async with get_session_context() as session:
        projet = Project(name="Escalier", contact_id=carnet[1].id, scope="global")
        session.add(projet)
        await session.flush()
        fil = Conversation(title="Escalier", project_id=projet.id, memory_scope="project")
        session.add(fil)
        await session.commit()
        cle = fil.id
    monkeypatch.setattr(chat, "get_qdrant_service", lambda: Index(carnet[4:9]))
    async with get_session_context() as session:
        contexte = str(await chat._get_memory_context(phrase, conversation_id=cle, session=session, inclure_fichiers=True) or "")
    assert contexte.count("**Contact**") == len(attendus) and all(nom in contexte for nom in attendus)
    assert "**Contact**, le client de ce projet: Paul Martin" in contexte and carnet[1].email in contexte and carnet[0].email not in contexte
    assert ("Plusieurs personnes" in contexte) is doute


async def test_un_projet_sans_rapport_reste_la_ou_il_est(client, monkeypatch):
    async with get_session_context() as session:
        projet = Project(name="Chantier de la rue Grande", description="Toiture", scope="global")
        session.add(projet)
        await session.commit()
        projet.name = "Chantier de l'avenue du Verdon"
        await session.commit()
        cle = projet.id
    index = Index([])
    index.trouves = [{"type": "project", "entity_id": cle, "text": "Projet: Chantier de la rue Grande", "score": 0.6, "metadata": {"name": "Chantier de la rue Grande"}}]
    assert "Chantier" not in await _part(monkeypatch, "C'est quoi un DTU ?", index)
    contexte = await _part(monkeypatch, "Où en est la toiture ?", index)
    assert "avenue du Verdon" in contexte and "rue Grande" not in contexte, "un projet renommé part sous son nom d'aujourd'hui"


@pytest.mark.parametrize(("cherche", "attendus"), [
    ("Martin", ["Anne Martin", "Jean-Paul Martin", "Paul Martin", "Paul Martin", "Louis Saint-Martin"]),
    ("Paul Martin", ["Paul Martin", "Paul Martin"]),
    ("Roy", ["Claire Roy"]),
    ("Mme Leroy", ["Claire Leroy"]),
    ("legoff", ["Zoé Le Goff", "Yannick Legoff"]),
    ("eve nguyen", ["Ève N'Guyen"]),
    ("D'HAUTERIVE", ["Marie D’Hauterive"]),
    ("Petitjean", ["Jeanne Petitjean"]),
    ("Fleurs du Cours", ["Delorme"]),
    ("client7@exemple.test", ["Zoé Le Goff"]),
    ("06 00 00 00 07", ["Zoé Le Goff"]),
    ("+33600000011", ["Claire Roy"]),
])
async def test_l_outil_rend_la_plus_juste_d_abord(carnet, cherche, attendus):
    async with get_session_context() as session:
        rendu = json.loads(await execute_read_contact({"query": cherche}, session, scope="global"))
    assert sorted(c["display_name"] for c in rendu["contacts"]) == sorted(attendus)
    assert rendu["contacts"][0]["display_name"] in attendus[:4]


async def test_la_commune_departage_les_homonymes(carnet):
    assert chercher(carnet, "Paul Martin Volx")[0].id == carnet[1].id


async def test_au_dela_de_cinq_les_autres_se_nomment(client):
    async with get_session_context() as session:
        session.add_all([Contact(first_name=f"Prénom{r}", last_name="Martin", scope="global", address=f"{r} rue Grande") for r in range(8)])
        await session.commit()
        rendu = json.loads(await execute_read_contact({"query": "Martin"}, session, scope="global"))
    assert len(rendu["contacts"]) == 5 and len(rendu["autres_fiches"]) == 3 and "demande laquelle" in rendu["consigne"]


@pytest.mark.parametrize(("prenom", "nom"), [("Marie", "D'Hauterive"), ("Marie", "d’Hauteville"), ("Ève", "N’Guyen"), ("Jean Paul", "Martin")])
async def test_une_autre_apostrophe_ne_fait_pas_une_seconde_fiche(carnet, prenom, nom):
    from app.services.memory_tools import contact_deja_present

    async with get_session_context() as session:
        rendu = json.loads(await contact_deja_present(session, {"first_name": prenom, "last_name": nom}, scope="global"))
    assert rendu["already_existed"] is True, rendu


async def test_un_debut_de_nom_se_cherche_toujours(carnet):
    async with get_session_context() as session:
        rendu = json.loads(await execute_read_contact({"query": "Hautev"}, session, scope="global"))
    assert [c["display_name"] for c in rendu["contacts"]] == ["Marie d'Hauteville"]
