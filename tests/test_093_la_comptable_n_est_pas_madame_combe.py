"""0.93 (Plateau, passe 11) : « transfert la facture à ma comptable » : « comptable » ressemblait à « Combe », une cliente, et la fiche du cabinet
n'était pas montrée. L'adresse était redemandée. Données inventées."""
import json

from app.models.entities import Contact
from app.services.memory_tools import execute_read_contact


async def test_un_nom_proche_ne_cache_pas_le_cabinet(db_session):
    for prenom, nom, societe in (("Régine", "Combe", "Les Amis du Lavoir"), ("Sylvie", "Arnoux", "Cabinet Arnoux")):
        db_session.add(Contact(first_name=prenom, last_name=nom, company=societe, email=f"{nom.lower()}@exemple.test"))
    await db_session.commit()
    lu = json.loads(await execute_read_contact({"query": "comptable"}, db_session, "global"))
    assert lu["found"] is False and {c["entreprise"] for c in lu["carnet"]} == {"Les Amis du Lavoir", "Cabinet Arnoux"}
    assert "une seule fiche" in lu["message"] and "Combe" not in lu["message"], "un nom du carnet ne va jamais dans la consigne"


async def test_un_nom_mal_ecrit_se_demande_toujours(db_session):
    db_session.add(Contact(first_name="Régine", last_name="Combe", company="Les Amis du Lavoir", email="combe@exemple.test"))
    await db_session.commit()
    for dit in ("combbe", "Combbe"):
        lu = json.loads(await execute_read_contact({"query": dit}, db_session, "global"))
        assert lu["suggestions"] == ["Régine Combe (Les Amis du Lavoir)"] and "Voulais-tu dire" in lu["message"]
