"""0.93 (Plateau, passe 11) : « Patrice veut un Excel des factures d'octobre à décembre ». Patrice est le comptable : ses factures n'existent pas, et THÉRÈSE
demandait « le nom exact du client »."""
from datetime import datetime

from app.models.entities import Contact, Invoice
from app.services.workspace_tools import execute_workspace_tool


async def _carnet(session):
    client, comptable = Contact(first_name="Bernard", last_name="Garcin", company="Transports Garcin"), Contact(first_name="Patrice", last_name="Viguier", company="Cabinet Viguier")
    session.add_all([client, comptable, Contact(first_name="Patrice", last_name="Aubert")])
    await session.flush()
    session.add(Invoice(invoice_number="FACT-2026-001", contact_id=client.id, document_type="facture", status="sent", subtotal_ht=780, total_tax=156, total_ttc=936,
                        issue_date=datetime(2026, 11, 3), due_date=datetime(2026, 12, 3)))
    await session.commit()


async def test_une_personne_du_carnet_sans_piece_attend_peut_etre_le_tableau(db_session):
    await _carnet(db_session)
    lu = await execute_workspace_tool("search_invoices", {"query": "Cabinet Viguier", "document_type": "facture"}, db_session)
    assert "est au carnet" in lu and "sans query" in lu and "Vérifie la référence" not in lu


async def test_un_inconnu_ou_deux_homonymes_gardent_la_reponse_d_avant(db_session):
    await _carnet(db_session)
    for query in ("Dupont", "Patrice"):
        lu = await execute_workspace_tool("search_invoices", {"query": query}, db_session)
        assert f"ne correspond à « {query} »" in lu and "est au carnet" not in lu


async def test_un_client_facture_se_retrouve_comme_avant(db_session):
    await _carnet(db_session)
    lu = await execute_workspace_tool("search_invoices", {"query": "Garcin"}, db_session)
    assert "FACT-2026-001" in lu and "est au carnet" not in lu
