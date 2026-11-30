"""Isole les clés du cache de courrier par compte."""

from collections.abc import Sequence

from app.models.entities import EmailMessage
from sqlalchemy import literal, or_
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import col, select

_PREFIXE_IMAP = "imap-cache:"
_SUFFIXE_IMAP = "!"


class ReferenceCacheAmbigue(ValueError):
    """Une référence distante désigne plusieurs boîtes."""


def _prefixe_imap(account_id: str) -> str:
    return f"{_PREFIXE_IMAP}{account_id}:"


def cle_cache_par_compte(account_id: str, message_id: str) -> str:
    # La clé conserve le préfixe historique IMAP, même pour les identifiants Graph.
    return f"{_prefixe_imap(account_id)}{message_id}{_SUFFIXE_IMAP}"


def identifiant_fournisseur(message: EmailMessage) -> str:
    identifiant: str = message.id
    distant = identifiant.removeprefix(_prefixe_imap(message.account_id))
    if distant != identifiant and distant.endswith(_SUFFIXE_IMAP):
        return distant.removesuffix(_SUFFIXE_IMAP)
    return identifiant


async def lire_message_cache(
    session: AsyncSession, account_id: str, message_id: str,
) -> EmailMessage | None:
    message = await session.get(EmailMessage, cle_cache_par_compte(account_id, message_id))
    if message is not None and message.account_id == account_id:
        return message
    # Les entrées antérieures conservent leur clé et les références des relances.
    ancien = await session.get(EmailMessage, message_id)
    if ancien is not None and ancien.account_id == account_id:
        return ancien
    return None


async def lire_reference_cache(session: AsyncSession, reference: str) -> EmailMessage | None:
    """Accepte la clé locale ou, pour une ancienne URL, un ID distant unique."""
    message = await session.get(EmailMessage, reference)
    if message is not None and identifiant_fournisseur(message) != reference:
        return message

    cle = literal(_PREFIXE_IMAP) + col(EmailMessage.account_id) + literal(f":{reference}{_SUFFIXE_IMAP}")
    requete = select(EmailMessage).where(col(EmailMessage.id) == cle)
    if message is not None:
        requete = requete.where(col(EmailMessage.account_id) != message.account_id)
    resultat = await session.execute(requete.limit(2))
    lignes: Sequence[EmailMessage] = resultat.scalars().all()
    if len(lignes) > 1 or (message is not None and lignes):
        raise ReferenceCacheAmbigue("Plusieurs boîtes ont ce message. Choisis la boîte avant de le modifier.")
    return message if message is not None else next(iter(lignes), None)


async def brouillons_par_identifiant_distant(session: AsyncSession, message_id: str) -> Sequence[EmailMessage]:
    """Trouve les brouillons dont la clé historique ou qualifiée désigne ce message."""
    identifiant = col(EmailMessage.id)
    cle = literal(_PREFIXE_IMAP) + col(EmailMessage.account_id) + literal(f":{message_id}{_SUFFIXE_IMAP}")
    requete = (
        select(EmailMessage)
        .where(or_(identifiant == message_id, identifiant == cle), col(EmailMessage.is_draft).is_(True))
        .order_by(identifiant != message_id)
        .limit(3)
    )
    resultat = await session.execute(requete)
    # Une ancienne ligne au plus et une clé qualifiée par compte.
    # L’ordre laisse la ligne qualifiée remplacer l’ancienne du même compte.
    return list({brouillon.account_id: brouillon for brouillon in resultat.scalars()}.values())


async def inserer_message_par_compte(session: AsyncSession, nouveau: EmailMessage) -> EmailMessage:
    """Une lecture et un classement simultanés partagent la même entrée."""
    await session.execute(
        insert(EmailMessage).values(**nouveau.model_dump()).on_conflict_do_nothing(index_elements=["id"])
    )
    message = await session.get(EmailMessage, nouveau.id)
    assert message is not None
    return message
