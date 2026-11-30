"""Sépare les identifiants de message IMAP des clés du cache local."""

from app.models.entities import EmailMessage
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.ext.asyncio import AsyncSession


def _prefixe_imap(account_id: str) -> str:
    return f"imap-cache:{account_id}:"


def cle_cache_imap(account_id: str, message_id: str) -> str:
    # Un ID IMAP distant se termine par son UID numérique, avec ou sans dossier.
    return f"{_prefixe_imap(account_id)}{message_id}!"


def identifiant_fournisseur(message: EmailMessage) -> str:
    identifiant: str = message.id
    distant = identifiant.removeprefix(_prefixe_imap(message.account_id))
    if distant != identifiant and distant.endswith("!"):
        return distant[:-1]
    return identifiant


async def lire_message_cache(
    session: AsyncSession, account_id: str, message_id: str,
) -> EmailMessage | None:
    message = await session.get(EmailMessage, cle_cache_imap(account_id, message_id))
    if message is not None and message.account_id == account_id:
        return message
    # Les entrées antérieures conservent leur clé et les références des relances.
    ancien = await session.get(EmailMessage, message_id)
    if ancien is not None and ancien.account_id == account_id:
        return ancien
    return None


async def inserer_message_imap(session: AsyncSession, nouveau: EmailMessage) -> EmailMessage:
    """Une lecture et un classement simultanés partagent la même entrée."""
    await session.execute(
        insert(EmailMessage).values(**nouveau.model_dump()).on_conflict_do_nothing(index_elements=["id"])
    )
    message = await session.get(EmailMessage, nouveau.id)
    assert message is not None
    return message
