"""
THÉRÈSE v2 - Schemas Escalation

Request/Response models pour le suivi de tokens, coûts et limites.
"""

from pydantic import BaseModel, Field


class DureesDebat(BaseModel):
    """Les appels du débat demandent au moins vingt secondes disponibles."""

    duree_s: int = Field(default=900, ge=20)
    replique_s: int = Field(default=210, ge=20)


class PlafondsDebat(DureesDebat):
    """Valeurs du Bureau pour un débat, en dollars et en secondes."""

    plafond_usd: float = Field(default=3.0, gt=0, allow_inf_nan=False)


class PlafondsParMode(BaseModel):
    """Les deux durées sont indépendantes. Seul le Cloud a un coût."""

    cloud: PlafondsDebat
    local: DureesDebat

    @classmethod
    def depuis_preference(cls, valeur: str | None) -> "PlafondsParMode":
        if valeur is None:
            return cls(cloud=PlafondsDebat(), local=DureesDebat())
        return cls.model_validate_json(valeur)


class TokenLimitsRequest(BaseModel):
    """Token limits configuration request."""

    # Validation gt=0 : une limite a 0 provoquait une division par zero -> 500 (rapport Syn 14/06)
    max_input_tokens: int = Field(default=8000, gt=0)
    max_output_tokens: int = Field(default=4000, gt=0)
    # 0.91 : le défaut ne bloque plus une journée de travail ; le plafond du
    # jour se compte en dollars (daily_budget_usd).
    daily_input_limit: int = Field(default=20_000_000, gt=0)
    # 0.93 : même raison, ce sont les 5 $ qui arrêtent la journée.
    daily_output_limit: int = Field(default=1_000_000, gt=0)
    monthly_budget_eur: float = Field(default=50.0, gt=0)
    daily_budget_usd: float = Field(default=5.0, gt=0)
    warn_at_percentage: int = Field(default=80, ge=1, le=100)


class CostEstimateRequest(BaseModel):
    """Cost estimation request."""

    # B-190 : sans borne, des jetons negatifs rendaient un cout negatif en
    # HTTP 200 - alors que la porte voisine (TokenLimitsRequest ci-dessus)
    # refuse deja des limites negatives. ge=0 et non gt=0 : estimer une
    # requete a zero jeton reste une question licite.
    model: str
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)


class UncertaintyCheckRequest(BaseModel):
    """Uncertainty check request."""

    response: str
