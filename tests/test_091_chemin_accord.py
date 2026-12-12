"""j-mac-008. Le refus du moteur doit permettre de retrouver le bon accord."""
from types import SimpleNamespace

import pytest


@pytest.mark.asyncio
@pytest.mark.parametrize("fournisseur", ["gemini", "grok", "openrouter"])
async def test_refus_guide_vers_accord_des_messages_sans_le_creer(client, fournisseur):
    from app.services.consentements import AccordEnvoiRequis, enregistrer_accord, verifier_envoi_llm
    from app.services.providers.base import LLMConfig, LLMProvider

    initiaux = {"anthropic", "openai", "synthetic", "mistral", "board"}
    for nom in initiaux:
        enregistrer_accord("llm", nom, True, "3", ["messages"])
    enregistrer_accord("images", fournisseur, True, "3", ["description"])

    config = LLMConfig(LLMProvider(fournisseur), "modele")
    contexte = SimpleNamespace(messages=[])
    with pytest.raises(AccordEnvoiRequis) as refus:
        verifier_envoi_llm(config, contexte)
    accords = (await client.get("/api/consents")).json()["grants"]
    assert {a["provider"] for a in accords if a["purpose"] == "llm"} == initiaux
    texte = str(refus.value)
    assert fournisseur in texte
    assert "conversation" in texte and "sans pièce jointe" in texte
    assert "Autoriser et envoyer" in texte


@pytest.mark.asyncio
@pytest.mark.parametrize(("finalite", "service"), [("llm", "board"), ("documents", "gemini"), ("voice", "groq")])
async def test_aucun_renvoi_vers_un_accord_de_messages_pour_un_autre_usage(client, finalite, service):
    from app.services.consentements import AccordEnvoiRequis, exiger_accord

    with pytest.raises(AccordEnvoiRequis) as refus:
        exiger_accord(finalite, service)
    assert "Autoriser et envoyer" not in str(refus.value)
