"""
THERESE v2 - Notification Service (US-004)

Gestion des notifications push in-app avec rappels automatiques.
Un solo oublie. Pas de notifications = pas de relances,
factures impayees oubliees, RDV rates.
"""

import asyncio
import logging
import time
from datetime import UTC, datetime, timedelta
from datetime import time as dt_time
from uuid import NAMESPACE_URL, uuid5
from zoneinfo import ZoneInfo

from app.models.database import get_session_context
from app.models.entities import (
    CalendarEvent,
    EmailAccount,
    Invoice,
    Notification,
    Task,
)
from app.services import reglements
from app.services.civil_time import date_civile_paris
from app.services.programmations import passer_les_echeances
from app.services.suivi_reponses import SOURCE_SUIVI, verifier_les_echeances
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import col, func, select

logger = logging.getLogger(__name__)


def _as_aware_utc(dt: datetime) -> datetime:
    """Rend un datetime comparable à ``datetime.now(UTC)``.

    Les valeurs relues depuis SQLite sont souvent naïves (sans tzinfo) ; on les
    suppose en UTC. Évite ``can't subtract offset-naive and offset-aware
    datetimes`` lors des calculs de retard/inactivité (BUG-126).
    """
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)


async def create_notification(
    session: AsyncSession,
    *,
    title: str,
    message: str,
    type: str = "info",
    source: str = "system",
    action_url: str | None = None,
    action_label: str | None = None,
    identifiant: str | None = None,
) -> Notification:
    """Cree une nouvelle notification."""
    notif = Notification(
        title=title,
        message=message,
        type=type,
        source=source,
        action_url=action_url,
        action_label=action_label,
    )
    if identifiant is not None:
        notif.id = identifiant
    session.add(notif)
    await session.flush()
    logger.info(f"Notification creee: [{type}] {title}")
    return notif


async def get_unread_count(session: AsyncSession) -> int:
    """Retourne le nombre de notifications non lues."""
    result = await session.execute(
        select(func.count(Notification.id)).where(Notification.is_read == False)  # noqa: E712
    )
    return result.scalar_one()


async def get_notifications(
    session: AsyncSession,
    *,
    limit: int = 50,
    unread_only: bool = False,
) -> list[Notification]:
    """Retourne la liste des notifications (les plus recentes en premier)."""
    stmt = select(Notification).order_by(Notification.created_at.desc()).limit(limit)
    if unread_only:
        stmt = stmt.where(Notification.is_read == False)  # noqa: E712
    result = await session.execute(stmt)
    return list(result.scalars().all())


async def mark_as_read(session: AsyncSession, notification_id: str) -> Notification | None:
    """Marque une notification comme lue."""
    result = await session.execute(
        select(Notification).where(Notification.id == notification_id)
    )
    notif = result.scalar_one_or_none()
    if notif:
        notif.is_read = True
        notif.read_at = datetime.now(UTC)
        session.add(notif)
        await session.flush()
    return notif


async def mark_all_read(session: AsyncSession) -> int:
    """Marque toutes les notifications comme lues. Retourne le nombre modifie."""
    from sqlalchemy import update

    now = datetime.now(UTC)
    result = await session.execute(
        update(Notification)
        .where(Notification.is_read == False)  # noqa: E712
        .values(is_read=True, read_at=now)
    )
    await session.flush()
    count = result.rowcount
    if count > 0:
        logger.info(f"{count} notifications marquees comme lues")
    return count


# =========================================================================
# Generation automatique de notifications (logique metier)
# =========================================================================


