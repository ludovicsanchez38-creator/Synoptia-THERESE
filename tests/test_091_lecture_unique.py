"""La reprise du classeur ne doit pas transmettre une deuxième fois le dossier."""

from types import SimpleNamespace

import pytest
from app.services import consentements
from app.services.providers.base import StreamEvent

from tests import test_chat_dossier_projet as dossier_projet
from tests.test_091_chemin_connecteur import cartes, moteur
from tests.test_chat_dossier_projet import (
    RAPPORT_BUREAU,
    RAPPORT_TERRAIN,
    demande,
    demander_apercu,
)

racine = dossier_projet.racine
conversation = dossier_projet.conversation


async def analyse(client, conversation, message):
    accord = await demander_apercu(client, conversation)
    return await client.post(
        "/api/chat/send",
        json=demande(
            conversation,
            True,
            message=message,
            disable_tools=False,
            dossier_apercu_id=accord["id"],
            dossier_confirme=True,
        ),
    )


@pytest.mark.parametrize("sortie", ["texte", "script"])
async def test_une_seule_lecture_du_lot(client, conversation, monkeypatch, sortie):
    appels = []

    async def lire(systeme, messages, outils):
        appels.append((RAPPORT_BUREAU in systeme, RAPPORT_TERRAIN in systeme, bool(outils)))
        contenu = "Il me manque les colonnes."
        if len(appels) == 1 and sortie == "script":
            contenu = "```python\nfrom openpyxl import Workbook\nwb = Workbook()\n```"
        yield StreamEvent(type="text", content=contenu)
        yield StreamEvent(type="done", stop_reason="end_turn")

    moteur(monkeypatch, SimpleNamespace(stream=lire), distant=True)
    consentements.enregistrer_accord("llm", "synthetic", True, "3", ["messages"])
    consentements.enregistrer_accord("documents", "synthetic", True, "3", ["documents"])
    flux = await analyse(
        client, conversation, "Crée un classeur Excel des relevés des deux rapports du dossier."
    )
    assert not cartes(flux)
    assert appels == [(True, True, True)], ("bureau, terrain, outils", appels)
