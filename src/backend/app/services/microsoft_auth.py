"""Connexion de bureau Microsoft pour Graph, partagée par le courrier et l’agenda."""

import json
import re
import secrets
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Literal
from urllib.parse import urlencode
from uuid import NAMESPACE_URL, UUID, uuid5

import httpx
from app.models.entities import EmailAccount
from app.services.encryption import decrypt_value, encrypt_value
from app.services.http_client import get_http_client
from app.services.oauth import generate_code_challenge, generate_code_verifier
from fastapi import HTTPException
from sqlalchemy import func
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select, update

MICROSOFT_PROVIDER = "microsoft"
MICROSOFT_CALLBACK_PATH = "/api/email/microsoft/callback"
MICROSOFT_REDIRECT_URI = f"http://127.0.0.1:17293{MICROSOFT_CALLBACK_PATH}"

# Microsoft Learn : authorization code PKCE et permissions déléguées de GET /me.
_LOGIN = "https://login.microsoftonline.com"
GRAPH_BASE = "https://graph.microsoft.com/v1.0"
PORTEES_COURRIER = frozenset({"mail.readwrite", "mail.send"})
PORTEES_AGENDA = frozenset({"calendars.readwrite"})
_SCOPES_COURRIER = ("User.Read", "offline_access", "Mail.ReadWrite", "Mail.Send")
_SCOPES = (*_SCOPES_COURRIER, "Calendars.ReadWrite")
_DUREE_FLUX = 600
_MARGE_JETON = timedelta(seconds=120)
_RECONNECTER = "La session Microsoft a expiré. Reconnecte ton compte dans Configuration Email."
RECONNECTER_AGENDA = "Reconnecte ton compte Microsoft pour autoriser l’accès à l’agenda."
RECONNECTER_COURRIER = "Reconnecte ton compte Microsoft pour autoriser l’accès au courrier."
_INDISPONIBLE = "Microsoft ne répond pas pour le moment. Réessaie dans un instant."
_ETAT_INVALIDE = "Cette tentative Microsoft a expiré ou a déjà été traitée. Recommence dans THÉRÈSE."
_COMPTE_EN_CONFLIT = (
    "Cette adresse est déjà enregistrée avec une autre connexion dans THÉRÈSE. "
    "Vérifie le compte dans Email avant de poursuivre."
)


def _maintenant() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _autorite(tenant_id: str | None) -> str:
    repertoire = str(UUID(tenant_id)) if tenant_id is not None else "common"
    return f"{_LOGIN}/{repertoire}/oauth2/v2.0"


def _erreur_microsoft(code: str, description: str = "", *, renouvellement: bool = False) -> HTTPException:
    codes = set(re.findall(r"\bAADSTS(\d+)\b", description))
    if codes & {"53002", "53003", "530035", "65001", "90094"} or code in {"consent_required", "unauthorized_client"}:
        return HTTPException(403, "Ton organisation bloque cet accès Microsoft. Demande à son administrateur.")
    if "65004" in codes or code == "access_denied":
        return HTTPException(400, "Le consentement Microsoft a été refusé. Relance la connexion si tu souhaites l’accorder.")
    if renouvellement and code in {"invalid_grant", "interaction_required", "login_required"}:
        return HTTPException(401, _RECONNECTER)
    if code in {"invalid_client", "invalid_request", "invalid_scope"}:
        return HTTPException(400, "Vérifie l’identifiant d’application, l’URI de retour et les autorisations dans Microsoft Entra.")
    if code in {"server_error", "temporarily_unavailable"}:
        return HTTPException(503, _INDISPONIBLE)
    return HTTPException(400, "Microsoft n’a pas terminé la connexion. Recommence dans THÉRÈSE.")


def _objet_json(reponse: httpx.Response) -> dict[str, Any]:
    try:
        corps = reponse.json()
    except ValueError:
        raise HTTPException(503, _INDISPONIBLE) from None
    if not isinstance(corps, dict):
        raise HTTPException(503, _INDISPONIBLE)
    return corps


@dataclass(frozen=True)
class _Jetons:
    acces: str
    renouvellement: str | None
    duree: int
    portees: list[str]


