"""0.93 (Plateau, passe 9) : « dis-moi ma journée tous les jours à 7 h 30 » : la carte du point posée, la réponse finissait par
« Je n'ai pas consulté ton agenda pour cette réponse : ces rendez-vous ne viennent pas de lui »."""
import pytest
from app.services.providers.base import StreamEvent, ToolCall

from tests.test_b1797_agenda_sans_outil import MENTION, _texte
from tests.test_r2_3_outil import fournisseur  # noqa: F401

ANNONCE = "Je prépare un point tous les jours à 7 h 30.\nTHÉRÈSE devra être ouverte à 7 h 30, sinon il sera rattrapé."


@pytest.mark.parametrize("carte", [True, False])
async def test_l_heure_d_une_carte_ne_vient_pas_de_l_agenda(client, fournisseur, carte):  # noqa: F811
    class Modele:
        async def stream(self, *args, **kwargs):
            yield StreamEvent(type="text", content=ANNONCE)
            if carte:
                yield StreamEvent(type="tool_call", tool_call=ToolCall(id="p", name="programmer", arguments={"type": "point", "heure": "07:30", "jours": "1234567"}))
            yield StreamEvent(type="done", stop_reason="tool_calls" if carte else "end_turn")

        async def continue_with_tool_results(self, *args, **kwargs):
            yield StreamEvent(type="text", content=" Confirme la carte.")
            yield StreamEvent(type="done", stop_reason="end_turn")

    fournisseur[0]._provider = Modele()
    reponse = await client.post("/api/chat/send", json={
        "message": "J'aimerais que tu me dises mes rendez-vous de la journée à 7 h 30", "include_memory": False, "stream": True})
    assert (MENTION in _texte(reponse, True)) is not carte