async def _check_overdue_invoices(session: AsyncSession) -> int:
    """Genere des notifications pour les factures impayees > 30 jours."""
    count = 0
    threshold = datetime.now(UTC) - timedelta(days=30)

    result = await session.execute(
        select(Invoice).where(
            Invoice.document_type == "facture", Invoice.status.in_(["sent", "overdue", "partial"]),
            Invoice.due_date < threshold,
        )
    )
    invoices = [inv for inv in result.scalars() if not reglements.soldee_par_avoir(inv)]

    for inv in invoices:
        days_overdue = (datetime.now(UTC) - _as_aware_utc(inv.due_date)).days
        # Verifier quon na pas deja une notif recente pour cette facture
        existing = await session.execute(
            select(Notification).limit(1).where(
                Notification.source == "invoice",
                Notification.action_url == f"/invoices/{inv.id}",
                Notification.created_at > datetime.now(UTC) - timedelta(days=7),
            )
        )
        if existing.scalar_one_or_none():
            continue

        await create_notification(
            session,
            title="Facture impayée",
            message=(f"Facture {inv.invoice_number} partiellement payée, solde en retard de {days_overdue} jours"
                     if inv.status == "partial" else f"Facture {inv.invoice_number} impayée depuis {days_overdue} jours"),
            type="warning",
            source="invoice",
            action_url=f"/invoices/{inv.id}",
            action_label="Relancer",
        )
        count += 1

    return count


async def _check_inactive_prospects(session: AsyncSession) -> int:
    """Genere des notifications pour les relances ECHUES.

    Anciennement : « prospects sans interaction depuis 15 jours », une
    deduction. Depuis le 29/08, une relance est une date posee.
    """
    count = 0

    # Le filtre vit dans `app.services.relances`, partagé avec le brief. Le
    # réécrire ici, c'est ce qui avait produit deux chiffres différents pour
    # la même question (24 contre 20 sur les données réelles).
    from app.services.relances import contacts_a_relancer

    result = await session.execute(contacts_a_relancer())
    contacts = result.scalars().all()

    for contact in contacts:
        # `last_interaction` peut etre vide : le filtre ne porte plus sur elle.
        # Le retard se compte depuis la date de relance, qui est toujours posee.
        jours_de_retard = (
            date_civile_paris(datetime.now(UTC)) - date_civile_paris(contact.next_follow_up)
        ).days
        # Verifier quon na pas deja une notif recente pour ce contact
        existing = await session.execute(
            select(Notification).limit(1).where(
                Notification.source == "crm",
                Notification.action_url == f"/crm/contacts/{contact.id}",
                Notification.created_at > datetime.now(UTC) - timedelta(days=7),
            )
        )
        if existing.scalar_one_or_none():
            continue

        await create_notification(
            session,
            title="Relance échue",
            message=(
                f"Relance de {contact.display_name} prévue il y a {jours_de_retard} jour"
                f"{'s' if jours_de_retard > 1 else ''}"
                if jours_de_retard > 0
                else f"Relance de {contact.display_name} prévue aujourd'hui"
            ),
            type="action",
            source="crm",
            action_url=f"/crm/contacts/{contact.id}",
            action_label="Relancer",
        )
        count += 1

    return count


async def _check_overdue_tasks(session: AsyncSession) -> int:
    """Genere des notifications pour les taches en retard."""
    count = 0
    now = datetime.now(UTC)

    result = await session.execute(
        select(Task).where(
            Task.status.in_(["todo", "in_progress"]),
            Task.due_date != None,  # noqa: E711
            Task.due_date < now,
        )
    )
    tasks = result.scalars().all()

    for task in tasks:
        jour = task.due_date
        if jour is not None and jour.time() == dt_time.min and jour.date() >= date_civile_paris(now):
            continue  # Sans heure, une tâche se fait dans la journée : « en retard » dès 1 h du matin était faux.
        days_overdue = (now - _as_aware_utc(task.due_date)).days
        # Verifier quon na pas deja une notif recente pour cette tache
        existing = await session.execute(
            select(Notification).limit(1).where(
                Notification.source == "task",
                Notification.action_url == f"/tasks/{task.id}",
                Notification.created_at > now - timedelta(days=3),
            )
        )
        if existing.scalar_one_or_none():
            continue

        await create_notification(
            session,
            title="Tâche en retard",
            message=(
                f"Tâche '{task.title}' en retard de {days_overdue} jour" + ("s" if days_overdue > 1 else "")
                if days_overdue > 0
                else f"Tâche '{task.title}' en retard de moins d'un jour"
            ),
            type="warning",
            source="task",
            action_url=f"/tasks/{task.id}",
            action_label="Voir",
        )
        count += 1

    return count


