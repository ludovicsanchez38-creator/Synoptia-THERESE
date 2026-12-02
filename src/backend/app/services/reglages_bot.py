"""Délégation de réglages par choix exact, sous le jeton dédié au pilote Hermes."""

import json
import re
import secrets
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from math import isfinite
from typing import Annotated, Literal
from uuid import uuid4

from app.models.entities import Preference
from app.services.audit import ActivityLog, AuditAction
from app.services.consentements import accord_valide
from app.services.encryption import decrypt_value, encrypt_value, is_value_encrypted
from app.services.image_generator import PREFERENCE_FOURNISSEUR_IMAGE as CLE_IMAGES
from app.services.integration_bot import (
    ENTETE_JETON,
    AccesReglagesBot,
    ErreurBot,
    IntegrationBot,
    enregistrer_integration,
    lire_identifiant_profil,
    lire_integration,
)
from app.services.llm import invalidate_llm_service
from app.services.modeles_catalogue import modeles_ordonnes
from app.services.providers.base import LLMProvider
from app.services.token_tracker import TokenLimits
from cryptography.fernet import InvalidToken
from fastapi import Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import func, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import col, select

AGENT = "Hermes"
CLE_ETAT = "delegation_reglages_bot"
RESSOURCE_JOURNAL = "reglages_bot"
VALIDITE_DEMANDE = timedelta(minutes=10)

Famille = Literal["chat", "images"]
PREFERENCES: dict[Famille, tuple[str, ...]] = {
    "chat": ("llm_provider", "llm_model"),
    "images": (CLE_IMAGES,),
}
CLES_IMAGES = {
    "gpt-image-2": ("openai_image_api_key", "openai_api_key"),
    "nanobanan-pro": ("gemini_image_api_key", "gemini_api_key"),
    "fal-flux-pro": ("fal_api_key",),
}


class ChoixReglage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    famille: Famille
    fournisseur: Annotated[str, Field(min_length=1, max_length=50)]
    modele: Annotated[str, Field(min_length=1, max_length=160)] | None = None

    def cles_du_coffre(self) -> tuple[str, ...]:
        if self.famille == "images":
            return CLES_IMAGES.get(self.fournisseur, ()) if self.modele is None else ()
        from app.routers.config import CLES_API_PAR_FOURNISSEUR

        if self.fournisseur not in CLES_API_PAR_FOURNISSEUR or self.modele not in modeles_ordonnes(self.fournisseur):
            return ()
        return (CLES_API_PAR_FOURNISSEUR[LLMProvider(self.fournisseur)][1],)

    def preferences(self) -> dict[str, str]:
        if self.famille == "images":
            return {CLE_IMAGES: self.fournisseur}
        return {"llm_provider": self.fournisseur, "llm_model": self.modele or ""}


class AutorisationReglage(BaseModel):
    choix: ChoixReglage
    conditions: str


class DemandeReglage(AutorisationReglage):
    id: str
    expire_le: datetime
    revision: str


class EtatDelegation(BaseModel):
    integration_id: str | None = None
    autorisations: list[AutorisationReglage] = Field(default_factory=list)
    demandes: dict[Famille, DemandeReglage] = Field(default_factory=dict)


class SuiviReglage(BaseModel):
    etat: Literal["accord_requis", "applique", "deja_applique", "cle_requise", "accord_cloud_requis"]
    id: str | None = None
    cle_disponible: bool
    accord_cloud: bool


class ApercuReglage(BaseModel):
    id: str
    agent: str = AGENT
    avant: dict[str, str]
    apres: ChoixReglage
    expire_le: datetime
    cle_disponible: bool
    accord_cloud: bool
    conditions_valides: bool
    plafonds: dict[str, int | float] | None = None


class TraceReglage(BaseModel):
    id: int
    le: datetime
    agent: str = AGENT
    famille: Famille
    avant: dict[str, str]
    apres: dict[str, str]
    issue: Literal["applique", "annule"]
    annulation_possible: bool = False


class DetailTrace(BaseModel):
    avant: dict[str, str]
    apres: dict[str, str]
    issue: Literal["applique", "annule"]
    retour: str | None = None
    revision: str
    origine: int | None = None
    precedente: int | None = None
    agent: str = AGENT


async def assurer_transaction(session: AsyncSession) -> None:
    # La révocation, l’accord local et le changement de valeur suivent le même verrou.
    await session.execute(text("BEGIN IMMEDIATE"))


