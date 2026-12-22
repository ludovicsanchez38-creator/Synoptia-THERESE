"""0.93 (chasse) : « Facture pour SCI du Verdon », déjà au carnet comme entreprise sans personne.

La fiche se créait une seconde fois, sans adresse, et la facture partait dessus. Données inventées.
"""

import json

import pytest
from app.models.entities import Contact
from app.services.memory_tools import contact_deja_present, execute_create_contact
from sqlmodel import select


async def _au_carnet(session, *fiches):
    session.add_all([Contact(**fiche) for fiche in fiches])
    await session.commit()


@pytest.mark.parametrize("demande", [
    {"company": "SCI du Verdon"}, {"company": "sci du verdon"}, {"last_name": "SCI du Verdon"}, {"first_name": "SCI du Verdon", "company": "SCI du Verdon"},
])
async def test_l_entreprise_deja_la_est_reprise(db_session, demande):
    await _au_carnet(db_session, {"company": "SCI du Verdon", "address": "ZA Les Iscles, 04700 Oraison"}, {"first_name": "Lucie", "last_name": "Faure"})
    connue = (await db_session.execute(select(Contact.id).where(Contact.company == "SCI du Verdon"))).scalar_one()
    assert connue in str(await contact_deja_present(db_session, demande)), "aucune carte de création"
    recu = json.loads(await execute_create_contact(demande, db_session))
    assert recu["contact_id"] == connue


@pytest.mark.parametrize("demande", [
    {"first_name": "Karim", "last_name": "Benali", "company": "SCI du Verdon"}, {"company": "SCI du Luberon"}, {"last_name": "Verdon"},
])
async def test_une_autre_personne_reste_un_autre_client(db_session, demande):
    await _au_carnet(db_session, {"company": "SCI du Verdon"})
    assert await contact_deja_present(db_session, demande) is None


async def test_deux_interlocuteurs_dans_l_entreprise_ne_se_devinent_pas(db_session):
    await _au_carnet(db_session, {"last_name": "Giraud", "company": "Garage Mistral"}, {"last_name": "Roux", "company": "Garage Mistral"})
    assert await contact_deja_present(db_session, {"company": "Garage Mistral"}) is None


async def test_l_interlocuteur_unique_est_le_client(db_session):
    await _au_carnet(db_session, {"last_name": "Giraud", "company": "Garage Mistral"})
    assert "Giraud" in str(await contact_deja_present(db_session, {"company": "Garage Mistral"}))
