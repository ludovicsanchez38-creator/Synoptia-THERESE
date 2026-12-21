"""0.93 : le point du matin qui cite une fiche tirée d'un document en garde l'origine.

Le point s'écrit sur l'ordinateur et montre tout. Mais la question suivante,
dans le même fil, le relit : sans l'accord « documents », le titre d'une tâche
écrite d'après un compte rendu ne doit pas repartir vers un service d'IA.
Données inventées."""

import json
from datetime import UTC, datetime, timedelta

import pytest
from app.models.database import get_session_context
from app.models.entities import (
    Calendar,
    CalendarEvent,
    Contact,
    Invoice,
    Message,
    Programmation,
    Task,
)
from app.services import programmations
from app.services.llm import LLMConfig, LLMProvider
from app.services.origines_documentaires import DOCUMENTS_DU_MESSAGE, ecriture_documentaire
from app.services.provenance_documents import filtrer_historique, provenance
from app.services.providers.base import Message as LLMMessage
from sqlmodel import select

A_HUIT_HEURES = datetime(2026, 12, 21, 8)
HIER = datetime(2026, 12, 1)
MISTRAL = LLMConfig(provider=LLMProvider.MISTRAL, model="mistral-large-4-0")


def _tache() -> list:
    return [Task(title="Rappeler le fournisseur de carrelage", due_date=HIER)]


def _facture() -> list:
    contact = Contact(id="c-fictif", first_name="Paul", last_name="Ferrier")
    return [contact, Invoice(contact_id=contact.id, invoice_number="FACT-2026-900", status="sent", total_ttc=1200.0,
                             client_name="Paul Ferrier", issue_date=HIER, due_date=HIER)]


def _prospect() -> list:
    return [Contact(first_name="Nadia", last_name="Morel", stage="discovery", next_follow_up=HIER)]


def _rendez_vous() -> list:
    debut = datetime.now().replace(hour=12, minute=0, second=0, microsecond=0)
    return [Calendar(id="agenda", summary="Agenda", provider="local"),
            CalendarEvent(id="rdv", calendar_id="agenda", summary="Visite du chantier Ferrier",
                          start_datetime=debut, end_datetime=debut + timedelta(hours=1))]


async def _point_apres(fiches: list, documents: list[str]) -> Message:
    async with get_session_context() as session:
        if documents:
            with ecriture_documentaire("fil-des-notes", documents):
                session.add_all(fiches)
                await session.flush()
        else:
            session.add_all(fiches)
        session.add(Programmation(genre="point", heure="08:00", jours="1234567", derniere_echeance="2026-12-20T22:00"))
    assert await programmations.passer_les_echeances(A_HUIT_HEURES) == 1
    async with get_session_context() as session:
        messages = (await session.execute(select(Message))).scalars().all()
    question, = [m for m in messages if m.role == "user"]
    assert provenance(question) == "sans_document"
    point, = [m for m in messages if m.role == "assistant"]
    return point


def _relu_par_mistral(point: Message) -> list[LLMMessage]:
    message = LLMMessage(role="assistant", content=point.content, contient_documents=provenance(point) != "sans_document")
    return filtrer_historique([message], MISTRAL)[0]


@pytest.mark.parametrize(("fiches", "cite"), [
    (_tache, "carrelage"), (_facture, "FACT-2026-900"), (_prospect, "Nadia Morel"), (_rendez_vous, "chantier Ferrier"),
])
async def test_le_point_qui_cite_une_fiche_tiree_d_un_document_garde_son_origine(client, fiches, cite):
    point = await _point_apres(fiches(), ["compte-rendu.docx"])
    assert cite in point.content, "le point, lui, montre tout"
    assert provenance(point) == "documents"
    assert json.loads(point.extra_data)[DOCUMENTS_DU_MESSAGE] == ["compte-rendu.docx"]
    assert _relu_par_mistral(point) == [], "sans l'accord « documents », rien ne repart"


async def test_un_point_sans_document_se_relit_comme_avant(client):
    point = await _point_apres(_tache(), [])
    assert provenance(point) == "sans_document" and DOCUMENTS_DU_MESSAGE not in (point.extra_data or "")
    assert len(_relu_par_mistral(point)) == 1


async def test_une_fiche_documentaire_absente_du_point_ne_le_marque_pas(client):
    """Une tâche à venir dans un mois n'est pas citée : le point du jour reste libre."""
    async with get_session_context() as session:
        with ecriture_documentaire("fil-des-notes", ["compte-rendu.docx"]):
            session.add(Task(title="Prévoir la visite de mars", due_date=datetime.now(UTC) + timedelta(days=30)))
            await session.flush()
    point = await _point_apres(_tache(), [])
    assert "visite de mars" not in point.content and provenance(point) == "sans_document"
