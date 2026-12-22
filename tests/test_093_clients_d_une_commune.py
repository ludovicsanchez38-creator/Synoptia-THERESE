"""0.93 (Plateau, passe 7) : « Quels clients j'ai à Banon ? » finissait par « joins un export du carnet et je te les extrairai »,
alors que chaque fiche porte son adresse. Données inventées."""
import json

from app.models.entities import Contact
from app.services.memory_tools import execute_read_contact


async def _carnet(session):
    session.add_all([
        Contact(first_name="Paul", last_name="Aubin", address="3 rue Grande, 04150 Banon", stage="active", email="paul@exemple.test"),
        Contact(first_name="Léa", last_name="Morel", address="8 chemin des Écoles, 04150 BANON", stage="contact"),
        Contact(company="Mairie de Banon", address="17 avenue des Lavandes, 04300 Niozelles", stage="active"),
        Contact(first_name="Jean", last_name="Roux", address="2 rue du Four, 04300 Mane", notes="Duster, pneus neige", stage="active"),
    ])
    await session.commit()


async def test_une_commune_rend_les_fiches_de_cette_adresse(db_session):
    await _carnet(db_session)
    lu = json.loads(await execute_read_contact({"query": "Banon"}, db_session, "global"))
    assert lu["count"] == 1 and lu["nombre_de_fiches"] == 2 and lu["dont_clients"] == 1
    assert [f["nom"] for f in lu["fiches_a_cette_adresse"]] == ["Paul Aubin", "Léa Morel"], "les clients d'abord"
    seule = json.loads(await execute_read_contact({"query": "clients à Mane"}, db_session, "global"))
    assert seule["found"] and [f["nom"] for f in seule["fiches_a_cette_adresse"]] == ["Jean Roux"]


async def test_un_mot_des_notes_se_retrouve_et_un_nom_reste_un_nom(db_session):
    await _carnet(db_session)
    assert json.loads(await execute_read_contact({"query": "Duster"}, db_session, "global"))["nombre_de_fiches"] == 1
    assert "nombre_de_fiches" not in json.loads(await execute_read_contact({"query": "Paul Aubin"}, db_session, "global"))
    assert not json.loads(await execute_read_contact({"query": "Introuvable"}, db_session, "global"))["found"]


async def test_une_autre_conversation_ne_lit_pas_cette_commune(db_session):
    db_session.add(Contact(last_name="Secret", address="1 rue Haute, 04150 Banon", scope="project", scope_id="autre-dossier"))
    await _carnet(db_session)
    assert "Secret" not in await execute_read_contact({"query": "Banon"}, db_session, "global")
