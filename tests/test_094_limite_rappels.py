"""Le dernier emplacement est disponible, la limite suivante se dit avant la carte."""
from datetime import date, timedelta

import pytest
from app.models.entities import Programmation

from tests.test_093_changer_depuis_la_conversation import outils, ranger
from tests.test_094_cartes_voisines import demander
from tests.test_chat_tool_confirmation import _parse_chunks


@pytest.mark.parametrize("nombre", [49, 50])
async def test_limite_des_rappels_sur_les_deux_chemins(client, monkeypatch, poste_a_paris, nombre):
    demain = (date.today() + timedelta(days=1)).isoformat()
    await ranger(*(Programmation(genre="rappel", texte=f"Client {n}", heure="08:00", le=demain,
                                 actif=n < nombre, derniere_echeance="") for n in range(51)),
                 Programmation(genre="point", heure="07:00", jours="1", derniere_echeance=""))
    demande = {"message": "Rappelle-moi demain à 9 h d'appeler Karim", "stream": True}
    flux = await client.post("/api/chat/send", json=demande)
    evenements = _parse_chunks(flux.text.splitlines())
    local = [e["carte_locale"] for e in evenements if e.get("carte_locale")]
    appel = ("programmer", {"type": "rappel", "texte": "Appeler Karim", "date": demain, "heure": "09:00"})
    _, cartes, _, appels = await demander(client, monkeypatch, "Rappelle-moi ça demain", outils(appel))
    if nombre == 49:
        assert len(local) == len(cartes) == 1
    else:
        assert not local and "50 rappels" in flux.text
        assert not cartes and "50 rappels" in appels[1]["messages"][-1]["content"]
