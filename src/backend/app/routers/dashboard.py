"""
THÉRÈSE v2 - Dashboard Router (US-005)

Endpoint agrégé "Ma journée" pour le tableau de bord à l'ouverture.
Données 100% locales SQLite, pas d'appel LLM.
"""

import json
import logging
import os
from datetime import UTC, datetime, timedelta
from typing import Any

from app.models.database import get_session
from app.models.entities import (
    Calendar,
    CalendarEvent,
    Contact,
    EmailAccount,
    EmailFollowUp,
    EmailMessage,
    Invoice,
    Preference,
    Task,
)
from app.services import reglements
from app.services.civil_time import date_civile_paris, instant_pour_ecran
from app.services.email_cache import identifiant_fournisseur
from app.services.invoice_status import statut_effectif_facture
from app.services.suivi_reponses import destinataires_du
from app.services.user_profile import get_cached_profile
from fastapi import APIRouter, Depends
from sqlalchemy import and_, func, or_
from sqlalchemy import (
    select as compter_select,  # B-425 : compte hors de la couture de test sur `select`
)
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from sqlmodel import col, select

router = APIRouter()
logger = logging.getLogger(__name__)


def _attendee_emails(raw_attendees: str | None) -> list[str]:
    """Extrait les emails participants sans supposer le format du provider."""
    if not raw_attendees:
        return []
    try:
        values = json.loads(raw_attendees)
    except (TypeError, json.JSONDecodeError):
        return []
    if not isinstance(values, list):
        return []
    emails: list[str] = []
    for value in values:
        email = value.get("email") if isinstance(value, dict) else value
        if isinstance(email, str) and email.strip():
            emails.append(email.strip().lower())
    return emails

# US-012 : détection « au moins une clé LLM configurée » pour la checklist
# de mise en route. Cycle 6 : la liste avait divergé (sept fournisseurs sur
# quatorze) ; elle dérive désormais de la table du routeur de configuration.
def _sources_de_cles() -> list[tuple[list[str], str]]:
    from app.routers.config import CLES_API_PAR_FOURNISSEUR

    sources: list[tuple[list[str], str]] = []
    for env_var, pref_key in CLES_API_PAR_FOURNISSEUR.values():
        variables = [env_var, "GOOGLE_API_KEY"] if env_var == "GEMINI_API_KEY" else [env_var]
        sources.append((variables, pref_key))
    for extra in ((["GROQ_API_KEY"], "groq_api_key"),):
        if extra[1] not in {pref for _v, pref in sources}:
            sources.append(extra)
    return sources


_LLM_KEY_SOURCES: list[tuple[list[str], str]] = _sources_de_cles()


async def _has_any_llm_key(session: AsyncSession) -> bool:
    """Au moins un LLM utilisable (clé cloud valide OU Ollama choisi/joignable) ?

    Revue adversariale US-012 - trois angles morts corrigés :
    - clé DB : vérifier le DÉCHIFFREMENT (une clé Fernet corrompue après
      réinitialisation du Keychain comptait comme configurée alors que le
      premier message échoue - exactement le cas que la checklist doit attraper) ;
    - env : pydantic-settings lit le .env sans peupler os.environ -> inclure
      settings.anthropic_api_key / settings.mistral_api_key ;
    - Ollama : le persona 100 % local n'a AUCUNE clé cloud ; sans cette
      détection, la carte « Configurer une clé IA (ou Ollama) » ne se masquait
      jamais pour lui.
    """
    from app.config import settings
    from app.routers.config import _check_key_decryptable

    for env_names, _ in _LLM_KEY_SOURCES:
        if any(os.environ.get(name) for name in env_names):
            return True
    # Fallback .env (pydantic-settings) pour les clés déclarées dans Settings
    if settings.anthropic_api_key or settings.mistral_api_key:
        return True

    # Cette lecture-ci ne masque PLUS son échec : l'appelant a besoin de
    # distinguer « aucune clé » de « on n'a pas pu lire ». Les replis
    # environnement et .env ont déjà été tentés au-dessus, sans risque d'échec.
    for _, db_key in _LLM_KEY_SOURCES:
        has_key, _corrupted = await _check_key_decryptable(session, db_key)
        if has_key:
            return True

    # Ollama : choisi comme provider (Preference) ou serveur local joignable.
    # Cette lecture ne masque plus son échec : une table de préférences
    # illisible n'est pas « pas de clé », et l'appelant doit pouvoir le dire.
    if await _lire_preference_ollama(session):
        return True
    try:
        from app.services.http_client import get_http_client

        client = await get_http_client()
        response = await client.get(f"{settings.ollama_base_url}/api/tags", timeout=1.0)
        if response.status_code == 200:
            return True
    except Exception:
        pass  # Ollama absent : attendu pour la plupart des installs cloud

    return False



