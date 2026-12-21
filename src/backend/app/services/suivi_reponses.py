"""Retrouver un mail envoyé, puis surveiller sa réponse, sur l'ordinateur.

« Préviens-moi si je n'ai pas de réponse vendredi » (0.93). Trois gestes :

- retrouver l'envoi dans les messages envoyés du compte, pour dire « parti »
  sur un constat et pas sur un clic ;
- à la date choisie, chercher une réponse dans la boîte, en lecture seule ;
- sans réponse, prévenir et préparer une relance que la personne relit.

Le suivi vit dans `email_follow_ups`. Rien n'est envoyé d'ici, et aucun service
d'IA n'est appelé.
"""

import logging
import re
import unicodedata
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from app.models.entities import EmailAccount, EmailFollowUp, EmailMessage, Notification
from app.models.schemas import adresse_unique_valide
from app.services.civil_time import heure_en_clair, heure_locale, jour_en_clair
from app.services.email.base_provider import EmailMessageDTO, EmailProvider
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import col, select

logger = logging.getLogger(__name__)

SOURCE_SUIVI = 'suivi_reponse'
REPONDU, SANS_REPONSE, NON_REMIS, INDISPONIBLE = 'repondu', 'sans_reponse', 'non_remis', 'indisponible'
RELANCE = 'relance'
#: Derniers messages relus juste après un envoi pour le retrouver.
DERNIERS_ENVOIS = 15
#: Une boîte injoignable est regardée de nouveau après ce délai. La première panne ne
#: dérange personne : au démarrage de l'ordinateur, le réseau arrive souvent après THÉRÈSE.
DELAI_NOUVEL_ESSAI = timedelta(minutes=10)
_ROBOTS_DE_REMISE = ('mailer-daemon', 'postmaster')
OuvrirProvider = Callable[[str, AsyncSession], Awaitable[EmailProvider]]


def _adresse(valeur: str | None) -> str:
    return (valeur or '').strip().casefold()


def _objet(valeur: str | None) -> str:
    return ' '.join((valeur or '').split()).casefold()


def _instant(valeur: datetime | None) -> datetime | None:
    if valeur is None:
        return None
    return valeur.replace(tzinfo=UTC) if valeur.tzinfo is None else valeur.astimezone(UTC)


def _envoye_par_un_robot(dto: EmailMessageDTO) -> bool:
    return _adresse(dto.from_email).split('@', 1)[0] in _ROBOTS_DE_REMISE


@dataclass(frozen=True)
class EnvoiCherche:
    """Ce qu'on sait d'un mail au moment où la personne vient de l'envoyer."""

    destinataires: tuple[str, ...]
    objet: str
    depuis: datetime
    message_id: str | None = None

    def correspond(self, dto: EmailMessageDTO) -> bool:
        if self.message_id and dto.id == self.message_id:
            return True
        date = _instant(dto.date)
        # Cinq minutes couvrent l'écart entre l'horloge du poste et celle du serveur.
        if date is None or date < self.depuis - timedelta(minutes=5):
            return False
        voulus = {_adresse(a) for a in self.destinataires}
        presents = {_adresse(a) for a in dto.to_emails}
        return bool(voulus) and voulus == presents and _objet(dto.subject) == _objet(self.objet)


@dataclass(frozen=True)
class ConstatEnvoi:
    etat: str  # retrouve, absent, non_remis
    message: EmailMessageDTO | None = None


async def retrouver_envoi(provider: EmailProvider, cherche: EnvoiCherche) -> ConstatEnvoi:
    """Le mail est-il dans les messages envoyés ? Lecture des en-têtes seulement."""
    recus, envoyes, _ = await provider.lire_en_tetes_suivi(DERNIERS_ENVOIS, cherche.depuis - timedelta(days=1))
    trouve = next((dto for dto in envoyes if cherche.correspond(dto)), None)
    if trouve is None:
        return ConstatEnvoi('absent')
    if any(_retour_de_remise(dto, trouve.message_id, trouve.thread_id) for dto in recus):
        return ConstatEnvoi(NON_REMIS, trouve)
    return ConstatEnvoi('retrouve', trouve)


def _rattache(dto: EmailMessageDTO, message_rfc: str | None, fil: str | None) -> bool:
    """Par les en-têtes de réponse ou le fil du fournisseur, jamais par l'objet seul."""
    parents = f'{dto.in_reply_to or ""} {dto.references or ""}'.casefold()
    if message_rfc and message_rfc.casefold() in parents:
        return True
    return bool(fil and dto.thread_id and dto.thread_id == fil)


