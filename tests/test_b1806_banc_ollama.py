"""Le scénario de refus doit rester valable sur une machine à grande mémoire."""

import pytest
from app.services import ollama_budget

from tests.test_r2_3_outil import fournisseur  # noqa: F401
from tests.test_r3_4_ollama import (
    test_refus_a_lecran_meme_sans_fiches as verifier_refus_existant,
)


@pytest.mark.asyncio
@pytest.mark.parametrize("memoire", [True, False])
@pytest.mark.parametrize("stream", [True, False])
async def test_refus_existant_avec_grande_fenetre(
    client, fournisseur, monkeypatch, memoire, stream  # noqa: F811
):
    # Le client recrée déjà les tables. Une seconde session doublerait la préparation
    # et reconstruirait encore le schéma à la fermeture (lot Windows, j-integration-027).
    monkeypatch.setattr(ollama_budget, "plafond_memoire", lambda: 131072)
    await verifier_refus_existant(client, fournisseur, monkeypatch, memoire, stream)
