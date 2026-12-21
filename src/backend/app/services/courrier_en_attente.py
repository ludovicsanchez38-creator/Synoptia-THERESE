"""Relève en lecture seule et suivi local des courriers restés sans réponse."""

import asyncio
import json
import logging
import re
from collections import defaultdict
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from typing import Any
from weakref import WeakValueDictionary

from app.models.database import chiffrement_base_actif
from app.models.entities import EmailAccount, EmailFollowUp, EmailMessage, Preference
from app.models.schemas import adresse_unique_valide
from app.services.civil_time import heure_en_clair, heure_locale, jour_en_clair
from app.services.email.base_provider import EmailMessageDTO, EmailProvider
from app.services.email_cache import inserer_message_par_compte
from app.services.maintenance import maintenance_mode
from app.services.memory_tools import ecritures_de_fond_suspendues, generation_des_donnees
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator
from sqlalchemy import delete
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import col, select

logger = logging.getLogger(__name__)
CLE_REGLAGES = 'courrier_en_attente.reglages'
PREFIXE_TRAITE = 'courrier_en_attente.traite.'
PREFIXE_BROUILLON = 'relance-locale:'
LIMITE_PAR_DOSSIER = 50
HORIZON_JOURS = 90
_ID_RFC = re.compile(r'<([^<>\s]+@[^<>\s]+)>')
_REPONSE = re.compile(r'^\s*(?:(?:re|aw|sv)\s*:\s*)+', re.IGNORECASE)
_VERROUS_BROUILLON: WeakValueDictionary[str, asyncio.Lock] = WeakValueDictionary()
OuvrirProvider = Callable[[str, AsyncSession], Awaitable[EmailProvider]]


class ReglagesCourrierEnAttente(BaseModel):
    model_config = ConfigDict(extra='forbid')

    actif: bool = False
    delai_jours: int = Field(default=3, ge=1, le=30)
    heure: str = Field(default='09:00', pattern=r'^(?:[01][0-9]|2[0-3]):[0-5][0-9]$')
    alias: list[str] = Field(default_factory=list, max_length=30)

    @field_validator('alias')
    @classmethod
    def valider_alias(cls, valeurs: list[str]) -> list[str]:
        adresses = list(dict.fromkeys(valeur.strip().casefold() for valeur in valeurs))
        if any(len(adresse) > 254 or not adresse_unique_valide(adresse) for adresse in adresses):
            raise ValueError('Saisis une adresse valide par alias.')
        return adresses


async def lire_reglages(session: AsyncSession) -> ReglagesCourrierEnAttente:
    valeur = await session.scalar(select(col(Preference.value)).where(col(Preference.key) == CLE_REGLAGES))
    if valeur:
        try:
            return ReglagesCourrierEnAttente.model_validate_json(valeur)
        except ValidationError:
            logger.warning('Paramètres du rendez-vous courrier illisibles')
    return ReglagesCourrierEnAttente()


async def enregistrer_reglages(session: AsyncSession, reglages: ReglagesCourrierEnAttente) -> None:
    requete = insert(Preference).values(key=CLE_REGLAGES, value=reglages.model_dump_json(), category='courrier')
    await session.execute(requete.on_conflict_do_update(
        index_elements=['key'], set_={'value': requete.excluded.value, 'updated_at': datetime.now(UTC)},
    ))


def _identifiants(valeur: str | None) -> tuple[str, ...]:
    if not valeur:
        return ()
    ids = _ID_RFC.findall(valeur)
    if not ids and adresse_unique_valide(valeur):
        ids = [valeur]
    return tuple(identifiant.casefold() for identifiant in ids[:20])


def _adresse(valeur: str) -> str:
    return valeur.strip().casefold()


