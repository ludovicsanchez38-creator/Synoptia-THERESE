"""0.93 (Plateau, passe 5) : « relance tous ceux qui me doivent de l'argent » préparait six mails, dont quatre
pour des factures qui n'arrivent à échéance que le 31 décembre. Le tri se lit dans l'outil. Données inventées."""
from datetime import UTC, datetime, timedelta

import pytest
from app.models.entities import Contact, Invoice
from app.services.releve_facturation import CONSIGNE_DE_RELANCE
from app.services.workspace_tools import execute_workspace_tool


def _facture(numero, client, jours, statut="sent", genre="facture"):
    return Invoice(invoice_number=numero, contact_id=client.id, document_type=genre, status=statut, subtotal_ht=100, total_tax=20,
                   total_ttc=120, issue_date=datetime.now(UTC) - timedelta(days=40), due_date=datetime.now(UTC) + timedelta(days=jours))


@pytest.fixture
async def clients(db_session):
    a, b = Contact(company="Salle Inventée"), Contact(company="Syndic Fictif")
    db_session.add_all([a, b])
    await db_session.commit()
    return a, b


async def _lire(session, **arguments):
    return await execute_workspace_tool("search_invoices", arguments, session)


async def test_les_retards_d_un_cote_les_echeances_de_l_autre(db_session, clients):
    a, b = clients
    db_session.add_all([_facture("FACT-1", a, -9), _facture("FACT-2", a, 9), _facture("FACT-3", b, 12),
                        _facture("FACT-4", b, -3, statut="paid"), _facture("DEV-5", b, 12, genre="devis")])
    await db_session.commit()
    rendu = await _lire(db_session)
    retard = rendu.split("En retard, à relancer : ")[1].split("\n")[0]
    a_venir = rendu.split("Pas encore à échéance, à citer sans relancer : ")[1].split("\n")[0]
    assert "FACT-1, Salle Inventée" in retard and "FACT-2" not in retard and "FACT-4" not in retard
    assert "FACT-2" in a_venir and "FACT-3, Syndic Fictif" in a_venir and "DEV-5" not in a_venir
    assert f"échéance le {(datetime.now(UTC) + timedelta(days=12)).date().isoformat()}" in a_venir
    assert CONSIGNE_DE_RELANCE in rendu


async def test_sans_echeance_a_venir_rien_de_plus(db_session, clients):
    db_session.add_all([_facture("FACT-1", clients[0], -9), _facture("FACT-2", clients[1], -2)])
    await db_session.commit()
    rendu = await _lire(db_session)
    assert "Pas encore à échéance" not in rendu and CONSIGNE_DE_RELANCE not in rendu


async def test_les_encaissements_ne_parlent_pas_de_relance(db_session, clients):
    payee = _facture("FACT-1", clients[0], 9, statut="paid")
    payee.payment_date = datetime.now(UTC)
    db_session.add_all([payee, _facture("FACT-2", clients[1], 9)])
    await db_session.commit()
    assert "à citer sans relancer" not in await _lire(db_session, date_de="paiement")
