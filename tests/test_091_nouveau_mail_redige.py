"""0.91, point 17 septies : un nouveau mail se rédige avec Thérèse.

Retour de Ludo (TG 24873, 06/12) : dans « Nouveau message », impossible de
demander à l'IA d'écrire le mail. Le générateur de réponse n'acceptait qu'un
mail reçu. La route de rédaction d'un nouveau mail reprend le même moteur
(prompt, causes d'échec lisibles, provenance) sans mail cité.
"""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from app.models.entities import Contact
from app.services.llm import LLMConfig, LLMProvider


@pytest.fixture
async def redaction(client, db_session, monkeypatch):
    db_session.add(Contact(
        id="contact-bride", first_name="Hélène", last_name="Martin",
        company="Hydraulique du Sud", email="helene@example.test",
        notes="Score interne à ne jamais citer",
    ))
    await db_session.commit()

    modele = SimpleNamespace(
        config=LLMConfig(LLMProvider.OLLAMA, "modele-test"),
        generate_content=AsyncMock(
            return_value="Objet : Visite de jeudi\n\nBonjour Hélène,\n\nJe vous propose une visite jeudi."
        ),
    )
    monkeypatch.setattr("app.services.email_response_generator.get_llm_service", lambda: modele)

    async def demander(charge, **params):
        return await client.post("/api/email/compose/generate", params=params, json=charge)

    return demander, modele.generate_content


@pytest.mark.asyncio
async def test_une_phrase_rend_un_objet_et_un_corps(redaction):
    demander, generer = redaction
    reponse = await demander({
        "intent": "  Propose une visite jeudi à Hélène pour la bride.\n ",
        "tone": "friendly", "length": "short", "to": ["helene@example.test"],
    })
    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert corps["subject"] == "Visite de jeudi"
    assert corps["body"].startswith("Bonjour Hélène,")
    assert "Objet" not in corps["body"]

    arguments = generer.await_args.kwargs
    assert "Propose une visite jeudi à Hélène pour la bride." in arguments["prompt"]
    # Fiche du contact en contexte quand le destinataire est dans Clients.
    assert "Hydraulique du Sud" in arguments["prompt"]
    assert "Ton amical" in arguments["system_prompt"]
    assert "2-3 phrases" in arguments["system_prompt"]
    assert "nouvel email" in arguments["system_prompt"]
    assert "Ne mentionne JAMAIS le score CRM" in arguments["system_prompt"]
    assert "Ne prends aucun engagement" in arguments["system_prompt"]


@pytest.mark.asyncio
async def test_un_objet_deja_saisi_est_garde(redaction):
    demander, generer = redaction
    reponse = await demander({"intent": "Relance pour le devis.", "subject": "Devis 2026-12"})
    assert reponse.status_code == 200
    assert reponse.json()["subject"] == "Devis 2026-12"
    assert "Devis 2026-12" in generer.await_args.kwargs["prompt"]


@pytest.mark.asyncio
async def test_sans_ligne_objet_le_corps_entier_reste(redaction):
    demander, generer = redaction
    generer.return_value = "Bonjour,\n\nVoici le devis."
    reponse = await demander({"intent": "Envoie le devis."})
    assert reponse.status_code == 200
    assert reponse.json()["subject"] == ""
    assert reponse.json()["body"].startswith("Bonjour,")


@pytest.mark.asyncio
async def test_une_consigne_vide_est_refusee(redaction):
    demander, generer = redaction
    reponse = await demander({"intent": "  \n "})
    assert reponse.status_code == 422
    generer.assert_not_awaited()


@pytest.mark.asyncio
async def test_une_panne_du_modele_remonte_sa_cause(redaction):
    demander, generer = redaction
    generer.side_effect = RuntimeError("401 Unauthorized invalid_api_key sk-secret")
    reponse = await demander({"intent": "Remercie pour la commande."})
    assert reponse.status_code == 502
    assert "clé d'API" in reponse.text
    assert "sk-secret" not in reponse.text
