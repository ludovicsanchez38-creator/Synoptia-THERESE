"""Au retour dans un fil : la carte perdue, celle qui a reçu une réponse, et l'action acceptée qu'un arrêt a coupée."""

import json
import logging
from collections.abc import Iterable
from typing import Any

from app.models.database import get_session_context
from app.models.entities import Activity, Conversation, Message
from app.services import action_journal
from app.services.error_handler import ecriture_impossible
from app.services.tool_confirmations import arguments_en_attente
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import col, select

logger = logging.getLogger(__name__)

_CLE = "_cartes_du_message"
#: Vrai sans condition : aucune action ne commence avant d'être au journal (`action_journal.commencer`), et ce fil n'y a rien.
AVIS = "Cette carte n’est plus disponible, et rien n’a été fait : refais ta demande si tu en as encore besoin."
DEJA_EN_COURS = "Tu as déjà accepté cette carte : l’action est en cours. Attends son résultat avant de la redemander."
DEJA_ACCEPTEE = "Tu as déjà répondu oui à cette carte : rien n’a été refait. Son résultat est dans la conversation."
DEJA_ANNULEE = "Tu avais annulé cette carte : rien n’a été fait."

#: Un reçu qui ne sait pas dire si l'action a abouti. Le modèle le relit ainsi, au lieu de « l'action a été exécutée ».
ISSUE_INCONNUE = "issue_inconnue"

#: Titre au journal → ce que la personne avait accepté, ce qui reste à savoir, où regarder.
_ACTIONS = {
    "Envoi de mail": ("l’envoi de ton mail", "s’il est parti", "Demande à la personne si elle l’a reçu"),
    "Création de rendez-vous": ("l’enregistrement de ton rendez-vous", "s’il est noté", "Regarde dans Agenda"),
    "Création de tâche": ("l’enregistrement de ta tâche", "si elle est notée", "Regarde dans Tâches"),
    "Création de contact": ("l’enregistrement de ta fiche", "si elle est enregistrée", "Regarde dans Clients"),
    "Création de projet": ("la création de ton projet", "s’il est créé", "Regarde dans Projets"),
    "Création de brouillon de facturation": ("la création de ton brouillon", "s’il est créé", "Regarde dans Devis et factures"),
    "Création de document": ("la création de ton document", "s’il est créé", "Regarde dans Documents"),
    "Modification ou annulation": ("le changement que tu avais accepté", "s’il est fait", "Regarde l’élément concerné"),
}
_AUTRE = ("l’action que tu avais acceptée", "si elle est faite", "Vérifie-la")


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


async def relier_les_avis(session: AsyncSession, fil: str, cartes: list[dict[str, Any]]) -> None:
    """Relier la carte reprise au message qui porte son avis, sans en copier le texte."""
    par_id = {carte["confirmation_id"]: carte for carte in cartes}
    if not par_id:
        return
    messages = await session.execute(select(Message.id, Message.extra_data).where(
        Message.conversation_id == fil, Message.role == "assistant",
        col(Message.extra_data).contains(f'"{_CLE}"'), col(Message.extra_data).contains('"avis"'),
    ))
    for identifiant, brut in messages:
        try:
            donnees = json.loads(brut or "{}")
        except ValueError:
            continue
        if not isinstance(donnees, dict) or not isinstance(donnees.get(_CLE), list):
            continue
        avis = donnees.get("avis")
        if isinstance(avis, list) and any(isinstance(a, str) and a.strip() for a in avis):
            for reference in donnees[_CLE]:
                if isinstance(reference, str) and reference in par_id:
                    par_id[reference]["message_id"] = identifiant


async def deja_repondue(session: AsyncSession, execution_id: str) -> str:
    """Le clic sur une carte qui n'attend plus : double fenêtre, moteur relancé. Dire ce qui est vrai, au lieu de « introuvable ou déjà traitée »."""
    if action_journal.est_en_cours(execution_id):
        return DEJA_EN_COURS
    trace = (await session.execute(select(Activity).where(
        Activity.type == "agent_action", col(Activity.execution_id) == execution_id))).scalars().first()
    if trace is None:
        return AVIS
    return DEJA_ANNULEE if _donnees(trace).get("outcome") == "annulee" else DEJA_ACCEPTEE


def carte_gardee(erreur: BaseException) -> str:
    """L'accord n'a pas pu être noté : rien n'a commencé, la carte attend toujours."""
    cause = ecriture_impossible(erreur)
    if cause:
        return f"Rien n’a été fait, la carte t’attend. {cause}, puis accepte-la de nouveau."
    return "Rien n’a été fait, la carte t’attend : THÉRÈSE n’a pas pu noter ton accord. Accepte-la de nouveau ; si cela recommence, ferme et rouvre THÉRÈSE."