async def prospects_a_relancer(session: AsyncSession) -> list[dict[str, Any]]:
    """Les relances dues, telles que le brief les affiche.

    Le filtre vit dans `app.services.relances` et NULLE PART AILLEURS : c'est
    ce qui empêche l'accueil et les notifications de répondre deux chiffres
    différents à la même question, comme ils le faisaient avant le 29/08.
    """
    from app.services.relances import contacts_a_relancer

    resultat = await session.execute(contacts_a_relancer())
    return [
        {
            "id": p.id,
            "name": p.display_name,
            "company": p.company,
            "stage": p.stage,
            "email": p.email,
            "last_interaction": p.last_interaction.isoformat() if p.last_interaction else None,
            "next_follow_up": p.next_follow_up.isoformat() if p.next_follow_up else None,
        }
        for p in resultat.scalars().all()
    ]


@router.get("/setup-status")
async def get_setup_status(session: AsyncSession = Depends(get_session)):
    """Retourne l'état de configuration initial pour la vue Accueil.

    Indique si l'utilisateur a déjà connecté un calendrier, un compte mail,
    et si son profil de facturation est complet.
    Permet d'afficher un guide de mise en route contextuel.
    """
    indisponibles: list[str] = []

    try:
        has_calendar = await _lire_a_un_calendrier(session)
    except Exception as e:
        logger.warning(f"Erreur lecture calendrier (setup-status): {e}")
        has_calendar = False
        indisponibles.append("calendrier")

    try:
        has_email = await _lire_a_un_compte_email(session)
    except Exception as e:
        logger.warning(f"Erreur lecture compte email (setup-status): {e}")
        has_email = False
        indisponibles.append("email")

    try:
        billing_complete = await _lire_facturation_complete(session)
    except Exception as e:
        logger.warning(f"Erreur lecture profil facturation (setup-status): {e}")
        billing_complete = False
        indisponibles.append("facturation")

    try:
        has_llm_key = await _lire_a_une_cle_ia(session)
    except Exception as e:
        logger.warning(f"Erreur lecture clés LLM (setup-status): {e}")
        has_llm_key = False
        indisponibles.append("cle_ia")

    # 0.55 : l'accueil masque le verbe « Facturer » tant que rien n'a été
    # facturé - huit personas sur dix ne se reconnaissaient pas dans un premier
    # écran qui les habille en commerçant. `billing_complete` ne suffit pas :
    # le profil emetteur ne conditionne que le PDF, pas la creation d'une
    # piece. Un artisan avec trente factures et sans profil perdrait le verbe
    # a chaque redemarrage.
    try:
        has_invoices = await _a_des_pieces_de_facturation(session)
    except Exception as e:
        logger.warning(f"Erreur lecture pieces de facturation (setup-status): {e}")
        has_invoices = False
        indisponibles.append("facturation_pieces")

    return {
        "has_calendar": has_calendar,
        "has_email": has_email,
        "billing_complete": billing_complete,
        "has_invoices": has_invoices,
        "has_llm_key": has_llm_key,
        # Ce qu'on n'a PAS PU vérifier, nommément. Sans cette liste, un échec
        # de lecture sortait en `False`, indistinguable d'un « non configuré » :
        # l'écran demandait alors de connecter un calendrier DÉJÀ connecté, et
        # l'utilisateur allait réparer ce qui n'était pas cassé.
        "indisponibles": indisponibles,
    }


async def _lire_preference_ollama(session: AsyncSession) -> bool:
    """Ollama est-il le fournisseur choisi ? Laisse remonter ses échecs."""
    result = await session.execute(
        select(Preference.value).where(Preference.key == "llm_provider").limit(1)
    )
    return bool(result.scalar() == "ollama")


