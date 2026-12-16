"""Avis rapide. Un incident réseau se lit en français après son décompte."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from app.services import llm
from app.services.error_handler import ErreurPourEcran
from app.services.providers.base import StreamEvent, message_fournisseur_pour_ecran


@pytest.mark.asyncio
@pytest.mark.parametrize(("brut", "motif"), [
    ("Erreur réseau vers le service d'IA (ReadError)", "La connexion au service d’IA a été interrompue."),
    ("Erreur réseau vers Ollama (ReadError). Vérifie que le service est lancé.",
     "La connexion à Ollama a été interrompue."),
])
async def test_coupure_avis_rapide_comptee_et_lisible(monkeypatch, brut, motif):
    fournisseur = llm.LLMProvider.OLLAMA if "Ollama" in brut else llm.LLMProvider.OPENAI
    service = llm.LLMService(llm.LLMConfig(fournisseur, "modele-essai"))
    disjoncteur = Mock()
    monkeypatch.setattr(llm, "get_circuit_breaker", lambda: disjoncteur)

    async def flux(*args, **kwargs):
        yield StreamEvent(type="error", content=brut)

    monkeypatch.setattr(service, "stream_response_with_tools", flux)
    for board, debat in ((False, None), (True, "autre-debat"), (True, None)):
        disjoncteur.reset_mock()
        contexte = SimpleNamespace(accord_board=board, accord_debat=debat)
        with pytest.raises(ErreurPourEcran) as erreur:
            async for _ in service.stream_response(contexte, raise_on_error=True):
                pytest.fail("Aucun texte attendu après la panne")
        disjoncteur.record_failure.assert_called_once_with(fournisseur.value, brut)
        if board and not debat:
            assert motif in str(erreur.value) and "ReadError" not in str(erreur.value)
        else:
            assert str(erreur.value) == message_fournisseur_pour_ecran(brut)
