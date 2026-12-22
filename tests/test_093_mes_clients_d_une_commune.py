"""0.93 (Plateau, passe 8) : « Écris à mes clients de Volx » : trente-quatre cartes d'envoi, une par personne. Données inventées."""
import json

import pytest
from app.models.entities import Contact
from app.services import tool_confirmations
from app.services.memory_tools import execute_read_contact


async def _commune(session, combien):
    session.add_all([Contact(first_name=f"Prénom{k}", last_name=f"Nom{k}", email=f"c{k}@exemple.test" if k % 5 else None, address=f"{k} rue Haute, 04130 Volx", stage="active") for k in range(combien)])
    session.add_all([Contact(last_name="Ailleurs", email="a@exemple.test", address="1 rue Basse, 04100 Manosque", stage="active")])
    await session.commit()


async def test_au_dela_de_dix_le_texte_et_un_fichier(db_session):
    await _commune(db_session, 30)
    lu = json.loads(await execute_read_contact({"query": "Volx"}, db_session, "global", conversation_id="fil-volx"))
    assert lu["nombre_de_fiches"] == 30 and "N'appelle pas send_email" in lu["consigne"] and "24 adresses, 6 fiches sans e-mail" in lu["consigne"]
    appel = {"format": "xlsx", "title": "Volx", "content": "[[pieces:1]]"}
    contenu = tool_confirmations.canoniser_arguments("generate_document", appel, conversation_id="fil-volx")["content"]
    assert contenu.count("@exemple.test") == 24 and "Ailleurs" not in contenu


@pytest.mark.parametrize("combien", [3, 10])
async def test_en_dessous_chacun_garde_sa_carte(db_session, combien):
    await _commune(db_session, combien)
    lu = json.loads(await execute_read_contact({"query": "Volx"}, db_session, "global", conversation_id="fil-petit"))
    assert lu["nombre_de_fiches"] == combien and "send_email" not in lu["consigne"]