def _retour_de_remise(dto: EmailMessageDTO, message_rfc: str | None, fil: str | None) -> bool:
    return _envoye_par_un_robot(dto) and _rattache(dto, message_rfc, fil)


@dataclass(frozen=True)
class ConstatReponse:
    issue: str
    detail: str | None = None


def juger_les_messages(
    messages: Iterable[EmailMessageDTO], *, message_rfc: str | None, fil: str | None, envoye_le: datetime,
    destinataires: set[str], propres: set[str],
) -> ConstatReponse:
    """Dire ce que la boîte montre depuis l'envoi : réponse, refus de remise, ou rien."""
    depuis = envoye_le.replace(microsecond=0)
    recus = sorted(
        (dto for dto in messages if not dto.is_draft and _adresse(dto.from_email) not in propres
         and (date := _instant(dto.date)) is not None
         # Une réponse rattachée est postérieure par nature, même si l'horloge du correspondant retarde.
         and (date >= depuis or _rattache(dto, message_rfc, fil))),
        key=lambda dto: _instant(dto.date) or depuis,
    )
    for dto in recus:
        if not dto.automatique and not _envoye_par_un_robot(dto) and _rattache(dto, message_rfc, fil):
            return ConstatReponse(REPONDU, f'{_nom(dto)} t’a répondu {_quand(dto)}.')
    for dto in recus:
        if _retour_de_remise(dto, message_rfc, fil):
            return ConstatReponse(NON_REMIS, 'Le serveur a renvoyé ton mail : il n’a pas été remis.')
    ailleurs = [dto for dto in recus if _adresse(dto.from_email) in destinataires and not dto.automatique]
    if ailleurs:
        dto = ailleurs[-1]
        return ConstatReponse(
            SANS_REPONSE,
            f'{_nom(dto)} t’a écrit {_quand(dto)} dans un autre fil, « {dto.subject or "Sans objet"} ». '
            'Regarde ce message avant de relancer.',
        )
    absence = next((dto for dto in recus if dto.automatique and _rattache(dto, message_rfc, fil)), None)
    if absence is not None:
        return ConstatReponse(SANS_REPONSE, f'Seule une réponse automatique est arrivée {_quand(absence)}.')
    return ConstatReponse(SANS_REPONSE)


def mots_du_nom(nom: str) -> list[str]:
    """« Mme Hélène Garcia » devient [helene, garcia] : sans accent ni civilité."""
    sans_accent = ''.join(c for c in unicodedata.normalize('NFKD', nom.casefold()) if not unicodedata.combining(c))
    return [mot for mot in re.split(r'[^a-z0-9]+', sans_accent) if mot not in ('', 'm', 'mme', 'mlle', 'monsieur', 'madame')]


def nomme(adresse: str, mots: list[str]) -> bool:
    """L'adresse porte-t-elle ce nom ? « garcia » dans l.garcia@…, pas « client » dans …@clients.fr."""
    local = adresse.casefold().split('@', 1)[0]
    morceaux = mots_du_nom(adresse)
    return bool(mots) and all(mot in morceaux or (len(mot) >= 4 and mot in local) for mot in mots)


def _nom(dto: EmailMessageDTO) -> str:
    return (dto.from_name or '').strip() or dto.from_email


def _quand(dto: EmailMessageDTO) -> str:
    local = heure_locale(dto.date)
    return f'le {jour_en_clair(local)} à {heure_en_clair(local)}' if local else ''


def destinataires_du(message: EmailMessage | None) -> list[str]:
    import json

    if message is None:
        return []
    try:
        adresses = json.loads(message.to_emails or '[]')
    except ValueError:
        return []
    return [a for a in adresses if isinstance(a, str) and adresse_unique_valide(a)]


