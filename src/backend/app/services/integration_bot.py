"""Autorisations locales du pont THÉRÈSE Bot."""

import os
import re
import secrets
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Literal
from uuid import uuid4

from app.config import settings
from app.models.entities import Preference
from app.services.user_profile import PROFILE_CATEGORY, PROFILE_KEY
from fastapi import Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select
from starlette.responses import JSONResponse

PREFIXE_BOT = "/api/bot/v1"
GESTION_BOT = "/api/config/integration-bot"
ENTETE_JETON = "X-Therese-Token"
PorteeBot = Literal["contacts:lire", "taches:creer", "agenda:lire", "brouillons:creer", "notes:creer"]
PORTEES_LECTURE: frozenset[PorteeBot] = frozenset({"contacts:lire", "agenda:lire"})
FICHIER_INTEGRATION = "integration-bot.json"
_ID = re.compile(r"[a-zA-Z0-9_.:-]{1,128}")


class ErreurBot(Exception):
    def __init__(self, statut: int, code: str, message: str) -> None:
        super().__init__(message)
        self.statut = statut
        self.code = code
        self.message = message

    def reponse(self) -> JSONResponse:
        return JSONResponse(
            status_code=self.statut,
            content={"code": self.code, "message": self.message},
            headers={"Cache-Control": "no-store"},
        )


def chemin_bot(chemin: str) -> bool:
    return chemin == PREFIXE_BOT or chemin.startswith(PREFIXE_BOT + "/")


def exiger_boucle_locale(request: Request) -> None:
    transmis = any(
        nom in {"forwarded", "via", "x-real-ip"} or nom.startswith("x-forwarded-")
        for nom in request.headers
    )
    hote, _, _ = request.headers.get("host", "").partition(":")
    if request.client is None or request.client.host != "127.0.0.1" or hote != "127.0.0.1" or transmis:
        raise ErreurBot(403, "ACCES_NON_LOCAL", "Le pont Bot est accessible depuis 127.0.0.1 uniquement.")


def identifiant_valide(identifiant: str) -> bool:
    return identifiant not in {".", ".."} and _ID.fullmatch(identifiant) is not None


class AccesReglagesBot(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    empreinte: str


class IntegrationBot(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    profil_id: str
    portees: list[PorteeBot]
    calendriers: list[str] = Field(default_factory=list)
    empreinte: str | None
    empreinte_lecture: str | None = None
    reglages: AccesReglagesBot | None = None


async def lire_identifiant_profil(session: AsyncSession) -> str | None:
    resultat = await session.execute(
        select(Preference.id).where(
            Preference.key == PROFILE_KEY, Preference.category == PROFILE_CATEGORY,
        )
    )
    profil_id = resultat.scalar_one_or_none()
    return profil_id if isinstance(profil_id, str) else None


def _chemin_integration() -> Path:
    dossier = settings.data_dir
    if dossier is None:
        raise ErreurBot(503, "BOT_INDISPONIBLE", "Le stockage du pont Bot est indisponible.")
    # Les archives de sauvegarde ont une liste fermée. Restaurer une ancienne
    # base ne rétablit donc jamais une empreinte qui a été révoquée ou renouvelée.
    return Path(dossier) / FICHIER_INTEGRATION


def lire_integration(profil_id: str | None) -> IntegrationBot | None:
    if profil_id is None:
        return None
    try:
        integration = IntegrationBot.model_validate_json(_chemin_integration().read_bytes())
    except FileNotFoundError:
        return None
    except (OSError, ValidationError):
        raise ErreurBot(503, "BOT_INDISPONIBLE", "Le stockage du pont Bot est indisponible.") from None
    return integration if integration.profil_id == profil_id else None


def _ecrire_integration(chemin: Path, contenu: bytes) -> None:
    try:
        with NamedTemporaryFile(dir=chemin.parent, prefix=".integration-bot-", delete=False) as fichier:
            fichier.write(contenu)
            fichier.flush()
            os.fsync(fichier.fileno())
        os.replace(fichier.name, chemin)
    except OSError:
        raise ErreurBot(503, "BOT_INDISPONIBLE", "Le stockage du pont Bot est indisponible.") from None


def enregistrer_integration(integration: IntegrationBot) -> None:
    champs_omis = {champ for champ in ("empreinte_lecture", "reglages") if getattr(integration, champ) is None}
    _ecrire_integration(_chemin_integration(), integration.model_dump_json(exclude=champs_omis).encode("utf-8"))


def invalider_integration_apres_perte_des_recus(dossier: Path) -> bytes | None:
    """Révoque l’accès et garde son état pour un éventuel retour confirmé."""
    chemin = dossier / FICHIER_INTEGRATION
    try:
        etat = chemin.read_bytes()
    except FileNotFoundError:
        return None
    except OSError:
        raise ErreurBot(503, "BOT_INDISPONIBLE", "Le stockage du pont Bot est indisponible.") from None
    invalidee = IntegrationBot(id=str(uuid4()), profil_id="", empreinte=None, portees=[])
    _ecrire_integration(chemin, invalidee.model_dump_json(exclude={"empreinte_lecture"}).encode("utf-8"))
    return etat


def retablir_integration_apres_retour(dossier: Path, etat: bytes) -> None:
    """Remet l’accès avant de rouvrir les API après un retour confirmé."""
    _ecrire_integration(dossier / FICHIER_INTEGRATION, etat)


def delivrer_jeton(
    profil_id: str, existante: IntegrationBot | None, portees: list[PorteeBot],
    calendriers: tuple[str, ...] = (),
    *, jeton_lecture: str | None = None,
) -> tuple[IntegrationBot, str]:
    jeton = secrets.token_urlsafe(32)
    integration = IntegrationBot(
        id=existante.id if existante else str(uuid4()),
        profil_id=profil_id,
        portees=list(dict.fromkeys(portees)),
        calendriers=list(dict.fromkeys(calendriers)),
        empreinte=sha256(jeton.encode("ascii")).hexdigest(),
        empreinte_lecture=sha256(jeton_lecture.encode("ascii")).hexdigest() if jeton_lecture else None,
        reglages=existante.reglages if existante else None,
    )
    enregistrer_integration(integration)
    return integration, jeton


async def authentifier_bot(
    request: Request, session: AsyncSession, portee: PorteeBot,
) -> IntegrationBot:
    jetons = request.headers.getlist(ENTETE_JETON)
    integration = None
    if len(jetons) == 1 and re.fullmatch(r"[a-zA-Z0-9_-]{43}", jetons[0]):
        integration = lire_integration(await lire_identifiant_profil(session))
        if integration and integration.empreinte:
            empreinte = sha256(jetons[0].encode("ascii")).hexdigest()
            est_jeton_principal = secrets.compare_digest(integration.empreinte, empreinte)
            est_jeton_lecture = bool(
                integration.empreinte_lecture and secrets.compare_digest(integration.empreinte_lecture, empreinte)
            )
            if est_jeton_principal or est_jeton_lecture:
                meme_famille = est_jeton_lecture == (portee in PORTEES_LECTURE)
                if portee not in integration.portees or (integration.empreinte_lecture and not meme_famille):
                    raise ErreurBot(403, "PORTEE_MANQUANTE", "Ce geste ne fait pas partie des accès du jeton.")
                return integration

    raise ErreurBot(401, "JETON_INVALIDE", "Le jeton d’intégration est absent, invalide ou révoqué.")
