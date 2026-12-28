"""Un point qui échoue retenait tous les rappels : la boucle s'arrêtait au premier, à chaque minute. Relecture du 28/12/2026."""
from datetime import datetime

import pytest
from app.models.database import get_session_context
from app.models.entities import Notification, Programmation
from app.services import programmations
from sqlmodel import select

from tests.test_093_changer_depuis_la_conversation import ranger


@pytest.mark.parametrize("genre,heure,jour", [("point", "7h30", None), ("rappel", "07:30", "2026-02-29")])
async def test_une_ligne_illisible_ne_retient_pas_le_rappel_suivant(client, genre, heure, jour):
    await ranger(Programmation(genre=genre, heure=heure, jours="1234567", le=jour, derniere_echeance=""),
                 Programmation(genre="rappel", texte="Appeler Karim", heure="08:00", le="2026-12-28", derniere_echeance=""))
    assert await programmations.passer_les_echeances(datetime(2026, 12, 28, 8, 1)) == 1
    assert await programmations.passer_les_echeances(datetime(2026, 12, 28, 8, 2)) == 0
    async with get_session_context() as session:
        assert [n.message for n in (await session.execute(select(Notification))).scalars()] == ["Appeler Karim"]


async def test_un_point_en_panne_laisse_sonner_les_rappels(client, monkeypatch):
    ordre = []

    async def en_panne(*args, **kwargs):
        ordre.append("point")
        raise RuntimeError("agenda verrouillé")

    monkeypatch.setattr("app.services.point_du_jour.composer_le_point", en_panne)
    sonner = programmations._passer_un_rappel

    async def noter(*args):
        ordre.append("rappel")
        return await sonner(*args)

    monkeypatch.setattr(programmations, "_passer_un_rappel", noter)
    await ranger(Programmation(id="point", genre="point", heure="09:00", jours="1234567", derniere_echeance="2026-12-27T09:00", created_at=datetime(2026, 12, 1)))
    await ranger(*(Programmation(id=f"r{n}", genre="rappel", texte=f"Appeler Karim {n}", heure="09:00", le="2026-12-28", derniere_echeance="2026-12-27T09:00",
                                 created_at=datetime(2026, 12, 20 + n)) for n in range(2)))
    assert await programmations.passer_les_echeances(datetime(2026, 12, 28, 9, 1)) == 2
    assert ordre == ["rappel", "rappel", "point"], "un point lit les agendas et la boîte : les rappels n'attendent pas derrière lui"
    async with get_session_context() as session:
        assert {n.message for n in (await session.execute(select(Notification))).scalars()} == {"Appeler Karim 0", "Appeler Karim 1"}
    # Le point sera repris à la minute suivante ; les rappels, eux, ne sonnent qu'une fois.
    assert await programmations.passer_les_echeances(datetime(2026, 12, 28, 9, 2)) == 0


async def test_un_horaire_illisible_ne_bloque_pas_la_liste_des_echeances(client):
    await ranger(Programmation(genre="point", heure="7h30", jours="1234567", derniere_echeance="2026-12-27T07:30"),
                 Programmation(genre="rappel", heure="09:00", le="2026-12-28", texte="Appeler", derniere_echeance="2026-12-27T10:00"))
    assert await programmations.passer_les_echeances(datetime(2026, 12, 28, 9, 1)) == 1
    assert await programmations.passer_les_echeances(datetime(2026, 12, 28, 9, 2)) == 0
