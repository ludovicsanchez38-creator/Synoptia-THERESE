"""Un point réglé par le modèle : « 7:30 », 5 ou [1, 3] se lisent, « 1-5 » reste à préciser. Relecture du 28/12/2026."""
import pytest
from app.models.database import get_session_context
from app.services import changements
from app.services.outils_metier import preparer_ajout_point

from tests.test_093_changer_depuis_la_conversation import preparer, ranger


async def carte(**arguments):
    async with get_session_context() as session:
        return await preparer_ajout_point({"type": "point", **arguments}, session)


@pytest.mark.parametrize(("heure", "jours", "attendu"), [
    ("7:30", "12345", ("07:30", "12345")), ("07:30", 5, ("07:30", "5")), ("08:00", [1, 3], ("08:00", "13")), ("08:00", ["3", "1"], ("08:00", "13")),
    ("08:00", "1, 3", ("08:00", "13")),
])
async def test_ce_que_le_modele_ecrit_presque_juste(client, heure, jours, attendu):
    lue = await carte(heure=heure, jours=jours)
    assert (lue["heure"], lue["jours"]) == attendu


@pytest.mark.parametrize("champs", [{"jours": "1-5"}, {"jours": "lundi"}, {"jours": "8"}, {"jours": "0"}, {"jours": ""}, {"jours": None}, {"heure": "8 h"}, {"heure": "25:00"}])
async def test_ce_qui_reste_a_preciser(client, champs):
    with pytest.raises(changements.Refus, match="HH:MM"):
        await carte(**champs)


async def test_la_meme_lecture_pour_changer_un_point(client):
    from app.models.entities import Programmation

    await ranger(Programmation(genre="point", heure="08:00", jours="1234567", derniere_echeance=""))
    change = await preparer(quoi="point", geste="modifier", cible="point", heure="7:30", jours=[1, 2, 3, 4, 5])
    assert change["_valeurs"] == {"jours": "12345", "heure": "07:30"}
