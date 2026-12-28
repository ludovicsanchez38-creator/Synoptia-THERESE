"""0.94, relecture du 28/12. « Qu'a-t-on fait pour Mme d'Hauteville ? » L'apostrophe courbe d'un Mac cachait son projet. Données inventées."""

import pytest
from app.models.database import get_session_context
from app.models.entities import Contact, Project
from app.services.suivi_client import realisations


@pytest.mark.parametrize(("nom", "projet"), [("d’Hauteville", "Véranda d'Hauteville"), ("d'Hauteville", "Véranda de Mme d’Hauteville"), ("Le Goff", "Cuisine Le Goff")])
async def test_le_projet_se_retrouve_par_le_nom(client, nom, projet):
    async with get_session_context() as session:
        fiche = Contact(first_name="Marie", last_name=nom)
        session.add_all([fiche, Project(name=projet, scope="global"), Project(name="Escalier Roche", scope="global")])
        await session.commit()
        faites = await realisations(fiche, session, scope="global", scope_id=None, conversation_id=None)
    assert [p["nom"] for p in faites["projets"]] == [projet]
