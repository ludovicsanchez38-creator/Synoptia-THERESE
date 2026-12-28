"""Vérifier qu'un mail est parti et suivre sa réponse (0.93). Rien ne s'envoie d'ici."""

import logging
from datetime import UTC, date, datetime, timedelta
from typing import Any

from app.models.database import get_session
from app.models.entities import EmailAccount, EmailFollowUp, EmailMessage
from app.services import courrier_en_attente, programmations, suivi_reponses
from app.services.civil_time import (
    date_civile_paris,
    echeance_de_relance,
    heure_en_clair,
    heure_locale,
    jour_en_clair,
)
from app.services.email.base_provider import EmailMessageDTO, EmailProvider
from app.services.email_cache import (
    identifiant_fournisseur,
    inserer_message_par_compte,
    lire_message_cache,
)
from app.services.memory_tools import generation_des_donnees
from app.services.suivi_reponses import EnvoiCherche
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import col, select

logger = logging.getLogger(__name__)
router = APIRouter()
_RFC = r'^<[^<>\s]+>$'
#: Suivis terminés encore montrés dans la liste.
TERMINES_MONTRES = 5


class DemandeVerification(BaseModel):
    account_id: str
    to: list[str] = Field(min_length=1, max_length=200)
    subject: str
    message_id: str | None = Field(default=None, max_length=1000)
    # Instant du clic, pour ne pas confondre avec un envoi plus ancien au même destinataire.
    depuis: datetime | None = None


class DemandeSuivi(BaseModel):
    account_id: str
    message_id: str = Field(max_length=1000)
    message_rfc: str | None = Field(default=None, max_length=1000, pattern=_RFC)
    echeance: date
    carte_message_id: str | None = Field(default=None, min_length=1, max_length=100)


class DemandeReport(BaseModel):
    echeance: date


def _ouvrir() -> suivi_reponses.OuvrirProvider:
    # Lu à chaque appel : les essais remplacent l'ouverture de la boîte à cet endroit.
    from app.routers import email

    return email._provider_pieces_recues


def _echeance_a_venir(jour: date) -> str:
    if jour <= date_civile_paris():
        raise HTTPException(422, 'Choisis une date à partir de demain.')
    if jour > date_civile_paris() + timedelta(days=courrier_en_attente.HORIZON_JOURS):
        raise HTTPException(422, f'Choisis une date dans les {courrier_en_attente.HORIZON_JOURS} prochains jours.')
    echeance: str = echeance_de_relance(jour.isoformat())
    return echeance


def _resume_envoi(dto: EmailMessageDTO, compte: EmailAccount) -> dict[str, Any]:
    local = heure_locale(dto.date)
    return {
        'account_id': compte.id, 'compte': compte.email, 'message_id': dto.id,
        'message_rfc': dto.message_id, 'objet': dto.subject or 'Sans objet', 'destinataires': dto.to_emails,
        'date': dto.date.isoformat() if dto.date else None,
        'quand': f'{jour_en_clair(local)} à {heure_en_clair(local)}' if local else None,
    }


async def _garder_en_cache(session: AsyncSession, dto: EmailMessageDTO, account_id: str) -> EmailMessage:
    from app.routers.email import _message_cache_depuis_dto

    connu = await lire_message_cache(session, account_id, dto.id)
    return connu or await inserer_message_par_compte(session, _message_cache_depuis_dto(dto, account_id))


def _resume_suivi(suivi: EmailFollowUp, message: EmailMessage | None) -> dict[str, Any]:
    echeance = datetime.fromisoformat(suivi.due_date)
    return {
        'id': suivi.id, 'statut': suivi.status, 'issue': suivi.issue, 'detail': suivi.issue_detail,
        'echeance': suivi.due_date[:10], 'echeance_en_clair': f'{jour_en_clair(echeance)} à {heure_en_clair(echeance)}',
        'objet': (message.subject if message else None) or 'Sans objet',
        'destinataires': suivi_reponses.destinataires_du(message),
        'account_id': message.account_id if message else None,
        'message_id': identifiant_fournisseur(message) if message else None,
    }


