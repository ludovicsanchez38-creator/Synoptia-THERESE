"""Le point de la journée, écrit sur l'ordinateur sans service d'IA (0.93).

Mêmes sources que « Ta journée » sur l'accueil : agenda, tâches, relances et
factures. S'y ajoutent les mails sans réponse quand une boîte est branchée,
lus dans les en-têtes. Ce qui n'a pas pu être lu se dit : un point muet sur une
panne passerait pour une journée calme.
"""

import asyncio
import logging
import re
from collections.abc import Iterable
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

from app.models.entities import Calendar, EmailAccount
from app.services.civil_time import a_l_heure_du_poste, heure_en_clair, jour_en_clair
from app.services.courrier_en_attente import Courrier
from app.services.origines_documentaires import masquer, noter_lecture
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import col, select

logger = logging.getLogger(__name__)
#: Lignes par rubrique : un point se lit d'un coup d'œil.
LIGNES_PAR_RUBRIQUE = 6
FRAICHEUR_DES_RECUS = timedelta(days=3)
FRAICHEUR_DES_ENVOYES = timedelta(days=21)
ATTENTE_DE_L_AGENDA_S = 20
ATTENTE_DU_RESEAU_S = 25
_SANS_REPONSE_POSSIBLE = re.compile(r'^(?:no[-_.]?reply|ne[-_.]?pas[-_.]?repondre|notifications?|newsletter|mailer-daemon|postmaster)\b', re.I)
_NOMS_DES_SOURCES = {
    'calendrier': 'ton agenda', 'taches': 'tes tâches', 'relances_email': 'tes relances de mails',
    'factures': 'tes factures', 'prospects': 'tes relances de clients',
}
#: Les fiches que le point cite : genre, rubrique de la journée, champ de l'identifiant.
_FICHES_CITEES = (
    ('event', 'events', 'id'), ('task', 'urgent_tasks', 'id'), ('contact', 'due_follow_ups', 'contact_id'),
    ('contact', 'stale_prospects', 'id'), ('invoice', 'overdue_invoices', 'id'), ('contact', 'overdue_invoices', 'contact_id'),
)


def _ligne(valeur: str | None, longueur: int = 110) -> str:
    """Un titre venu d'ailleurs (invitation, mail) sur une ligne, sans mise en forme active."""
    propre = ' '.join((valeur or '').split())
    propre = re.sub(r'([\\`*_\[\]<>#|])', r'\\\1', propre)
    # Une adresse web citée dans un objet de mail reste du texte : aucun lien à cliquer dans le point.
    propre = re.sub(r'(?i)\b(https?|ftp):(?=//)|\bwww\.', lambda m: m[0][:-1] + '\\' + m[0][-1], propre)
    return propre if len(propre) <= longueur else propre[:longueur].rsplit(' ', 1)[0] + '…'


def _rubrique(titre: str, lignes: list[str], total: int | None = None) -> str | None:
    if not lignes:
        return None
    montrees = lignes[:LIGNES_PAR_RUBRIQUE]
    reste = max(total or 0, len(lignes)) - len(montrees)
    if reste > 0:
        montrees.append(f'et {reste} autre{"s" if reste > 1 else ""}')
    return f'**{titre}**\n' + '\n'.join(f'- {ligne}' for ligne in montrees)


def _jour(valeur: str | None) -> date | None:
    try:
        return date.fromisoformat((valeur or '')[:10])
    except ValueError:
        return None


def _montant(valeur: float | None, devise: str | None) -> str:
    entier, centimes = f'{valeur or 0:,.2f}'.split('.')
    return f"{entier.replace(',', chr(0x202f))},{centimes} {'€' if (devise or 'EUR') == 'EUR' else devise}"


def _heure_du_jour(evenement: dict[str, Any], aujourdhui: date) -> str:
    """« 14 h » ; « Jusqu’à 8 h » pour l'astreinte commencée hier soir ; « Toute la journée » au milieu d'un salon."""
    debut, fin = evenement['start_datetime'], evenement.get('end_datetime')
    if evenement['all_day'] or not debut:
        return 'Toute la journée'
    commence = a_l_heure_du_poste(datetime.fromisoformat(debut))
    if commence.date() >= aujourdhui:
        dite: str = heure_en_clair(commence)
        return dite
    finit = a_l_heure_du_poste(datetime.fromisoformat(fin)) if fin else None
    return f'Jusqu’à {heure_en_clair(finit)}' if finit and finit.date() == aujourdhui else 'Toute la journée'


