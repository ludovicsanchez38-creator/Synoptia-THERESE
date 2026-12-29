"""Un mot commun avec une tâche ne complète pas une ligne à facturer."""

import pytest
from app.models.entities import Task
from app.services.taches_evoquees import note_des_taches


@pytest.mark.parametrize(("titre", "demande"), [
    ("Enlever les tentures du théâtre", "Tentures livrées chez Anne, facture 470 euros et envoie le PDF."),
    ("Préparer la verrière du musée", "La verrière de Luc est prête. Tu peux la lui facturer ?"),
    ("Acheter les cordes du conservatoire", "Un devis pour les cordes de Malo, 50 euros."),
])
async def test_pas_de_tache_suggeree_sur_une_piece(db_session, titre, demande):
    db_session.add(Task(title=titre))
    await db_session.commit()
    assert await note_des_taches(db_session, demande) == ""


async def test_une_tache_de_facturation_explicitement_designee_reste_visible(db_session):
    titre = "Facturer la verrière"
    db_session.add(Task(title=titre))
    await db_session.commit()
    assert titre in await note_des_taches(db_session, "Marque la tâche de facturation de la verrière comme faite.")
