"""Au retour dans un fil, distinguer la carte perdue de celle qui a reçu une réponse."""

import json
from collections.abc import Iterable

from app.models.entities import Activity, Message
from app.services.tool_confirmations import arguments_en_attente
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import col, select

_CLE = "_cartes_du_message"
AVIS = "Cette carte n’est plus disponible. Si tu n’avais pas encore confirmé, refais ta demande."


def noter(message: Message, identifiants: Iterable[str]) -> None:
    """Uniquement les références nécessaires au rapprochement avec le journal, jamais les arguments."""
    references = list(dict.fromkeys(identifiants))
    if references:
        donnees = json.loads(message.extra_data or "{}")
        donnees[_CLE] = references
        message.extra_data = json.dumps(donnees, ensure_ascii=False)


async def relire(session: AsyncSession, fil: str, messages: list[Message]) -> tuple[set[str], dict[str, str | None]]:
    """Une seule lecture du journal pour la page. Ni nouvelle carte ni écriture."""
    sans_carte: dict[str, set[str]] = {}
    metadonnees: dict[str, str | None] = {}
    for message in messages:
        if message.role != "assistant" or not message.extra_data or _CLE not in message.extra_data:
            continue
        try:
            donnees = json.loads(message.extra_data)
        except ValueError:
            continue
        if not isinstance(donnees, dict) or _CLE not in donnees:
            continue
        references = donnees.pop(_CLE)
        metadonnees[message.id] = json.dumps(donnees, ensure_ascii=False) if donnees else None
        if isinstance(references, list):
            absentes = {i for i in references if isinstance(i, str) and arguments_en_attente(i, fil=fil) is None}
            if absentes:
                sans_carte[message.id] = absentes

    if not sans_carte:
        return set(), metadonnees
    ids = {i for groupe in sans_carte.values() for i in groupe}
    decisions = await session.execute(select(Activity.execution_id).where(
        Activity.conversation_id == fil, Activity.type == "agent_action", col(Activity.execution_id).in_(ids),
    ))
    traitees = set(decisions.scalars())
    return {msg for msg, cartes in sans_carte.items() if cartes - traitees}, metadonnees
