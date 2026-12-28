"""Le point qui revient et le rappel à l'heure dite (0.93), sur l'ordinateur.

THÉRÈSE ne tourne pas quand elle est fermée. L'échéance manquée est donc
rattrapée à l'ouverture, une seule fois : après une semaine de vacances, un seul
point attend, celui du jour. Quand l'échéance du jour est encore à venir, elle
suffit et rien n'est rattrapé.

Les heures sont celles du poste, sans fuseau : « 8 h » reste 8 h après un
changement d'heure.
"""

import json
import logging
import re
from collections.abc import Iterator
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from app.models.entities import Conversation, EmailFollowUp, Message, Notification, Programmation
from app.services.civil_time import heure_en_clair, jour_en_clair
from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import col, select

logger = logging.getLogger(__name__)

POINT, RAPPEL = 'point', 'rappel'
RAPPELS_AU_PLUS = 50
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
    if len(choisis) == 6:
        return f'tous les jours sauf le {next(n for i, n in enumerate(_NOMS_DES_JOURS, 1) if str(i) not in choisis)}'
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


async def limite_des_rappels(session: AsyncSession) -> str | None:
    if sum(p.genre == RAPPEL for p in await programmations_actives(session)) >= RAPPELS_AU_PLUS:
        return f'Tu as déjà {RAPPELS_AU_PLUS} rappels en attente. Retire un rappel ou attends qu’il sonne avant d’en ajouter un.'
    return None


async def points_actifs(session: AsyncSession) -> list[Programmation]:
    # La session du chat peut encore détenir les anciens horaires au moment de l’accord.
    resultat = await session.execute(
        select(Programmation).where(col(Programmation.actif).is_(True), col(Programmation.genre) == POINT)
        .order_by(col(Programmation.created_at)).execution_options(populate_existing=True)
    )
    return list(resultat.scalars().all())


def reglage_ecrit(arguments: dict[str, Any]) -> dict[str, Any]:
    """« 7:30 », 5 ou [1, 3] : le modèle écrit presque juste. « 1-5 » reste refusé, un tiret ne dit pas s'il relie ou s'il sépare."""
    heure, jours = arguments.get('heure'), arguments.get('jours')
    if isinstance(heure, str) and re.fullmatch(r'\d:[0-5]\d', heure.strip()):
        heure = '0' + heure.strip()
    chiffres = re.sub(r'[\s,;]', '', ''.join(map(str, jours)) if isinstance(jours, list) else str(jours))
    return {**arguments, 'heure': heure, 'jours': chiffres if re.fullmatch(r'[1-7]+', chiffres) else jours}


def horaire_du_point(jours: str, heure: str) -> str:
    return f'{jours_en_clair(jours)} à {heure_en_clair(time.fromisoformat(heure))}'


#: Dit au modèle avec la liste.
OU_LES_CHANGER = ("Un rappel ou un point se modifie ou s’arrête avec modifier_ou_annuler s’il t’est proposé. "
                  "Sinon sur l'accueil, carte « Ta journée », bouton « Régler ».")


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


async def rappel_deja_pose(session: AsyncSession, arguments: dict[str, Any]) -> str | None:
    """« Lundi 8 h 15 », puis « non, 9 h 15 » : le modèle en posait un second, et les deux sonnaient (passe 10). Pour lui, à la place de la carte."""
    if arguments.get('type') != RAPPEL:
        return None

    def mots(texte: object) -> frozenset[str]:
        return frozenset(re.findall(r'\w{3,}', str(texte or '').casefold()))

    depuis = datetime.now(UTC) - timedelta(hours=1)
    voulus = mots(arguments.get('texte'))
    for prog in await programmations_actives(session):
        pose_le = prog.created_at if prog.created_at.tzinfo else prog.created_at.replace(tzinfo=UTC)
        if prog.genre == RAPPEL and voulus and mots(prog.texte) == voulus and pose_le >= depuis:
            quand = resume(prog, datetime.now())['prochaine_en_clair']
            return (f"Ce rappel est déjà posé {quand} : « {prog.texte} ». Aucune carte n'est posée. Si l'utilisateur change l'heure ou le jour, appelle "
                    "modifier_ou_annuler avec geste=modifier pour ce rappel. S'il veut vraiment les deux, rappelle programmer avec un texte qui les distingue.")
    return None


def _carte_du_message(message: Message) -> dict[str, Any] | None:
    try:
        carte = json.loads(message.extra_data or '{}').get('carte_locale')
    except (ValueError, TypeError, AttributeError):
        return None
    return carte if isinstance(carte, dict) else None


def echanges_avec_carte(messages: list[Message]) -> dict[str, dict[str, Any] | None]:
    """Les demandes réglées sur le poste (rappel, point, suivi) et leur carte, par identifiant de message."""
    gardes: dict[str, dict[str, Any] | None] = {}
    for avant, message in zip([None, *messages], messages, strict=False):
        if message.role == 'assistant' and (carte := _carte_du_message(message)) is not None:
            if avant is not None and avant.role == 'user':
                gardes[avant.id] = None
            gardes[message.id] = carte
    return gardes