@router.post('/envois/verifier')
async def verifier_un_envoi(
    demande: DemandeVerification, reponse: Response, session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """« Ton mail est parti » se constate dans les messages envoyés du compte."""
    reponse.headers['Cache-Control'] = 'no-store'
    compte = await session.get(EmailAccount, demande.account_id)
    if compte is None:
        raise HTTPException(404, 'Ce compte n’est plus branché.')
    depuis = demande.depuis or datetime.now(UTC) - timedelta(minutes=10)
    cherche = EnvoiCherche(
        tuple(demande.to), demande.subject,
        depuis.replace(tzinfo=UTC) if depuis.tzinfo is None else depuis.astimezone(UTC), demande.message_id,
    )
    try:
        provider: EmailProvider = await _ouvrir()(compte.id, session)
        constat = await suivi_reponses.retrouver_envoi(provider, cherche)
    except Exception as exc:
        logger.info('Vérification d’un envoi impossible (%s)', type(exc).__name__)
        return {'etat': 'indisponible', 'message': None}
    if constat.message is None:
        return {'etat': constat.etat, 'message': None}
    await _garder_en_cache(session, constat.message, compte.id)
    await session.commit()
    return {'etat': constat.etat, 'message': _resume_envoi(constat.message, compte)}


async def _derniers_envois(
    session: AsyncSession, au_plus: int = 8, compte_id: str | None = None,
) -> tuple[list[tuple[EmailMessageDTO, EmailAccount]], list[EmailAccount], list[str]]:
    requete = select(EmailAccount).order_by(col(EmailAccount.email))
    if compte_id:
        requete = requete.where(EmailAccount.id == compte_id)
    comptes = list((await session.execute(requete)).scalars().all())
    envois: list[tuple[EmailMessageDTO, EmailAccount]] = []
    indisponibles: list[str] = []
    for compte in comptes:
        try:
            provider = await _ouvrir()(compte.id, session)
            _, envoyes, _ = await provider.lire_en_tetes_suivi(au_plus, datetime.now(UTC) - timedelta(days=30))
        except Exception as exc:
            logger.info('Derniers envois illisibles (%s, %s)', compte.provider, type(exc).__name__)
            indisponibles.append(compte.email)
            continue
        envois += [(dto, compte) for dto in envoyes if dto.to_emails and dto.date and not dto.automatique]
    envois.sort(key=lambda envoi: envoi[0].date.isoformat() if envoi[0].date else '', reverse=True)
    return envois[:au_plus], comptes, indisponibles


@router.get('/envois/recents')
async def envois_recents(reponse: Response, session: AsyncSession = Depends(get_session)) -> dict[str, Any]:
    """Les derniers mails envoyés, pour choisir celui dont on attend la réponse."""
    reponse.headers['Cache-Control'] = 'no-store'
    envois, comptes, indisponibles = await _derniers_envois(session)
    return {
        'branche': bool(comptes), 'envois': [_resume_envoi(dto, compte) for dto, compte in envois],
        'indisponibles': indisponibles,
    }


@router.get('/suivis')
async def lister_les_suivis(reponse: Response, session: AsyncSession = Depends(get_session)) -> list[dict[str, Any]]:
    reponse.headers['Cache-Control'] = 'no-store'
    base = select(EmailFollowUp).where(col(EmailFollowUp.attend_reponse).is_(True))
    en_cours = (await session.execute(
        base.where(col(EmailFollowUp.status) == 'pending').order_by(col(EmailFollowUp.due_date)),
    )).scalars().all()
    termines = (await session.execute(
        base.where(col(EmailFollowUp.status) == 'done').order_by(col(EmailFollowUp.verifie_le).desc())
        .limit(TERMINES_MONTRES),
    )).scalars().all()
    return [_resume_suivi(s, await session.get(EmailMessage, s.email_message_id)) for s in (*en_cours, *termines)]


@router.post('/suivis')
async def suivre_une_reponse(demande: DemandeSuivi, session: AsyncSession = Depends(get_session)) -> dict[str, Any]:
    """Un seul suivi par mail : redemander change la date."""
    echeance = _echeance_a_venir(demande.echeance)
    if await session.get(EmailAccount, demande.account_id) is None:
        raise HTTPException(404, 'Ce compte n’est plus branché.')
    message = await lire_message_cache(session, demande.account_id, demande.message_id)
    if message is None:
        # Le mail vient de la liste des derniers envois, pas encore gardée ici.
        try:
            provider = await _ouvrir()(demande.account_id, session)
            dto = await provider.entetes_du_message(demande.message_id)
        except Exception as exc:
            logger.info('Mail à suivre illisible (%s)', type(exc).__name__)
            raise HTTPException(502, 'Je n’ai pas retrouvé ce mail dans ta boîte. Réessaie.') from None
        message = await _garder_en_cache(session, dto, demande.account_id)
    if not suivi_reponses.destinataires_du(message):
        raise HTTPException(422, 'Ce mail n’a pas de destinataire à suivre.')
    suivi = (await session.execute(select(EmailFollowUp).where(
        col(EmailFollowUp.email_message_id) == message.id, col(EmailFollowUp.attend_reponse).is_(True),
        col(EmailFollowUp.status) == 'pending',
    ))).scalars().first()
    if suivi is None:
        from app.routers.email import get_crm_contact_by_email

        destinataires = suivi_reponses.destinataires_du(message)
        contact = await get_crm_contact_by_email(session, destinataires[0]) if len(destinataires) == 1 else None
        suivi = EmailFollowUp(
            email_message_id=message.id, attend_reponse=True, contact_id=contact.id if contact else None,
            due_date=echeance,
        )
    suivi.due_date = echeance
    suivi.message_rfc = demande.message_rfc or suivi.message_rfc
    suivi.issue = suivi.issue_detail = suivi.verifie_le = None
    session.add(suivi)
    if demande.carte_message_id:
        await programmations.lier_la_carte(session, demande.carte_message_id, suivi.id, type_carte='suivi')
    await session.commit()
    await session.refresh(suivi)
    return _resume_suivi(suivi, message)


async def _suivi(session: AsyncSession, identifiant: str) -> tuple[EmailFollowUp, EmailMessage | None]:
    suivi = await session.get(EmailFollowUp, identifiant)
    if suivi is None or not suivi.attend_reponse:
        raise HTTPException(404, 'Ce suivi n’existe plus.')
    return suivi, await session.get(EmailMessage, suivi.email_message_id)


@router.put('/suivis/{suivi_id}')
async def reporter_un_suivi(
    suivi_id: str, demande: DemandeReport, session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    suivi, message = await _suivi(session, suivi_id)
    suivi.due_date = _echeance_a_venir(demande.echeance)
    suivi.status = 'pending'
    suivi.issue = suivi.issue_detail = suivi.verifie_le = None
    session.add(suivi)
    await session.commit()
    return _resume_suivi(suivi, message)


@router.delete('/suivis/{suivi_id}')
async def arreter_un_suivi(suivi_id: str, session: AsyncSession = Depends(get_session)) -> dict[str, bool]:
    suivi, _ = await _suivi(session, suivi_id)
    suivi.status = 'cancelled'
    session.add(suivi)
    await session.commit()
    return {'arrete': True}


@router.post('/suivis/{suivi_id}/relance')
async def preparer_la_relance(
    suivi_id: str, reponse: Response, session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """La relance est un brouillon local, relu dans la Rédaction. Une réponse arrivée entre-temps l'annule."""
    reponse.headers['Cache-Control'] = 'no-store'
    generation = generation_des_donnees()
    suivi, message = await _suivi(session, suivi_id)
    if message is None:
        raise HTTPException(409, 'La boîte de ce mail n’est plus branchée.')
    constat, corps_original = None, None
    try:
        constat = await suivi_reponses.regarder_la_boite(session, suivi, _ouvrir())
        # Le texte d'origine est un confort : son absence n'efface pas le constat.
        provider = await _ouvrir()(message.account_id, session)
        corps_original = (await provider.get_message(identifiant_fournisseur(message))).body_plain
    except Exception as exc:
        logger.info('Relance préparée sans relire toute la boîte (%s)', type(exc).__name__)
    await session.rollback()
    await session.execute(text('BEGIN IMMEDIATE'))
    courrier_en_attente.autoriser_les_ecritures(generation)
    suivi, message = await _suivi(session, suivi_id)
    if message is None or await session.get(EmailAccount, message.account_id) is None:
        raise HTTPException(409, 'La boîte de ce mail n’est plus branchée.')
    if constat is not None:
        suivi_reponses.noter_le_constat(suivi, constat)
        session.add(suivi)
        if constat.issue == suivi_reponses.REPONDU:
            await session.commit()
            raise HTTPException(409, constat.detail or 'Une réponse est arrivée. La relance n’est plus utile.')
    compte = await session.get(EmailAccount, message.account_id)
    assert compte is not None
    brouillon = await courrier_en_attente.preparer_brouillon_du_suivi(
        session, suivi, message, compte, corps_original,
    )
    await session.commit()
    a_relire: dict[str, Any] = courrier_en_attente.resume_brouillon(brouillon)
    return a_relire



async def dernier_envoi_a(
    session: AsyncSession, destinataire: str, *, compte_id: str | None = None,
    apercu: bool = False, attendu: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Le dernier mail envoyé à cette personne, reconnue à son adresse ou au nom de sa fiche.

    Cent envois relus, pas huit : après un mot à tous ses clients, la question posée la veille passait pour jamais envoyée (passe 10).
    Une boîte illisible se dit, elle ne vaut pas « aucun mail ».
    """
    from app.models.entities import Contact

    voulu = destinataire.strip().casefold()
    adresses = {voulu} if '@' in voulu else set()
    mots = suivi_reponses.mots_du_nom(destinataire)
    if not adresses and not mots:
        return None
    if not adresses:
        for fiche in (await session.execute(select(Contact).where(col(Contact.email).is_not(None)))).scalars():
            nom = suivi_reponses.mots_du_nom(f'{fiche.first_name or ""} {fiche.last_name or ""} {fiche.company or ""}')
            if all(mot in nom for mot in mots):
                adresses.add((fiche.email or '').strip().casefold())
    envois, _, indisponibles = await _derniers_envois(session, 100, compte_id)
    if not adresses:
        adresses = {adresse.casefold() for dto, _ in envois for adresse in dto.to_emails
                    if suivi_reponses.nomme(adresse, mots)}
    if len(adresses) > 1:
        raise HTTPException(409, 'Plusieurs adresses correspondent à ce nom. Précise le destinataire du mail à surveiller.')
    for dto, compte in envois:
        if adresses.intersection(adresse.casefold() for adresse in dto.to_emails):
            envoi = _resume_envoi(dto, compte)
            # Une carte périmée ne doit même pas prendre le verrou d'écriture du cache.
            if attendu is not None and envoi != attendu:
                raise HTTPException(409, 'Le dernier mail a changé. Rien n’est surveillé. Demande une nouvelle carte.')
            if not apercu:
                message = await _garder_en_cache(session, dto, compte.id)
                if (suivi_reponses.destinataires_du(message) != dto.to_emails
                        or (message.subject or 'Sans objet') != (dto.subject or 'Sans objet')):
                    raise HTTPException(409, 'Le mail retrouvé ne correspond plus à celui de la boîte. Rien n’est surveillé.')
            return envoi
    if indisponibles:
        raise HTTPException(503, f"Je n'ai pas pu lire {', '.join(indisponibles)} : je ne sais pas si ce mail est parti. Rien n'est surveillé.")
    return None
