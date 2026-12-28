"""L’agenda écrit le rendez-vous après accord. Le journal sait si la création a abouti."""

import json
from datetime import datetime, timedelta

import pytest
from app.models.database import get_session_context
from app.models.entities import CalendarEvent, Conversation
from app.services.action_journal import issue_structuree
from app.services.tool_confirmations import register_pending
from app.services.workspace_tools import get_calendar_confirmation_destination
from sqlmodel import select


async def _confirmer(client, titre, accord=True):
    debut = (datetime.now() + timedelta(days=3)).replace(hour=10, minute=0, second=0, microsecond=0)
    async with get_session_context() as session:
        session.add(Conversation(id="essai", title="Mes disponibilités"))
        destination = await get_calendar_confirmation_destination(session)
    identifiant = register_pending("create_calendar_event", {
        "summary": titre, "start": debut.isoformat(), "end": (debut + timedelta(hours=1)).isoformat(),
        "_confirmation_destination": destination, "_provenance_documents": "sans_document",
    }, conversation_id="essai")
    decision = {"confirmation_id": identifiant, "approved": accord, "conversation_id": "essai"}
    rep = await client.post("/api/chat/confirm-tool", json=decision)
    assert rep.status_code == 200, rep.text
    assert (await client.post("/api/chat/confirm-tool", json=decision)).status_code == 404
    async with get_session_context() as session:
        visites = (await session.execute(select(CalendarEvent.summary))).scalars().all()
    lignes = (await client.get("/api/crm/activities?type=agent_action")).json()
    assert len(lignes) == 1
    assert lignes[0]["execution_id"] == identifiant
    assert titre not in json.dumps(lignes, ensure_ascii=False)
    return rep.json(), visites, json.loads(lignes[0]["extra_data"])


async def test_la_creation_confirmee_est_reussie_dans_le_journal(client):
    titre = "Essayage du fauteuil"
    reponse, visites, trace = await _confirmer(client, titre)
    assert visites == [titre]
    assert "Événement créé" in reponse["result"] and titre in reponse["result"]
    assert trace["outcome"] == "reussie"


async def test_l_annulation_ne_cree_pas_de_rendez_vous(client):
    _, visites, trace = await _confirmer(client, "Remise de la tenture", accord=False)
    assert not visites
    assert trace["outcome"] == "annulee"


@pytest.mark.parametrize("texte", ["Événement créé : **Visite**", "Aucune réponse de l’agenda."])
def test_le_texte_ne_prouve_pas_la_creation(texte):
    assert issue_structuree("create_calendar_event", texte) == {"outcome": "indeterminee"}


async def test_sans_reponse_de_l_agenda_le_journal_ne_conclut_pas(client, monkeypatch):
    from app.services import workspace_tools

    class Agenda:
        async def create_event(self, demande):
            raise TimeoutError

    async def indisponible(*args, **kwargs):
        return Agenda(), "essai", None

    monkeypatch.setattr(workspace_tools, "_get_calendar_provider", indisponible)
    _, visites, trace = await _confirmer(client, "Visite du local")
    assert not visites
    assert trace["outcome"] == "indeterminee"
