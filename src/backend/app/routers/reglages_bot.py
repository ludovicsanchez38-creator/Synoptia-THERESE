"""Contrat local des réglages Hermes et décisions depuis le bureau."""

from datetime import UTC, datetime
from typing import Annotated, Literal
from uuid import UUID, uuid4

from app.models.database import get_session
from app.services import reglages_bot as reglages
from app.services.integration_bot import GESTION_BOT, PREFIXE_BOT, ErreurBot
from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(prefix=f"{PREFIXE_BOT}/reglages", tags=["Paramètres par un agent"])
gestion = APIRouter(prefix=f"{GESTION_BOT}/reglages", tags=["Paramètres par un agent"])
Session = Annotated[AsyncSession, Depends(get_session)]


class EtatBureau(BaseModel):
    actif: bool
    agent: str = reglages.AGENT
    choix_autorises: list[reglages.ChoixReglage]
    demandes: list[reglages.ApercuReglage]
    journal: list[reglages.TraceReglage]


class NouveauJeton(BaseModel):
    jeton: str


class VeilleBureau(BaseModel):
    demandes: list[str] = Field(default_factory=list)
    revision_chat: int | None = None
    revision_images: int | None = None


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["appliquer", "autoriser", "refuser"]


@gestion.get("")
async def etat_bureau(session: Session, reponse: Response) -> EtatBureau:
    reponse.headers["Cache-Control"] = "no-store"
    integration = await reglages.integration_courante(session)
    acces = integration.reglages if integration else None
    _, etat = await reglages.lire_etat(session, acces)
    maintenant = datetime.now(UTC)
    return EtatBureau(
        actif=acces is not None,
        choix_autorises=[autorisation.choix for autorisation in etat.autorisations],
        demandes=[
            await reglages.apercu(session, demande)
            for demande in etat.demandes.values() if demande.expire_le > maintenant
        ],
        journal=await reglages.lire_journal(session),
    )


@gestion.get("/attente")
async def demandes_en_attente(session: Session, reponse: Response) -> VeilleBureau:
    reponse.headers["Cache-Control"] = "no-store"
    integration = await reglages.integration_courante(session)
    if integration is None:
        return VeilleBureau()
    _, etat = await reglages.lire_etat(session, integration.reglages)
    maintenant = datetime.now(UTC)
    revisions = await reglages.lire_revisions(session)
    return VeilleBureau(
        demandes=[demande.id for demande in etat.demandes.values() if demande.expire_le > maintenant],
        revision_chat=revisions.get("chat"),
        revision_images=revisions.get("images"),
    )


@gestion.post("", status_code=201)
async def appairer(session: Session, reponse: Response) -> NouveauJeton:
    await reglages.assurer_transaction(session)
    jeton = await reglages.appairer_reglages(session)
    await session.commit()
    reponse.headers["Cache-Control"] = "no-store"
    return NouveauJeton(jeton=jeton)


@gestion.delete("")
async def revoquer(session: Session) -> dict[str, bool]:
    await reglages.assurer_transaction(session)
    await reglages.revoquer_reglages(session)
    await session.commit()
    return {"actif": False}


@router.post("", response_model_exclude_none=True)
async def demander(
    choix: reglages.ChoixReglage, session: Session, request: Request, reponse: Response,
) -> reglages.SuiviReglage:
    await reglages.assurer_transaction(session)
    acces = await reglages.authentifier_reglages(session, request)
    ligne, etat = await reglages.lire_etat(session, acces)
    actives = await reglages.courant(session, choix.famille)
    conditions = await reglages.conditions(session, choix)
    suivi = reglages.SuiviReglage(
        etat="accord_requis", cle_disponible=conditions.cle_disponible, accord_cloud=conditions.accord_cloud,
    )
    if reglages.autorisation_valide(etat, choix, conditions):
        if not conditions.cle_disponible:
            suivi.etat = "cle_requise"
        elif not conditions.accord_cloud:
            suivi.etat = "accord_cloud_requis"
        else:
            change = await reglages.appliquer(session, choix, actives)
            await session.commit()
            reglages.actualiser_chat(choix.famille, change)
            suivi.etat = "applique" if change else "deja_applique"
        return suivi

    maintenant = datetime.now(UTC)
    ancienne = etat.demandes.get(choix.famille)
    revision = reglages.revision(actives)
    if ancienne and ancienne.expire_le > maintenant:
        if ancienne.choix != choix:
            raise ErreurBot(409, "DEMANDE_EN_ATTENTE", "Une demande de cette famille attend déjà un choix dans THÉRÈSE.")
        if ancienne.revision == revision and ancienne.conditions == conditions.empreinte:
            reponse.status_code = 202
            suivi.id = ancienne.id
            return suivi
    demande = reglages.DemandeReglage(
        id=str(uuid4()), choix=choix, revision=revision, conditions=conditions.empreinte,
        expire_le=maintenant + reglages.VALIDITE_DEMANDE,
    )
    etat.demandes[choix.famille] = demande
    reglages.ecrire_etat(session, ligne, etat)
    await session.commit()
    reponse.status_code = 202
    suivi.id = demande.id
    return suivi


@gestion.post("/demandes/{demande_id}")
async def arbitrer(demande_id: UUID, corps: Decision, session: Session) -> dict[str, str]:
    await reglages.assurer_transaction(session)
    integration = await reglages.integration_courante(session)
    acces = integration.reglages if integration else None
    ligne, etat = await reglages.lire_etat(session, acces)
    demande = next((d for d in etat.demandes.values() if d.id == str(demande_id)), None)
    if demande is None or demande.expire_le <= datetime.now(UTC):
        raise ErreurBot(404, "DEMANDE_INTROUVABLE", "Cette demande a expiré ou a déjà été traitée.")

    choix = demande.choix
    change = False
    if corps.decision != "refuser":
        actives = await reglages.courant(session, choix.famille)
        conditions = await reglages.conditions(session, choix)
        if demande.revision != reglages.revision(actives) or demande.conditions != conditions.empreinte:
            raise ErreurBot(409, "DEMANDE_DEPASSEE", "Les réglages ont changé. Demande à Hermes de refaire sa proposition.")
        if not conditions.cle_disponible:
            raise ErreurBot(409, "CLE_REQUISE", "Renseigne la clé dans les réglages de THÉRÈSE.")
        if not conditions.accord_cloud:
            raise ErreurBot(409, "ACCORD_CLOUD_REQUIS", "Accorde cet usage cloud dans THÉRÈSE avant d’appliquer le choix.")
        if corps.decision == "autoriser":
            reglages.retenir_autorisation(etat, choix, conditions)
        change = await reglages.appliquer(session, choix, actives)
    del etat.demandes[choix.famille]
    reglages.ecrire_etat(session, ligne, etat)
    await session.commit()
    reglages.actualiser_chat(choix.famille, change)
    return {"etat": "refuse" if corps.decision == "refuser" else "applique"}


@gestion.post("/journal/{trace_id}/annuler")
async def annuler(trace_id: Annotated[int, Field(gt=0)], session: Session) -> dict[str, str]:
    await reglages.assurer_transaction(session)
    famille = await reglages.annuler(session, trace_id)
    await session.commit()
    reglages.actualiser_chat(famille, True)
    return {"etat": "annule"}
