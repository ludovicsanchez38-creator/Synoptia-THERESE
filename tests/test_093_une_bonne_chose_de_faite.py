"""0.93 (Plateau, passe 9) : « j'ai enfin eu le tonnelier, une bonne chose de faite » : « parfait ! », et la tâche restait ouverte.

Le moteur rapproche le message des tâches par leurs mots et par leur son, sans lire de tournure ; le modèle juge."""
import pytest
from app.models.entities import Project, Task
from app.services.taches_evoquees import evoque, note_des_taches

TACHE = "Appeler le tonnelier pour les deux barriques"


@pytest.mark.parametrize("message", [
    "Ça y est, j'ai enfin eu le tonnelier, une bonne chose de faite", "g eu le tonelier c reglé", "tonnelier appelé", "pour les barriques c'est bon, il passe en janvier"])
def test_la_tache_du_tonnelier_est_reconnue(message):
    assert evoque(message, TACHE)


@pytest.mark.parametrize("message", ["J'ai appelé Régis ce matin", "Fais-moi un devis pour deux cartons", "c réglé", "bonjour"])
def test_un_verbe_ou_un_mot_de_tous_les_jours_ne_suffit_pas(message):
    assert not evoque(message, TACHE)


async def test_seules_les_taches_ouvertes_et_a_portee_sont_citees(db_session):
    db_session.add(Project(id="p1", name="Chai"))
    for titre, etat, projet in ((TACHE, "todo", None), ("Payer le tonnelier", "done", None), ("Rappeler le tonnelier du chai", "todo", "p1"), ("Trier les bouchons", "todo", None)):
        db_session.add(Task(title=titre, status=etat, project_id=projet))
    await db_session.commit()
    note = await note_des_taches(db_session, "g eu le tonelier c reglé")
    assert f"« {TACHE} »" in note and "Payer" not in note and "chai" not in note and "bouchons" not in note and "geste=terminer" in note
    assert "du chai" in await note_des_taches(db_session, "g eu le tonelier c reglé", "p1")
    assert await note_des_taches(db_session, "Quel temps de séchage pour cette peinture ?") == ""
