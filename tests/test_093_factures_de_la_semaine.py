"""0.93 : l'accueil disait « rien de daté dans les sept prochains jours » avec trois factures à échéance.

Une facture émise et pas encore réglée fait partie de ce qui vient ; un brouillon, une facture payée, un devis
ou une échéance plus lointaine, non. Clients et montants inventés."""
from datetime import date, datetime, time, timedelta

from app.models.entities import Contact, Invoice

JOUR = date(2026, 12, 22)


def facture(numero, jours, *, statut="sent", genre="facture", montant=1440.0, devise="EUR"):
    echeance = datetime.combine(JOUR + timedelta(days=jours), time(0))
    return Invoice(contact_id="c-garage", invoice_number=numero, status=statut, document_type=genre, currency=devise, client_name="Garage Mistral",
                   issue_date=echeance - timedelta(days=30), due_date=echeance, subtotal_ht=montant, total_tax=0.0, total_ttc=montant)


async def test_les_factures_a_echeance_sont_dans_la_semaine(client, db_session, monkeypatch):
    monkeypatch.setattr("app.routers.dashboard.date_civile_paris", lambda *_a, **_k: JOUR)
    db_session.add(Contact(id="c-garage", company="Garage Mistral"))
    await db_session.flush()
    db_session.add_all([
        facture("FACT-2026-012", 1), facture("FACT-2026-013", 7, statut="overdue", devise="CHF"), facture("FACT-2026-014", 0), facture("FACT-2026-015", 8),
        facture("BROUILLON-1", 2, statut="draft"), facture("FACT-2026-010", 3, statut="paid"), facture("DEV-2026-004", 3, genre="devis")])
    await db_session.commit()
    a_venir = (await client.get("/api/dashboard/semaine")).json()["a_venir"]
    assert [(e["kind"], e["titre"]) for e in a_venir] == [
        ("facture", "À encaisser : FACT-2026-012, Garage Mistral (1\u202f440,00 €)"), ("facture", "À encaisser : FACT-2026-013, Garage Mistral (1\u202f440,00 CHF)")]