async def relire_la_carte(session: AsyncSession, message: Message, carte: dict[str, Any], suivante: datetime | None = None) -> str:
    """0.93 (Plateau, passe 5) : « Rappelle-moi demain à 9 h… », puis « en fait plutôt jeudi à 14 h ».

    La demande se règle sur le poste, sans modèle : il n'en savait rien et demandait « quel élément ? ».
    Il relit maintenant ce que la carte montrait, et ce qui en a été fait."""
    maintenant = datetime.now()
    if carte.get('type') == POINT:
        points = await points_actifs(session)
        jours, heure = str(carte.get('jours') or '1234567'), carte.get('heure')
        # La personne peut régler l'heure sur la carte, puis la modifier ailleurs.
        # Pour une ancienne carte sans lien, seul le même réglage est reconnaissable.
        if identifiant := carte.get('point_id'):
            point = next((p for p in points if p.id == identifiant), None)
        else:
            point = next((p for p in points if (p.jours, p.heure) == (jours, heure)), None)
        if point is None:
            etat = f"proposé {jours_en_clair(jours)} à {heure}, carte non validée ou point arrêté depuis"
            if not points:
                etat += ' : aucun point n’est programmé'
            suite = 'Pour le proposer à une autre heure ou d’autres jours, appelle programmer, type point. Rien à arrêter sur cette carte.'
        else:
            etat = f"réglé {jours_en_clair(point.jours or '')} à {point.heure}, identifiant {point.id}"
            suite = 'Pour le modifier ou l’arrêter, appelle modifier_ou_annuler, quoi point, cet identifiant dans cible.'
        return f'[Trace du logiciel, pas une réponse rédigée : point qui revient, {etat}. {suite}]'
    if carte.get('type') == 'suivi':
        if suivi_id := carte.get('suivi_id'):
            suivi = await session.get(EmailFollowUp, suivi_id)
            if suivi is None or not suivi.attend_reponse:
                etat_suivi = 'introuvable'
            elif suivi.status == 'pending':
                etat_suivi = f'en cours, vérification prévue le {suivi.due_date[:10]}'
            else:
                etat_suivi = 'arrêté' if suivi.status == 'cancelled' else 'terminé'
            return f'[Trace du logiciel, suivi de réponse {etat_suivi}. Détail dans Mail, « En attente ».]'
        return ('[Trace du logiciel, pas une réponse rédigée : carte affichée pour surveiller la réponse '
                f"{'de ' + str(carte['destinataire']) if carte.get('destinataire') else 'à un mail'}"
                f"{', à vérifier le ' + str(carte['echeance']) if carte.get('echeance') else ''}. Le mail et la date se choisissent sur cette carte.]")
    requete = select(Programmation).where(col(Programmation.genre) == RAPPEL, col(Programmation.created_at) >= message.created_at)
    if suivante is not None:
        requete = requete.where(col(Programmation.created_at) < suivante)
    poses = list((await session.execute(requete.order_by(col(Programmation.created_at)))).scalars().all())
    texte = ' '.join(str(carte.get('texte') or '').split())
    pose = next((p for p in poses if (p.texte or '').casefold() == texte.casefold()), poses[0] if poses else None)
    if pose is None:
        quand = f"{carte.get('le') or 'jour à choisir'} à {carte.get('heure')}"
        return (f'[Trace du logiciel, pas une réponse rédigée : carte de rappel affichée, « {texte} », {quand}. PAS encore validée : rien n’est '
                'programmé. Si l’utilisateur change le jour, l’heure ou le texte, appelle programmer, type rappel, avec les trois valeurs '
                'à jour : la nouvelle carte remplace celle-ci, dis-lui de valider la nouvelle. S’il renonce, dis que rien n’est programmé.]')
    prochaine = prochaine_echeance(pose, maintenant) if pose.actif else None
    if prochaine is None:
        return f'[Trace du logiciel, pas une réponse rédigée : rappel « {pose.texte} » programmé puis annulé, ou déjà passé. Il n’existe plus.]'
    return (f'[Trace du logiciel, pas une réponse rédigée : rappel « {pose.texte} » programmé {quand_en_clair(prochaine, maintenant)}, '
            f'identifiant {pose.id}. Pour le reporter ou l’annuler : modifier_ou_annuler, quoi rappel, cet identifiant dans cible.]')


async def relire_les_cartes(session: AsyncSession, messages: list[Message], cartes: dict[str, dict[str, Any] | None]) -> dict[str, str]:
    avec = [m for m in messages if cartes.get(m.id)]
    return {m.id: await relire_la_carte(session, m, cartes[m.id] or {}, suivante.created_at if suivante else None)
            for m, suivante in zip(avec, [*avec[1:], None], strict=False)}