async def _a_des_pieces_de_facturation(session: AsyncSession) -> bool:
    """Au moins un devis, une facture ou un avoir enregistre.

    Un DEVIS compte : quelqu'un qui a chiffre une prestation a engage la
    facturation, meme s'il n'a pas encore emis de facture.
    """
    from app.models.entities import Invoice

    resultat = await session.execute(select(Invoice.id).limit(1))
    return resultat.scalar() is not None


async def _lire_a_une_cle_ia(session: AsyncSession) -> bool:
    return await _has_any_llm_key(session)


async def _lire_a_un_calendrier(session: AsyncSession) -> bool:
    result = await session.execute(select(Calendar.id).limit(1))
    return result.scalar() is not None


async def _lire_a_un_compte_email(session: AsyncSession) -> bool:
    result = await session.execute(select(EmailAccount.id).limit(1))
    return result.scalar() is not None


async def _lire_facturation_complete(session: AsyncSession) -> bool:
    profile = get_cached_profile()
    if profile is None:
        # Cache vide après un démarrage avec profil chiffré : lecture de
        # secours en session (déchiffre et répare le cache au passage).
        from app.services.user_profile import get_user_profile

        profile = await get_user_profile(session)
    return profile.is_billing_complete() if profile is not None else False


# B-425 : chaque liste du brief est plafonnée, et le total réel est annoncé
# pour que l'écran puisse dire « et N autres » au lieu de tout charger.
PLAFOND_BRIEF = 50


async def _compter(session: AsyncSession, requete) -> int:
    resultat = await session.execute(compter_select(func.count()).select_from(requete.order_by(None).subquery()))
    return int(resultat.scalar_one() or 0)


