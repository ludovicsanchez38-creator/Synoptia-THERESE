"""Une heure à communiquer n'autorise pas à proposer une inscription à l'agenda."""

import pytest
from app.services.tool_capabilities import capacites_outils

pytestmark = pytest.mark.usefixtures("poste_a_paris")


@pytest.mark.parametrize("autres", [["send_email"], ["programmer"], ["send_email", "programmer"]])
def test_un_horaire_dans_un_mail_ou_un_rappel_ne_demande_pas_un_rendez_vous(autres):
    note = capacites_outils(["create_calendar_event", *autres])
    ligne = next(t for t in note.splitlines() if "**create_calendar_event**" in t)
    assert "à confirmer" in ligne and "Mon calendrier" in ligne
    assert "demande de l’inscrire" in ligne and "mail" in ligne and "rappel" in ligne
    assert "**create_calendar_event**" not in capacites_outils(autres)
