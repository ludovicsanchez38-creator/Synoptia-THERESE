"""API Chat Completions de Synthetic.

Documentation et base annoncée : https://dev.synthetic.new/docs/api/overview
"""

import logging
import re
from typing import Any

import httpx

from .openai import OpenAIProvider

logger = logging.getLogger(__name__)

SYNTHETIC_BASE_URL = "https://api.synthetic.new/openai/v1"
SYNTHETIC_MODELS_URL = f"{SYNTHETIC_BASE_URL}/models"
_IDENTIFIANT = re.compile(r"(?:fast:)?(?:hf:[^/:\s]+/[^/:\s]+|syn:[^:\s]+:[^/:\s]+|infinite:[^:\s]+:[^/:\s]+)")


def est_identifiant_synthetic(identifiant: str) -> bool:
    """Reconnaît les espaces de noms du fournisseur avant le routage par ponctuation."""
    return _IDENTIFIANT.fullmatch(identifiant) is not None


async def modeles_synthetic_en_ligne(client: Any) -> list[str]:
    """La liste des modèles Synthetic qu'on propose, lue sur GET /models.

    Une seule lecture, partagée par le sélecteur du chat et le Board (0.91,
    point 17 quindecies, réponse de Ludo du 07/12 : « lire la liste en ligne
    de Synthetic, comme le chat »). La liste est publique : aucune clé ne part.
    Seuls les identifiants Synthetic qui gèrent les outils sont gardés. Les
    alias connus du catalogue restent en tête, les modèles tournants suivent.
    Repli sur le catalogue si la liste ne répond pas ou ne dit rien d'utile.
    """
    from app.services.modeles_catalogue import modeles_ordonnes

    repli: list[str] = modeles_ordonnes("synthetic")
    try:
        reponse = await client.get(SYNTHETIC_MODELS_URL, timeout=3.0)
        reponse.raise_for_status()
        lignes = reponse.json().get("data")
        if isinstance(lignes, list):
            identifiants = dict.fromkeys(
                identifiant
                for ligne in lignes
                if isinstance(ligne, dict)
                and isinstance(identifiant := ligne.get("id"), str)
                and est_identifiant_synthetic(identifiant)
                and ("supported_features" not in ligne or (
                    isinstance(ligne["supported_features"], list) and "tools" in ligne["supported_features"]
                ))
            )
            if identifiants:
                return list(dict.fromkeys([m for m in repli if m in identifiants] + list(identifiants)))
    except (httpx.HTTPError, ValueError, AttributeError) as erreur:
        logger.debug("Catalogue Synthetic indisponible (%s)", type(erreur).__name__)
    return repli


class SyntheticProvider(OpenAIProvider):
    """Fournisseur compatible OpenAI avec flux et outils."""

    API_URL = f"{SYNTHETIC_BASE_URL}/chat/completions"