@router.get("/today")
async def get_today_dashboard(session: AsyncSession = Depends(get_session)):
    """Retourne les données du jour pour le tableau de bord.

    Agrège : RDV du jour, tâches urgentes, relances email proches,
    factures impayées échues et relances échues (date posée).
    Conçu pour se charger en <500ms (SQLite local, pas d'appel réseau).
    """
    today = date_civile_paris(datetime.now(UTC))
    today_dt = datetime.combine(today, datetime.min.time())
    tomorrow_dt = datetime.combine(today + timedelta(days=1), datetime.min.time())
    today_str = today.isoformat()  # "YYYY-MM-DD" pour all-day events
    follow_up_horizon = (today + timedelta(days=2)).isoformat()

    # B-051 : ce que l'écran n'a PAS PU lire, nommément. Les cinq blocs
    # ci-dessous dégradent en liste vide sur exception ; sans cette liste, une
    # base verrouillée, une migration en cours ou une corruption se
    # présentaient comme une journée sans rien à faire. Même doctrine, même
    # forme et même vocabulaire que `get_setup_status`, dans ce fichier.
    indisponibles: list[str] = []

    # --- RDV du jour (CalendarEvent) ---
    events_today = []
    try:
        # Events avec heure (start_datetime dans la journée)
        stmt_timed = select(CalendarEvent).where(
            and_(
                CalendarEvent.start_datetime >= today_dt,
                CalendarEvent.start_datetime < tomorrow_dt,
                CalendarEvent.status != "cancelled",
            )
        )
        result_timed = await session.execute(stmt_timed)
        timed_events = result_timed.scalars().all()

        # La fin est inclusive dans le modèle local : un événement du 29 au
        # 31 doit rester visible le 30, pas uniquement son jour de départ.
        stmt_allday = select(CalendarEvent).where(
            and_(
                CalendarEvent.all_day == True,  # noqa: E712
                CalendarEvent.start_date <= today_str,
                or_(
                    CalendarEvent.end_date == None,  # noqa: E711
                    CalendarEvent.end_date >= today_str,
                ),
                CalendarEvent.status != "cancelled",
            )
        )
        result_allday = await session.execute(stmt_allday)
        allday_events = result_allday.scalars().all()

        attendee_emails_by_event = {
            ev.id: _attendee_emails(ev.attendees) for ev in [*timed_events, *allday_events]
        }
        attendee_emails = {
            email for emails in attendee_emails_by_event.values() for email in emails
        }
        contacts_by_email: dict[str, Contact] = {}
        if attendee_emails:
            contacts = (
                await session.execute(
                    select(Contact).where(func.lower(Contact.email).in_(attendee_emails))
                )
            ).scalars().all()
            from collections import Counter

            cles = [
                contact.email.strip().lower()
                for contact in contacts
                if contact.email and contact.email.strip()
            ]
            doublons = {cle for cle, n in Counter(cles).items() if n > 1}
            # Finding 6 (30/08) : le dernier gagne dans un dict. Deux fiches
            # jean@x.fr, et le brief collait l'une au hasard.
            contacts_by_email = {
                contact.email.strip().lower(): contact
                for contact in contacts
                if contact.email and contact.email.strip()
                and contact.email.strip().lower() not in doublons
            }

        ids_agendas = {ev.calendar_id for ev in [*timed_events, *allday_events] if ev.calendar_id}
        noms_agendas: dict[str, str] = {}
        if ids_agendas:
            agendas = (
                await session.execute(select(Calendar).where(Calendar.id.in_(ids_agendas)))
            ).scalars().all()
            noms_agendas = {agenda.id: agenda.summary for agenda in agendas}

        for ev in [*timed_events, *allday_events]:
            event_attendees = attendee_emails_by_event[ev.id]
            events_today.append({
                "id": ev.id,
                "summary": ev.summary,
                "start_datetime": instant_pour_ecran(ev.start_datetime),
                "start_date": ev.start_date,
                "end_datetime": instant_pour_ecran(ev.end_datetime),
                "location": ev.location,
                "all_day": ev.all_day,
                "attendees_count": len(event_attendees),
                "crm_contact_ids": [
                    contacts_by_email[email].id
                    for email in event_attendees
                    if email in contacts_by_email
                ],
                # Finding 2 (30/08) : sans le nom, l'accueil mélangeait
                # tous les agendas comme s'il n'y en avait qu'un.
                "calendar_name": noms_agendas.get(ev.calendar_id),
            })
    except Exception as e:
        logger.warning(f"Erreur lecture événements calendrier: {e}")
        indisponibles.append("calendrier")

    # --- Tâches urgentes (en retard ou dues aujourd'hui) ---
    urgent_tasks = []
    tasks_total = 0
    try:
        # BUG-125 : trier par échéance croissante (la plus en retard d'abord).
        # Sans ORDER BY, l'ordre était arbitraire (insertion) : avec plusieurs
        # tâches urgentes, une tâche en retard pouvait passer après les tâches
        # dues aujourd'hui et sortir du top-3 affiché par le tableau de bord -
        # elle semblait alors « invisible ».
        stmt_tasks = (
            select(Task)
            .where(
                and_(
                    # Borne STRICTE : une tâche due demain à 00:00 pile n'est
                    # pas urgente aujourd'hui (off-by-one relevé en revue).
                    Task.due_date < tomorrow_dt,
                    Task.status.notin_(["done", "cancelled"]),
                )
            )
            .order_by(Task.due_date.asc(), Task.id.asc())
        )
        tasks_total = await _compter(session, stmt_tasks)
        result_tasks = await session.execute(stmt_tasks.limit(PLAFOND_BRIEF))
        tasks = result_tasks.scalars().all()

        for t in tasks:
            urgent_tasks.append({
                "id": t.id,
                "title": t.title,
                "status": t.status,
                "priority": t.priority,
                "due_date": t.due_date.isoformat() if t.due_date else None,
                "project_id": t.project_id,
                # P-134 : « Relancer … » ouvre la personne, pas la liste des tâches.
                "contact_id": t.contact_id,
            })
    except Exception as e:
        logger.warning(f"Erreur lecture tâches: {e}")
        indisponibles.append("taches")

    # --- Relances email échues ou proches (J+2 maximum) ---
    due_follow_ups: list[dict[str, Any]] = []
    follow_ups_total = 0
    try:
        stmt_follow_ups = (
            select(EmailFollowUp)
            .where(EmailFollowUp.status == "pending")
            .where(func.substr(EmailFollowUp.due_date, 1, 10) <= follow_up_horizon)
            # 0.93 : tant que la boîte n'a rien dit, une réponse attendue n'est pas une tâche.
            .where(or_(
                col(EmailFollowUp.attend_reponse).is_(False),
                col(EmailFollowUp.issue).in_(("sans_reponse", "non_remis")),
            ))
            .order_by(EmailFollowUp.due_date.asc(), EmailFollowUp.id.asc())
        )
        follow_ups_total = await _compter(session, stmt_follow_ups)
        follow_ups = (await session.execute(stmt_follow_ups.limit(PLAFOND_BRIEF))).scalars().all()
        message_ids = {follow_up.email_message_id for follow_up in follow_ups}
        contact_ids = {follow_up.contact_id for follow_up in follow_ups if follow_up.contact_id}
        messages = (
            await session.execute(select(EmailMessage).where(EmailMessage.id.in_(message_ids)))
        ).scalars().all() if message_ids else []
        contacts = (
            await session.execute(select(Contact).where(Contact.id.in_(contact_ids)))
        ).scalars().all() if contact_ids else []
        messages_by_id = {message.id: message for message in messages}
        contacts_by_id = {contact.id: contact for contact in contacts}

        for follow_up in follow_ups:
            message = messages_by_id.get(follow_up.email_message_id)
            contact = contacts_by_id.get(follow_up.contact_id) if follow_up.contact_id else None
            due_follow_ups.append({
                "id": follow_up.id,
                "due_date": follow_up.due_date,
                "note": follow_up.note,
                # Entrée 8 : le serveur s'en sert pour retrouver l'objet et
                # l'expéditeur, puis le jetait. Sans lui, un clic sur une
                # relance ne peut ouvrir que la boîte entière, à charge pour
                # l'utilisateur d'y retrouver sa ligne.
                "email_message_id": identifiant_fournisseur(message) if message else follow_up.email_message_id,
                "email_subject": message.subject if message else None,
                "email_from": (message.from_name or message.from_email) if message else None,
                "contact_id": follow_up.contact_id,
                "contact_name": contact.display_name if contact else None,
            } | ({
                # 0.93 : « non_remis » ou « sans_reponse », pour un mail envoyé et suivi seulement.
                "issue": follow_up.issue, "destinataires": destinataires_du(message),
            } if follow_up.attend_reponse else {}))
    except Exception as e:
        logger.warning(f"Erreur lecture relances email: {e}")
        indisponibles.append("relances_email")

    # --- Factures impayées dont l'échéance est dépassée ---
    overdue_invoices = []
    invoices_total = 0
    try:
        stmt_invoices = select(Invoice).options(selectinload(Invoice.contact)).where(
            Invoice.document_type == "facture",
            or_(
                Invoice.status == "overdue",
                and_(Invoice.status.in_(("sent", "partial")), Invoice.due_date < today_dt),
            ),
            # Annulée ou soldée par un avoir : plus rien à réclamer.
            col(Invoice.id).not_in(await reglements.soldees_par_avoir(session)),
        )
        invoices_total = await _compter(session, stmt_invoices)
        result_invoices = await session.execute(
            stmt_invoices.order_by(Invoice.due_date.asc(), Invoice.id.asc()).limit(PLAFOND_BRIEF)
        )
        invoices = result_invoices.scalars().all()

        for inv in invoices:
            if reglements.anomalie(inv):
                if "factures" not in indisponibles:
                    indisponibles.append("factures")
                invoices_total -= 1
                continue
            overdue_invoices.append({
                "id": inv.id,
                "invoice_number": inv.invoice_number,
                "contact_id": inv.contact_id,
                # B4 : le brief affichait « Facture FACT-2026-001 » — une
                # référence, pas un client. L'artisan cherche Garcia.
                "contact_name": (
                    inv.client_name
                    or (getattr(inv.contact, "display_name", None) if inv.contact else None)
                ),
                "total_ttc": reglements.reste_du(inv),
                "currency": inv.currency,
                "due_date": inv.due_date.isoformat() if inv.due_date else None,
                "status": statut_effectif_facture(
                    inv.status, inv.document_type, inv.due_date, aujourd_hui=today
                ),
            })
    except Exception as e:
        logger.warning(f"Erreur lecture factures: {e}")
        indisponibles.append("factures")

    # --- Relances dues : une DATE POSÉE et échue, jamais une déduction ---
    stale_prospects = []
    try:
        stale_prospects = await prospects_a_relancer(session)
    except Exception as e:
        logger.warning(f"Erreur lecture prospects: {e}")
        indisponibles.append("prospects")

    return {
        "date": today.isoformat(),
        "events": events_today,
        "urgent_tasks": urgent_tasks,
        "due_follow_ups": due_follow_ups,
        "overdue_invoices": overdue_invoices,
        "stale_prospects": stale_prospects,
        # « Rien à faire » et « on n'a pas pu savoir » sont deux réponses.
        "indisponibles": indisponibles,
        "summary": {
            "events_count": len(events_today),
            "tasks_count": len(urgent_tasks),
            "follow_ups_count": len(due_follow_ups),
            "invoices_count": len(overdue_invoices),
            "prospects_count": len(stale_prospects),
            # B-425 : totaux réels, l'écran dit « et N autres » au-delà du plafond
            "tasks_total": tasks_total,
            "follow_ups_total": follow_ups_total,
            "invoices_total": invoices_total,
            # 0.93 : un rappel à 11 h n'est pas une journée dégagée.
            "reminders_count": await _rappels_du_jour(session),
        },
    }


