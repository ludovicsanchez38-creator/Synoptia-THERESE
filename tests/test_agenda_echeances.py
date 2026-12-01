"""L'Agenda lit les dates civiles locales, indépendamment du calendrier sélectionné."""

from datetime import datetime

import pytest
from app.models.entities import (
    Calendar,
    CalendarEvent,
    Contact,
    EmailAccount,
    EmailFollowUp,
    EmailMessage,
    Task,
)
from sqlmodel import select

ROUTE = "/api/calendar/echeances"
PLAGE = {"debut": "2026-11-30", "fin": "2026-12-07"}


@pytest.mark.asyncio
async def test_agenda_lit_les_origines_sans_creer_de_rendez_vous(client, db_session):
    compte = EmailAccount(id="compte", email="louis@example.test")
    message = EmailMessage(
        id="msg",
        account_id=compte.id,
        thread_id="fil",
        subject="Courbes de pression",
        from_email="atelier@example.test",
        to_emails="[]",
        date=datetime(2026, 11, 28),
        internal_date=datetime(2026, 11, 28),
        labels="[]",
    )
    db_session.add(compte)
    await db_session.flush()
    db_session.add(message)
    await db_session.flush()
    db_session.add_all([
        Task(id="ancienne", title="Relever les pressions", due_date=datetime(2026, 11, 30)),
        Task(id="fin", title="Appeler le site voisin", due_date=datetime(2026, 12, 7)),
        Task(id="annulee", title="Déplacement annulé", due_date=datetime(2026, 12, 2), status="cancelled"),
        Task(id="sans-date", title="Préparer le salon"),
        Task(id="close", title="Valider le devis", due_date=datetime(2026, 12, 3), status="done"),
        Contact(id="louis", first_name="Louis", last_name="Terrain", next_follow_up=datetime(2026, 12, 4, 9)),
        Contact(id="archive", stage="archive", next_follow_up=datetime(2026, 12, 4, 9)),
        EmailFollowUp(id="suivi", email_message_id=message.id, due_date="2026-12-02T09:00:00"),
        EmailFollowUp(id="classe", email_message_id=message.id, due_date="2026-12-01", status="done"),
        EmailFollowUp(id="renonce", email_message_id=message.id, due_date="2026-12-01", status="cancelled"),
    ])
    await db_session.commit()

    attendus = [
        {"type": "tache", "id": "ancienne", "titre": "Relever les pressions", "jour": "2026-11-30", "terminee": False},
        {"type": "relance-email", "id": "classe", "titre": "Courbes de pression", "jour": "2026-12-01", "terminee": True},
        {"type": "relance-email", "id": "suivi", "titre": "Courbes de pression", "jour": "2026-12-02", "terminee": False},
        {"type": "tache", "id": "close", "titre": "Valider le devis", "jour": "2026-12-03", "terminee": True},
        {"type": "relance-contact", "id": "louis", "titre": "Louis Terrain", "jour": "2026-12-04", "terminee": False},
    ]
    for _ in range(2):
        reponse = await client.get(ROUTE, params=PLAGE)
        assert reponse.status_code == 200
        assert reponse.json() == attendus

    assert (await db_session.execute(select(CalendarEvent))).scalars().all() == []
    assert (await db_session.execute(select(Calendar))).scalars().all() == []


@pytest.mark.asyncio
@pytest.mark.parametrize("debut,fin", [
    ("2026-12-01", "2026-12-01"),
    ("2026-12-07", "2026-11-30"),
    ("2026-11-30", "2027-01-12"),
    ("2026-02-30", "2026-03-04"),
])
async def test_agenda_refuse_les_plages_invalides(client, debut, fin):
    reponse = await client.get(ROUTE, params={"debut": debut, "fin": fin})
    assert reponse.status_code == 422
