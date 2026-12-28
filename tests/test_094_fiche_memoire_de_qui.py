"""0.94, relecture du 28/12. Une fiche mémoire dit de qui elle parle, et suit la coordonnée que la personne corrige.

« Paie toujours en trois fois », notée pour Paul Martin, partait avec un devis pour Anne Martin, sans nom. Et la fiche qui citait
l'ancien numéro restait active : « les corrections utilisateur priment », donc l'ancien numéro revenait. Données inventées."""

import pytest
from app.models.database import get_session_context
from app.models.entities import Contact
from app.services import memory_cards as service
from app.services.memory_card_context import bloc_fiches

ANCIEN, NEUF = "06 00 88 77 66", "07 11 22 33 44"


@pytest.fixture
async def clients(client):
    lignes = {"paul": Contact(first_name="Paul", last_name="Martin", phone="06 01 02 03 04"),
              "anne": Contact(first_name="Anne", last_name="Martin", phone="06 05 06 07 08"),
              "delorme": Contact(first_name="Martine", last_name="Delorme", company="Fleurs du Cours", phone=ANCIEN, email="fleurs@exemple.test")}
    async with get_session_context() as session:
        session.add_all(lignes.values())
        await session.commit()
        for ligne in lignes.values():
            await session.refresh(ligne)
    return lignes


async def _fiche(genre, sujet, titre, contenu, contact=None):
    return await service.ecrire({"kind": genre, "subject": sujet, "title": titre, "content": contenu, **({"contact_id": contact.id} if contact else {})})


async def _lues(phrase):
    return await service.lire_pour_chat(phrase, "global", None)


async def test_la_note_de_paul_ne_part_pas_pour_anne(clients):
    note = await _fiche("preference", "règlement", "Règlement", "Paie toujours en trois fois", clients["paul"])
    assert note["id"] not in {f["id"] for f in await _lues("Fais un devis pour Anne Martin, payable en trois fois")}
    [lue] = await _lues("Fais un devis pour Paul Martin")
    assert lue["personne"] == "Paul Martin"
    assert '"personne":"Paul Martin"' in bloc_fiches([lue]) and "ne vaut pour aucun autre client" in bloc_fiches([lue])


async def test_le_nom_seul_garde_les_deux_martin(clients):
    notes = {(await _fiche("preference", f"règlement {q}", "Règlement", t, clients[q]))["id"] for q, t in (("paul", "Paie en trois fois"), ("anne", "Paie comptant"))}
    assert {f["id"] for f in await _lues("M. Martin a réglé ?")} == notes


@pytest.mark.parametrize("liee", [True, False], ids=["fiche liée", "fiche au nom de la cliente"])
async def test_corriger_le_numero_du_carnet_corrige_la_fiche_memoire(client, clients, liee):
    delorme = clients["delorme"]
    note = await _fiche("correction", "mme delorme", "Numéro de Mme Delorme", "Le numéro de Mme Delorme a changé, c'est le 06.00.88.77.66", delorme if liee else None)
    fixe = await _fiche("fait", "mme delorme boutique", "Boutique de Mme Delorme", "Le fixe de la boutique est le 04 92 00 00 01", delorme if liee else None)
    reponse = await client.patch(f"/api/memory/contacts/{delorme.id}", json={"phone": NEUF})
    assert reponse.status_code == 200, reponse.text
    lues = {f["id"]: f for f in await _lues("Rappelle-moi le numéro de Mme Delorme")}
    assert NEUF in lues[note["id"]]["content"] and "88" not in lues[note["id"]]["content"]
    assert "04 92 00 00 01" in lues[fixe["id"]]["content"], "un autre numéro de la même personne ne bouge pas"


async def test_deux_numeros_qui_se_contredisent_se_disent(clients):
    await _fiche("fait", "mme delorme", "Numéro de Mme Delorme", "Le numéro de Mme Delorme est le 06 99 99 99 99", clients["delorme"])
    [lue] = await _lues("Le numéro de Mme Delorme ?")
    assert lue["au_carnet_aujourd_hui"] == {"telephone": ANCIEN} and lue["notee_le"]
    assert "ne tranche pas en silence" in bloc_fiches([lue])


async def test_un_changement_sans_coordonnee_ne_touche_a_rien(client, clients):
    note = await _fiche("fait", "mme delorme", "Numéro", f"Le numéro de Mme Delorme est le {ANCIEN}", clients["delorme"])
    assert (await client.patch(f"/api/memory/contacts/{clients['delorme'].id}", json={"notes": "Boutique fermée le lundi"})).status_code == 200
    [lue] = await _lues("Le numéro de Mme Delorme ?")
    assert (lue["version"], lue["content"]) == (note["version"], note["content"]) and "au_carnet_aujourd_hui" not in lue
