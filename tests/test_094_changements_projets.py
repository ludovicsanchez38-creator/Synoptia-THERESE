"""Le projet nommé dans le fil ne change qu’à l’accord et reste seul concerné."""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from app.models.entities import Conversation, Project, Task
from app.services import changements_projets as projets
from app.services.audit import ActivityLog
from app.services.changements import Refus
from sqlmodel import select


@pytest.fixture
async def dossier(db_session, monkeypatch):
    indexer = AsyncMock()
    monkeypatch.setattr("app.routers.memory._embed_project", indexer)
    db_session.add_all([
        Project(id="a", name="Chantier des Tilleuls", budget=320, notes="Garder le portillon"),
        Project(id="b", name="Cour des Mimosas", status="on_hold"),
        Project(id="c", name="Verger", status="completed"),
        Project(id="d", name="Belvédère", status="cancelled"),
    ])
    await db_session.commit()
    db_session.add_all([Task(id="t", title="Peindre", project_id="a"),
                        Conversation(id="fil", title="Chantier", project_id="a", memory_scope="project")])
    await db_session.commit()
    return db_session, indexer


async def preparer(dossier, cible="Tilleuls", geste="terminer", titre=None, fil=None, projet=None):
    perimetre = SimpleNamespace(conversation_id=fil, scope="project" if projet else "global", scope_id=projet)
    arguments = {"quoi": "projet", "cible": cible, "geste": geste, "titre": titre}
    return await projets.preparer(arguments, geste, dossier[0], perimetre)


async def clic(dossier, carte, geste="terminer"):
    return await projets.faire(geste, carte.cible, carte.valeurs, vars(carte), dossier[0])


@pytest.mark.parametrize(("cible", "etat"), [("le chantier des Tilleuls", "en cours"), ("b", "en pause")])
async def test_terminer_ne_touche_pas_aux_taches_ni_au_budget(dossier, cible, etat):
    session, indexer = dossier
    carte = await preparer(dossier, cible)
    assert (carte.avant, carte.apres) == (etat, "terminé")
    assert "tâches" in carte.a_savoir[0]
    assert (await session.get(Project, carte.cible["id"])).status != "completed"
    indexer.assert_not_awaited()
    assert "terminé" in await clic(dossier, carte)
    indexer.assert_awaited_once()
    assert (await session.get(Project, carte.cible["id"], populate_existing=True)).status == "completed"
    assert (await session.get(Task, "t")).status == "todo"
    assert (await session.get(Project, "a")).budget == 320
    with pytest.raises(Refus, match="changé"):
        await clic(dossier, carte)
    indexer.assert_awaited_once()


async def test_renommer_garde_le_lien_les_notes_et_le_statut(dossier):
    session, indexer = dossier
    carte = await preparer(dossier, "a", "modifier", "  Cour des Tilleuls  ", "fil", "a")
    assert (carte.avant, carte.apres) == ("Chantier des Tilleuls", "Cour des Tilleuls")
    assert "portillon" not in repr(carte)
    assert (await session.get(Project, "a")).name == carte.avant
    assert carte.apres in await clic(dossier, carte, "modifier")
    projet = await session.get(Project, "a", populate_existing=True)
    assert (projet.name, projet.status, projet.notes) == (carte.apres, "active", "Garder le portillon")
    assert (await session.get(Conversation, "fil")).project_id == "a"
    assert (await session.get(Task, "t")).project_id == "a"
    indexer.assert_awaited_once()
    trace = (await session.execute(select(ActivityLog).where(ActivityLog.resource_id == "a"))).scalar_one()
    assert trace.action == "project_updated" and "name" in trace.details


@pytest.mark.parametrize(("cible", "geste", "titre", "motif"), [
    ("Tilleuls", "modifier", " ", "nouveau nom"),
    ("Tilleuls", "modifier", "Chantier des Tilleuls", "déjà"),
    ("Tilleuls", "annuler", None, "suppression"),
    ("Tilleuls", "terminer", "Nouvelle cour", "autre carte"),
    ("Verger", "terminer", None, "déjà terminé"),
    ("Belvedere", "terminer", None, "déjà annulé"),
    ("chantier des Lilas", "terminer", None, "Aucun projet"),
    ("", "terminer", None, "Aucun projet"),
])
async def test_une_demande_sans_geste_possible_ne_pose_pas_de_carte(dossier, cible, geste, titre, motif):
    with pytest.raises(Refus, match=motif):
        await preparer(dossier, cible, geste, titre)
    dossier[1].assert_not_awaited()


async def test_ambiguite_puis_identifiant(dossier):
    session, _ = dossier
    session.add(Project(id="e", name="Allée des Tilleuls"))
    await session.commit()
    with pytest.raises(Refus, match="Plusieurs projets"):
        await preparer(dossier)
    assert (await preparer(dossier, "e")).element == "Projet « Allée des Tilleuls »"


@pytest.mark.parametrize("fil,projet", [("fil", "a"), ("fil", None), (None, "a")])
async def test_un_dossier_ne_revele_pas_son_voisin(dossier, fil, projet):
    with pytest.raises(Refus, match="Aucun projet") as erreur:
        await preparer(dossier, "b", fil=fil, projet=projet)
    assert "Mimosas" not in str(erreur.value)


@pytest.mark.parametrize("cause", ["fil", "nom", "budget", "carte", "supplement"])
async def test_refus_au_clic_si_la_carte_ne_tient_plus(dossier, cause):
    session, indexer = dossier
    carte = await preparer(dossier, fil="fil", projet="a")
    projet = await session.get(Project, "a")
    if cause == "fil":
        (await session.get(Conversation, "fil")).project_id = "b"
    elif cause == "nom":
        projet.name = "Autre nom"
    elif cause == "budget":
        from app.models.schemas import ProjectUpdate
        from app.routers import memory

        await memory.update_project("a", ProjectUpdate(budget=150), session)
        indexer.reset_mock()
    elif cause == "carte":
        carte.apres = "supprimé"
    else:
        carte.valeurs["budget"] = 0
    await session.commit()
    with pytest.raises(Refus):
        await clic(dossier, carte)
    assert (await session.get(Project, "a", populate_existing=True)).status == "active"
    assert projet.budget == (150 if cause == "budget" else 320)
    indexer.assert_not_awaited()


async def test_ne_pas_confondre_deux_lots_d_un_chantier(dossier):
    session, _ = dossier
    session.add(Project(id="e", name="Chantier des Lilas B"))
    await session.commit()
    with pytest.raises(Refus, match="Aucun projet"):
        await preparer(dossier, "Chantier des Lilas A")


async def test_renomme_le_dans_le_dossier_apres_la_fin(dossier):
    carte = await preparer(dossier, "Tilleuls", fil="fil", projet="a")
    await clic(dossier, carte)
    suite = await preparer(dossier, "ce projet", "modifier", "Cour des Tilleuls", "fil", "a")
    assert suite.avant == "Chantier des Tilleuls"
    await clic(dossier, suite, "modifier")
    projet = await dossier[0].get(Project, "a", populate_existing=True)
    assert (projet.name, projet.status) == ("Cour des Tilleuls", "completed")
