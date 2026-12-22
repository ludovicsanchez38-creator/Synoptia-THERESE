"""0.93 (Plateau, passe 6) : « Fais un mail à tous mes clients » en trouvait quatre sur six.

L'outil ne savait lire qu'une fiche à la fois, par son nom : le modèle devinait la liste, et le disait
comme si elle était complète. Données inventées."""
import json
from datetime import datetime

import pytest
from app.models.entities import Contact, Invoice
from app.services.memory_tools import _TOUT_LE_CARNET_RE, execute_read_contact
from app.services.tool_capabilities import capacites_outils


async def _carnet(session, combien: int = 7):
    fiches = [Contact(first_name=f"P{k}", last_name=f"Client{k}", company=f"Société {k}", email=f"c{k}@exemple.test", stage="active") for k in range(combien)]
    fiches += [Contact(first_name="Lucie", last_name="Arnal", stage="contact"), Contact(company="Mairie", stage="discovery")]
    session.add_all(fiches)
    await session.flush()
    session.add(Invoice(invoice_number="FACT-2026-001", contact_id=fiches[-1].id, document_type="facture", status="sent", due_date=datetime(2027, 1, 31)))
    session.add(Invoice(invoice_number="BROUILLON-1", contact_id=fiches[-2].id, document_type="facture", status="draft", due_date=datetime(2027, 1, 31)))
    await session.commit()
    return fiches


@pytest.mark.parametrize("demande", ["tous", "clients", "tous mes clients", "Clients actifs", "liste des contacts"])
async def test_le_carnet_entier_se_lit_d_un_coup(db_session, demande):
    await _carnet(db_session)
    lu = json.loads(await execute_read_contact({"query": demande}, db_session, "global"))
    assert lu["total"] == 9 and len(lu["contacts"]) == 9 and "COMPLETE" in lu["consigne"]
    par_nom = {c["nom"] or c["entreprise"]: c for c in lu["contacts"]}
    assert par_nom["P3 Client3"]["email"] == "c3@exemple.test" and par_nom["P3 Client3"]["etape"]
    assert par_nom["Mairie"]["deja_facture"] and not par_nom["Lucie Arnal"]["deja_facture"], "un brouillon n'est pas une facture"


async def test_un_nom_reste_une_recherche(db_session):
    await _carnet(db_session)
    lu = json.loads(await execute_read_contact({"query": "Lucie"}, db_session, "global"))
    assert lu["count"] == 1 and "total" not in lu
    assert not _TOUT_LE_CARNET_RE.match("client3") and not _TOUT_LE_CARNET_RE.match("mairie")


async def test_plus_de_cinq_fiches_du_meme_nom_se_disent(db_session):
    await _carnet(db_session)
    lu = json.loads(await execute_read_contact({"query": "Société"}, db_session, "global"))
    assert lu["count"] == 5 and "7 fiches correspondent" in lu["consigne"]


async def test_le_carnet_reste_cloisonne(db_session):
    db_session.add(Contact(last_name="Secret", scope="project", scope_id="autre-dossier"))
    await _carnet(db_session)
    lu = json.loads(await execute_read_contact({"query": "tous"}, db_session, "global"))
    assert lu["total"] == 9 and "Secret" not in json.dumps(lu)


def test_le_modele_sait_demander_la_liste():
    assert "tous mes clients" in capacites_outils(["read_contact"])
