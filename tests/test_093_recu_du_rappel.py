"""0.93 (Plateau, passe 2) : « … avant le 8 janvier à 12 h.. Il s'affichera »."""

import json
from datetime import timedelta

import pytest
from app.models.database import get_session_context
from app.services.civil_time import date_civile_paris
from app.services.workspace_tools import execute_workspace_tool


@pytest.mark.parametrize("texte", ["Envoyer les pièces à la mairie.", "Envoyer les pièces à la mairie"])
async def test_le_recu_ne_double_pas_le_point(client, texte):
    demain = (date_civile_paris() + timedelta(days=1)).isoformat()
    async with get_session_context() as session:
        recu = json.loads(await execute_workspace_tool("programmer", {"type": "rappel", "date": demain, "heure": "09:00", "texte": texte}, session))
    assert "à la mairie. Il s'affichera" in recu["message"]
