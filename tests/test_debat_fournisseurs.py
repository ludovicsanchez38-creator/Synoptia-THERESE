"""Motif de fin, coût des réponses vides et nombre de requêtes du débat."""

from unittest.mock import AsyncMock

import pytest
from app.services.consentements import ouvrir_accord_debat
from app.services.error_handler import ErreurPourEcran
from app.services.llm import ContextWindow, LLMConfig, LLMProvider, LLMService, Message

from tests.doubles_board import AVIS, VIDE_LENGTH, VIDE_STOP, DoubleBoard, Reponse


async def envoyer(double, fournisseur, monkeypatch):
    ouvrir_accord_debat("exemple")
    config = LLMConfig(
        LLMProvider(fournisseur), "gpt-6-sol", api_key="factice", effort="medium",
        base_url="http://127.0.0.1:18101" if fournisseur == "ollama" else None,
        context_window=65_536,
    )
    service = LLMService(config, bascule_circuit=False)
    contexte = ContextWindow(messages=[Message(role="user", content="Avis sur le samedi ?")])
    contexte.accord_board = True
    contexte.accord_debat = "exemple"
    usage, motif = {}, {}
    async with double.client() as client:
        monkeypatch.setattr("app.services.http_client.get_http_client", AsyncMock(return_value=client))
        texte = [bloc async for bloc in service.stream_response(
            contexte, usage_sink=usage, motif_sink=motif, raise_on_error=True, enable_grounding=False,
        )]
    assert not "".join(texte)
    assert len(double.appels) == 1
    return motif["stop_reason"], usage


@pytest.mark.asyncio
@pytest.mark.parametrize("fournisseur", ["openai", "openrouter", "perplexity", "ollama"])
@pytest.mark.parametrize("reponse", [VIDE_LENGTH, VIDE_STOP])
async def test_motif_et_jetons_meme_sans_texte(db_session, fournisseur, reponse, monkeypatch):
    motif, usage = await envoyer(DoubleBoard(reponse), fournisseur, monkeypatch)
    assert (motif == "length") == (reponse is VIDE_LENGTH)
    assert usage == {"input_tokens": reponse.entree, "output_tokens": reponse.sortie}


@pytest.mark.asyncio
async def test_refus_effort_ne_relance_pas_le_debat(db_session, monkeypatch):
    double = DoubleBoard(Reponse("", statut=400), AVIS)
    with pytest.raises(ErreurPourEcran):
        await envoyer(double, "openai", monkeypatch)
    assert len(double.appels) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("fournisseur", ["perplexity", "openrouter"])
async def test_motif_natif_du_plafond(db_session, fournisseur, monkeypatch):
    reponse = Reponse("", finish_reason="MAX_TOKENS")
    motif, _ = await envoyer(DoubleBoard(reponse), fournisseur, monkeypatch)
    assert motif == "length"