async def issue_perdue(tool_name: str, trace_id: str, erreur: BaseException) -> tuple[str, bool]:
    """L'action acceptée s'est cassée en route. Rend (ce qu'il faut dire, vrai si elle est faite)."""
    quoi, inconnu, ou = _ACTIONS.get(action_journal.titre_de(tool_name), _AUTRE)
    issue: object = None
    try:
        async with get_session_context() as session:
            if trace := await session.get(Activity, trace_id):
                issue = _donnees(trace).get("outcome")
    except Exception:  # noqa: BLE001 - la base peut être la panne elle-même
        logger.warning("Journal illisible après une action interrompue")
    if issue in ("envoyee", "reussie"):
        return f"C’est fait : {quoi} a abouti. La suite n’a pas pu être préparée : redemande-la, sans refaire ce qui est fait.", True
    cause = ecriture_impossible(erreur)
    return (f"{cause}, puis reprends : je me suis arrêtée pendant {quoi}. " if cause else f"Une panne a coupé {quoi}. ") + (
        f"Je ne sais pas {inconnu}. {ou} avant de me le redemander."), False


def _donnees(trace: Activity) -> dict[str, object]:
    try:
        donnees = json.loads(trace.extra_data or "{}")
    except ValueError:
        return {}
    return donnees if isinstance(donnees, dict) else {}


def _recit(trace: Activity) -> tuple[str, dict[str, bool]]:
    """La phrase d'une action qu'un arrêt a coupée, et la marque qui la fera relire juste au modèle."""
    donnees = _donnees(trace)
    if donnees.get(action_journal.A_RACONTER) == action_journal.CONSULTATION:
        return "THÉRÈSE s’est arrêtée pendant la recherche que tu avais acceptée. Redemande-la-moi si tu en as encore besoin.", {"echec_apres_accord": True}
    quoi, inconnu, ou = _ACTIONS.get(trace.title, _AUTRE)
    issue = donnees.get("outcome")
    if issue in ("envoyee", "reussie"):
        return f"THÉRÈSE s’est arrêtée juste après {quoi} : c’est fait, ne me le redemande pas.", {}
    if issue == "echouee":
        return f"THÉRÈSE s’est arrêtée pendant {quoi}, qui n’avait pas abouti. Redemande-le-moi si tu en as encore besoin.", {"echec_apres_accord": True}
    return f"THÉRÈSE s’est arrêtée pendant {quoi}. Je ne sais pas {inconnu}. {ou} avant de me le redemander.", {ISSUE_INCONNUE: True}


async def raconter_les_interrompues() -> int:
    """Au démarrage : chaque action acceptée dont la personne n'a pas lu la suite la reçoit dans son fil, une seule fois.

    Fermer THÉRÈSE juste après « Envoyer » laisse cinq secondes au moteur ; un mail en prend jusqu'à soixante-dix. Au retour, le fil disait
    seulement « Vérifie la carte » : parti, pas parti, rien ne le disait, et le mail se redemandait (relecture des pannes, 28/12/2026)."""
    from app.routers.chat import MODELE_RECU_CONFIRME
    from app.services.provenance_documents import memoriser_provenance

    racontees = 0
    async with get_session_context() as session:
        traces = (await session.execute(select(Activity).where(
            Activity.type == "agent_action", col(Activity.extra_data).contains(f'"{action_journal.A_RACONTER}"'),
        ).order_by(col(Activity.created_at)))).scalars().all()
        for trace in traces:
            donnees = _donnees(trace)
            if not donnees.get(action_journal.A_RACONTER) or action_journal.est_en_cours(trace.execution_id or ""):
                continue
            texte, marque = _recit(trace)
            if trace.conversation_id and await session.get(Conversation, trace.conversation_id):
                recu = Message(conversation_id=trace.conversation_id, role="assistant", content=texte, model=MODELE_RECU_CONFIRME,
                               extra_data=json.dumps(marque) if marque else None)
                memoriser_provenance(recu, False)
                session.add(recu)
                racontees += 1
            donnees.pop(action_journal.A_RACONTER)
            if donnees.get("outcome") == "confirmee":
                donnees["outcome"] = "indeterminee"
            trace.extra_data = json.dumps(donnees, ensure_ascii=False)
            session.add(trace)
    return racontees
