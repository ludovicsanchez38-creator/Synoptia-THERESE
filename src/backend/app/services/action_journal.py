"""Journal local : aucune copie des arguments ou de la prose des outils."""
import json
from typing import Any

from app.models.database import get_session_context
from app.models.entities import Activity, Contact, Conversation, Project
from app.services.memory_card_security import contient_sensible, message_refus
from fastapi import HTTPException
from sqlmodel import col, select


def verifier_texte(title: str, description: str | None, extra_data: str | None) -> None:
    try:
        extra = json.loads(extra_data) if extra_data else None
    except (ValueError, TypeError):
        raise HTTPException(422, 'Les informations de la trace doivent être un objet JSON.') from None
    if refus := message_refus([title, description, extra]):
        raise HTTPException(422, refus)


def issue_structuree(tool_name: str, resultat: str) -> dict[str, Any]:
    from app.services.tool_result import ResultatOutil
    if isinstance(resultat, ResultatOutil):
        data = resultat.issue
    else:
        try:
            data = json.loads(resultat)
        except (ValueError, TypeError):
            data = {}
    if not isinstance(data, dict):
        data = {}
    if data.get('success') is False or data.get('error'):
        return {'outcome': 'echouee'}
    envoi = tool_name.split('__')[-1] == 'send_email'
    recu = data.get('message_id')
    # Le reçu est conservé tel quel seulement si la garde l'admet.
    if envoi and data.get('success') is True and isinstance(recu, str) and recu and not contient_sensible(recu):
        return {'outcome': 'envoyee', 'receipt': recu}
    return {'outcome': 'reussie' if data.get('success') is True and not envoi else 'indeterminee'}


async def _prendre_la_main(session: Any) -> None:
    """La base occupée plus de cinq secondes (un gros document s'enregistre) : on attend encore, l'action n'a pas commencé. Deux envois sur huit finissaient
    par « Une erreur inattendue s'est produite » (0.93, Plateau, passe 11)."""
    from sqlalchemy import text
    from sqlalchemy.exc import OperationalError

    for essai in range(3):
        try:
            await session.execute(text('BEGIN IMMEDIATE'))
            return
        except OperationalError as occupee:
            if essai == 2 or 'locked' not in str(occupee).casefold():
                raise
            await session.rollback()


async def commencer(execution_id: str, arguments: dict[str, Any], conversation_id: str | None,
                   approved: bool, tool_name: str = "") -> str:
    async with get_session_context() as session:
        await _prendre_la_main(session)
        precedente: Activity | None = (await session.execute(select(Activity).where(col(Activity.execution_id) == execution_id))).scalar_one_or_none()
        if precedente:
            return precedente.id
        conv = await session.get(Conversation, conversation_id) if conversation_id else None
        contact_id = arguments.get('contact_id')
        contact = await session.get(Contact, contact_id) if isinstance(contact_id, str) else None
        projet_id = conv.project_id if conv else None
        if not projet_id and isinstance(arguments.get('project_id'), str):
            projet = await session.get(Project, arguments['project_id'])
            projet_id = projet.id if projet else None
        titres = {'send_email': 'Envoi de mail', 'create_task': 'Création de tâche',
                  'create_contact': 'Création de contact', 'create_project': 'Création de projet',
                  'create_invoice': 'Création de brouillon de facturation',
                  'generate_document': 'Création de document', 'create_calendar_event': 'Création de rendez-vous',
                  'modifier_ou_annuler': 'Modification ou annulation'}
        titre = titres.get(tool_name.split('__')[-1], 'Action de Thérèse')
        trace = Activity(type='agent_action', title=titre,
            contact_id=contact.id if contact else None, project_id=projet_id,
            conversation_id=conv.id if conv else None, execution_id=execution_id,
            extra_data=json.dumps({'outcome': 'confirmee' if approved else 'annulee'}))
        verifier_texte(trace.title, trace.description, trace.extra_data)
        session.add(trace)
        await session.commit()
        return trace.id


async def terminer(trace_id: str, tool_name: str, resultat: str) -> None:
    async with get_session_context() as session:
        trace = await session.get(Activity, trace_id)
        if trace is None:
            return
        trace.extra_data = json.dumps(issue_structuree(tool_name, resultat), ensure_ascii=False)
        verifier_texte(trace.title, trace.description, trace.extra_data)
        session.add(trace)
        await session.commit()


def clause_du_contact(contact_id: str) -> Any:
    from sqlalchemy import or_
    projets = select(col(Project.id)).where(col(Project.contact_id) == contact_id)
    return or_(col(Activity.contact_id) == contact_id, col(Activity.project_id).in_(projets))


async def effacer_activites(session: Any, clause: Any) -> int:
    from sqlalchemy import delete, update
    # Le premier write prend le verrou même si le périmètre était vide.
    # Relire le prédicat dans le DELETE évite un instantané d'ids périmé.
    ids = select(col(Activity.id)).where(clause)
    await session.execute(update(Activity).where(col(Activity.remplace_id).in_(ids)).values(remplace_id=None))
    retires = (await session.execute(delete(Activity).where(clause).returning(col(Activity.id)))).scalars().all()
    return len(retires)