async def integration_courante(session: AsyncSession) -> IntegrationBot | None:
    return lire_integration(await lire_identifiant_profil(session))


async def authentifier_reglages(session: AsyncSession, request: Request) -> AccesReglagesBot:
    jetons = request.headers.getlist(ENTETE_JETON)
    if len(jetons) == 1 and re.fullmatch(r"[a-zA-Z0-9_-]{43}", jetons[0]):
        integration = await integration_courante(session)
        acces = integration.reglages if integration else None
        if acces and secrets.compare_digest(acces.empreinte, sha256(jetons[0].encode("ascii")).hexdigest()):
            return acces
    raise ErreurBot(401, "JETON_INVALIDE", "L’accès aux réglages est absent, invalide ou révoqué.")


async def appairer_reglages(session: AsyncSession) -> str:
    profil = await lire_identifiant_profil(session)
    if profil is None:
        raise ErreurBot(409, "PROFIL_REQUIS", "Enregistre ton profil avant de brancher Hermes.")
    integration = lire_integration(profil)
    if integration and integration.reglages:
        raise ErreurBot(409, "INTEGRATION_ACTIVE", "Révoque d’abord l’accès actif aux réglages.")
    if integration is None:
        integration = IntegrationBot(id=str(uuid4()), profil_id=profil, portees=[], empreinte=None)
    jeton = secrets.token_urlsafe(32)
    acces = AccesReglagesBot(id=str(uuid4()), empreinte=sha256(jeton.encode("ascii")).hexdigest())
    enregistrer_integration(integration.model_copy(update={"reglages": acces}))
    return jeton


async def revoquer_reglages(session: AsyncSession) -> None:
    integration = await integration_courante(session)
    if integration and integration.reglages:
        enregistrer_integration(integration.model_copy(update={"reglages": None}))


async def _preferences(session: AsyncSession, cles: tuple[str, ...]) -> dict[str, Preference]:
    resultat = await session.execute(select(Preference).where(col(Preference.key).in_(cles)))
    return {pref.key: pref for pref in resultat.scalars()}


async def lire_etat(
    session: AsyncSession, acces: AccesReglagesBot | None,
) -> tuple[Preference | None, EtatDelegation]:
    if acces is None:
        return None, EtatDelegation()
    ligne = (await _preferences(session, (CLE_ETAT,))).get(CLE_ETAT)
    etat = EtatDelegation(integration_id=acces.id)
    if ligne is not None:
        try:
            lu = EtatDelegation.model_validate_json(ligne.value)
        except ValidationError:
            raise ErreurBot(503, "BOT_INDISPONIBLE", "Appaire de nouveau les réglages de l’agent.") from None
        if lu.integration_id == acces.id:
            etat = lu
    return ligne, etat


def ecrire_etat(session: AsyncSession, ligne: Preference | None, etat: EtatDelegation) -> None:
    if ligne is None:
        session.add(Preference(key=CLE_ETAT, value=etat.model_dump_json(), category="integration"))
    else:
        ligne.value = etat.model_dump_json()
        ligne.updated_at = datetime.now(UTC)


def _empreinte(contenu: object) -> str:
    return sha256(json.dumps(contenu, sort_keys=True, ensure_ascii=True).encode("ascii")).hexdigest()


def revision(courantes: dict[str, Preference]) -> str:
    return _empreinte({
        cle: (pref.id, pref.updated_at.replace(tzinfo=UTC).isoformat(), pref.value)
        for cle, pref in courantes.items()
    })


def _valeurs(courantes: dict[str, Preference]) -> dict[str, str]:
    return {cle: pref.value for cle, pref in courantes.items()}


def _apercu(famille: Famille, valeurs: dict[str, str]) -> dict[str, str]:
    if famille == "images":
        identifiant = valeurs.get(CLE_IMAGES)
        return {"fournisseur": identifiant} if identifiant in CLES_IMAGES else {}
    fournisseur, modele = valeurs.get("llm_provider"), valeurs.get("llm_model")
    if fournisseur is None:
        return {}
    if fournisseur not in {f.value for f in LLMProvider}:
        return {"fournisseur": "autre"}
    return {
        "fournisseur": fournisseur,
        **({"modele": modele} if modele and modele in modeles_ordonnes(fournisseur) else {}),
    }


async def _cle_disponible(session: AsyncSession, cles: tuple[str, ...]) -> bool:
    for pref in (await _preferences(session, cles)).values():
        try:
            if pref.value and is_value_encrypted(pref.value) and decrypt_value(pref.value):
                return True
        except (InvalidToken, ValueError):
            continue
    return False