async def _echanger(donnees: dict[str, str], tenant_id: str | None) -> _Jetons:
    client = await get_http_client()
    try:
        reponse = await client.post(f"{_autorite(tenant_id)}/token", data=donnees, timeout=20, follow_redirects=False)
    except httpx.HTTPError:
        raise HTTPException(503, _INDISPONIBLE) from None

    if reponse.status_code >= 500 or reponse.status_code in (408, 429):
        raise HTTPException(503, _INDISPONIBLE)
    corps = _objet_json(reponse)
    if reponse.status_code != 200:
        raise _erreur_microsoft(
            str(corps.get("error", "")), str(corps.get("error_description", "")),
            renouvellement=donnees["grant_type"] == "refresh_token",
        )

    acces = corps.get("access_token")
    renouvellement = corps.get("refresh_token")
    duree = corps.get("expires_in")
    portees = corps.get("scope", donnees.get("scope", ""))
    if not isinstance(acces, str) or not acces or type(duree) is not int or not 0 < duree <= 86400:
        raise HTTPException(503, _INDISPONIBLE)
    if renouvellement is not None and (not isinstance(renouvellement, str) or not renouvellement):
        raise HTTPException(503, _INDISPONIBLE)
    if not isinstance(portees, str):
        raise HTTPException(503, _INDISPONIBLE)
    return _Jetons(acces, renouvellement, duree, portees.split())


def _normaliser_portees_graph(portees: list[str]) -> set[str]:
    return {portee.lower().removeprefix("https://graph.microsoft.com/") for portee in portees}


def a_les_portees_microsoft(account: EmailAccount, exigees: frozenset[str]) -> bool:
    try:
        portees = json.loads(account.scopes or "[]")
    except ValueError:
        return False
    return (
        isinstance(portees, list)
        and all(isinstance(portee, str) for portee in portees)
        and exigees <= _normaliser_portees_graph(portees)
    )


async def lire_profil_microsoft(jeton: str) -> tuple[str, str]:
    """Renvoie l’identifiant Graph et l’adresse du compte qui vient de consentir."""
    client = await get_http_client()
    try:
        reponse = await client.get(
            f"{GRAPH_BASE}/me", params={"$select": "id,mail,userPrincipalName"},
            headers={"Authorization": f"Bearer {jeton}"}, timeout=15, follow_redirects=False,
        )
    except httpx.HTTPError:
        raise HTTPException(503, _INDISPONIBLE) from None
    if reponse.status_code == 401:
        raise HTTPException(401, _RECONNECTER)
    if reponse.status_code == 403:
        raise HTTPException(403, "Le profil Microsoft est inaccessible. Vérifie les autorisations avec ton administrateur.")
    if reponse.status_code != 200:
        raise HTTPException(503, _INDISPONIBLE)

    profil = _objet_json(reponse)
    identifiant = profil.get("id")
    adresse = profil.get("mail") or profil.get("userPrincipalName")
    if (
        not isinstance(identifiant, str) or not identifiant
        or not isinstance(adresse, str) or not re.fullmatch(r"[^\s@]+@[^\s@]+", adresse)
        or "#ext#" in adresse.lower()
    ):
        raise HTTPException(400, "Microsoft n’a pas fourni d’adresse pour ce compte. Vérifie que tu as choisi le bon compte.")
    return identifiant, adresse.lower()


