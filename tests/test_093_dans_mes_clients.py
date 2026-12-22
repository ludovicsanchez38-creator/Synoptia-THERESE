"""0.93 (Plateau, passe 8) : « Mets ces gens-là dans mes clients », puis « préviens tous mes clients » : aucun d'eux n'en était.

Cinq clients prévenus sur onze fiches, sans un mot des autres. Données inventées."""
import json

import pytest
from app.models.entities import Contact
from app.services import civilite_contact
from app.services.memory_tools import execute_create_contact, execute_read_contact
from sqlmodel import select


@pytest.mark.parametrize("demande", [
    "Mets ces gens-là dans mes clients", "J'ai une nouvelle cliente, Mme Lorin", "ajoute-les à mon fichier clients", "Enregistre le client Paul Bertin", "crée une fiche client pour Paul Bertin"])
def test_un_client_dit_client(demande):
    assert civilite_contact.noter_l_etape({"last_name": "Lorin", "stage": "won"}, demande) == {"last_name": "Lorin", "etape": "client actif"}


@pytest.mark.parametrize("demande", ["Ajoute Paul Bertin à mes contacts", "C'est un client potentiel, note-le", "un futur client, Paul Bertin", "Ajoute ce prospect, pas encore client"])
def test_les_autres_restent_des_contacts(demande):
    assert "etape" not in civilite_contact.noter_l_etape({"last_name": "Bertin", "etape": "client actif"}, demande)


async def test_la_fiche_nait_cliente_et_recoit_le_mail_a_tous(db_session):
    await execute_create_contact({"last_name": "Lorin", "email": "lorin@exemple.test", "etape": "client actif"}, db_session, "global")
    await execute_create_contact({"last_name": "Vidal", "email": "vidal@exemple.test"}, db_session, "global")
    db_session.expire_all()
    etapes = {c.last_name: c.stage for c in (await db_session.execute(select(Contact))).scalars()}
    assert etapes == {"Lorin": "active", "Vidal": "contact"}
    lu = json.loads(await execute_read_contact({"query": "tous mes clients"}, db_session, "global"))
    assert lu["comptes"]["fiches_clients"] == 1
    assert "laissees de cote : Vidal" in lu["consigne"] and "Lorin" not in lu["consigne"].split("laissees de cote")[1][:40]
