"""Retour navigateur et gestion locale de la connexion Microsoft."""

from html import escape
from typing import Annotated
from uuid import UUID

from app.models.database import get_session
from app.models.entities import EmailAccount
from app.services.encryption import decrypt_value
from app.services.microsoft_auth import (
    MICROSOFT_PROVIDER,
    connexion_microsoft,
    ensure_microsoft_access_token,
    lire_profil_microsoft,
    verifier_organisation_microsoft,
)
from fastapi import APIRouter, Depends, Form, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select

router = APIRouter(prefix="/microsoft")


class DemandeConnexion(BaseModel):
    client_id: UUID
    tenant_id: UUID | None = None


class DemandeStatut(BaseModel):
    state: str = Field(min_length=1, max_length=128)


@router.post("/connect")
async def commencer_connexion(demande: DemandeConnexion) -> dict[str, str]:
    organisation = str(demande.tenant_id) if demande.tenant_id is not None else None
    if organisation is not None:
        await verifier_organisation_microsoft(organisation)
    flux: dict[str, str] = connexion_microsoft.commencer(str(demande.client_id), tenant_id=organisation)
    return flux


@router.post("/flow-status")
async def statut_connexion(demande: DemandeStatut) -> dict[str, str]:
    statut: dict[str, str] = connexion_microsoft.statut(demande.state)
    return statut


@router.post("/callback", response_class=HTMLResponse)
async def retour_microsoft(
    state: Annotated[str, Form(max_length=128)] = "",
    code: Annotated[str, Form(max_length=8192)] = "",
    error: Annotated[str, Form(max_length=128)] = "",
    error_description: Annotated[str, Form(max_length=8192)] = "",
    session: AsyncSession = Depends(get_session),
) -> HTMLResponse:
    try:
        adresse = await connexion_microsoft.terminer(session, state, code, error, error_description)
        titre = "Connexion Microsoft réussie"
        message = f"Le compte {adresse} est connecté à THÉRÈSE."
        statut = 200
    except HTTPException as exc:
        titre = "Connexion Microsoft interrompue"
        message = str(exc.detail)
        statut = exc.status_code

    return HTMLResponse(
        f"<!doctype html><html lang='fr'><head><meta charset='utf-8'><title>{titre}</title></head>"
        f"<body><main><h1>{titre}</h1><p>{escape(message)}</p>"
        "<p>Tu peux fermer cette fenêtre et revenir dans THÉRÈSE.</p></main></body></html>",
        status_code=statut,
        headers={"Cache-Control": "no-store", "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'"},
    )


@router.get("/accounts")
async def comptes_microsoft(session: AsyncSession = Depends(get_session)) -> list[dict[str, str]]:
    resultat = await session.execute(
        select(EmailAccount).where(EmailAccount.provider == MICROSOFT_PROVIDER).order_by(EmailAccount.email)
    )
    return [{"id": compte.id, "email": compte.email} for compte in resultat.scalars()]


async def _compte_microsoft(account_id: str, session: AsyncSession) -> EmailAccount:
    compte = await session.get(EmailAccount, account_id)
    if compte is None or compte.provider != MICROSOFT_PROVIDER:
        raise HTTPException(404, "Compte Microsoft introuvable.")
    return compte


@router.post("/accounts/{account_id}/reconnect")
async def reconnecter_compte(account_id: str, session: AsyncSession = Depends(get_session)) -> dict[str, str]:
    compte = await _compte_microsoft(account_id, session)
    if not compte.client_id:
        raise HTTPException(400, "Renseigne l’identifiant d’application dans Configuration Email.")
    flux: dict[str, str] = connexion_microsoft.commencer(
        decrypt_value(compte.client_id), tenant_id=compte.microsoft_tenant_id, compte_attendu=compte.id,
    )
    return flux


@router.post("/accounts/{account_id}/check")
async def verifier_connexion(account_id: str, session: AsyncSession = Depends(get_session)) -> dict[str, str]:
    compte = await _compte_microsoft(account_id, session)
    jeton = await ensure_microsoft_access_token(compte, session)
    _, adresse = await lire_profil_microsoft(jeton)
    return {"email": adresse}