async def _check_upcoming_events(session: AsyncSession) -> int:
    """Genere des notifications pour les RDV du lendemain."""
    count = 0
    now = datetime.now(UTC)
    paris = ZoneInfo("Europe/Paris")
    # L'API stocke start_datetime en heure murale de Paris naïve.
    # Comparer deux minuits civils dans cette même convention, même au changement d'heure.
    tomorrow_start = (now.astimezone(paris) + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0, tzinfo=None)
    tomorrow_end = tomorrow_start + timedelta(days=1)

    result = await session.execute(
        select(CalendarEvent).where(
            ((CalendarEvent.start_datetime >= tomorrow_start) & (CalendarEvent.start_datetime < tomorrow_end))
            | ((CalendarEvent.all_day == True) & (CalendarEvent.start_date == tomorrow_start.date().isoformat()))  # noqa: E712
            | ((CalendarEvent.recurrence != None) & (CalendarEvent.recurrence != '[]')),  # noqa: E711
            CalendarEvent.status == "confirmed",
        )
    )
    souches = result.scalars().all()
    from app.services.calendar.local_provider import LocalCalendarProvider, _occurrences_locales
    provider = LocalCalendarProvider(session)
    events = []
    for souche in souches:
        occurrences = await asyncio.to_thread(
            _occurrences_locales, provider._event_to_dto(souche), tomorrow_start, tomorrow_end, 1001,
        )
        if len(occurrences) > 1000:
            raise ValueError("Trop d'occurrences dans une journée pour préparer les rappels.")
        for occurrence in occurrences:
            if str(occurrence.start)[:10] < tomorrow_start.date().isoformat():
                continue  # Commencée avant et toujours en cours.
            events.append(souche.model_copy(update={
                'start_datetime': occurrence.start if not occurrence.all_day else None,
                'end_datetime': occurrence.end if not occurrence.all_day else None,
            }))

    for event in events:
        # Verifier quon na pas deja une notif pour cet evenement
        existing = await session.execute(
            select(Notification).limit(1).where(
                Notification.source == "calendar",
                Notification.action_url == f"/calendar/events/{event.id}",
                Notification.created_at > now - timedelta(hours=12),
            )
        )
        if existing.scalar_one_or_none():
            continue

        time_str = event.start_datetime.strftime("%Hh%M") if event.start_datetime else ""
        await create_notification(
            session,
            title="RDV demain",
            message=(
                f"RDV demain à {time_str} : {event.summary}"
                if time_str else f"RDV demain : {event.summary}"
            ),
            type="reminder",
            source="calendar",
            action_url=f"/calendar/events/{event.id}",
            action_label="Voir",
        )
        count += 1

    return count


async def generate_automatic_notifications() -> dict[str, int]:
    """
    Genere toutes les notifications automatiques.
    Appele par le scheduler toutes les heures et au demarrage.
    """
    results: dict[str, int] = {}

    try:
        async with get_session_context() as session:
            results["factures_impayees"] = await _check_overdue_invoices(session)
            results["prospects_inactifs"] = await _check_inactive_prospects(session)
            results["taches_en_retard"] = await _check_overdue_tasks(session)
            results["rdv_demain"] = await _check_upcoming_events(session)

        total = sum(results.values())
        if total > 0:
            logger.info(f"Notifications generees: {results} (total: {total})")
        else:
            logger.debug("Aucune nouvelle notification generee")

    except Exception as e:
        logger.error(f"Erreur generation notifications: {e}")

    return results