async def _enregistrer_compte(
    session: AsyncSession, flux: "_Flux", jetons: _Jetons,
) -> str:
    if not jetons.renouvellement:
        raise HTTPException(400, "Microsoft n’a pas autorisé le renouvellement. Recommence et accepte le maintien de l’accès.")
    identifiant, adresse = await lire_profil_microsoft(jetons.acces)
    compte_id = str(uuid5(NAMESPACE_URL, f"{GRAPH_BASE}/users/{identifiant}"))
    if flux.compte_attendu is not None and compte_id != flux.compte_attendu:
        raise HTTPException(409, "Sélectionne le même compte Microsoft pour le reconnecter.")
    # L’adresse seule ne distingue pas deux identités Graph. Une collision
    # ne doit écraser ni un compte Gmail/IMAP ni une autre identité Microsoft.
    conflit = await session.execute(
        select(EmailAccount.id).where(func.lower(EmailAccount.email) == adresse, EmailAccount.id != compte_id)
    )
    if conflit.first() is not None:
        raise HTTPException(409, _COMPTE_EN_CONFLIT)

    maintenant = _maintenant()
    valeurs = {
        "email": adresse,
        "client_id": encrypt_value(flux.client_id),
        "microsoft_tenant_id": flux.tenant_id,
        "access_token": encrypt_value(jetons.acces),
        "refresh_token": encrypt_value(jetons.renouvellement),
        "token_expiry": maintenant + timedelta(seconds=jetons.duree),
        "scopes": json.dumps(jetons.portees),
        "updated_at": maintenant,
    }
    try:
        if flux.compte_attendu is not None:
            resultat = await session.execute(
                update(EmailAccount)
                .where(EmailAccount.id == compte_id, EmailAccount.provider == MICROSOFT_PROVIDER)
                .values(**valeurs).returning(EmailAccount.id)
            )
            if resultat.first() is None:
                raise HTTPException(404, "Ce compte Microsoft a été déconnecté. Recommence pour le connecter.")
        else:
            ajout = insert(EmailAccount).values(
                id=compte_id, provider=MICROSOFT_PROVIDER, created_at=maintenant, **valeurs,
            )
            resultat = await session.execute(
                ajout.on_conflict_do_update(
                    index_elements=["id"], set_=valeurs, where=EmailAccount.provider == MICROSOFT_PROVIDER,
                ).returning(EmailAccount.id)
            )
            if resultat.first() is None:
                raise HTTPException(409, _COMPTE_EN_CONFLIT)
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(409, _COMPTE_EN_CONFLIT) from None
    return adresse


async def ensure_microsoft_access_token(
    account: EmailAccount, session: AsyncSession, *, portees: frozenset[str] = frozenset(),
) -> str:
    """Lit le jeton chiffré et enregistre sa rotation sans écraser une reconnexion."""
    if account.provider != MICROSOFT_PROVIDER:
        raise HTTPException(404, "Compte Microsoft introuvable.")

    reconnexion = RECONNECTER_AGENDA if portees == PORTEES_AGENDA else RECONNECTER_COURRIER
    for _ in range(2):
        if portees and not a_les_portees_microsoft(account, portees):
            raise HTTPException(401, reconnexion)
        ancien_acces = account.access_token
        if ancien_acces and account.token_expiry and _maintenant() < account.token_expiry - _MARGE_JETON:
            jeton: str = decrypt_value(ancien_acces)
            return jeton

        if not account.refresh_token or not account.client_id:
            raise HTTPException(401, _RECONNECTER)
        courrier = a_les_portees_microsoft(account, PORTEES_COURRIER)
        agenda = a_les_portees_microsoft(account, PORTEES_AGENDA)
        autorisees = _SCOPES if agenda else _SCOPES_COURRIER
        jetons = await _echanger({
            "client_id": decrypt_value(account.client_id),
            "grant_type": "refresh_token",
            "refresh_token": decrypt_value(account.refresh_token),
            **({"scope": " ".join(autorisees)} if courrier or agenda else {}),
        }, account.microsoft_tenant_id)
        obtenues = _normaliser_portees_graph(jetons.portees)
        if courrier and not obtenues >= PORTEES_COURRIER:
            raise HTTPException(401, RECONNECTER_COURRIER)
        if not portees <= obtenues:
            raise HTTPException(401, reconnexion)
        valeurs = {
            "access_token": encrypt_value(jetons.acces),
            "scopes": json.dumps(jetons.portees),
            "token_expiry": _maintenant() + timedelta(seconds=jetons.duree),
            "updated_at": _maintenant(),
        }
        if jetons.renouvellement:
            valeurs["refresh_token"] = encrypt_value(jetons.renouvellement)
        ecriture = await session.execute(
            update(EmailAccount)
            .where(
                EmailAccount.id == account.id,
                EmailAccount.provider == MICROSOFT_PROVIDER,
                EmailAccount.access_token == ancien_acces,
            )
            .values(**valeurs)
            .returning(EmailAccount.id)
        )
        if ecriture.first() is not None:
            await session.commit()
            return jetons.acces

        compte_id = account.id
        await session.rollback()
        compte_courant = await session.get(EmailAccount, compte_id)
        if compte_courant is None or compte_courant.provider != MICROSOFT_PROVIDER:
            raise HTTPException(404, "Compte Microsoft introuvable.")
        account = compte_courant

    raise HTTPException(503, "La connexion Microsoft a changé. Réessaie dans un instant.")


