"""0.93 : « quels sont mes projets en cours ? » répondait « je ne vois aucun projet », avec deux projets
ouverts : aucun outil ne les lisait. La cloison des conversations reste entière. Données inventées."""
import json

import pytest
from app.models.database import get_session_context
from app.models.entities import Conversation, Project
from app.services.workspace_tools import execute_workspace_tool


@pytest.fixture
async def projets(client):
    async with get_session_context() as session:
        session.add_all([Conversation(id="ici", title="Ici"), Conversation(id="ailleurs", title="Ailleurs")])
        session.add_all([
            Project(id="g", name="Rénovation de l'hôtel", budget=12000), Project(id="p", name="Salle de bain", status="on_hold"),
            Project(id="f", name="Chantier fini", status="completed"),
            Project(id="i", name="Né ici", scope="conversation", scope_id="ici"),
            Project(id="a", name="Né ailleurs", scope="conversation", scope_id="ailleurs")])


async def lire(conversation, **arguments):
    async with get_session_context() as session:
        return json.loads(await execute_workspace_tool("list_tasks", arguments, session, conversation_id=conversation))


async def test_les_projets_ouverts_se_lisent(projets):
    lu = await lire("ici")
    assert {"Rénovation de l'hôtel", "Salle de bain", "Né ici"} <= {p["nom"] for p in lu["projets_en_cours"]}
    assert "Chantier fini" not in json.dumps(lu, ensure_ascii=False)
    assert next(p for p in lu["projets_en_cours"] if p["id"] == "g")["budget"] == 12000
    assert next(p for p in lu["projets_en_cours"] if p["id"] == "p")["statut"] == "en pause"


async def test_un_projet_ne_dans_une_autre_conversation_se_nomme_aussi(projets):
    """Décision de Ludo du 22/12 : la question « quels sont mes projets ? » les nomme tous."""
    async with get_session_context() as session:
        session.add(Project(id="s", name="Lot peinture de l'hôtel", scope="project", scope_id="g"))
    lu = await lire("ici")
    assert {p["nom"] for p in lu["projets_en_cours"]} == {
        "Rénovation de l'hôtel", "Salle de bain", "Né ici", "Né ailleurs", "Lot peinture de l'hôtel"}


async def test_au_dela_de_cinquante_le_reste_se_dit(projets):
    async with get_session_context() as session:
        session.add_all([Project(id=f"n{r}", name=f"Chantier {r}") for r in range(50)])
    lu = await lire("ici")
    assert len(lu["projets_en_cours"]) == 50 and lu["autres_projets_en_cours"].startswith("4 de plus")


async def test_une_conversation_rattachee_ne_lit_que_son_projet(projets):
    async with get_session_context() as session:
        session.add(Conversation(id="hotel", title="Hôtel", memory_scope="project", project_id="g"))
    lu = await lire("hotel")
    assert [p["id"] for p in lu["projets_en_cours"]] == ["g"] and "Né ailleurs" not in json.dumps(lu, ensure_ascii=False)


async def test_les_taches_finies_ne_parlent_pas_de_projets(projets):
    assert "projets_en_cours" not in await lire("ici", status="done")