@dataclass(frozen=True)
class Courrier:
    dto: EmailMessageDTO
    compte_id: str
    compte: str
    date: datetime
    envoye: bool
    correspondants: frozenset[str]
    message_rfc: str | None
    parents: frozenset[str]

    @property
    def id(self) -> str:
        # Sans Message-ID, l'UID IMAP peut être réutilisé après UIDVALIDITY.
        identite = self.message_rfc or (self.dto.id, self.date.isoformat(), self.dto.from_email, self.dto.subject)
        octets = json.dumps((self.compte_id, self.envoye, identite), ensure_ascii=False).encode()
        return sha256(octets).hexdigest()

    @property
    def identifiant_rfc_exact(self) -> str | None:
        """Le Message-ID tel que reçu : la comparaison le met en minuscules, un en-tête de réponse non."""
        trouve = _ID_RFC.search(self.dto.message_id or '')
        return trouve[1] if trouve else None

    @property
    def cles_de_fil(self) -> tuple[str, ...]:
        cles = tuple(f'rfc:{identifiant}' for identifiant in sorted(self.parents))
        if self.message_rfc:
            cles += (f'rfc:{self.message_rfc}',)
        if self.dto.thread_id:
            cles += (f'fil:{self.compte_id}:{self.dto.thread_id}',)
        return cles or (f'message:{self.compte_id}:{self.dto.id}',)

    def resume(self) -> dict[str, Any]:
        return {
            'id': self.id, 'compte_id': self.compte_id, 'compte': self.compte,
            'message_id': self.dto.id, 'objet': self.dto.subject or 'Sans objet',
            'correspondants': sorted(self.correspondants), 'date': self.date,
        }


def _courriers(
    boite: EmailAccount, messages: Iterable[EmailMessageDTO], propres: set[str],
    depuis: datetime, maintenant: datetime, *, envoye: bool,
) -> Iterable[Courrier]:
    for dto in messages:
        if dto.is_draft or dto.automatique or dto.date is None:
            continue
        date = dto.date.replace(tzinfo=UTC) if dto.date.tzinfo is None else dto.date.astimezone(UTC)
        if not depuis <= date <= maintenant:
            continue
        expediteur = _adresse(dto.from_email)
        sortant = envoye or expediteur in propres
        adresses = [*dto.to_emails, *dto.cc_emails] if sortant else [expediteur]
        correspondants = frozenset(_adresse(a) for a in adresses if adresse_unique_valide(a)) - propres
        if not correspondants:
            continue
        message_rfc = next(iter(_identifiants(dto.message_id)), None)
        yield Courrier(
            dto, boite.id, boite.email, date, sortant, correspondants, message_rfc,
            frozenset(_identifiants(dto.in_reply_to) + _identifiants(dto.references)),
        )


def _traiter_fils(courriers: list[Courrier]) -> list[Courrier]:
    racines: dict[str, str] = {}

    def racine(cle: str) -> str:
        chemin = []
        while cle in racines:
            chemin.append(cle)
            cle = racines[cle]
        for precedente in chemin:
            racines[precedente] = cle
        return cle

    for courrier in courriers:
        premiere, *suite = courrier.cles_de_fil
        for autre in suite:
            debut, fin = racine(premiere), racine(autre)
            if debut != fin:
                racines[fin] = debut

    attente: dict[str, list[Courrier]] = defaultdict(list)
    deja_vus: set[tuple[str | None, bool, frozenset[str]]] = set()
    for courant in sorted(courriers, key=lambda ligne: ligne.date):
        empreinte = (courant.message_rfc, courant.envoye, courant.correspondants)
        if courant.message_rfc:
            if empreinte in deja_vus:
                continue
            deja_vus.add(empreinte)
        fil = attente[racine(courant.cles_de_fil[0])]
        # Certains serveurs datent à la seconde. La référence conserve l'ordre
        # causal quand le parent et sa réponse ont reçu la même date.
        if courant.message_rfc and any(courant.message_rfc in ancien.parents for ancien in fil):
            continue
        fil[:] = [
            ancien for ancien in fil
            if not (courant.correspondants & ancien.correspondants
                    or (courant.envoye != ancien.envoye and ancien.message_rfc in courant.parents))
        ]
        fil.append(courant)
    return [courrier for fil in attente.values() for courrier in fil]


@dataclass
class Releve:
    envoyes: list[Courrier]
    recus: list[Courrier]
    comptes_incomplets: list[str]
    comptes_indisponibles: list[str]

    def resume(self) -> dict[str, Any]:
        return {
            'envoyes': [courrier.resume() for courrier in self.envoyes],
            'recus': [courrier.resume() for courrier in self.recus],
            'comptes_incomplets': self.comptes_incomplets,
            'comptes_indisponibles': self.comptes_indisponibles,
            'limite_par_dossier': LIMITE_PAR_DOSSIER, 'horizon_jours': HORIZON_JOURS,
        }


