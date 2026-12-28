"""Un fournisseur peut répondre à la première page et tomber sur la suivante."""

from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

from app.services import workspace_tools
from app.services.calendar.base_provider import CalendarEventDTO


async def test_ma_premiere_page_est_toujours_la_si_la_suite_coupe(monkeypatch):
    lundi = datetime(2027, 1, 4, 8)
    lignes = [CalendarEventDTO(id=str(n), calendar_id="salon", summary=f"Cliente {n}",
                               start=lundi + timedelta(minutes=30*n), end=lundi + timedelta(minutes=30*(n+1)))
              for n in range(50)]
    fournisseur = SimpleNamespace(list_events=AsyncMock(side_effect=[(lignes, "suite"), TimeoutError()]))
    monkeypatch.setattr(workspace_tools, "_resoudre_calendrier", AsyncMock(return_value=(None, None)))
    monkeypatch.setattr(workspace_tools, "_get_calendar_provider", AsyncMock(return_value=(fournisseur, "salon", None)))
    lu = await workspace_tools._agenda_de_la_periode({"time_min": "2027-01-04", "time_max": "2027-01-11"}, None)
    assert lu.count("Cliente ") == 50, lu
    assert lu.startswith("LECTURE INCOMPLÈTE")
    for ligne in lignes:
        ligne.status = "cancelled"
    fournisseur.list_events = AsyncMock(side_effect=[(lignes, "suite"), TimeoutError()])
    lu = await workspace_tools._agenda_de_la_periode({"time_min": "2027-01-04", "time_max": "2027-01-11"}, None)
    assert lu.startswith("LECTURE INCOMPLÈTE") and "vide" not in lu
