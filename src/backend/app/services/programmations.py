"""Le point qui revient et le rappel à l'heure dite (0.93), sur l'ordinateur.

THÉRÈSE ne tourne pas quand elle est fermée. L'échéance manquée est donc
rattrapée à l'ouverture, une seule fois : après une semaine de vacances, un seul
point attend, celui du jour. Quand l'échéance du jour est encore à venir, elle
suffit et rien n'est rattrapé.

Les heures sont celles du poste, sans fuseau : « 8 h » reste 8 h après un
changement d'heure.
"""

import logging
from collections.abc import Iterator
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from app.models.entities import Conversation, Message, Notification, Programmation
from app.services.civil_time import heure_en_clair, jour_en_clair
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import col, select

logger = logging.getLogger(__name__)

POINT, RAPPEL = 'point', 'rappel'
MODELE_DU_POINT = 'point-programme'
#: Au-delà, un passage est un rattrapage et le dit.
RETARD_TOLERE = timedelta(minutes=5)
_FORMAT = '%Y-%m-%dT%H:%M'
_NOMS_DES_JOURS = ('lundi', 'mardi', 'mercredi', 'jeudi', 'vendredi', 'samedi', 'dimanche')


def _echeance(jour: date, heure: str) -> datetime:
    return datetime.combine(jour, time.fromisoformat(heure))


def _echeances_du_point(prog: Programmation, jours: Iterator[date]) -> Iterator[datetime]:
    for jour in jours:
        if str(jour.isoweekday()) in (prog.jours or ''):
            yield _echeance(jour, prog.heure)


def prochaine_echeance(prog: Programmation, maintenant: datetime) -> datetime | None:
    """La prochaine fois, en heure du poste. None pour un rappel déjà passé."""
    if prog.genre == RAPPEL:
        voulue = _echeance(date.fromisoformat(prog.le or ''), prog.heure)
        return voulue if voulue > maintenant else None
    a_venir = (maintenant.date() + timedelta(days=n) for n in range(8))
    return next((e for e in _echeances_du_point(prog, a_venir) if e > maintenant), None)


def echeance_a_passer(prog: Programmation, maintenant: datetime) -> datetime | None:
    """L'échéance à honorer maintenant : à l'heure, ou manquée et rattrapée une fois."""
    if prog.genre == RAPPEL:
        voulue = _echeance(date.fromisoformat(prog.le or ''), prog.heure)
        return voulue if voulue <= maintenant else None
    passees = (maintenant.date() - timedelta(days=n) for n in range(8))
    derniere = next((e for e in _echeances_du_point(prog, passees) if e <= maintenant), None)
    if derniere is None or derniere.strftime(_FORMAT) <= prog.derniere_echeance:
        return None
    prochaine = prochaine_echeance(prog, maintenant)
    if derniere.date() < maintenant.date() and prochaine is not None and prochaine.date() == maintenant.date():
        return None
    return derniere


def jours_en_clair(jours: str) -> str:
    choisis = ''.join(sorted(set(jours)))
    if choisis == '1234567':
        return 'tous les jours'
    if choisis == '12345':
        return 'du lundi au vendredi'
    noms = [_NOMS_DES_JOURS[int(j) - 1] for j in choisis]
    return 'le ' + (', '.join(noms[:-1]) + ' et ' + noms[-1] if len(noms) > 1 else noms[0])


def quand_en_clair(echeance: datetime, maintenant: datetime) -> str:
    ecart = (echeance.date() - maintenant.date()).days
    jour = {0: 'aujourd’hui', 1: 'demain'}.get(ecart, jour_en_clair(echeance))
    return f'{jour} à {heure_en_clair(echeance)}'


def resume(prog: Programmation, maintenant: datetime | None = None) -> dict[str, Any]:
    local = maintenant or datetime.now()
    prochaine = prochaine_echeance(prog, local) if prog.actif else None
    return {
        'id': prog.id, 'genre': prog.genre, 'texte': prog.texte, 'heure': prog.heure, 'jours': prog.jours, 'le': prog.le,
        'jours_en_clair': jours_en_clair(prog.jours) if prog.jours else None,
        'prochaine_en_clair': quand_en_clair(prochaine, local) if prochaine else None,
        'conversation_id': prog.conversation_id if prog.dernier_passage else None,
    }


