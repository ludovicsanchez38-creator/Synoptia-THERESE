"""0.93 (Plateau, passe 1) : « combien j'ai de devis en attente et pour quel montant ? »

La réponse disait « aucun devis » alors que trois brouillons attendaient : la
recherche prenait « devis en attente » pour le nom d'un client. Données inventées.
"""

from datetime import datetime

import pytest
from app.models.entities import Contact, Invoice
from app.services.workspace_tools import _filtres_de_facturation, execute_workspace_tool


async def _pieces(session):
    contact = Contact(last_name="Garcin")
    session.add(contact)
    await session.flush()
    for rang, (genre, statut, montant) in enumerate([
        ("devis", "draft", 245.30), ("devis", "sent", 1045.0), ("devis", "accepted", 500.0),
        ("facture", "sent", 218.90), ("facture", "paid", 90.0),
    ]):
        session.add(Invoice(invoice_number=f"P-{rang}", contact_id=contact.id, document_type=genre, status=statut,
                            subtotal_ht=montant, total_tax=0, total_ttc=montant, issue_date=datetime(2026, 12, rang + 1),
                            due_date=datetime(2027, 1, 20)))
    await session.commit()


@pytest.mark.parametrize("arguments", [
    {"document_type": "devis", "statut": "en_attente"}, {"query": "devis en attente"}, {"query": "devis", "statut": "en_attente"},
])
async def test_les_devis_en_attente_se_comptent(db_session, arguments):
    await _pieces(db_session)
    lu = await execute_workspace_tool("search_invoices", arguments, db_session)
    assert lu.startswith("2 document(s)") and "P-0" in lu and "P-1" in lu and "P-2" not in lu and "P-3" not in lu
    assert "245.30 EUR TTC" in lu and "1045.00 EUR TTC" in lu


async def test_le_total_porte_sur_toutes_les_pieces(db_session):
    await _pieces(db_session)
    session = db_session
    contact = Contact(last_name="Teyssier")
    session.add(contact)
    await session.flush()
    for rang in range(12):
        session.add(Invoice(invoice_number=f"D-{rang}", contact_id=contact.id, document_type="devis", status="draft",
                            subtotal_ht=100, total_tax=0, total_ttc=100, issue_date=datetime(2026, 11, 1), due_date=datetime(2027, 1, 1)))
    await session.commit()
    lu = await execute_workspace_tool("search_invoices", {"query": "Teyssier"}, session)
    assert "12 document(s) trouvé(s) (les 10 plus récents sont listés)" in lu and "12 devis (brouillon), 1200.00 EUR TTC" in lu


async def test_un_client_inconnu_ne_fait_pas_dire_aucun_devis(db_session):
    await _pieces(db_session)
    lu = await execute_workspace_tool("search_invoices", {"query": "Dupont"}, db_session)
    assert "ne correspond à « Dupont »" in lu and "3 devis" in lu and "2 factures" in lu


@pytest.mark.parametrize(("query", "attendu"), [
    ("mes devis en attente", ("", "devis", "en_attente")), ("factures impayées", ("", "facture", "envoye")),
    ("factures non payées", ("", "facture", "envoye")), ("devis pas encore envoyés", ("", "devis", "brouillon")),
    ("devis acceptés", ("", "devis", "accepte")), ("brouillons", ("", None, "brouillon")), ("devis", ("", "devis", None)),
    ("FACT-2026-001", ("FACT-2026-001", None, None)), ("devis Garcin", ("Garcin", "devis", None)), ("SCI Les Tilleuls", ("SCI Les Tilleuls", None, None)),
])
def test_ce_que_dit_la_recherche(query, attendu):
    assert _filtres_de_facturation({"query": query}) == attendu