def rubriques_du_jour(donnees: dict[str, Any], aujourdhui: date) -> list[str]:
    def retard(valeur: str | None, avant: str) -> str:
        jour = _jour(valeur)
        return f' ({avant} {jour_en_clair(jour)})' if jour and jour < aujourdhui else ''

    rendez_vous = []
    evenements = sorted(donnees['events'], key=lambda e: (not e['all_day'], e['start_datetime'] or ''))
    for evenement in evenements:
        quand = _heure_du_jour(evenement, aujourdhui)
        lieu = f", {_ligne(evenement['location'], 60)}" if evenement['location'] else ''
        rendez_vous.append(f"{quand} : {_ligne(evenement['summary'])}{lieu}")
    taches = [
        _ligne(t['title']) + (retard(t['due_date'], 'en retard depuis le') or '') for t in donnees['urgent_tasks']
    ]
    relances = []
    for relance in donnees['due_follow_ups']:
        objet = _ligne(relance['email_subject'] or relance['note'] or 'Mail sans objet')
        if relance.get('issue') == 'sans_reponse':
            relances.append(f"Pas de réponse de {_ligne(', '.join(relance['destinataires']))} : « {objet} »")
        elif relance.get('issue') == 'non_remis':
            relances.append(f"Mail non remis à {_ligne(', '.join(relance['destinataires']))} : « {objet} »")
        elif (jour := _jour(relance['due_date'])) and jour <= aujourdhui:
            relances.append(f"{_ligne(relance['contact_name'] or relance['email_from'])} : « {objet} »"
                            + retard(relance['due_date'], 'prévu le'))
    relances += [
        _ligne(' · '.join(p for p in (fiche['name'], fiche['company']) if p)) + retard(fiche['next_follow_up'], 'prévu le')
        for fiche in donnees['stale_prospects']
    ]
    factures = [
        f"{_ligne(f['invoice_number'])}, {_ligne(f['contact_name'] or 'client inconnu')}, "
        f"{_montant(f['total_ttc'], f['currency'])}" + retard(f['due_date'], 'échéance le')
        for f in donnees['overdue_invoices']
    ]
    totaux = donnees['summary']
    trouvees = (
        _rubrique('Rendez-vous', rendez_vous), _rubrique('À faire', taches, totaux.get('tasks_total')),
        _rubrique('À relancer', relances), _rubrique('Factures en retard', factures, totaux.get('invoices_total')),
    )
    return [r for r in trouvees if r]


def rubrique_du_courrier(envoyes: Iterable[Courrier], recus: Iterable[Courrier], maintenant: datetime) -> str | None:
    def utiles(courriers: Iterable[Courrier], fraicheur: timedelta) -> list[Courrier]:
        return [c for c in courriers if c.date >= maintenant - fraicheur
                and not any(_SANS_REPONSE_POSSIBLE.match(a) for a in c.correspondants)]

    lignes = [
        f"{_ligne((c.dto.from_name or '').strip() or ', '.join(sorted(c.correspondants)), 60)} attend une réponse : « {_ligne(c.dto.subject or 'Sans objet', 80)} »"
        for c in utiles(recus, FRAICHEUR_DES_RECUS)
    ] + [
        f"Sans réponse de {_ligne(', '.join(sorted(c.correspondants)), 60)} depuis le {jour_en_clair(a_l_heure_du_poste(c.date))} : "
        f"« {_ligne(c.dto.subject or 'Sans objet', 80)} »"
        for c in utiles(envoyes, FRAICHEUR_DES_ENVOYES)
    ]
    return _rubrique('Mails', lignes)


