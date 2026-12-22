"""
THERESE v2 - Escalation Router

API endpoints for token tracking, cost estimation, and limits.
US-ESC-01 to US-ESC-05.
"""

import json
import logging

from app.models.database import get_session
from app.models.entities import Preference
from app.models.schemas_escalation import (
    CostEstimateRequest,
    PlafondsParMode,
    TokenLimitsRequest,
    UncertaintyCheckRequest,
)
from app.services.token_tracker import (
    LIMITES_CHOISIES,
    TokenLimits,
    TokenTracker,
    detect_uncertainty,
    get_token_tracker,
)
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select

logger = logging.getLogger(__name__)

router = APIRouter()


def _avec_montants_usd(donnees: dict[str, object]) -> dict[str, object]:
    """Expose l'unité et des noms exacts sans casser les anciennes clés."""
    alias = {
        "monthly_budget_eur": "monthly_budget_usd",
        "budget_eur": "budget_usd",
        "cost_eur": "cost_usd",
    }
    return {
        **donnees,
        **{nouveau: donnees[ancien] for ancien, nouveau in alias.items() if ancien in donnees},
        "currency": "USD",
    }


# ============================================================
# US-ESC-02: Cost Estimation
# ============================================================


@router.post("/estimate-cost")
async def estimate_cost(request: CostEstimateRequest):
    """
    Estimate cost for a request.

    Returns estimated cost in USD (tarifs fournisseurs en dollars).
    """
    tracker = get_token_tracker()
    cost = tracker.estimate_cost(
        request.model,
        request.input_tokens,
        request.output_tokens,
    )

    # B-189 : le montant vient de la MEME grille que GET /prices, qui se
    # declare deja en dollars. Un champ nomme `_eur` sur un montant en
    # dollars n'est pas un nom historique, c'est une valeur metier fausse
    # des qu'un affichage y accole un symbole euro.
    return {
        "model": request.model,
        "input_tokens": request.input_tokens,
        "output_tokens": request.output_tokens,
        "estimated_cost_usd": cost,
        "currency": "USD",
        # B-190 : 0.0 « parce que c'est local et gratuit » et 0.0 « parce
        # que je ne connais pas ce modele » ne sont pas le meme montant.
        "tarif_connu": tracker.tarif_connu(request.model),
    }


@router.get("/prices")
async def get_token_prices():
    """Get current token pricing information."""
    from app.services.token_tracker import TOKEN_PRICES

    # Format prices for display
    formatted = {}
    for model, prices in TOKEN_PRICES.items():
        if model == "default":
            continue
        formatted[model] = {
            "input_per_1m": prices["input"],
            "output_per_1m": prices["output"],
            "input_per_1k": prices["input"] / 1000,
            "output_per_1k": prices["output"] / 1000,
        }

    # Revue Soso passe 2 (finding 5) : les tarifs de TOKEN_PRICES sont relevés
    # en USD chez tous les fournisseurs - annoncer « EUR » était une valeur
    # métier FAUSSE (et non un simple nom de champ historique).
    return {"prices": formatted, "currency": "USD"}


# ============================================================
# US-ESC-03: Token Limits
# ============================================================


@router.get("/limits")
async def get_token_limits(
    session: AsyncSession = Depends(get_session),
):
    """Get current token limits configuration."""
    # Try to load from database
    result = await session.execute(
        select(Preference).where(Preference.key == "token_limits")
    )
    pref = result.scalar_one_or_none()

    if pref:
        try:
            data = json.loads(pref.value)
            choisies = await session.scalar(select(Preference.id).where(Preference.key == LIMITES_CHOISIES))
            limits = TokenLimits.from_dict(data, choisies=choisies is not None)
            # Update tracker with saved limits
            tracker = get_token_tracker()
            tracker.set_limits(limits)
            return _avec_montants_usd(limits.to_dict())
        except (json.JSONDecodeError, TypeError):
            pass

    # Return default limits
    return _avec_montants_usd(TokenLimits().to_dict())


@router.post("/limits")
async def set_token_limits(
    request: TokenLimitsRequest,
    session: AsyncSession = Depends(get_session),
):
    """Set token limits configuration."""
    limits = TokenLimits(
        max_input_tokens=request.max_input_tokens,
        max_output_tokens=request.max_output_tokens,
        daily_input_limit=request.daily_input_limit,
        daily_output_limit=request.daily_output_limit,
        monthly_budget_eur=request.monthly_budget_eur,
        daily_budget_usd=request.daily_budget_usd,
        warn_at_percentage=request.warn_at_percentage,
    )

    # Save to database
    result = await session.execute(
        select(Preference).where(Preference.key == "token_limits")
    )
    pref = result.scalar_one_or_none()

    value = json.dumps(limits.to_dict())

    if pref:
        pref.value = value
    else:
        pref = Preference(
            key="token_limits",
            value=value,
            category="llm",
        )
        session.add(pref)
    if await session.scalar(select(Preference.id).where(Preference.key == LIMITES_CHOISIES)) is None:
        session.add(Preference(key=LIMITES_CHOISIES, value="true", category="llm"))

    await session.commit()

    # Update tracker
    tracker = get_token_tracker()
    tracker.set_limits(limits)

    return _avec_montants_usd(limits.to_dict())


@router.get("/limits/debat")
async def lire_plafonds_debat(
    session: AsyncSession = Depends(get_session),
) -> PlafondsParMode:
    """Le Bot traite chaque entrée de token_limits comme un nombre."""
    resultat = await session.execute(
        select(Preference.value).where(Preference.key == "plafonds_debat")
    )
    return PlafondsParMode.depuis_preference(resultat.scalar_one_or_none())


