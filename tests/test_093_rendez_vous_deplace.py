"""0.93, Plateau (passe 3) : « finalement plutôt vendredi matin » ajoutait un second rendez-vous.

Le premier restait dans l'agenda et le reçu n'en disait rien. Données inventées."""
from datetime import UTC, datetime, timedelta

from app.services.civil_time import jour_en_clair
from app.services.workspace_tools import _create_calendar_event

DEBUT = (datetime.now(UTC) + timedelta(days=9)).replace(hour=9, minute=0, second=0, microsecond=0)


async def _poser(session, titre: str, jours: int) -> str:
    debut = DEBUT + timedelta(days=jours)
    return await _create_calendar_event({"summary": titre, "start": debut.isoformat(), "end": (debut + timedelta(hours=1)).isoformat()}, session)


async def test_l_ancien_rendez_vous_se_dit_sur_le_recu(db_session):
    assert "toujours dans ton agenda" not in await _poser(db_session, "Réparation du vélo", 0)
    assert "toujours dans ton agenda" not in await _poser(db_session, "Livraison", 1)
    recu = await _poser(db_session, "Réparation du vélo", 2)
    assert recu.startswith("Événement créé") and "toujours dans ton agenda" in recu and "supprime-le dans Agenda" in recu
    assert f"{jour_en_clair(DEBUT.date())}, " in recu and "\u00a0h" in recu
