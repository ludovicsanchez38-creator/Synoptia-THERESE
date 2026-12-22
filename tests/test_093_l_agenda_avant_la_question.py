"""0.93 (Plateau, passe 6) : « Écris à Bastien et Lucie quand on ferme » demandait les dates de fermeture, deux fois sur quatre.
Elles étaient dans l'agenda."""
from app.services.tool_capabilities import capacites_outils


def test_une_date_se_cherche_dans_l_agenda_avant_de_se_demander():
    assert "avant de lui demander une date qu'il a pu y noter" in capacites_outils(["list_calendar_events"])
    assert "avant de lui demander une date" not in capacites_outils(["send_email"])
