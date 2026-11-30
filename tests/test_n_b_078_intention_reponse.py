"""n-B-078 : l'intention formulée dans Email parvient au modèle de rédaction."""

from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from app.models.entities import EmailMessage
from app.services.llm import LLMConfig, LLMProvider


@pytest.fixture
async def redaction(client, db_session, monkeypatch):
    maintenant = datetime.now(UTC)
    db_session.add(EmailMessage(
        id="mail-pompe", account_id="compte-atelier", thread_id="",
        subject="Livraison de la pompe", from_email="client@example.test",
        to_emails="[]", labels="[]", date=maintenant, internal_date=maintenant,
        body_plain="Merci de confirmer une livraison demain.",
    ))
    await db_session.commit()

    modele = SimpleNamespace(
        config=LLMConfig(LLMProvider.OLLAMA, "modele-test"),
        generate_content=AsyncMock(return_value="Brouillon fictif"),
    )
    monkeypatch.setattr("app.services.email_response_generator.get_llm_service", lambda: modele)

    async def demander(charge):
        return await client.post(
            "/api/email/messages/mail-pompe/generate-response",
            params={"account_id": "compte-atelier"}, json=charge,
        )

    return demander, modele.generate_content


@pytest.mark.asyncio
async def test_la_route_transmet_la_consigne_comme_intention_principale(redaction):
    demander, generer = redaction
    intention = "Propose une visite jeudi.\nDemande le diamètre de la bride."
    reponse = await demander({"tone": "friendly", "length": "short", "intent": f"  {intention}\n "})
    assert reponse.status_code == 200
    assert reponse.json()["draft"].startswith("Brouillon fictif")

    arguments = generer.await_args.kwargs
    prompt = arguments["prompt"]
    assert "[Source: email]" in prompt and "[End email]" in prompt
    assert "Merci de confirmer une livraison demain." in prompt
    assert intention in prompt
    assert prompt.index("[End email]") < prompt.index(intention)
    assert "l’intention principale" in arguments["system_prompt"]
    assert "Ne prends aucun engagement" in arguments["system_prompt"]
    assert "Ton amical" in arguments["system_prompt"]
    assert "2-3 phrases" in arguments["system_prompt"]


@pytest.mark.asyncio
async def test_une_consigne_vide_emploie_le_prompt_habituel(redaction):
    demander, generer = redaction
    for charge in ({}, {"intent": " \n\t "}, {"intent": None}):
        reponse = await demander(charge)
        assert reponse.status_code == 200

    appels = generer.await_args_list
    assert appels[0].kwargs == appels[1].kwargs == appels[2].kwargs
    assert appels[0].kwargs["prompt"].endswith("Rédige une réponse appropriée en français.")