async def programmations_actives(session: AsyncSession) -> list[Programmation]:
    resultat = await session.execute(
        select(Programmation).where(col(Programmation.actif).is_(True)).order_by(col(Programmation.created_at))
    )
    return list(resultat.scalars().all())


#: Dit au modèle avec la liste.
OU_LES_CHANGER = ("Un rappel se reporte ou s'annule, et le point s'arrête, avec modifier_ou_annuler s'il t'est proposé ; "
                  "sinon sur l'accueil, carte « Ta journée », bouton « Régler ».")


async def rappels_a_venir(
    session: AsyncSession, maintenant: datetime | None = None, *, depuis: date | None = None, jusqu_a: datetime | None = None,
) -> list[dict[str, str]]:
    """Les rappels posés, du plus proche au plus lointain. Sans eux, « quels rappels j'ai ? » répondait qu'il n'y en a pas."""
    from app.services.origines_documentaires import noter_lecture

    local = maintenant or datetime.now()
    trouves = sorted(
        ((e, p) for p in await programmations_actives(session) if p.genre == RAPPEL and (e := prochaine_echeance(p, local)) is not None
         and (depuis is None or e.date() >= depuis) and (jusqu_a is None or e < jusqu_a)), key=lambda x: x[0])
    noter_lecture('programmation', [p.id for _, p in trouves])
    return [{'quand': quand_en_clair(e, local), 'quoi': p.texte or 'Rappel'} for e, p in trouves]


async def regler_le_point(session: AsyncSession, heure: str, jours: str, maintenant: datetime | None = None) -> Programmation:
    """Un seul point : le redemander change son heure et ses jours. L'appelant commit."""
    local = maintenant or datetime.now()
    prog = next((p for p in await programmations_actives(session) if p.genre == POINT), None)
    if prog is None:
        prog = Programmation(genre=POINT, heure=heure, derniere_echeance='')
        # Un point arrêté puis redemandé retrouve son fil.
        ancien = (await session.execute(
            select(Programmation).where(col(Programmation.genre) == POINT).order_by(col(Programmation.updated_at).desc()).limit(1)
        )).scalars().first()
        if ancien is not None:
            prog.conversation_id = ancien.conversation_id
    prog.heure, prog.jours = heure, ''.join(sorted(set(jours)))
    # Rien à rattraper avant l'instant du réglage : une heure déjà passée attend demain.
    prog.derniere_echeance = local.strftime(_FORMAT)
    prog.updated_at = datetime.now(UTC)
    session.add(prog)
    return prog


def titre_du_fil(heure: str) -> str:
    return 'Point du matin' if heure < '12:00' else 'Point du soir' if heure >= '17:00' else 'Point du jour'


async def _fil_du_point(session: AsyncSession, prog: Programmation) -> Conversation:
    fil = await session.get(Conversation, prog.conversation_id) if prog.conversation_id else None
    if fil is None:
        # Premier passage, ou fil supprimé par la personne : on n'insiste pas, on en ouvre un neuf.
        fil = Conversation(title=titre_du_fil(prog.heure))
        session.add(fil)
        await session.flush()
        prog.conversation_id = fil.id
    return fil


async def deposer_le_point(
    session: AsyncSession, prog: Programmation, contenu: str, maintenant: datetime, demande: str,
) -> Conversation:
    """Deux messages dans le fil du point : ce qui l'a déclenché, puis le point. L'appelant commit.

    Un point qui cite une fiche tirée d'un document en garde l'origine : à la
    question suivante, il ne repart vers un service d'IA que sous l'accord « documents »."""
    from app.services.origines_documentaires import contexte_a_marquer, noter_les_documents
    from app.services.provenance_documents import memoriser_provenance

    fil = await _fil_du_point(session, prog)
    instant = datetime.now(UTC)
    question = Message(conversation_id=fil.id, role='user', content=demande, created_at=instant)
    reponse = Message(
        conversation_id=fil.id, role='assistant', content=contenu, model=MODELE_DU_POINT,
        created_at=instant + timedelta(milliseconds=1),
    )
    memoriser_provenance(question, False)
    if memoriser_provenance(reponse, await contexte_a_marquer(session)) == 'documents':
        noter_les_documents(reponse)
    session.add_all([question, reponse])
    fil.updated_at = instant
    prog.dernier_passage = instant
    session.add_all([fil, prog])
    return fil


