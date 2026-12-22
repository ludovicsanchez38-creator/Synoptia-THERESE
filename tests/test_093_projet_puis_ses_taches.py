"""0.93 : « crée un projet avec trois tâches » : le modèle prépare le projet, puis les tâches au tour
suivant. Les quatre se créaient, le projet restait vide. Même chose pour la fiche puis son projet."""
import pytest
from app.models.entities import Contact, Project, Task
from app.services.providers.base import LLMProvider
from sqlmodel import select

from tests.test_092_relance_annoncee_sans_outil import CONTACT, _jouer, flux_texte
from tests.test_093_projet_du_contact import _repondre
from tests.test_chat_contact_puis_tache import flux_outils

PROJET = {"name": "Chantier Les Cèdres"}


def tour(*appels):
    return flux_outils(LLMProvider.SYNTHETIC, list(appels))


@pytest.mark.parametrize("ordre", [("create_project", "create_task"), ("create_task", "create_project")])
async def test_les_taches_du_tour_suivant_rejoignent_le_projet(client, db_session, monkeypatch, ordre):
    _, cartes, _ = await _jouer(client, monkeypatch, "Crée un projet Chantier Les Cèdres avec une tâche : tirer les gaines", [
        tour(("create_project", PROJET)), tour(("create_task", {"title": "Tirer les gaines"})), flux_texte("Tout attend ta confirmation.")])
    assert cartes["create_task"]["confirmation"]["arguments"]["project_name"] == "Chantier Les Cèdres", "la carte dit le lien"
    fil = cartes["create_project"]["conversation_id"]
    for outil in ordre:
        await _repondre(client, cartes[outil]["confirmation"], fil)
    projet = (await db_session.execute(select(Project))).scalars().one()
    assert (await db_session.execute(select(Task.project_id))).scalars().all() == [projet.id]


async def test_le_projet_du_tour_suivant_rejoint_la_fiche(client, db_session, monkeypatch):
    projet = {"name": f"Rénovation {CONTACT['last_name']}"}
    _, cartes, _ = await _jouer(client, monkeypatch, "Crée la fiche de Paul Ferrier puis son projet de rénovation", [
        tour(("create_contact", CONTACT)), tour(("create_project", projet)), flux_texte("Tout attend ta confirmation.")])
    fil = cartes["create_contact"]["conversation_id"]
    for outil in ("create_contact", "create_project"):
        await _repondre(client, cartes[outil]["confirmation"], fil)
    fiche = (await db_session.execute(select(Contact))).scalars().one()
    assert (await db_session.execute(select(Project.contact_id))).scalars().all() == [fiche.id]