async def courant(session: AsyncSession, famille: Famille) -> dict[str, Preference]:
    return await _preferences(session, PREFERENCES[famille])


class ConditionsReglage(BaseModel):
    cle_disponible: bool
    accord_cloud: bool
    empreinte: str
    plafonds: dict[str, int | float] | None = None


async def conditions(session: AsyncSession, choix: ChoixReglage) -> ConditionsReglage:
    cles = choix.cles_du_coffre()
    if not cles:
        raise ErreurBot(422, "CHAMPS_INVALIDES", "Choisis un modèle ou un moteur d’images du catalogue.")
    plafonds = None
    empreinte = ""
    if choix.famille == "chat":
        adresse = f"{choix.fournisseur}_base_url"
        prefs = _valeurs(await _preferences(session, (adresse, "token_limits", "llm_effort")))
        if prefs.get(adresse):
            raise ErreurBot(409, "DESTINATION_PERSONNALISEE", "Choisis cette destination dans les réglages de THÉRÈSE.")
        brut = prefs.get("token_limits")
        try:
            plafonds = TokenLimits.from_dict(json.loads(brut) if brut else {}).to_dict()
        except (ValueError, TypeError, AttributeError):
            raise ErreurBot(409, "PLAFONDS_INVALIDES", "Vérifie les plafonds dans les réglages de THÉRÈSE.") from None
        if any(type(valeur) not in (int, float) or not isfinite(valeur) or valeur < 0 for valeur in plafonds.values()):
            raise ErreurBot(409, "PLAFONDS_INVALIDES", "Vérifie les plafonds dans les réglages de THÉRÈSE.")
        empreinte = _empreinte((plafonds, prefs.get("llm_effort") or "auto"))
    return ConditionsReglage(
        cle_disponible=await _cle_disponible(session, cles),
        accord_cloud=accord_valide("llm" if choix.famille == "chat" else "images", choix.fournisseur),
        empreinte=empreinte, plafonds=plafonds,
    )


def autorisation_valide(etat: EtatDelegation, choix: ChoixReglage, conditions: ConditionsReglage) -> bool:
    return any(a.choix == choix and a.conditions == conditions.empreinte for a in etat.autorisations)


def retenir_autorisation(etat: EtatDelegation, choix: ChoixReglage, conditions: ConditionsReglage) -> None:
    etat.autorisations = [a for a in etat.autorisations if a.choix != choix]
    etat.autorisations.append(AutorisationReglage(choix=choix, conditions=conditions.empreinte))


async def apercu(session: AsyncSession, demande: DemandeReglage) -> ApercuReglage:
    choix = demande.choix
    actives = await courant(session, choix.famille)
    try:
        disponible = await conditions(session, choix)
    except ErreurBot:
        disponible = ConditionsReglage(cle_disponible=False, accord_cloud=False, empreinte="")
        valide = False
    else:
        valide = revision(actives) == demande.revision and disponible.empreinte == demande.conditions
    return ApercuReglage(
        id=demande.id, avant=_apercu(choix.famille, _valeurs(actives)), apres=choix,
        expire_le=demande.expire_le, cle_disponible=disponible.cle_disponible,
        accord_cloud=disponible.accord_cloud, conditions_valides=valide, plafonds=disponible.plafonds,
    )


async def _modifier(
    session: AsyncSession, famille: Famille, actives: dict[str, Preference], nouvelles: dict[str, str],
) -> dict[str, Preference]:
    resultat: dict[str, Preference] = {}
    for cle in PREFERENCES[famille]:
        pref, valeur = actives.get(cle), nouvelles.get(cle)
        if valeur is None:
            if pref is not None:
                await session.delete(pref)
        elif pref is None:
            resultat[cle] = nouvelle = Preference(
                key=cle, value=valeur, category="llm" if famille == "chat" else "general",
            )
            session.add(nouvelle)
        else:
            if pref.value != valeur:
                pref.value = valeur
                pref.updated_at = datetime.now(UTC)
            resultat[cle] = pref
    return resultat


def _journaliser(session: AsyncSession, famille: Famille, trace: DetailTrace) -> None:
    session.add(ActivityLog(
        action=AuditAction.CONFIG_CHANGED.value, resource_type=RESSOURCE_JOURNAL, resource_id=famille,
        details=trace.model_dump_json(),
    ))