async def _rappels_du_jour(session: AsyncSession) -> int:
    from app.services.programmations import rappels_a_venir

    maintenant = datetime.now()
    demain = datetime.combine(maintenant.date() + timedelta(days=1), datetime.min.time())
    try:
        return len(await rappels_a_venir(session, maintenant, jusqu_a=demain))
    except Exception as e:  # noqa: BLE001 - l'accueil s'affiche sans ce compte
        logger.warning(f"Erreur lecture rappels du jour: {e}")
        return 0


# P-135 : les étapes d'un prospect en cours, c'est-à-dire avant la livraison.
# P-132 (constat 6 de la revue) : « signature » en est encore une. Signature =
# l'accord est donné ou en cours de formalisation, la livraison n'a pas
# commencé ; la base légale RGPD la range déjà en contrat (rgpd.py, inférence),
# sans contradiction : l'accord existe, la vente n'est pas encore menée.
# « delivery », « active », « lost » (Perdu) et « archive » n'en sont pas.
# Liste blanche : une étape ajoutée au pipeline n'y entre que si on l'y écrit.
ETAPES_DE_PROSPECT = ("contact", "discovery", "proposition", "signature")
HORIZON_DE_LA_SEMAINE = 7
PLAFOND_SEMAINE = 20


@router.get("/semaine")
async def get_semaine(session: AsyncSession = Depends(get_session)) -> dict[str, Any]:
    """P-135 : l'Accueil ne regardait qu'aujourd'hui.

    - `a_venir` : relances datées (fiche), échéances de tâches ouvertes et de
      factures à encaisser, de demain à J+7 (aujourd'hui est déjà au brief) ;
    - `encaisse_du_mois` : total TTC des factures payées dont le paiement
      tombe dans le mois civil de Paris, par devise (jamais additionnées) ;
    - `prospects_par_etape` : fiches aux étapes de prospect.
    Chaque bloc dégrade à part et se dit dans `indisponibles`, comme /today.
    """
    today = date_civile_paris(datetime.now(UTC))
    demain = datetime.combine(today + timedelta(days=1), datetime.min.time())
    horizon = datetime.combine(today + timedelta(days=HORIZON_DE_LA_SEMAINE + 1), datetime.min.time())
    indisponibles: list[str] = []

    a_venir: list[dict[str, Any]] = []
    try:
        relances = (await session.execute(
            select(Contact).where(
                Contact.next_follow_up >= demain, Contact.next_follow_up < horizon,
            ).order_by(Contact.next_follow_up.asc()).limit(PLAFOND_SEMAINE)
        )).scalars().all()
        for contact in relances:
            nom = " ".join(p for p in (contact.first_name, contact.last_name) if p) or contact.company or "ce contact"
            a_venir.append({
                "kind": "relance", "id": contact.id, "contact_id": contact.id,
                "titre": f"Relancer {nom}",
                "date": contact.next_follow_up.isoformat() if contact.next_follow_up else None,
            })
        taches = (await session.execute(
            select(Task).where(
                Task.due_date >= demain, Task.due_date < horizon,
                Task.status.notin_(["done", "cancelled"]),
            ).order_by(Task.due_date.asc()).limit(PLAFOND_SEMAINE)
        )).scalars().all()
        for tache in taches:
            a_venir.append({
                "kind": "tache", "id": tache.id, "contact_id": tache.contact_id,
                "titre": tache.title,
                "date": tache.due_date.isoformat() if tache.due_date else None,
            })
        # 0.93 : « Rien de daté » avec trois factures à échéance dans la semaine. Une facture émise et pas encore réglée en fait partie.
        factures = (await session.execute(
            select(Invoice).where(
                Invoice.document_type == "facture", Invoice.status.in_(reglements.OUVERTES),
                col(Invoice.id).not_in(await reglements.soldees_par_avoir(session)),
                Invoice.due_date >= demain, Invoice.due_date < horizon,
            ).order_by(Invoice.due_date.asc()).limit(PLAFOND_SEMAINE)
        )).scalars().all()
        for facture in factures:
            if reglements.anomalie(facture):
                titre = f"Facture à vérifier · {facture.invoice_number}"
            else:
                du = f"{reglements.reste_du(facture):,.2f}".replace(",", "\u202f").replace(".", ",")
                devise = {"EUR": "€", None: "€"}.get(facture.currency, facture.currency)
                titre = f"À encaisser : {facture.invoice_number}, {facture.client_name or 'client'} ({du} {devise})"
            a_venir.append({
                "kind": "facture", "id": facture.id, "contact_id": facture.contact_id,
                "titre": titre,
                "date": facture.due_date.isoformat() if facture.due_date else None,
            })
        # B-1430 (recette P-146, lot 1) : « Rien de daté » s'affichait au-dessus
        # de deux rendez-vous. Les rendez-vous de demain à J+7 en font partie
        # (avec heure, ou sur la journée, qui commencent dans la fenêtre).
        demain_str = (today + timedelta(days=1)).isoformat()
        horizon_str = (today + timedelta(days=HORIZON_DE_LA_SEMAINE + 1)).isoformat()
        rendez_vous = (await session.execute(
            select(CalendarEvent).where(
                CalendarEvent.status != "cancelled",
                or_(
                    and_(CalendarEvent.start_datetime >= demain, CalendarEvent.start_datetime < horizon),
                    and_(
                        CalendarEvent.all_day == True,  # noqa: E712
                        CalendarEvent.start_date >= demain_str,
                        CalendarEvent.start_date < horizon_str,
                    ),
                ),
            ).limit(PLAFOND_SEMAINE)
        )).scalars().all()
        for evenement in rendez_vous:
            debut = instant_pour_ecran(evenement.start_datetime) or evenement.start_date
            a_venir.append({
                "kind": "rdv", "id": evenement.id, "contact_id": None,
                "titre": evenement.summary, "date": debut,
            })
        a_venir.sort(key=lambda e: e["date"] or "")
        a_venir = a_venir[:PLAFOND_SEMAINE]
    except Exception as e:
        logger.warning(f"Erreur lecture de la semaine : {e}")
        indisponibles.append("semaine")
        a_venir = []

    encaisse: dict[str, float] = {}
    debut_du_mois = datetime.combine(today.replace(day=1), datetime.min.time())
    mois_suivant = (today.replace(day=28) + timedelta(days=4)).replace(day=1)
    fin_du_mois = datetime.combine(mois_suivant, datetime.min.time())
    try:
        payees = (await session.execute(
            select(Invoice).where(
                Invoice.document_type == "facture",
                or_(col(Invoice.versements).is_not(None), col(Invoice.status) == "partial",
                    and_(col(Invoice.status) == "paid", Invoice.payment_date >= debut_du_mois,
                         Invoice.payment_date < fin_du_mois)),
            )
        )).scalars().all()
        for facture in payees:
            if reglements.anomalie(facture):
                indisponibles.append("encaisse")
                encaisse = {}
                break
            devise = facture.currency or "EUR"
            mouvements = reglements.pendant(facture, debut_du_mois.date(), mois_suivant - timedelta(days=1))
            if mouvements:
                encaisse[devise] = round(encaisse.get(devise, 0.0) + sum(v.centimes for v in mouvements) / 100, 2)
    except Exception as e:
        logger.warning(f"Erreur lecture de l'encaissé : {e}")
        indisponibles.append("encaisse")
        encaisse = {}

    prospects: dict[str, int] = {}
    try:
        lignes = (await session.execute(
            select(Contact.stage, func.count()).where(
                Contact.stage.in_(ETAPES_DE_PROSPECT)
            ).group_by(Contact.stage)
        )).all()
        prospects = {etape: int(nombre) for etape, nombre in lignes if nombre}
    except Exception as e:
        logger.warning(f"Erreur lecture du pipeline : {e}")
        indisponibles.append("pipeline")
        prospects = {}

    return {
        "date": today.isoformat(),
        "mois": today.strftime("%Y-%m"),
        "a_venir": a_venir,
        "encaisse_du_mois": encaisse,
        "prospects_par_etape": prospects,
        "indisponibles": indisponibles,
    }
