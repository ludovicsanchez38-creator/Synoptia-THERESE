"""j-courrier-013. Seule la tâche terminée revient à faire, après accord."""

from datetime import UTC, datetime, time
from types import SimpleNamespace

import pytest
from app.models.database import get_session_context
from app.models.entities import Conversation, Project, Task
from app.services import changements
from app.services.tool_selection import domaines_demandes
from sqlmodel import select

from tests.test_092_relance_annoncee_sans_outil import _jouer, flux_texte
from tests.test_093_changer_depuis_la_conversation import (
    JEUDI,
    OUTIL,
    confirmer,
    outils,
    preparer,
    ranger,
    relire,
)

DEMANDE = dict(quoi="tache", geste="rouvrir", cible="Appeler la scierie")
ECHEANCE = datetime.combine(JEUDI, time(16))


def terminee(**champs):
    return Task(title="Appeler la scierie", status="done", completed_at=datetime.now(UTC),
                priority="high", due_date=ECHEANCE, description="Commande de bois", **champs)


@pytest.mark.parametrize("phrase", [
    "Remets la tâche à faire", "Rouvre ma tâche", "Réouvre la tâche de la scierie", "Remets-la à faire",
])
def test_geste_offert_meme_au_petit_modele(phrase):
    assert "changement" in domaines_demandes([SimpleNamespace(role="user", content=phrase)])
    assert "rouvrir" in changements.PROPRIETES["geste"]["enum"]


@pytest.mark.parametrize("accepter", [True, False])
async def test_remets_la_tache_a_faire_dans_le_fil(client, monkeypatch, accepter):
    identifiant, ouverte = await ranger(terminee(), Task(title=DEMANDE["cible"]))
    _, cartes, _ = await _jouer(client, monkeypatch, "Remets la tâche appeler la scierie à faire", [
        outils((OUTIL, DEMANDE)), flux_texte("Vérifie la tâche.")])
    assert set(cartes) == {OUTIL}
    fil, carte = cartes[OUTIL]["conversation_id"], cartes[OUTIL]["confirmation"]
    contenu = carte["arguments"]
    assert contenu["geste"] == "rouvrir" and "terminée" in contenu["avant"] and "à faire" in contenu["apres"]
    assert "jeudi" in contenu["avant"] and "jeudi" in contenu["apres"]
    assert (await relire(Task, identifiant)).status == "done"
    accord = dict(conversation_id=fil, confirmation_id=carte["confirmation_id"], approved=accepter)
    retour = await client.post("/api/chat/confirm-tool", json=accord)
    assert retour.status_code == 200
    if accepter:
        assert "à faire" in retour.json()["result"]
    else:
        assert retour.json()["status"] == "cancelled"
    assert (await client.post("/api/chat/confirm-tool", json=accord)).status_code == 404
    async with get_session_context() as session:
        taches = {t.id: t for t in (await session.execute(select(Task))).scalars()}
        assert set(taches) == {identifiant, ouverte} and taches[ouverte].status == "todo"
        tache = taches[identifiant]
        assert tache.status == ("todo" if accepter else "done")
        assert (tache.completed_at is None) is accepter
        assert (tache.due_date, tache.priority, tache.description) == (ECHEANCE, "high", "Commande de bois")


@pytest.mark.parametrize("etat", ["todo", "in_progress", "cancelled"])
async def test_seule_une_tache_terminee_peut_revenir(client, etat):
    await ranger(Task(title=DEMANDE["cible"], status=etat))
    with pytest.raises(changements.Refus, match="Aucune tâche terminée"):
        await preparer(**DEMANDE)


async def test_homonymes_et_carte_perimee(client):
    a, b = await ranger(terminee(), terminee())
    with pytest.raises(changements.Refus, match="Plusieurs tâches"):
        await preparer(**DEMANDE)
    carte = await preparer(**{**DEMANDE, "cible": a})
    async with get_session_context() as session:
        (await session.get(Task, a)).status = "cancelled"
        await session.commit()
    assert not (await confirmer(carte))["success"]
    assert (await relire(Task, a)).status == "cancelled" and (await relire(Task, b)).status == "done"


async def test_une_tache_terminee_dans_un_autre_dossier_reste_invisible(client):
    await ranger(Project(id="ici", name="Atelier"), Project(id="ailleurs", name="Autres commandes"))
    await ranger(Conversation(id="fil", title="Atelier", project_id="ici", memory_scope="project"), terminee(project_id="ailleurs"))
    async with get_session_context() as session:
        with pytest.raises(changements.Refus, match="Aucune tâche terminée") as refus:
            await changements.preparer(DEMANDE, session, "fil")
    assert "scierie" not in str(refus.value)


@pytest.mark.parametrize("changement", ["fil", "tache"])
async def test_changement_de_dossier_apres_la_carte(client, changement):
    await ranger(Project(id="ici", name="Atelier"), Project(id="ailleurs", name="Autres commandes"))
    fil, identifiant = await ranger(Conversation(id="fil", title="Atelier", project_id="ici", memory_scope="project"),
                                    terminee(project_id="ici"))
    async with get_session_context() as session:
        carte = await changements.preparer(DEMANDE, session, fil)
        if changement == "fil":
            (await session.get(Conversation, fil)).project_id = "ailleurs"
        else:
            (await session.get(Task, identifiant)).project_id = "ailleurs"
        await session.commit()
    assert not (await confirmer(carte))["success"]
    assert (await relire(Task, identifiant)).status == "done"


async def test_la_tache_du_fil_sans_son_nom(client):
    await ranger(terminee(), Task(title="Regarder la commande", status="todo"))
    carte = await preparer(**{**DEMANDE, "cible": "la tâche"})
    assert "Appeler la scierie" in carte["element"]


async def test_une_ancienne_tache_reste_accessible_et_compte_parmi_les_homonymes(client):
    ancienne = terminee()
    ancienne.completed_at = datetime(2024, 1, 10, tzinfo=UTC)
    identifiant, = await ranger(ancienne)
    async with get_session_context() as session:
        session.add_all(Task(title=f"Commande {i}", status="done", completed_at=datetime.now(UTC)) for i in range(300))
        await session.commit()
    assert (await preparer(**DEMANDE))["_cible"]["id"] == identifiant
    await ranger(terminee())
    with pytest.raises(changements.Refus, match="Plusieurs tâches"):
        await preparer(**DEMANDE)