async def appliquer(session: AsyncSession, choix: ChoixReglage, actives: dict[str, Preference]) -> bool:
    famille = choix.famille
    avant, apres = _valeurs(actives), choix.preferences()
    if avant == apres:
        return False
    precedente = await _derniere_trace(session, famille)
    cible_precedente = _cible_annulation(precedente, revision(actives))
    resultat = await _modifier(session, famille, actives, apres)
    _journaliser(session, famille, DetailTrace(
        avant=_apercu(famille, avant), apres=_apercu(famille, apres), issue="applique",
        retour=encrypt_value(json.dumps(avant, ensure_ascii=True)), revision=revision(resultat),
        precedente=cible_precedente,
    ))
    return True


def actualiser_chat(famille: Famille, change: bool) -> None:
    if change and famille == "chat":
        invalidate_llm_service()


async def _traces(session: AsyncSession) -> list[ActivityLog]:
    resultat = await session.execute(
        select(ActivityLog).where(col(ActivityLog.resource_type) == RESSOURCE_JOURNAL)
        .order_by(col(ActivityLog.id).desc()).limit(20),
    )
    return list(resultat.scalars())


async def _derniere_trace(session: AsyncSession, famille: Famille) -> ActivityLog | None:
    return await session.scalar(
        select(ActivityLog).where(
            col(ActivityLog.resource_type) == RESSOURCE_JOURNAL, col(ActivityLog.resource_id) == famille,
        ).order_by(col(ActivityLog.id).desc()).limit(1),
    )


async def lire_revisions(session: AsyncSession) -> dict[str, int]:
    resultat = await session.execute(
        select(col(ActivityLog.resource_id), func.max(col(ActivityLog.id)))
        .where(col(ActivityLog.resource_type) == RESSOURCE_JOURNAL)
        .group_by(col(ActivityLog.resource_id)),
    )
    return {famille: identifiant for famille, identifiant in resultat if famille is not None and identifiant is not None}


def _cible_annulation(trace: ActivityLog | None, revision_actuelle: str) -> int | None:
    if trace is None or not trace.details:
        return None
    detail = DetailTrace.model_validate_json(trace.details)
    if detail.revision != revision_actuelle:
        return None
    return trace.id if detail.issue == "applique" else detail.precedente


async def lire_journal(session: AsyncSession) -> list[TraceReglage]:
    journal: list[TraceReglage] = []
    actuelles = {famille: revision(await courant(session, famille)) for famille in PREFERENCES}
    cibles: dict[str, int | None] = {}
    for ligne in await _traces(session):
        if ligne.id is None or ligne.resource_id not in ("chat", "images") or not ligne.details:
            continue
        famille = ligne.resource_id
        detail = DetailTrace.model_validate_json(ligne.details)
        if famille not in cibles:
            cibles[famille] = _cible_annulation(ligne, actuelles[famille])
        journal.append(TraceReglage(
            id=ligne.id, le=ligne.timestamp.replace(tzinfo=UTC), agent=detail.agent, famille=famille,
            avant=detail.avant, apres=detail.apres, issue=detail.issue,
            annulation_possible=ligne.id == cibles[famille],
        ))
    return journal


async def annuler(session: AsyncSession, trace_id: int) -> Famille:
    trace = await session.get(ActivityLog, trace_id)
    if trace is None or trace.resource_type != RESSOURCE_JOURNAL or not trace.details:
        raise ErreurBot(404, "TRACE_INTROUVABLE", "Ce changement est introuvable.")
    if trace.resource_id not in ("chat", "images"):
        raise ErreurBot(404, "TRACE_INTROUVABLE", "Ce changement est introuvable.")
    famille: Famille = "chat" if trace.resource_id == "chat" else "images"
    detail = DetailTrace.model_validate_json(trace.details)
    actives = await courant(session, famille)
    derniere = await _derniere_trace(session, famille)
    if detail.retour is None or trace.id != _cible_annulation(derniere, revision(actives)):
        raise ErreurBot(409, "CHANGEMENT_DEPASSE", "Les réglages ont changé depuis ce geste.")
    avant = json.loads(decrypt_value(detail.retour))
    resultat = await _modifier(session, famille, actives, avant)
    _journaliser(session, famille, DetailTrace(
        avant=detail.apres, apres=detail.avant, issue="annule", revision=revision(resultat), origine=trace_id,
        precedente=detail.precedente,
    ))
    return famille