@router.post("/limits/debat")
async def enregistrer_plafonds_debat(
    choix: PlafondsParMode,
    session: AsyncSession = Depends(get_session),
) -> PlafondsParMode:
    """Enregistrer les deux modes ensemble, sans réécrire les budgets du chat."""
    resultat = await session.execute(
        select(Preference).where(Preference.key == "plafonds_debat")
    )
    pref = resultat.scalar_one_or_none()
    if pref is None:
        session.add(Preference(key="plafonds_debat", value=choix.model_dump_json(), category="llm"))
    else:
        pref.value = choix.model_dump_json()
    await session.commit()
    return choix


@router.post("/check-limits")
async def check_limits(
    input_tokens: int = Query(..., description="Number of input tokens"),
    output_tokens: int | None = Query(None, description="Estimated output tokens"),
    model: str | None = Query(None, description="Modele reellement employe"),
):
    """
    Check if a request would exceed limits.

    Returns allowed status and any warnings/errors.

    B-007 : sans `model`, le plafond mensuel projetait le cout de la requete
    au tarif « default » (0,00 USD) et ne pouvait donc jamais se declencher.
    Le parametre reste facultatif - l'absence retombe sur l'ancien tarif nul
    plutot que sur un tarif suppose.
    """
    tracker = get_token_tracker()
    result = tracker.check_limits(input_tokens, output_tokens, model=model)
    return result


# ============================================================
# US-ESC-04: Usage History
# ============================================================


def _compteur_lisible() -> TokenTracker:
    """Les réglages ne doivent pas afficher zéro si le cumul manque."""
    compteur = get_token_tracker()
    if not compteur.actualiser_cumuls():
        raise HTTPException(503, "Impossible de lire tes dépenses. Réessaie dans un instant.")
    return compteur


@router.get("/usage/daily")
async def get_daily_usage():
    """Get today's token usage summary."""
    tracker = _compteur_lisible()
    return _avec_montants_usd(tracker.get_daily_usage())


@router.get("/usage/monthly")
async def get_monthly_usage():
    """Get this month's token usage summary."""
    tracker = _compteur_lisible()
    return _avec_montants_usd(tracker.get_monthly_usage())


@router.get("/usage/history")
async def get_usage_history(
    limit: int = Query(50, ge=1, le=500),
    conversation_id: str | None = None,
):
    """
    Get token usage history.

    Optionally filter by conversation.
    """
    tracker = get_token_tracker()
    history = tracker.get_usage_history(limit, conversation_id)
    return {
        "history": history,
        "count": len(history),
    }


@router.get("/usage/stats")
async def get_usage_stats():
    """Get overall usage statistics."""
    tracker = _compteur_lisible()
    # B-1475 : les champs `cost_eur`/`budget_eur` portent des dollars (grille
    # de GET /prices) ; la réponse dit son unité en attendant leur renommage.
    return {**tracker.get_stats(), "currency": "USD"}


# ============================================================
# US-ESC-01: Uncertainty Detection
# ============================================================


@router.post("/check-uncertainty")
async def check_uncertainty(request: UncertaintyCheckRequest):
    """
    Check if a response indicates uncertainty.

    Returns confidence level and detected uncertainty phrases.
    """
    result = detect_uncertainty(request.response)
    return result


# ============================================================
# US-ESC-05: Context Truncation Info
# ============================================================


@router.get("/context-info")
async def get_context_info():
    """
    Get information about context window limits.

    Returns model context limits and truncation policies.
    """
    context_limits = {
        # Anthropic
        "claude-opus-4-8": 1000000,
        "claude-sonnet-4-6": 1000000,
        "claude-haiku-4-5-20251001": 200000,
        # OpenAI
        "gpt-5.5": 1050000,
        "gpt-5.5-pro": 1050000,
        "gpt-5.4": 1050000,
        "gpt-5.4-mini": 400000,
        "gpt-5.3-codex": 400000,
        # Gemini
        "gemini-3.1-pro-preview": 1048576,
        "gemini-3.5-flash": 1048576,
        "gemini-3.1-flash-lite": 1048576,
        # Mistral
        "mistral-large-latest": 128000,
        "codestral-latest": 256000,
        "mistral-small-latest": 128000,
        # Grok
        "grok-4.3": 1000000,
        "grok-4.20-0309-reasoning": 1000000,
        "grok-4.20-0309-non-reasoning": 1000000,
        # DeepSeek
        "deepseek-v4-pro": 1000000,
        "deepseek-v4-flash": 1000000,
    }

    truncation_policy = {
        "strategy": "oldest_first",
        "description": "Les messages les plus anciens sont supprimés en premier",
        "keep_system_prompt": True,
        "keep_last_n_messages": 4,
        "warning_threshold_pct": 90,
    }

    return {
        "context_limits": context_limits,
        "truncation_policy": truncation_policy,
        "recommendation": "Pour les conversations longues, creez une nouvelle conversation ou utilisez un modele avec un contexte plus large (Gemini).",
    }


# ============================================================
# Combined Status
# ============================================================


@router.get("/status")
async def get_escalation_status(
    session: AsyncSession = Depends(get_session),
):
    """Get combined escalation and limits status."""
    tracker = _compteur_lisible()

    return {
        "daily_usage": _avec_montants_usd(tracker.get_daily_usage()),
        "monthly_usage": _avec_montants_usd(tracker.get_monthly_usage()),
        "limits": _avec_montants_usd(tracker.get_limits().to_dict()),
        "recent_history_count": len(tracker._usage_history),
        "currency": "USD",
    }
