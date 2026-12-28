"""0.94, retour d'un testeur du 28/12 : 2 190 contacts importés d'un coup, et des « contacts fantômes » dont il ignorait l'origine.

Une fiche née d'un fichier vCard dit de quel import elle vient. Un couple qui partage une adresse mail reste deux personnes :
Paul Martin prenait la fiche d'Anne Martin. Personnes et adresses inventées."""

import json
from datetime import date

import pytest
from app.models.database import get_session_context
from app.models.entities import Contact
from app.services.memory_tools import execute_read_contact
from sqlmodel import select


def _vcf(*cartes):
    return "\r\n".join(
        f"BEGIN:VCARD\r\nVERSION:3.0\r\nN:{nom};{prenom};;;\r\nFN:{prenom} {nom}\r\nTEL:{tel}\r\n" + (f"EMAIL:{mail}\r\n" if mail else "") + "END:VCARD"
        for prenom, nom, tel, mail in cartes).encode()


async def _importer(client, contenu, nom="carnet-iphone.vcf", mettre_a_jour=False):
    reponse = await client.post(f"/api/memory/contacts/import?update_existing={str(mettre_a_jour).lower()}", files={"file": (nom, contenu, "text/vcard")})
    assert reponse.status_code == 200, reponse.text
    async with get_session_context() as session:
        return reponse.json(), {c.first_name: c for c in (await session.execute(select(Contact))).scalars().all()}


async def test_une_fiche_importee_dit_d_ou_elle_vient(client):
    async with get_session_context() as session:
        session.add(Contact(first_name="Zoé", last_name="Le Goff", email="zoe@exemple.test", source="Bouche à oreille"))
        await session.commit()
    _, fiches = await _importer(client, _vcf(("Nina", "Fontaine", "0600000001", ""), ("Zoé", "Le Goff", "0600000002", "zoe@exemple.test")), mettre_a_jour=True)
    attendue = f"Import vCard du {date.today():%d/%m/%Y} : carnet-iphone.vcf"
    assert fiches["Nina"].source == attendue
    assert (fiches["Zoé"].source, fiches["Zoé"].phone) == ("Bouche à oreille", "0600000002"), "une fiche déjà là garde la sienne"
    async with get_session_context() as session:
        lue = json.loads(await execute_read_contact({"query": "Nina Fontaine"}, session, scope="global"))
    assert lue["contacts"][0]["source"] == attendue, "« d'où vient ce contact ? » a sa réponse"


@pytest.mark.parametrize("mettre_a_jour", [False, True])
async def test_un_couple_a_une_adresse_reste_deux_personnes(client, mettre_a_jour):
    bilan, fiches = await _importer(client, _vcf(("Anne", "Martin", "0600000001", "martin@exemple.test"), ("Paul", "Martin", "0600000002", "martin@exemple.test")), mettre_a_jour=mettre_a_jour)
    assert bilan["created"] == 2 and {n: c.phone for n, c in fiches.items()} == {"Anne": "0600000001", "Paul": "0600000002"}


TELEPHONE = (
    "BEGIN:VCARD\r\nVERSION:3.0\r\nN:;Papa;;;\r\nFN:Papa\r\nTEL:0600000010\r\nEND:VCARD\r\n"
    "BEGIN:VCARD\r\nVERSION:3.0\r\nN:;Paul;;;\r\nFN:Paul\r\nTEL:0600000011\r\nEND:VCARD\r\n"
    "BEGIN:VCARD\r\nVERSION:3.0\r\nN:;Paul;;;\r\nFN:Paul\r\nTEL:0600000012\r\nEND:VCARD\r\n"
    "BEGIN:VCARD\r\nVERSION:3.0\r\nN:;;;;\r\nFN:Matériaux du Verdon\r\nORG:Matériaux du Verdon;\r\nTEL:0492000001\r\nX-ABShowAs:COMPANY\r\nEND:VCARD\r\n"
    "BEGIN:VCARD\r\nVERSION:3.0\r\nN:;;;;\r\nFN:Lina Roche\r\nTEL:0600000013\r\nEND:VCARD\r\n").encode()


async def test_le_carnet_d_un_telephone_garde_ses_entreprises_et_ne_double_rien(client):
    """« Papa », deux Paul, un fournisseur sans nom de personne : importés une fois, puis une seconde."""
    async def lire():
        async with get_session_context() as session:
            return sorted((c.display_name, c.phone) for c in (await session.execute(select(Contact))).scalars().all())

    premier, _ = await _importer(client, TELEPHONE)
    attendu = [("Lina Roche", "0600000013"), ("Matériaux du Verdon", "0492000001"), ("Papa", "0600000010"), ("Paul", "0600000011"), ("Paul", "0600000012")]
    assert premier["created"] == 5 and not premier["ecartees"] and await lire() == attendu
    second, _ = await _importer(client, TELEPHONE, mettre_a_jour=True)
    assert second["created"] == 0 and await lire() == attendu


async def test_le_meme_fichier_deux_fois_ne_double_rien(client):
    contenu = _vcf(("Anne", "Martin", "0600000001", "martin@exemple.test"), ("Paul", "Martin", "0600000002", "martin@exemple.test"), ("Jean Pierre", "Roy", "0600000003", "jp@exemple.test"))
    await _importer(client, contenu)
    bilan, fiches = await _importer(client, contenu, mettre_a_jour=True)
    assert (bilan["created"], len(fiches)) == (0, 3)
