"""Réserve Lite, geste 29 : une fin normale sans texte laisse une bulle vide."""

import json

import httpx
import pytest
from app.services.consentements import enregistrer_accord
from app.services.llm import LLMConfig, LLMProvider
from app.services.providers.mistral import MistralProvider

from tests.test_t4_7_rfc import evenements, preparer

DEMANDE = "Crée maintenant ce classeur Excel avec ce tableau, avec les filtres sur les colonnes."


@pytest.mark.parametrize("texte_modele", ["", " \n  "], ids=["vide", "espaces"])
async def test_mistral_sans_reponse_visible_propose_de_reessayer(client, monkeypatch, texte_modele):
    enregistrer_accord("llm", "mistral", True, "3", [])
    appels = []

    async def transport(requete):
        appels.append(requete)
        morceaux = [
            {"choices": [{"delta": {"content": texte_modele}, "finish_reason": "stop"}]},
            {"choices": [], "usage": {"prompt_tokens": 33, "completion_tokens": 4}},
        ]
        flux = "".join(f"data: {json.dumps(m)}\n\n" for m in morceaux) + "data: [DONE]\n\n"
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, text=flux)

    async with httpx.AsyncClient(transport=httpx.MockTransport(transport)) as http:
        service = preparer(monkeypatch, http)
        service.config = LLMConfig(LLMProvider.MISTRAL, "mistral-large-4-0", api_key="factice")
        service._provider = MistralProvider(service.config, http)
        reponse = await client.post("/api/chat/send", json={"message": DEMANDE, "stream": True})

    assert reponse.status_code == 200
    assert len(appels) == 1
    flux = evenements(reponse)
    fin = next(e for e in flux if e["type"] == "done")
    assert fin["usage"]["input_tokens"] == 33
    assert fin["usage"]["output_tokens"] == 4
    assert not [e for e in flux if e["type"] in {"skill_file", "confirmation_required"}]
    affiche = "".join(e["content"] or "" for e in flux if e["type"] == "text").strip()
    assert affiche == "Le modèle n’a pas rédigé de réponse. Tu peux renvoyer ta demande."

    historique = await client.get(f"/api/chat/conversations/{fin['conversation_id']}/messages")
    assert [m["content"] for m in historique.json() if m["role"] == "assistant"] == [affiche]