def autoriser_les_ecritures(generation: int) -> None:
    if generation != generation_des_donnees() or ecritures_de_fond_suspendues() or maintenance_mode.active:
        raise HTTPException(503, 'Une opération sur tes données est en cours. Réessaie ensuite.')


def verrou_brouillon(identifiant: str) -> asyncio.Lock:
    return _VERROUS_BROUILLON.setdefault(identifiant, asyncio.Lock())


async def relever(
    session: AsyncSession, ouvrir: OuvrirProvider, generation: int, *, forcer: bool = False,
) -> Releve:
    """`forcer` : relève demandée autrement que par le rendez-vous courrier (point du jour, 0.93)."""
    releve = Releve([], [], [], [])
    reglages = await lire_reglages(session)
    if not reglages.actif and not forcer:
        return releve
    autoriser_les_ecritures(generation)
    maintenant = datetime.now(UTC)
    depuis = maintenant - timedelta(days=HORIZON_JOURS)
    comptes = (await session.execute(select(EmailAccount).order_by(col(EmailAccount.email)))).scalars().all()
    adresses = {_adresse(compte.email) for compte in comptes} | set(reglages.alias)
    tout: list[Courrier] = []
    for compte in comptes:
        autoriser_les_ecritures(generation)
        if await lire_reglages(session) != reglages:
            raise HTTPException(409, 'Les paramètres ont changé. Actualise les mails en attente.')
        try:
            async with asyncio.timeout(30):
                provider = await ouvrir(compte.id, session)
                recus, envoyes, partiel = await provider.lire_en_tetes_suivi(LIMITE_PAR_DOSSIER, depuis)
        except Exception as exc:
            logger.info('Relève du courrier indisponible (%s, %s)', compte.provider, type(exc).__name__)
            releve.comptes_indisponibles.append(compte.email)
            continue
        if partiel:
            releve.comptes_incomplets.append(compte.email)
        tout.extend(_courriers(compte, envoyes, adresses, depuis, maintenant, envoye=True))
        tout.extend(_courriers(compte, recus, adresses, depuis, maintenant, envoye=False))

    autoriser_les_ecritures(generation)
    if await lire_reglages(session) != reglages:
        raise HTTPException(409, 'Les paramètres ont changé. Actualise les mails en attente.')
    traites = set((await session.execute(select(col(Preference.key)).where(
        col(Preference.key).startswith(PREFIXE_TRAITE), col(Preference.updated_at) >= depuis,
    ))).scalars())
    avant_delai = maintenant - timedelta(days=reglages.delai_jours)
    for courrier in sorted(_traiter_fils(tout), key=lambda ligne: ligne.date, reverse=True):
        if PREFIXE_TRAITE + courrier.id in traites:
            continue
        if not courrier.envoye:
            releve.recus.append(courrier)
        elif courrier.date <= avant_delai:
            releve.envoyes.append(courrier)
    return releve


async def traiter(session: AsyncSession, identifiant: str) -> None:
    requete = insert(Preference).values(key=PREFIXE_TRAITE + identifiant, value='true', category='courrier')
    await session.execute(requete.on_conflict_do_nothing(index_elements=['key']))
    await session.execute(delete(Preference).where(
        col(Preference.key).startswith(PREFIXE_TRAITE),
        col(Preference.updated_at) < datetime.now(UTC) - timedelta(days=HORIZON_JOURS),
    ))