async def _passer_un_point(session: AsyncSession, prog: Programmation, echeance: datetime, maintenant: datetime) -> bool:
    from app.services.point_du_jour import composer_le_point

    retard = maintenant - echeance > RETARD_TOLERE
    identifiant = prog.id
    contenu = await composer_le_point(session, maintenant, patient=True)
    if retard:
        contenu = f'Préparé à l’ouverture : THÉRÈSE était fermée {quand_du_retard(echeance, maintenant)}.\n\n{contenu}'
    await session.rollback()
    await session.execute(text('BEGIN IMMEDIATE'))
    # Relu sous le verrou : la personne a pu arrêter ou régler le point pendant sa préparation.
    frais = await session.get(Programmation, identifiant, populate_existing=True)
    if frais is None or not frais.actif or echeance_a_passer(frais, maintenant) != echeance:
        return False
    demande = f'Mon point du {jour_en_clair(maintenant)} (programmé à {heure_en_clair(echeance)})'
    fil = await deposer_le_point(session, frais, contenu, maintenant, demande)
    frais.derniere_echeance = echeance.strftime(_FORMAT)
    session.add(Notification(
        id=str(uuid5(NAMESPACE_URL, f'therese:programmation:{frais.id}:{frais.derniere_echeance}')),
        title='Ton point est prêt', message=f'{jour_en_clair(maintenant).capitalize()}.', type='reminder',
        source=POINT, action_url=f'/conversations/{fil.id}', action_label='Lire le point',
    ))
    return True


def quand_du_retard(echeance: datetime, maintenant: datetime) -> str:
    if echeance.date() == maintenant.date():
        return f'à {heure_en_clair(echeance)}'
    return f'{jour_en_clair(echeance)} à {heure_en_clair(echeance)}'


async def _passer_un_rappel(session: AsyncSession, prog: Programmation, echeance: datetime, maintenant: datetime) -> bool:
    texte = prog.texte or 'Tu m’avais demandé un rappel.'
    if maintenant - echeance > RETARD_TOLERE:
        texte += f' (Prévu {quand_du_retard(echeance, maintenant)}, THÉRÈSE était fermée.)'
    prog.actif = False
    prog.derniere_echeance = echeance.strftime(_FORMAT)
    prog.dernier_passage = datetime.now(UTC)
    session.add(prog)
    session.add(Notification(
        id=str(uuid5(NAMESPACE_URL, f'therese:programmation:{prog.id}')), title='Rappel', message=texte,
        type='reminder', source=RAPPEL,
    ))
    return True


async def passer_les_echeances(instant: datetime | None = None) -> int:
    """Une fois par minute et à l'ouverture. Rend le nombre d'échéances honorées."""
    from app.models.database import get_session_context
    from app.services.maintenance import RequestAdmission, maintenance_mode
    from app.services.memory_tools import ecritures_de_fond_suspendues, generation_des_donnees

    maintenant = instant or datetime.now()
    admission = maintenance_mode.admit('POST', '/api/programmations/passage')
    if admission is RequestAdmission.REJECTED:
        return 0
    generation = generation_des_donnees()
    honorees = 0
    try:
        if ecritures_de_fond_suspendues():
            return 0
        async with get_session_context() as session:
            dues = [(p.id, e) for p in await programmations_actives(session)
                    if (e := echeance_a_passer(p, maintenant)) is not None]
        for identifiant, echeance in dues:
            async with get_session_context() as session:
                prog = await session.get(Programmation, identifiant)
                if prog is None or not prog.actif:
                    continue
                passer = _passer_un_point if prog.genre == POINT else _passer_un_rappel
                fait = await passer(session, prog, echeance, maintenant)
                if generation != generation_des_donnees() or ecritures_de_fond_suspendues():
                    # Une purge ou une restauration a commencé : ne rien réécrire derrière elle.
                    await session.rollback()
                    return honorees
                honorees += fait
    finally:
        maintenance_mode.release(admission)
    return honorees
