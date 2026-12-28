"""Depuis un projet, la réponse sur les tâches précise ce qui a été lu."""

import json
from datetime import datetime, timedelta

import pytest
from app.models.database import get_session_context
from app.models.entities import Conversation, Project, Task
from app.routers import chat
from app.services.context import ContextWindow
from app.services.providers.base import Message, StreamEvent, ToolCall
from app.services.workspace_tools import execute_workspace_tool


@pytest.fixture
async def deux_retards(client):
    hier = datetime.now() - timedelta(days=1)
    async with get_session_context() as session:
        session.add_all([Project(id="atelier", name="Mon premier projet"), Project(id="autre", name="Annexe privée")])
        session.add_all([
            Conversation(id="dedans", title="La suite", project_id="atelier", memory_scope="project"),
            Conversation(id="dehors", title="Tout le travail"),
            Task(title="Livrer les rouleaux", due_date=hier),
            Task(title="Laver les vélos", due_date=hier, project_id="autre"),
        ])


async def _lire(fil, **arguments):
    async with get_session_context() as session:
        return json.loads(await execute_workspace_tool("list_tasks", arguments, session, conversation_id=fil))


async def test_quelles_taches_sont_en_retard(deux_retards):
    tout = await _lire("dehors")
    assert {t["title"] for t in tout["tasks"]} == {"Livrer les rouleaux", "Laver les vélos"}
    assert "portee_des_taches" not in tout
    ici = await _lire("dedans")
    assert ici["tasks"] == []
    assert all(x not in json.dumps(ici, ensure_ascii=False) for x in ("rouleaux", "vélos", "Annexe privée"))
    assert "ce projet" in ici["portee_des_taches"]
    assert "Tâches" in ici["portee_des_taches"]


async def test_lire_les_taches_terminees_garde_le_meme_perimetre(deux_retards):
    async with get_session_context() as session:
        session.add(Task(title="Réparer la porte", status="done", project_id="atelier"))
    ici = await _lire("dedans", status="done")
    assert [t["title"] for t in ici["tasks"]] == ["Réparer la porte"]
    assert "projets_en_cours" not in ici
    assert "ce projet" in ici["portee_des_taches"]
    assert "Tâches" in ici["portee_des_taches"]


class _Modele:
    config = None

    def prepare_context(self, messages):
        return ContextWindow(messages=messages)

    async def continue_with_tool_results(self, *args, **kwargs):
        yield StreamEvent(type="text", content="Voici le résultat de la lecture.")
        yield StreamEvent(type="done", stop_reason="end_turn")


async def _reponse(fil, question):
    appel = ToolCall(id="liste", name="list_tasks", arguments={})
    outils = [{"type": "function", "function": {"name": appel.name}}]
    contexte = ContextWindow(messages=[Message(role="user", content=question)])
    async with get_session_context() as session:
        return [json.loads(bloc.removeprefix("data: ")) async for bloc in chat._execute_tools_and_continue(
            _Modele(), None, contexte, "", [appel], outils, fil, 3, session=session,
        )]


async def test_la_personne_lit_la_limite_meme_si_le_modele_l_oublie(deux_retards):
    evenements = await _reponse("dedans", "Quelles tâches sont en retard ?")
    avis = [e["content"] for e in evenements if e.get("limite_recherche")]
    assert len(avis) == 1
    assert "ce projet" in avis[0] and "Tâches" in avis[0]
    assert any("Voici le résultat" in e.get("content", "") for e in evenements if e["type"] == "text")


async def test_aucun_avis_dans_la_conversation_generale(deux_retards):
    evenements = await _reponse("dehors", "Quelles tâches sont en retard ?")
    assert not any(e.get("limite_recherche") for e in evenements)
    assert any("Voici le résultat" in e.get("content", "") for e in evenements if e["type"] == "text")


async def test_l_absence_de_taches_urgentes_ne_vide_pas_le_projet(deux_retards):
    async with get_session_context() as session:
        session.add(Task(title="Prendre les mesures", priority="low", project_id="atelier"))
    filtre = await _lire("dedans", priority="urgent")
    assert filtre["tasks"] == []
    assert "ce projet" in filtre["portee_des_taches"]
    assert "aucune tâche" not in filtre["portee_des_taches"]
    liste = await _lire("dedans")
    assert [t["title"] for t in liste["tasks"]] == ["Prendre les mesures"]
    assert "aucune tâche" not in liste["portee_des_taches"]


@pytest.mark.parametrize("question", [
    "J’ai laissé passer une date ?",
    "Tu peux faire le point sur ce qui traîne ?",
    "Il fallait finir quoi avant ce matin ?",
])
async def test_la_limite_depend_du_projet_et_de_la_lecture(deux_retards, question):
    evenements = await _reponse("dedans", question)
    avis = [e["content"] for e in evenements if e.get("limite_recherche")]
    assert len(avis) == 1
    assert "aucune tâche dans ce projet" in avis[0]
    assert "ouvre « Tâches »" in avis[0]
    assert all(x not in json.dumps(evenements, ensure_ascii=False) for x in ("rouleaux", "vélos", "Annexe privée"))