@dataclass
class _Flux:
    client_id: str
    verifier: str
    expiration: float
    tenant_id: str | None
    compte_attendu: str | None = None
    status: Literal["pending", "processing", "connected", "failed"] = "pending"
    email: str | None = None
    message: str | None = None


class ConnexionMicrosoft:
    """Suit les tentatives locales une à une et associe chaque retour à son écran."""

    def __init__(self) -> None:
        self._flux: dict[str, _Flux] = {}

    def commencer(
        self, client_id: str, *, tenant_id: str | None = None, compte_attendu: str | None = None,
    ) -> dict[str, str]:
        maintenant = time.monotonic()
        self._flux = {
            etat: flux for etat, flux in self._flux.items()
            if maintenant < flux.expiration or flux.status == "processing"
        }
        if len(self._flux) >= 30:
            raise HTTPException(429, "Trop de tentatives Microsoft récentes. Patiente quelques minutes.")
        etat = secrets.token_urlsafe(32)
        verifier = generate_code_verifier()
        autorite = _autorite(tenant_id)
        self._flux[etat] = _Flux(client_id, verifier, maintenant + _DUREE_FLUX, tenant_id, compte_attendu)
        params = {
            "client_id": client_id,
            "response_type": "code",
            "response_mode": "form_post",
            "redirect_uri": MICROSOFT_REDIRECT_URI,
            "scope": " ".join(_SCOPES),
            "state": etat,
            "code_challenge": generate_code_challenge(verifier),
            "code_challenge_method": "S256",
            "prompt": "select_account",
        }
        return {
            "auth_url": f"{autorite}/authorize?{urlencode(params)}",
            "state": etat,
            "redirect_uri": MICROSOFT_REDIRECT_URI,
        }

    def statut(self, etat: str) -> dict[str, str]:
        flux = self._flux.get(etat)
        if flux is None or time.monotonic() >= flux.expiration:
            raise HTTPException(404, _ETAT_INVALIDE)
        if flux.status == "connected" and flux.email:
            return {"status": "connected", "email": flux.email}
        if flux.status == "failed" and flux.message:
            return {"status": "failed", "message": flux.message}
        return {"status": "pending"}

    async def terminer(
        self, session: AsyncSession, etat: str, code: str, erreur: str, description: str,
    ) -> str:
        flux = self._flux.get(etat)
        if flux is None or flux.status != "pending" or time.monotonic() >= flux.expiration:
            raise HTTPException(400, _ETAT_INVALIDE)

        flux.status = "processing"
        verifier = flux.verifier
        flux.verifier = ""
        try:
            if erreur:
                raise _erreur_microsoft(erreur, description)
            if not code:
                raise HTTPException(400, "Microsoft n’a pas renvoyé de code. Recommence dans THÉRÈSE.")
            jetons = await _echanger({
                "client_id": flux.client_id,
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": MICROSOFT_REDIRECT_URI,
                "code_verifier": verifier,
                "scope": " ".join(_SCOPES),
            }, flux.tenant_id)
            if not _normaliser_portees_graph(jetons.portees) >= PORTEES_COURRIER:
                raise HTTPException(403, "Microsoft n’a pas accordé les autorisations du courrier. Vérifie l’inscription Entra.")
            adresse = await _enregistrer_compte(session, flux, jetons)
            flux.email = adresse
            flux.status = "connected"
            return adresse
        except HTTPException as exc:
            flux.status = "failed"
            flux.message = str(exc.detail)
            raise
        finally:
            if flux.status == "processing":
                # Une annulation ou une erreur d’écriture laisse un état terminal,
                # même si le moteur ferme la requête avant la page de retour.
                flux.status = "failed"
                flux.message = "La connexion Microsoft a été interrompue. Recommence dans THÉRÈSE."


connexion_microsoft = ConnexionMicrosoft()
