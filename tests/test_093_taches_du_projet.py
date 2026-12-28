"""0.93, Plateau (passe 3) : « Crée un projet avec trois tâches » créait les quatre
sans lien, la fiche du projet restait vide. Données inventées."""
from datetime import date, timedelta

import pytest
from app.models.entities import Project, Task
from app.services.taches_du_projet import projet_de_la_tache
from sqlmodel import select

from tests.test_093_projet_du_contact import _cartes, _repondre

PROJET = {"name": "Vélos à l'hôtel", "description": "Location pour les clients"}


def _tache():
    # La demande de _cartes dit « dans une semaine ». La date de la réponse simulée doit suivre le jour du test.
    return {"title": "Préparer les contrats", "due_date": (date.today() + timedelta(days=7)).isoformat()}


@pytest.mark.parametrize("premier,second,recus", [
    ("create_project", "create_task", (None, "Elle est dans le projet Vélos à l'hôtel.")),
    ("create_task", "create_project", ("Elle rejoindra le projet Vélos à l'hôtel quand il sera créé.", "La tâche déjà créée le rejoint."))])
async def test_la_tache_rejoint_le_projet_dans_les_deux_ordres(client, db_session, monkeypatch, premier, second, recus):
    tache = _tache()
    cartes, fil, _ = await _cartes(client, monkeypatch, ("create_project", PROJET), ("create_task", tache))
    assert cartes["create_task"]["arguments"]["due_date"] == tache["due_date"]
    assert cartes["create_task"]["arguments"]["project_name"] == "Vélos à l'hôtel", "la carte dit le lien"
    for outil, attendu in zip((premier, second), recus, strict=True):
        recu = await _repondre(client, cartes[outil], fil)
        assert attendu is None or recu.endswith(attendu), recu
    projet = (await db_session.execute(select(Project))).scalars().one()
    assert (await db_session.execute(select(Task.project_id))).scalars().all() == [projet.id]


async def test_le_projet_refuse_laisse_la_tache_seule(client, db_session, monkeypatch):
    cartes, fil, _ = await _cartes(client, monkeypatch, ("create_project", PROJET), ("create_task", _tache()))
    await _repondre(client, cartes["create_project"], fil, oui=False)
    recu = await _repondre(client, cartes["create_task"], fil)
    assert "projet" not in recu
    assert (await db_session.execute(select(Task.project_id))).scalars().all() == [None]


async def test_une_tache_ajoutee_plus_tard_se_reconnait_au_nom(db_session):
    db_session.add(Project(name="Vélos à l'hôtel", scope="conversation", scope_id="fil-a"))
    db_session.add(Project(name="Autre", scope="conversation", scope_id="fil-b"))
    await db_session.commit()

    async def lire(demande, fil="fil-a", projets=()):
        return await projet_de_la_tache(db_session, list(projets), demande, fil)

    assert await lire("Ajoute une tâche au projet vélos à l’hôtel : appeler Claire") == "Vélos à l'hôtel"
    assert await lire("Ajoute une tâche : appeler Claire") is None
    assert await lire("Ajoute une tâche au projet Autre") is None, "un projet d'un autre fil reste cloisonné"
    assert await lire("x", projets=[{"name": "A"}, {"name": "B"}]) is None, "deux projets : aucun n'est choisi"
