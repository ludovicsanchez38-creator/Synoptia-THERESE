"""Le tableau indique les colonnes ignorées avant la création des contacts."""

import pytest
from httpx import AsyncClient


@pytest.mark.parametrize(("colonnes", "ligne", "notes", "ignoree"), [
    ("Remarques", "Rappeler mardi", "Rappeler mardi", None),
    ("Notes;Remarques", ";Rappeler mardi", "", "Remarques"),
    ("remarques;NOTES", "Rappeler mardi;Client fidèle", "Client fidèle", "remarques"),
])
async def test_remarques_signalees_avant_import(client: AsyncClient, colonnes, ligne, notes, ignoree):
    tableau = f"Prénom;Nom;{colonnes}\nLina;Exemple;{ligne}\n"
    fichier = {"file": ("suivi.csv", tableau.encode(), "text/csv")}
    lecture = await client.post("/api/crm/import/contacts/preview", files=fichier)
    assert lecture.status_code == 200
    apercu = lecture.json()
    assert apercu["can_import"]
    avertissements = [e for e in apercu["validation_errors"] if "remarques" in e["message"].lower()]
    if ignoree:
        assert apercu["column_mapping"][ignoree] == "notes"
        assert len(avertissements) == 1
        assert avertissements[0]["row"] == 0
        assert "Notes" in avertissements[0]["message"]
        assert "ignorée" in avertissements[0]["message"]
    else:
        assert apercu["column_mapping"]["Remarques"] == "notes"
        assert not avertissements
    retour = await client.post("/api/crm/import/contacts", files=fichier)
    assert retour.status_code == 200 and retour.json()["created"] == 1
    fiche, = (await client.get("/api/memory/contacts")).json()
    assert (fiche["notes"] or "") == notes