async def _actualiser_les_agendas(session: AsyncSession, jour: date) -> list[str]:
    """Relire les agendas distants avant d'en parler ; rend ceux qui n'ont pas répondu."""
    from app.routers.calendar import list_events

    distants = (await session.execute(select(Calendar).where(col(Calendar.provider) != 'local'))).scalars().all()
    muets = []
    for identifiant, compte, nom in [(a.id, a.account_id, a.summary) for a in distants]:
        try:
            async with asyncio.timeout(ATTENTE_DE_L_AGENDA_S):
                await list_events(
                    calendar_id=identifiant, account_id=compte, max_results=50, session=session,
                    time_min=datetime.combine(jour, time.min).astimezone().isoformat(),
                    time_max=datetime.combine(jour + timedelta(days=1), time.min).astimezone().isoformat(),
                )
        except Exception as exc:
            logger.info('Agenda non relu pour le point (%s)', type(exc).__name__)
            await session.rollback()
            muets.append(nom)
    return muets


async def composer_le_point(session: AsyncSession, maintenant: datetime, *, patient: bool = False) -> str:
    """Le texte du point, en Markdown simple. N'écrit rien et n'envoie rien.

    `patient` : à l'heure dite, l'ordinateur sort parfois de veille et le réseau
    n'est pas encore là. Un second essai évite un point qui s'excuse pour rien.
    """
    masquer(False)  # Tout se lit : le point reste sur l'ordinateur. Les fiches citées se notent (`deposer_le_point`).
    texte, reseau_muet = await _composer(session, maintenant)
    if patient and reseau_muet:
        await session.rollback()
        await asyncio.sleep(ATTENTE_DU_RESEAU_S)
        texte, _ = await _composer(session, maintenant)
    return texte


async def _rappels_du_jour(session: AsyncSession, maintenant: datetime) -> list[str]:
    from app.services.programmations import rappels_a_venir

    demain = datetime.combine(maintenant.date() + timedelta(days=1), time.min)
    return [f"{r['quand'].partition(' à ')[2]} : {_ligne(r['quoi'])}" for r in await rappels_a_venir(session, maintenant, jusqu_a=demain)]


async def _composer(session: AsyncSession, maintenant: datetime) -> tuple[str, bool]:
    from app.routers import email as routeur_mail
    from app.routers.dashboard import get_today_dashboard
    from app.services.courrier_en_attente import relever
    from app.services.memory_tools import generation_des_donnees

    aujourdhui = maintenant.date()
    pannes = [f'l’agenda « {_ligne(nom, 40)} »' for nom in await _actualiser_les_agendas(session, aujourdhui)]
    reseau_muet = bool(pannes)
    donnees = await get_today_dashboard(session)
    for genre, rubrique, champ in _FICHES_CITEES:
        noter_lecture(genre, [fiche.get(champ) for fiche in donnees[rubrique]])
    pannes += [_NOMS_DES_SOURCES.get(cle, cle) for cle in donnees['indisponibles']]
    rubriques = rubriques_du_jour(donnees, aujourdhui)
    if rappels := _rubrique('Rappels', await _rappels_du_jour(session, maintenant)):
        rubriques.insert(0, rappels)
    if await session.scalar(select(col(EmailAccount.id)).limit(1)) is not None:
        try:
            releve = await relever(session, routeur_mail._provider_pieces_recues, generation_des_donnees(), forcer=True)
            pannes += [f'la boîte {adresse}' for adresse in releve.comptes_indisponibles]
            reseau_muet = reseau_muet or bool(releve.comptes_indisponibles)
            courrier = rubrique_du_courrier(releve.envoyes, releve.recus, datetime.now(UTC))
            rubriques += [courrier] if courrier else []
        except Exception as exc:
            logger.info('Courrier non relu pour le point (%s)', type(exc).__name__)
            pannes.append('ta boîte mail')
            reseau_muet = True
    if not rubriques:
        rubriques = ['Rien ne presse : aucun rendez-vous, aucune échéance et aucune relance pour aujourd’hui.'
                     if not pannes else 'Rien ne remonte de ce que j’ai pu lire.']
    texte = f'**{jour_en_clair(aujourdhui).capitalize()}**\n\n' + '\n\n'.join(rubriques)
    if pannes:
        texte += f"\n\nJe n’ai pas pu lire {', '.join(dict.fromkeys(pannes))}. Ce qui en vient manque ici."
    return texte, reseau_muet
