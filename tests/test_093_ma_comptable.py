"""0.93 (Plateau, passe 9) : « envoie-la à ma comptable » : « je n'ai pas trouvé son adresse », pour le seul cabinet du carnet. Vu à la mesure d'arrivée, corrigé après. Données inventées."""
import json

from app.models.entities import Contact
from app.services.memory_tools import execute_read_contact


async def test_ma_comptable_se_cherche_dans_le_carnet(db_session):
    for nom, societe, mail in (("Astoin", "Cabinet Astoin", "nadine@cabinet-astoin.test"), ("Amphoux", "Cave du Pont", "regis@cave.test")):
        db_session.add(Contact(last_name=nom, company=societe, email=mail))
    await db_session.commit()
    lu = json.loads(await execute_read_contact({"query": "comptable"}, db_session, "global"))
    assert lu["found"] is False and {c["entreprise"] for c in lu["carnet"]} == {"Cabinet Astoin", "Cave du Pont"} and "une seule fiche" in lu["message"]
    nom = json.loads(await execute_read_contact({"query": "Théo Garnier"}, db_session, "global"))
    assert nom["found"] is False and "carnet" not in nom, "un nom inconnu n'est pas un métier : la fiche reste à créer"
