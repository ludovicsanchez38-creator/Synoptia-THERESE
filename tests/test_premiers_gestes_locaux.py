from unittest.mock import patch

import pytest


@pytest.mark.parametrize("texte", [
    "Rappelle-moi à 10 h",
    "Rappelle moi demain à 10h de relire la note Vitrail.",
    "Peux-tu me rappeler à 10 h 30 ?",
])
@pytest.mark.parametrize("stream", [False, True])
async def test_propose_une_echeance_sans_modele_ni_rendez_vous(client, texte, stream):
    with patch("app.routers.chat.get_llm_service", side_effect=AssertionError("appel modèle")):
        reponse = await client.post("/api/chat/send", json={"message": texte, "stream": stream})
    assert reponse.status_code == 200
    if stream:
        from tests.test_chat_tool_confirmation import _parse_chunks

        chunks = _parse_chunks(reponse.text.splitlines())
        assert [chunk["type"] for chunk in chunks] == ["text", "done"]
        contenu = chunks[0]["content"]
    else:
        contenu = reponse.json()["content"]
        assert reponse.json()["confirmations"] is None
    # 0.93 : le rappel existe ; la réponse dit où et quand il s'affiche.
    assert "s’affichera dans THÉRÈSE à l’heure dite" in contenu
    assert "prochaine ouverture" in contenu and "ne sais pas" not in contenu


async def test_demande_locale_inconnue_ne_part_pas_au_modele(client):
    with patch("app.routers.chat.get_llm_service", side_effect=AssertionError("appel modèle")):
        reponse = await client.post("/api/chat/send", json={
            "message": "Rédige un texte", "locale_seulement": True,
        })
    assert reponse.status_code == 422


async def test_briefing_recurrent_ne_devient_pas_un_rendez_vous_unique(client, monkeypatch):
    from unittest.mock import AsyncMock

    from app.services import llm
    from app.services.providers.base import LLMConfig, LLMProvider, StreamEvent, ToolCall

    from tests.test_chat_tool_confirmation import _parse_chunks

    service = llm.LLMService(LLMConfig(LLMProvider.OLLAMA, "gemma4:4b", base_url="http://127.0.0.1:9"))
    monkeypatch.setattr(llm, "_llm_service", service)
    monkeypatch.setattr(service, "actualiser_fenetre_locale", AsyncMock())

    async def rendez_vous_unique(*args, **kwargs):
        yield StreamEvent(type="tool_call", tool_call=ToolCall(
            id="rdv", name="create_calendar_event", arguments={
                "summary": "Briefing", "start": "2026-12-11T08:00:00", "end": "2026-12-11T08:15:00",
                "description": "Récurrence souhaitée : tous les matins à 8 h.",
            },
        ))
        yield StreamEvent(type="done", stop_reason="tool_calls")

    async def suite(*args, **kwargs):
        yield StreamEvent(type="done", stop_reason="end_turn")

    monkeypatch.setattr(service, "stream_response_with_tools", rendez_vous_unique)
    monkeypatch.setattr(service, "continue_with_tool_results", suite)

    reponse = await client.post("/api/chat/send", json={
        "message": "Programme ce briefing tous les matins à 8 heures.",
        "stream": True, "include_memory": False,
    })
    assert reponse.status_code == 200
    evenements = _parse_chunks(reponse.text.splitlines())
    assert [e["tool_name"] for e in evenements if e["type"] == "confirmation_required"] == []
    assert [e["type"] for e in evenements] == ["text", "done"]
    # 0.93 : ce qui se programme est le point ; la carte porte son heure et ses jours.
    assert evenements[0]["content"].startswith("Voici ce que contiendra ce point")
    assert evenements[1]["carte_locale"] == {"type": "point", "heure": "08:00", "jours": "1234567"}