async def regarder_la_boite(session: AsyncSession, suivi: EmailFollowUp, ouvrir: OuvrirProvider) -> ConstatReponse:
    """Chercher une réponse au mail suivi. Lève si la boîte est injoignable."""
    message = await session.get(EmailMessage, suivi.email_message_id)
    if message is None:
        return ConstatReponse(INDISPONIBLE, 'La boîte de ce mail n’est plus branchée.')
    comptes = (await session.execute(select(EmailAccount))).scalars().all()
    propres = {_adresse(compte.email) for compte in comptes}
    destinataires = {_adresse(a) for a in destinataires_du(message)}
    envoye_le = _instant(message.date) or datetime.now(UTC)
    # IMAP n'a pas de fil : le cache y répète l'identifiant du message. Chez Gmail,
    # le fil porte justement l'identifiant de son premier message : ne pas l'écarter.
    sans_fil = any(c.id == message.account_id and c.provider == 'imap' for c in comptes)
    fil = None if sans_fil else message.thread_id
    provider = await ouvrir(message.account_id, session)
    messages = await provider.messages_apres_envoi(
        message_rfc=suivi.message_rfc, fil=fil, correspondants=sorted(destinataires), depuis=envoye_le,
    )
    return juger_les_messages(
        messages, message_rfc=suivi.message_rfc, fil=fil, envoye_le=envoye_le,
        destinataires=destinataires, propres=propres,
    )


def noter_le_constat(suivi: EmailFollowUp, constat: ConstatReponse, maintenant: datetime | None = None) -> None:
    suivi.issue = constat.issue
    suivi.issue_detail = constat.detail
    suivi.verifie_le = (maintenant or datetime.now(UTC)).isoformat()
    if constat.issue == REPONDU:
        suivi.status = 'done'


def identifiant_de_l_alerte(suivi: EmailFollowUp, issue: str) -> str:
    """Une alerte par suivi, par échéance et par constat : un redémarrage ne la répète pas."""
    return str(uuid5(NAMESPACE_URL, f'therese:suivi-reponse:{suivi.id}:{suivi.due_date[:10]}:{issue}'))


def alerte_du_suivi(suivi: EmailFollowUp, message: EmailMessage | None) -> Notification | None:
    """Ce qu'on dit à la personne. Une réponse reçue ne dérange pas : elle se lit dans la liste."""
    objet = (message.subject if message else None) or 'Sans objet'
    a_qui = ', '.join(destinataires_du(message)) or 'ton destinataire'
    if suivi.issue == SANS_REPONSE:
        titre, texte = 'Pas de réponse à ton mail', f'{a_qui} n’a pas répondu à «\u00a0{objet}\u00a0».'
    elif suivi.issue == NON_REMIS:
        titre, texte = 'Ton mail n’a pas été remis', f'«\u00a0{objet}\u00a0» n’est pas arrivé chez {a_qui}. Vérifie l’adresse.'
    elif suivi.issue == INDISPONIBLE:
        titre = 'Je n’ai pas pu regarder ta boîte'
        texte = f'Je ne sais pas si {a_qui} a répondu à «\u00a0{objet}\u00a0». Je réessaie tant que THÉRÈSE est ouverte.'
    else:
        return None
    if suivi.issue == SANS_REPONSE and suivi.issue_detail:
        texte += f' {suivi.issue_detail}'
    return Notification(
        id=identifiant_de_l_alerte(suivi, suivi.issue), title=titre, message=texte, type='reminder',
        source=SOURCE_SUIVI, action_url=f'/email/suivis/{suivi.id}', action_label='Voir le suivi',
    )


def suivis_echus(maintenant_local: datetime) -> Any:
    """Les mails suivis dont la date est arrivée et dont personne n'a encore de nouvelles."""
    return (
        select(EmailFollowUp)
        .where(
            col(EmailFollowUp.attend_reponse).is_(True), col(EmailFollowUp.status) == 'pending',
            col(EmailFollowUp.due_date) <= maintenant_local.strftime('%Y-%m-%dT%H:%M:%S'),
            (col(EmailFollowUp.issue).is_(None)) | (col(EmailFollowUp.issue) == INDISPONIBLE),
        )
        .order_by(col(EmailFollowUp.due_date), col(EmailFollowUp.id))
    )


def a_reessayer(suivi: EmailFollowUp, maintenant: datetime) -> bool:
    if suivi.issue != INDISPONIBLE or not suivi.verifie_le:
        return True
    return maintenant - datetime.fromisoformat(suivi.verifie_le) >= DELAI_NOUVEL_ESSAI


