"""Au premier démarrage après une interruption, le fil redevient consultable."""

import json

import pytest
from app import main
from app.models.board import BoardRequest
from app.models.database import get_session_context
from app.models.entities import BoardDecisionDB
from app.services.debat.fil import Fil

from tests.test_b1153_lifespan_astra_v2 import lifespan_isole  # noqa: F401


@pytest.mark.asyncio
@pytest.mark.usefixtures("lifespan_isole")
@pytest.mark.parametrize("pilote", ["sqlite", "sqlcipher"])
async def test_reprise_du_fil_au_demarrage(pilote: str) -> None:
    async with main.lifespan(main.app):
        fil = await Fil.ouvrir(
            "atelier",
            BoardRequest(question="Ouvrir le samedi matin ?"),
            {"participants": [], "plafond_usd": 3, "appels_max": 25, "recherche_web": True},
        )
        await fil.ajouter("intervention", agent="vous", texte="Et en visio ?")
        avant = list(fil.evenements)

    # La première reprise clôt le fil. La seconde ne doit pas ajouter de fin.
    for _ in range(2):
        async with main.lifespan(main.app), get_session_context() as session:
            ligne = await session.get(BoardDecisionDB, "atelier")
            assert ligne is not None
            apres = json.loads(ligne.fil_debat)
            assert apres[:-1] == avant
            assert apres[-1]["seq"] == 3
            assert apres[-1]["type"] == "fin"
            assert apres[-1]["raison"] == "interrompu"
            assert "interrompu" in ligne.recommendation