async def preparer_brouillon(session: AsyncSession, courrier: Courrier, contact_id: str | None) -> EmailMessage:
    if not chiffrement_base_actif():
        raise HTTPException(503, 'Le stockage chiffré des brouillons est indisponible.')
    if not courrier.envoye and courrier.dto.reply_to_emails:
        destinataires = [a for a in courrier.dto.reply_to_emails if adresse_unique_valide(a)]
    else:
        destinataires = sorted(courrier.correspondants)
    if not destinataires:
        raise HTTPException(422, 'Ce message ne donne pas d’adresse à laquelle répondre.')
    # Un seul brouillon par courrier, y compris si un clic est répété ou rejoué.
    objet = ' '.join((courrier.dto.subject or 'Message sans objet').split())
    titre = objet if _REPONSE.match(objet) else f'Re: {objet}'
    corps = texte_de_relance(objet, courrier.date)
    if not courrier.envoye:
        corps = 'Bonjour,\n\nMerci pour votre message.\n\nCordialement,'
    maintenant = datetime.now(UTC)
    return await inserer_message_par_compte(session, EmailMessage(
        id=PREFIXE_BROUILLON + courrier.id, account_id=courrier.compte_id,
        thread_id=courrier.dto.thread_id or courrier.dto.id, from_email=courrier.compte,
        subject=titre, to_emails=json.dumps(destinataires), labels='["DRAFT"]', is_draft=True,
        is_read=True, body_plain=corps, date=maintenant, internal_date=maintenant, contact_id=contact_id,
        in_reply_to=f'<{identifiant}>' if (identifiant := courrier.identifiant_rfc_exact) else None,
    ))


def identifiant_brouillon_du_suivi(suivi_id: str) -> str:
    return PREFIXE_BROUILLON + sha256(f'suivi:{suivi_id}'.encode()).hexdigest()


def texte_de_relance(objet: str, envoye_le: datetime | None, nom: str | None = None) -> str:
    """Une relance courte qui rappelle de quoi il s'agit ; la personne la relit et la change."""
    local = heure_locale(envoye_le)
    quand = f' du {jour_en_clair(local)}' if local else ''
    return (
        f'Bonjour,\n\nJe reviens vers vous au sujet de mon message{quand}, « {objet} ». '
        'Avez-vous pu en prendre connaissance ?\n\nJe reste à votre disposition.\n\nCordialement,'
        + (f'\n{nom}' if nom else '')
    )


def citer_l_original(corps: str | None, envoye_le: datetime | None, expediteur: str) -> str:
    texte = (corps or '').strip()
    if not texte:
        return ''
    local = heure_locale(envoye_le)
    entete = f'Le {jour_en_clair(local)} à {heure_en_clair(local)}, {expediteur} a écrit :' if local else f'{expediteur} a écrit :'
    lignes = texte[:4000].splitlines()
    return '\n\n\n' + entete + '\n' + '\n'.join(f'> {ligne}' for ligne in lignes)


async def preparer_brouillon_du_suivi(
    session: AsyncSession, suivi: EmailFollowUp, message: EmailMessage, compte: EmailAccount,
    corps_original: str | None = None,
) -> EmailMessage:
    """Le brouillon local d'une relance demandée sur un mail précis (0.93). Un seul par suivi."""
    if not chiffrement_base_actif():
        raise HTTPException(503, 'Le stockage chiffré des brouillons est indisponible.')
    from app.services.user_profile import get_cached_profile

    objet = ' '.join((message.subject or 'Message sans objet').split())
    profil = get_cached_profile()
    # Une signature du compte s'ajoute déjà à l'envoi : ne pas signer deux fois.
    nom = profil.name if profil and profil.name and not compte.signature_html else None
    corps = texte_de_relance(objet, message.date, nom) + citer_l_original(corps_original, message.date, compte.email)
    maintenant = datetime.now(UTC)
    return await inserer_message_par_compte(session, EmailMessage(
        id=identifiant_brouillon_du_suivi(suivi.id), account_id=compte.id, thread_id=message.thread_id,
        from_email=compte.email, subject=objet if _REPONSE.match(objet) else f'Re: {objet}',
        to_emails=message.to_emails, cc_emails=message.cc_emails, labels='["DRAFT"]', is_draft=True, is_read=True,
        body_plain=corps, date=maintenant, internal_date=maintenant, contact_id=suivi.contact_id,
        in_reply_to=suivi.message_rfc,
    ))


def resume_brouillon(message: EmailMessage) -> dict[str, Any]:
    return {
        'id': message.id, 'account_id': message.account_id, 'subject': message.subject or '',
        'to_emails': json.loads(message.to_emails), 'cc_emails': json.loads(message.cc_emails or '[]'),
        'bcc_emails': json.loads(message.bcc_emails or '[]'),
        'body_plain': message.body_plain, 'body_html': message.body_html,
    }