async def verifier_les_echeances(ouvrir: OuvrirProvider | None = None, instant: datetime | None = None) -> int:
    """À la date choisie, regarder la boîte puis prévenir s'il le faut. Rend le nombre d'alertes posées.

    Appelée par la boucle à la minute (`planifier_notifications`) et donc aussi
    à l'ouverture : une date passée pendant que THÉRÈSE était fermée est
    vérifiée une fois, au démarrage.
    """
    from app.models.database import get_session_context
    from app.services.maintenance import RequestAdmission, maintenance_mode
    from app.services.memory_tools import ecritures_de_fond_suspendues, generation_des_donnees

    if ouvrir is None:
        from app.routers import email

        ouvrir = email._provider_pieces_recues
    local = instant or datetime.now().astimezone()
    absolu = local.astimezone(UTC)
    admission = maintenance_mode.admit('POST', '/api/email/suivis/verifier')
    if admission is RequestAdmission.REJECTED:
        return 0
    generation = generation_des_donnees()
    alertes = 0
    try:
        if ecritures_de_fond_suspendues():
            return 0
        async with get_session_context() as session:
            echus = [s for s in (await session.execute(suivis_echus(local))).scalars() if a_reessayer(s, absolu)]
            identifiants = [suivi.id for suivi in echus]
        for identifiant in identifiants:
            async with get_session_context() as session:
                suivi = await session.get(EmailFollowUp, identifiant)
                if suivi is None or suivi.status != 'pending':
                    continue
                try:
                    constat = await regarder_la_boite(session, suivi, ouvrir)
                except Exception as exc:
                    logger.info('Suivi d’un mail : boîte injoignable (%s)', type(exc).__name__)
                    constat = ConstatReponse(INDISPONIBLE)
                if generation != generation_des_donnees() or ecritures_de_fond_suspendues():
                    return alertes
                # La lecture a pu durer : ne pas réécrire un suivi arrêté entre-temps.
                await session.refresh(suivi)
                if suivi.status != 'pending':
                    continue
                seconde_panne = suivi.issue == INDISPONIBLE
                noter_le_constat(suivi, constat, absolu)
                message = await session.get(EmailMessage, suivi.email_message_id)
                alerte = alerte_du_suivi(suivi, message)
                if constat.issue == INDISPONIBLE and not seconde_panne:
                    alerte = None
                if alerte is not None and await session.get(Notification, alerte.id) is None:
                    session.add(alerte)
                    alertes += 1
                session.add(suivi)
    finally:
        maintenance_mode.release(admission)
    return alertes


async def clore_le_suivi_relance(session: AsyncSession, brouillon_id: str) -> None:
    """La relance préparée depuis un suivi vient de partir : ce suivi est terminé."""
    from app.services.courrier_en_attente import identifiant_brouillon_du_suivi

    en_cours = (await session.execute(select(EmailFollowUp).where(
        col(EmailFollowUp.attend_reponse).is_(True), col(EmailFollowUp.status) == 'pending',
    ))).scalars().all()
    for suivi in en_cours:
        if identifiant_brouillon_du_suivi(suivi.id) == brouillon_id:
            suivi.status = 'done'
            suivi.issue = RELANCE
            suivi.issue_detail = 'Tu as relancé.'
            suivi.verifie_le = datetime.now(UTC).isoformat()
            session.add(suivi)


async def effacer_les_suivis_du_compte(session: AsyncSession, account_id: str) -> None:
    messages = select(col(EmailMessage.id)).where(col(EmailMessage.account_id) == account_id)
    await session.execute(delete(EmailFollowUp).where(
        col(EmailFollowUp.attend_reponse).is_(True), col(EmailFollowUp.email_message_id).in_(messages),
    ))


async def effacer_les_suivis_de_la_personne(session: AsyncSession, contact_id: str, adresse: str | None) -> None:
    """Droit à l'effacement : les suivis de ses mails, leurs alertes et le mail gardé en cache. L'appelant commit."""
    suivis = (await session.execute(select(EmailFollowUp).where(col(EmailFollowUp.attend_reponse).is_(True)))).scalars().all()
    for suivi in suivis:
        message = await session.get(EmailMessage, suivi.email_message_id)
        ecrite_a = {_adresse(a) for a in destinataires_du(message)}
        if suivi.contact_id != contact_id and not (adresse and _adresse(adresse) in ecrite_a):
            continue
        await session.execute(delete(Notification).where(col(Notification.action_url) == f'/email/suivis/{suivi.id}'))
        await session.delete(suivi)
        if message is not None:
            await session.delete(message)