SOURCE_COURRIER_EN_ATTENTE = 'courrier_attente'
#: Alertes nées d'une demande de la personne (0.93), montrées à l'écran une fois.
SOURCES_DEMANDEES = (SOURCE_SUIVI, 'point', 'rappel')


async def alertes_demandees(session: AsyncSession) -> list[Notification]:
    resultat = await session.execute(
        select(Notification)
        .where(col(Notification.source).in_(SOURCES_DEMANDEES), col(Notification.is_read).is_(False))
        .order_by(col(Notification.created_at)).limit(5)
    )
    return list(resultat.scalars().all())


def identifiant_rendez_vous_courrier(instant_local: datetime) -> str:
    return str(uuid5(NAMESPACE_URL, f'therese:courrier-en-attente:{instant_local.date().isoformat()}'))


async def verifier_rendez_vous_courrier(instant_local: datetime | None = None) -> int:
    from app.services.courrier_en_attente import lire_reglages
    from app.services.maintenance import RequestAdmission, maintenance_mode
    from app.services.memory_tools import ecritures_de_fond_suspendues, generation_des_donnees

    instant = instant_local or datetime.now().astimezone()
    admission = maintenance_mode.admit('POST', '/api/email/en-attente/rappel')
    if admission is RequestAdmission.REJECTED:
        return 0
    generation = generation_des_donnees()
    try:
        if ecritures_de_fond_suspendues():
            return 0
        async with get_session_context() as session:
            reglages = await lire_reglages(session)
            if not reglages.actif or instant.strftime('%H:%M') < reglages.heure:
                return 0
            identifiant = identifiant_rendez_vous_courrier(instant)
            if await session.get(Notification, identifiant) is not None:
                return 0
            # Allocation atomique du rappel. Relire le réglage sous le verrou
            # d’écriture pour respecter une désactivation entre les deux lectures.
            await session.rollback()
            await session.execute(text('BEGIN IMMEDIATE'))
            if generation != generation_des_donnees() or ecritures_de_fond_suspendues():
                return 0
            reglages = await lire_reglages(session)
            if (not reglages.actif or instant.strftime('%H:%M') < reglages.heure
                    or await session.get(Notification, identifiant) is not None
                    or await session.scalar(select(col(EmailAccount.id)).limit(1)) is None):
                return 0
            await create_notification(
                session, identifiant=identifiant, title='Rendez-vous courrier', type='reminder',
                source=SOURCE_COURRIER_EN_ATTENTE, message='Fais le point sur les mails restés sans réponse.',
                action_url='/email/en-attente', action_label='Voir les mails en attente',
            )
            return 1
    finally:
        maintenance_mode.release(admission)


async def planifier_notifications() -> None:
    """Une seule boucle, avec les rappels quotidiens à la minute choisie."""
    horloge = asyncio.get_running_loop().time
    prochaine_generation = horloge()
    while True:
        # Un rappel sonne à son heure : il n'attend pas une boîte mail qui ne répond pas.
        try:
            await passer_les_echeances()
        except Exception as exc:
            logger.warning('Point ou rappel programmé indisponible (%s)', type(exc).__name__)
        try:
            await verifier_rendez_vous_courrier()
        except Exception as exc:
            logger.warning('Rendez-vous courrier indisponible (%s)', type(exc).__name__)
        try:
            await verifier_les_echeances()
        except Exception as exc:
            logger.warning('Suivi des réponses indisponible (%s)', type(exc).__name__)
        if horloge() >= prochaine_generation:
            try:
                await generate_automatic_notifications()
            except Exception as exc:
                logger.error('Erreur du planificateur de notifications : %s', type(exc).__name__)
            prochaine_generation = horloge() + 3600
        await asyncio.sleep(min(60 - time.time() % 60, max(0, prochaine_generation - horloge())))
