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
    assert "Je ne sais pas encore sonner à l’heure dite." in contenu
    assert "échéance" in contenu


async def test_demande_locale_inconnue_ne_part_pas_au_modele(client):
    with patch("app.routers.chat.get_llm_service", side_effect=AssertionError("appel modèle")):
        reponse = await client.post("/api/chat/send", json={
            "message": "Rédige un texte", "locale_seulement": True,
        })
    assert reponse.status_code == 422
