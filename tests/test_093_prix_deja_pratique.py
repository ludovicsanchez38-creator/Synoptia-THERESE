"""0.93 (Plateau, passe 7) : « Fais les trois devis, 1,5 h de main d'œuvre par véhicule » demandait le taux horaire, écrit sur cent factures,
et « main d'œuvre » cherché dans les pièces répondait « aucune facture ne correspond ». Données inventées."""
from datetime import datetime

from app.models.entities import Contact, Invoice, InvoiceLine
from app.services.llm import LLMService
from app.services.workspace_tools import execute_workspace_tool


async def _pieces(session):
    client = Contact(first_name="Paul", last_name="Aubin", stage="active")
    session.add(client)
    await session.flush()
    for rang, (jour, prix) in enumerate(((datetime(2026, 3, 2), 58.0), (datetime(2026, 11, 4), 62.0), (datetime(2026, 12, 18), 62.0)), 1):
        piece = Invoice(invoice_number=f"FACT-2026-{rang:03d}", contact_id=client.id, document_type="facture", status="paid", issue_date=jour, due_date=jour,
                        subtotal_ht=prix, total_tax=prix * 0.2, total_ttc=prix * 1.2)
        session.add(piece)
        await session.flush()
        session.add(InvoiceLine(invoice_id=piece.id, description="Main d’œuvre (h)", quantity=1, unit_price_ht=prix, tva_rate=20, total_ht=prix, total_ttc=prix * 1.2))
    await session.commit()


async def test_le_dernier_prix_facture_se_retrouve_par_sa_prestation(db_session):
    await _pieces(db_session)
    lu = await execute_workspace_tool("search_invoices", {"query": "main d'oeuvre"}, db_session)
    assert "62.00 EUR HT" in lu and "FACT-2026-003" in lu and "Paul Aubin" in lu
    assert lu.index("62.00") < lu.index("58.00"), "le plus récent d'abord"
    assert "sans le redemander" in lu


async def test_un_client_et_une_reference_restent_ce_qu_ils_sont(db_session):
    await _pieces(db_session)
    assert "3 document(s)" in await execute_workspace_tool("search_invoices", {"query": "Aubin"}, db_session)
    assert "Aucune facture" in await execute_workspace_tool("search_invoices", {"query": "vidange"}, db_session)


def test_un_libelle_proche_se_propose_en_le_disant():
    from app.services.releve_facturation import prix_pratiques

    class _Ligne:
        description, unit_price_ht, tva_rate = "Kit distribution et pompe à eau", 264, 20

    class _Piece:
        id, lines, currency, invoice_number, document_type, issue_date = "p", [_Ligne()], "EUR", "FACT-2026-009", "facture", datetime(2026, 5, 4)

    proches = prix_pratiques([_Piece()], {"p": "Paul Aubin"}, "courroie de distribution")
    assert "264.00 EUR HT" in proches and "Libellés proches" in proches and "04" in proches


def test_un_prix_se_cherche_avant_de_se_demander():
    assert "un prix" in LLMService.QUESTIONS_BLOCK