async def lier_la_carte(session: AsyncSession, message_id: str, identifiant: str, *, type_carte: str = POINT) -> None:
    """Relier la carte à la programmation confirmée, même après un report."""
    message = await session.get(Message, message_id)
    if message is None or message.role != 'assistant' or message.model != 'action-deterministe':
        if type_carte == 'suivi':
            raise HTTPException(404, 'Carte introuvable. Reprends le suivi dans Mail, « En attente ».')
        raise HTTPException(404, 'La carte de ce point est introuvable. Reprends le réglage depuis l’accueil.')
    carte = _carte_du_message(message)
    if not carte or carte.get('type') != type_carte:
        if type_carte == 'suivi':
            raise HTTPException(409, 'Cette carte ne propose pas de suivi.')
        raise HTTPException(409, 'Cette carte ne programme pas de point.')
    carte[f'{type_carte}_id'] = identifiant
    donnees = json.loads(message.extra_data or '{}')
    donnees['carte_locale'] = carte
    message.extra_data = json.dumps(donnees, ensure_ascii=False)


async def regler_le_point(
    session: AsyncSession, heure: str, jours: str, maintenant: datetime | None = None, *,
    identifiant: str | None = None, version: str | None = None,
) -> Programmation:
    """Sans identifiant on ajoute. Un deuxième clic ne réarme pas une échéance déjà traitée."""
    local = maintenant or datetime.now()
    jours = ''.join(sorted(set(jours)))
    points = await points_actifs(session)
    prog = next((p for p in points if p.id == identifiant), None)
    if identifiant is not None and prog is None:
        raise HTTPException(404, 'Ce point est introuvable ou déjà arrêté.')
    if prog and version is not None and version != f'{prog.jours} {prog.heure}':
        raise HTTPException(409, 'Ce point a changé depuis cette carte. Vérifie son nouvel horaire.')
    meme = next((p for p in points if (p.heure, p.jours) == (heure, jours)), None)
    if meme is not None:
        if prog is not None and prog.id != meme.id:
            raise HTTPException(409, 'Un autre point est déjà prévu à cette heure ces jours-là.')
        return meme
    if prog is None:
        prog = Programmation(genre=POINT, heure=heure, derniere_echeance='')
        # Seul un point arrêté puis redemandé au même horaire retrouve son fil.
        ancien = (await session.execute(
            select(Programmation).where(
                col(Programmation.genre) == POINT, col(Programmation.actif).is_(False),
                col(Programmation.heure) == heure, col(Programmation.jours) == jours,
            ).order_by(col(Programmation.updated_at).desc()).limit(1)
        )).scalars().first()
        if ancien is not None and not any(p.conversation_id == ancien.conversation_id for p in points):
            prog.conversation_id = ancien.conversation_id
    prog.heure, prog.jours = heure, jours
    # Rien à rattraper avant l'instant du réglage : une heure déjà passée attend demain.
    prog.derniere_echeance = local.strftime(_FORMAT)
    prog.updated_at = datetime.now(UTC)
    session.add(prog)
    return prog


def titre_du_fil(heure: str) -> str:
    return 'Point du matin' if heure < '12:00' else 'Point du soir' if heure >= '17:00' else 'Point du jour'


def correspond_au_point(prog: Programmation, cible: str) -> bool:
    """« Celui du vendredi », « le point du matin », « 7h30 » ou l’horaire complet."""
    def indice(texte: str) -> str:
        mots = re.sub(r"\b(?:le|mon|un|point|du|de|celui|à|l|des|les)\b|['’.,]", ' ', texte.casefold())
        return ' '.join(mots.split())

    heure = re.search(r'\b(\d{1,2})\s*(?:h(?:eures?)?|:)\s*(\d{2})?\b', cible, re.IGNORECASE)
    if heure:
        if f"{int(heure[1]):02d}:{heure[2] or '00'}" != prog.heure:
            return False
        cible = cible[:heure.start()] + cible[heure.end():]
    voulu = indice(cible)
    jours = prog.jours or ''
    if not voulu or voulu == indice(titre_du_fil(prog.heure)):
        return True
    if voulu in ('quotidien', 'chaque jour'):
        return jours == '1234567'
    if len(jours) == 1:
        nom = _NOMS_DES_JOURS[int(jours) - 1]
        return voulu in (nom, f'chaque {nom}', f'tous {nom}s', f'{nom}s')
    return voulu == indice(jours_en_clair(jours))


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
        contenu = f'Point prévu {quand_du_retard(echeance, maintenant)}, préparé à {heure_en_clair(maintenant)}.\n\n{contenu}'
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
        texte += f' (Prévu {quand_du_retard(echeance, maintenant)}, repris à {heure_en_clair(maintenant)}.)'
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
            dues = []
            for p in await programmations_actives(session):
                try:
                    if (e := echeance_a_passer(p, maintenant)) is not None:
                        dues.append((p.id, p.genre, e))
                except (ValueError, TypeError, OverflowError):
                    # Une ancienne ligne illisible ne donne pas une heure à deviner.
                    logger.warning('Horaire de programmation illisible (%s)', p.genre)
        # Les rappels d'abord : un point lit les agendas et la boîte, parfois une minute.
        for identifiant, genre, echeance in sorted(dues, key=lambda due: due[1] == POINT):
            try:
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
            except Exception as exc:
                # Celui-ci sera repris à la minute suivante. Il ne retient pas les autres.
                logger.warning('Programmation non honorée (%s, %s)', genre, type(exc).__name__)
    finally:
        maintenance_mode.release(admission)
    return honorees
