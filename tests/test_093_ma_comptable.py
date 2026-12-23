"""0.93 (Plateau, passe 9) : « envoie-la à ma comptable » : « je n'ai pas trouvé son adresse », pour le seul cabinet du carnet. Vu à la mesure d'arrivée, corrigé après. Données inventées."""
import json

import pytest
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


@pytest.mark.parametrize(("dit", "rendu"), [("ma comptable", True), ("l'imprimeur", True), ("expert-comptable", True), ("agent immobilier", True),
                                            ("personne d'autre", False), ("ok", False), ("quelqu'un qui aime le rosé", False)])
async def test_le_carnet_n_est_rendu_que_pour_un_metier(db_session, dit, rendu):
    """« personne d'autre » rendait le carnet entier, fiches tirées d'un document comprises : la réponse en était marquée."""
    db_session.add(Contact(last_name="Astoin", company="Cabinet Astoin", email="nadine@cabinet-astoin.test"))
    await db_session.commit()
    assert ("carnet" in json.loads(await execute_read_contact({"query": dit}, db_session, "global"))) is rendu
