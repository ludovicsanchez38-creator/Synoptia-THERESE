"""Exécuter un geste local avec son reçu et sa trace dans la même transaction."""

import json
import re
import unicodedata
from collections.abc import Awaitable, Callable
from datetime import UTC, date, datetime
from hashlib import sha256
from hmac import compare_digest, digest
from typing import Annotated

from app.models.entities import Activity, RecuBot
from app.services.integration_bot import ErreurBot, PorteeBot, authentifier_bot, identifiant_valide
from fastapi import Request, Response
from pydantic import AfterValidator, BaseModel, BeforeValidator, ConfigDict, Field
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession


def verifier_id(identifiant: str) -> str:
    if not identifiant_valide(identifiant):
        raise ValueError("Identifiant invalide.")
    return identifiant


def lire_date_civile(valeur: object) -> date:
    if not isinstance(valeur, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", valeur):
        raise ValueError("Date attendue au format AAAA-MM-JJ.")
    return date.fromisoformat(valeur)


def _verifier_caracteres(valeur: str, exceptions: str = "") -> str:
    if any(unicodedata.category(c) in {"Cc", "Cs", "Zl", "Zp"} and c not in exceptions for c in valeur):
        raise ValueError("Caractère interdit.")
    return valeur


def verifier_ligne(valeur: str) -> str:
    if not valeur.strip():
        raise ValueError("Texte vide.")
    return _verifier_caracteres(valeur)


def verifier_multiligne(valeur: str) -> str:
    return _verifier_caracteres(valeur, "\n\t")


def verifier_corps(valeur: str) -> str:
    if not valeur.strip():
        raise ValueError("Texte vide.")
    return verifier_multiligne(valeur)


DateCivile = Annotated[date, BeforeValidator(lire_date_civile)]
TitreBot = Annotated[str, Field(min_length=1, max_length=160), AfterValidator(verifier_ligne)]


class EcritureContact(BaseModel):
    model_config = ConfigDict(extra="forbid")

    contact_id: Annotated[str, AfterValidator(verifier_id)]


class RecuEcriture(BaseModel):
    id: str
    cree_le: datetime


def _reponse(recu: RecuBot) -> RecuEcriture:
    # SQLite ne conserve pas le décalage. Tous les instants écrits ici sont UTC.
    return RecuEcriture(id=recu.objet_id, cree_le=recu.cree_le.replace(tzinfo=UTC))


async def ecrire_avec_recu(
    request: Request,
    reponse: Response,
    session: AsyncSession,
    portee: PorteeBot,
    demande: EcritureContact,
    titre_journal: str,
    muter: Callable[[AsyncSession], Awaitable[tuple[str, datetime]]],
) -> RecuEcriture:
    await authentifier_bot(request, session, portee)
    cles = request.headers.getlist("Idempotency-Key")
    if len(cles) != 1 or not re.fullmatch(r"[a-zA-Z0-9_-]{16,128}", cles[0]):
        raise ErreurBot(422, "CHAMPS_INVALIDES", "Une clé de rejeu valide est requise.")
    cle = cles[0].encode("ascii")
    charge = json.dumps(demande.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
    empreinte = digest(cle, charge.encode("ascii"), "sha256").hex()

    try:
        # Le verrou précède la seconde autorisation et la lecture du reçu. Une
        # autre écriture concurrente voit le résultat entier ou attend SQLite.
        await session.execute(text("BEGIN IMMEDIATE"))
        integration = await authentifier_bot(request, session, portee)
        espace = json.dumps([integration.profil_id, integration.id, request.url.path]).encode("ascii")
        identifiant = sha256(espace + b":" + cle).hexdigest()
        ancien = await session.get(RecuBot, identifiant)
        if ancien is not None:
            if not compare_digest(ancien.empreinte_charge, empreinte):
                raise ErreurBot(409, "CLE_REUTILISEE", "Cette clé désigne déjà un autre geste.")
            reponse.status_code = 200
            resultat = _reponse(ancien)
            await session.rollback()
            return resultat

        objet_id, cree_le = await muter(session)
        cree_le = cree_le.astimezone(UTC) if cree_le.tzinfo else cree_le.replace(tzinfo=UTC)
        recu = RecuBot(id=identifiant, empreinte_charge=empreinte, objet_id=objet_id, cree_le=cree_le)
        session.add(recu)
        session.add(Activity(
            contact_id=demande.contact_id,
            type="agent_action",
            title=titre_journal,
            extra_data='{"outcome":"reussie"}',
        ))
        resultat = _reponse(recu)
        await session.commit()
    except SQLAlchemyError:
        raise ErreurBot(503, "BOT_INDISPONIBLE", "L’écriture est indisponible. Réessaie avec la même clé.") from None
    return resultat
