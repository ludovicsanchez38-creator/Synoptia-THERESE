"""B-1624 (régression de B-1431) : sans agenda, la carte de confirmation d'un
rendez-vous ne prévenait plus qu'un agenda serait créé. B-1431 avait réécrit
le message (« Aucun agenda configuré ») mais la destination cherchait encore
l'ancien texte (« Aucun calendrier configure ») : « Destination à vérifier »,
alors que la confirmation crée bien « Mon calendrier ».
"""

import pytest


@pytest.mark.asyncio
async def test_sans_agenda_la_destination_annonce_mon_calendrier(db_session):
    from app.services.workspace_tools import get_calendar_confirmation_destination

    destination = await get_calendar_confirmation_destination(db_session)

    assert destination["will_create_calendar"] is True, destination
    assert destination["calendar_name"] == "Mon calendrier"


@pytest.mark.asyncio
async def test_la_lecture_sans_agenda_explique_la_creation_locale_possible(db_session):
    from sqlalchemy import select

    from app.models.entities import Calendar
    from app.services.workspace_tools import execute_workspace_tool, poser_ecran

    poser_ecran()
    resultat = await execute_workspace_tool("list_calendar_events", {}, db_session)

    assert "Aucun agenda configuré" in resultat
    assert "premier rendez-vous" in resultat
    assert "confirmation" in resultat
    assert "Connecte un compte Google" not in resultat
    assert (await db_session.execute(select(Calendar))).scalars().all() == []


def test_la_capacite_annonce_le_calendrier_local_a_confirmer():
    from app.services.tool_capabilities import capacites_outils
    from app.services.workspace_tools import CREATE_CALENDAR_EVENT_TOOL

    capacites = capacites_outils(["list_calendar_events", "create_calendar_event"])

    assert "« Mon calendrier »" in capacites
    assert "à confirmer" in capacites
    assert "la confirmation peut créer le calendrier local" in CREATE_CALENDAR_EVENT_TOOL["function"]["description"]
