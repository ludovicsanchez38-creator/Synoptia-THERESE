"""0.93 (Plateau, passe 7) : « Écris à tous mes clients », avec trois cents fiches et des doublons. Données inventées."""
import json

import pytest
from app.models.entities import Contact
from app.services import carnet, releve_facturation
from app.services.memory_tools import execute_read_contact


def _fiche(**k):
    return Contact(**{"stage": "active", **k})


async def _garage(session, combien: int = 290):
    fiches = [_fiche(first_name=f"Prénom{k:03d}", last_name=f"Nom{k:03d}", email=f"c{k}@exemple.test" if k % 7 else None,
                     phone=f"06 00 00 {k // 100:02d} {k % 100:02d}", address=f"{k} rue du Four") for k in range(combien)]
    fiches += [
        _fiche(first_name="Prénom001", last_name="NOM001", phone="0600000001"),  # Sans e-mail : l'autre fiche l'a.
        _fiche(last_name="Mme Nom002", phone="+33 6 00 00 00 02"),
        _fiche(first_name="Prénom003", last_name="Nom003", email="C3@exemple.test"),
        *(Contact(last_name=f"Prospect{k}", stage="contact") for k in range(4)),
    ]
    session.add_all(fiches)
    await session.commit()
    return fiches


async def test_les_comptes_portent_sur_tout_le_carnet(db_session):
    await _garage(db_session)
    lu = json.loads(await execute_read_contact({"query": "tous mes clients"}, db_session, "global", conversation_id="fil-1"))
    assert lu["total"] == 297 and lu["comptes"]["fiches_clients"] == 293
    assert lu["comptes"]["clients_differents"] == 290 and len(lu["comptes"]["doublons_probables"]) == 3
    assert lu["comptes"]["adresses_differentes"] == 248 and lu["comptes"]["clients_sans_email"] == 42
    assert "sans redemander qui sont les clients" in lu["consigne"] and "un seul appel send_email avec to=tous_mes_clients" in lu["consigne"]
    assert "copie cachée" in lu["consigne"] and "N'appelle pas send_email" not in lu["consigne"]
    assert all(c["etape"] == "Actif" for c in lu["contacts"]), "les clients passent avant les simples contacts"


async def test_la_liste_entiere_se_pose_dans_un_classeur_sans_etre_recopiee(db_session):
    await _garage(db_session)
    lu = json.loads(await execute_read_contact({"query": "tous mes clients"}, db_session, "global", conversation_id="fil-2"))
    repere = releve_facturation.MARQUEUR.search(lu["consigne"])[0]
    pose = releve_facturation.inserer(repere, "fil-2", classeur=True)
    lignes = [x for x in pose.splitlines() if x.startswith("| ")]
    assert len(lignes) == 2 + 293 and "Prospect1" not in pose
    adresses = [x.split(" | ")[3] for x in lignes[2:] if "@" in x]
    assert len(adresses) == len({a.casefold() for a in adresses}) == 248, "une adresse ne se colle qu'une fois"
    assert "Doublon probable de Prénom001 Nom001" in pose
    assert releve_facturation.refus_de_reference(repere, "un-autre-fil") is not None


async def test_un_petit_carnet_se_dit_encore_nom_par_nom(db_session):
    await _garage(db_session, 6)
    lu = json.loads(await execute_read_contact({"query": "tous"}, db_session, "global"))
    assert "lesquelles" in lu["consigne"] and "N'appelle pas send_email" not in lu["consigne"]


async def test_vingt_clients_se_nomment_mais_ne_font_pas_vingt_cartes(db_session):
    await _garage(db_session, 20)
    lu = json.loads(await execute_read_contact({"query": "tous"}, db_session, "global"))
    assert "lesquelles" in lu["consigne"] and "un seul appel send_email avec to=tous_mes_clients" in lu["consigne"]
    assert "copie cachée" in lu["consigne"] and "N'appelle pas send_email" not in lu["consigne"]


@pytest.mark.parametrize(("a", "b", "meme"), [
    ({"first_name": "Hugues", "last_name": "Lantier", "phone": "06 00 31 22 08"}, {"last_name": "LANTIER Hugues", "phone": "0600312208"}, True),
    ({"last_name": "Mme Faure", "phone": "06 00 31 22 11"}, {"first_name": "Maryse", "last_name": "Faure", "phone": "0600312211"}, True),
    ({"first_name": "Paul", "last_name": "Blanc", "email": "famille@exemple.test"}, {"first_name": "Léa", "last_name": "Noir", "email": "famille@exemple.test"}, False),
    ({"first_name": "Paul", "last_name": "Blanc", "email": "a@exemple.test"}, {"first_name": "Paul", "last_name": "Blanc", "email": "b@exemple.test"}, False),
    ({"company": "Ambulances du Lac", "email": "a@lac.test"}, {"company": "Ambulances du Lac", "email": "compta@lac.test"}, False),
    ({"company": "Taxi Astre", "phone": "06 00 31 40 43"}, {"last_name": "Taxi Astre", "phone": "06 00 31 40 43"}, True),
])
def test_une_meme_personne(a, b, meme):
    assert carnet.meme_personne(_fiche(**a), _fiche(**b)) is meme and carnet.meme_personne(_fiche(**b), _fiche(**a)) is meme


async def test_deux_fiches_d_une_meme_personne_se_completent(db_session):
    db_session.add_all([_fiche(first_name="Hugues", last_name="Lantier", phone="06 00 31 22 08", address="31 rue du Four, 04300 Mane", email="h@exemple.test"),
                        _fiche(first_name="Hugues", last_name="LANTIER", phone="0600312208", notes="Duster")])
    await db_session.commit()
    lu = json.loads(await execute_read_contact({"query": "Hugues Lantier"}, db_session, "global"))
    assert lu["count"] == 2 and "se complètent" in lu["consigne"] and "demande laquelle choisir" not in lu["consigne"]


async def test_les_clients_pas_revus_depuis_un_an(db_session):
    """« Quelles voitures je dois rappeler, ça fait plus d'un an ? » faisait vingt-cinq recherches et s'arrêtait sans liste."""
    from datetime import datetime, timedelta

    from app.models.entities import Invoice
    from app.services.tool_capabilities import capacites_outils

    fiches = await _garage(db_session, 6)
    maintenant = datetime.now()
    for rang, (fiche, jours) in enumerate(((fiches[0], 500), (fiches[1], 400), (fiches[1], 30), (fiches[2], 420), (fiches[3], 10))):
        jour = maintenant - timedelta(days=jours)
        db_session.add(Invoice(invoice_number=f"FACT-{rang}", contact_id=fiche.id, document_type="facture", status="paid", issue_date=jour, due_date=jour))
    await db_session.commit()
    lu = json.loads(await execute_read_contact({"query": "tous"}, db_session, "global", conversation_id="fil-3"))
    assert lu["comptes"]["sans_facture_depuis_un_an"] == 2, "celle qui est revenue le mois dernier n'y est pas"
    assert lu["comptes"]["les_plus_anciens"][0].startswith("Prénom000 Nom000, ")
    repere = [m[0] for m in releve_facturation.MARQUEUR.finditer(lu["consigne"])][-1]
    lignes = releve_facturation.inserer(repere, "fil-3", classeur=True).strip().splitlines()
    assert len(lignes) == 4 and "Dernière facture" in lignes[0] and "Nom000" in lignes[2] and "Nom002" in lignes[3]
    assert "pas venu depuis un an" in capacites_outils(["read_contact"])
