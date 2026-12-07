"""0.91 : les modèles Synthetic ne sont plus coupés à 4 096 jetons.

Campagne des testeurs du 06/12/2026 (plan 0.91, points 17 duodecies et
17 terdecies) : les fiches Synthetic publiaient ``limite_sortie_fournisseur``
à 65 536 sans ``max_tokens_recommande`` ; ``LLMConfig`` gardait donc le
défaut produit de 4 096 et les longues réponses s'arrêtaient net.

Le plafond relevé ne dépasse jamais le quart de la fenêtre du modèle :
``prepare_context`` réserve ``max_tokens`` sur la fenêtre, et un petit modèle
(gpt-oss-120b, 131 072) perdrait sinon la moitié de la place de la
conversation et des pièces jointes.
"""

from __future__ import annotations

import json

import pytest
from app.services.modeles_catalogue import CATALOGUE, limite_sortie_fournisseur
from app.services.providers.base import LIMITE_SORTIE_PRODUIT, LLMConfig, LLMProvider

from tests.test_provider_usage import _collect, _FakeClient

_MODELES_SYNTHETIC = CATALOGUE["synthetic"].modeles


def _config(modele: str, **kwargs) -> LLMConfig:
    return LLMConfig(provider=LLMProvider.SYNTHETIC, model=modele, api_key="x", **kwargs)


@pytest.mark.parametrize("modele", _MODELES_SYNTHETIC)
def test_chaque_modele_synthetic_sort_du_defaut_4096(modele):
    config = _config(modele)
    assert config.max_tokens > LIMITE_SORTIE_PRODUIT
    assert config.max_tokens <= limite_sortie_fournisseur(modele)
    assert config.max_tokens <= config.context_window // 4


def test_le_grand_modele_texte_recoit_65536():
    assert _config("syn:large:text").max_tokens == 65_536


def test_le_petit_modele_garde_les_trois_quarts_de_sa_fenetre():
    config = _config("hf:openai/gpt-oss-120b")
    assert config.max_tokens == 32_768
    assert config.context_window - config.max_tokens >= config.context_window * 3 // 4


def test_un_plafond_explicite_l_emporte():
    assert _config("syn:large:text", max_tokens=8000).max_tokens == 8000


@pytest.mark.asyncio
async def test_le_corps_envoye_porte_le_plafond_releve():
    from app.services.providers.synthetic import SyntheticProvider

    client = _FakeClient([
        "data: " + json.dumps({"choices": [{"delta": {"content": "Bonjour"}, "finish_reason": "stop"}]}),
        "data: [DONE]",
    ])
    fournisseur = SyntheticProvider(_config("syn:large:text"), client=client)

    await _collect(fournisseur.stream(None, [{"role": "user", "content": "Écris long."}]))

    assert client.last_request["json"]["max_tokens"] == 65_536
