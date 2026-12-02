"""Pont local du Bot et gestion du jeton depuis l’application de bureau."""

import secrets
import unicodedata
from datetime import datetime, time
from typing import Annotated, Any, get_args

from app.models import database
from app.models.database import get_session
from app.models.entities import BrouillonCourrielLocal, Calendar, Contact, Task
from app.services.integration_bot import (
    GESTION_BOT,
    PORTEES_LECTURE,
    PREFIXE_BOT,
    ErreurBot,
    IntegrationBot,
    PorteeBot,
    authentifier_bot,
    delivrer_jeton,
    enregistrer_integration,
    identifiant_valide,
    lire_identifiant_profil,
    lire_integration,
)
from app.services.memory_tools import CONSIGNE_DE_LECTURE, _fold, fiche_selon_le_contrat
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import AfterValidator, BaseModel, ConfigDict, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import col, select
from sqlmodel.sql.expression import SelectOfScalar

from ..services.agenda_bot import ResultatAgenda, identifiant_calendrier_bot, lire_agenda_accorde
from ..services.brouillons_courriel_locaux import ContenuBrouillonCourrielLocal
from ..services.ecritures_bot import (
    DateCivile,
    EcritureContact,
    RecuEcriture,
    TitreBot,
    ecrire_avec_recu,
    verifier_corps,
    verifier_ligne,
    verifier_multiligne,
)
from ..services.notes_crm import NoteDatee, enregistrer_note_datee

router = APIRouter(prefix=PREFIXE_BOT, tags=["THÉRÈSE Bot"])
gestion = APIRouter(prefix=GESTION_BOT, tags=["Intégration Bot"])
Session = Annotated[AsyncSession, Depends(get_session)]


class DemandeIntegration(BaseModel):
    model_config = ConfigDict(extra="forbid")
    portees: list[PorteeBot] = Field(min_length=1, max_length=len(get_args(PorteeBot)))
    calendriers: list[Annotated[str, Field(min_length=1, max_length=512), AfterValidator(verifier_ligne)]] = Field(
        default_factory=list, max_length=50,
    )
    separer_jetons: bool = False


class EtatIntegration(BaseModel):
    id: str | None = None
    actif: bool = False
    portees: list[PorteeBot] = Field(default_factory=list)
    calendriers: list[str] = Field(default_factory=list)
    jetons_separes: bool = False


class NouvelleIntegration(EtatIntegration):
    jeton: str
    jeton_lecture: str | None = None


@gestion.get("")
async def etat_integration(session: Session) -> EtatIntegration:
    integration = lire_integration(await lire_identifiant_profil(session))
    if integration is None:
        return EtatIntegration()
    return EtatIntegration(
        id=integration.id, actif=bool(integration.empreinte),
        portees=integration.portees, calendriers=integration.calendriers,
        jetons_separes=bool(integration.empreinte_lecture),
    )


async def _profil_requis(session: AsyncSession) -> str:
    profil_id: str | None = await lire_identifiant_profil(session)
    if profil_id is None:
        raise ErreurBot(409, "PROFIL_REQUIS", "Enregistre ton profil avant de créer un accès pour le Bot.")
    return profil_id


def _delivrer_acces(
    reponse: Response, profil_id: str, actuelle: IntegrationBot | None,
    portees: list[PorteeBot], calendriers: tuple[str, ...], *, separer_jetons: bool,
) -> NouvelleIntegration:
    jeton_lecture = secrets.token_urlsafe(32) if separer_jetons else None
    integration, jeton = delivrer_jeton(profil_id, actuelle, portees, calendriers, jeton_lecture=jeton_lecture)
    reponse.headers["Cache-Control"] = "no-store"
    return NouvelleIntegration(
        id=integration.id, actif=True, portees=integration.portees, calendriers=integration.calendriers,
        jetons_separes=separer_jetons, jeton=jeton, jeton_lecture=jeton_lecture,
    )


@gestion.post("", status_code=201, response_model_exclude_none=True)
async def creer_integration(
    demande: DemandeIntegration, reponse: Response, session: Session,
) -> NouvelleIntegration:
    await session.execute(text("BEGIN IMMEDIATE"))
    profil_id = await _profil_requis(session)
    actuelle = lire_integration(profil_id)
    if actuelle and actuelle.empreinte:
        raise ErreurBot(409, "INTEGRATION_ACTIVE", "Un accès est déjà actif. Renouvelle ou révoque son jeton.")
    if demande.separer_jetons:
        portees = set(demande.portees)
        if not (portees & PORTEES_LECTURE and portees - PORTEES_LECTURE):
            raise ErreurBot(422, "CHAMPS_INVALIDES", "Choisis au moins un accès de lecture et un accès d’écriture.")
    if ("agenda:lire" in demande.portees) != bool(demande.calendriers):
        raise ErreurBot(422, "CHAMPS_INVALIDES", "Choisis les calendriers à partager avec le Bot.")
    if demande.calendriers:
        ids = await session.scalars(select(col(Calendar.id)).where(col(Calendar.id).in_(demande.calendriers)))
        if set(ids) != set(demande.calendriers):
            raise ErreurBot(404, "CALENDRIER_INTROUVABLE", "Un calendrier sélectionné est introuvable.")
    calendriers = tuple(identifiant_calendrier_bot(id) for id in demande.calendriers)
    return _delivrer_acces(
        reponse, profil_id, actuelle, demande.portees, calendriers, separer_jetons=demande.separer_jetons,
    )


@gestion.post("/renouveler", response_model_exclude_none=True)
async def renouveler_integration(reponse: Response, session: Session) -> NouvelleIntegration:
    await session.execute(text("BEGIN IMMEDIATE"))
    profil_id = await _profil_requis(session)
    actuelle = lire_integration(profil_id)
    if actuelle is None or actuelle.empreinte is None:
        raise ErreurBot(404, "INTEGRATION_INACTIVE", "Aucun accès actif à renouveler.")
    return _delivrer_acces(
        reponse, profil_id, actuelle, actuelle.portees, tuple(actuelle.calendriers),
        separer_jetons=bool(actuelle.empreinte_lecture),
    )


@gestion.delete("")
async def revoquer_integration(session: Session) -> EtatIntegration:
    await session.execute(text("BEGIN IMMEDIATE"))
    actuelle = lire_integration(await lire_identifiant_profil(session))
    if actuelle and actuelle.empreinte:
        enregistrer_integration(actuelle.model_copy(update={"empreinte": None, "empreinte_lecture": None}))
    return EtatIntegration(id=actuelle.id if actuelle else None)


class IdentiteContact(BaseModel):
    id: str
    nom: str
    societe: str | None
    email: str | None


class ResultatContacts(BaseModel):
    contacts: list[IdentiteContact]
    tronque: bool


class FicheContact(IdentiteContact):
    etat_courant: dict[str, Any] | None
    traces: list[dict[str, Any]]
    consigne: str


async def _lecture_contacts(request: Request, session: Session) -> IntegrationBot:
    return await authentifier_bot(request, session, "contacts:lire")


LectureContacts = Annotated[IntegrationBot, Depends(_lecture_contacts)]


async def _lecture_agenda(request: Request, session: Session) -> IntegrationBot:
    return await authentifier_bot(request, session, "agenda:lire")


@router.get("/agenda")
async def lire_agenda(
    debut: DateCivile, fin: DateCivile, session: Session,
    autorisation: Annotated[IntegrationBot, Depends(_lecture_agenda)],
) -> ResultatAgenda:
    if not 1 <= (fin - debut).days <= 7:
        raise ErreurBot(422, "CHAMPS_INVALIDES", "Choisis une période d’un à sept jours.")
    return await lire_agenda_accorde(session, autorisation.calendriers, debut, fin)


def _carnet_general() -> SelectOfScalar[Contact]:
    return select(Contact).where(col(Contact.scope) == "global", col(Contact.scope_id).is_(None))


def _identite(contact: Contact) -> IdentiteContact:
    return IdentiteContact(id=contact.id, nom=contact.display_name, societe=contact.company, email=contact.email)


@router.get("/contacts")
async def rechercher_contacts(
    session: Session,
    _autorisation: LectureContacts,
    q: Annotated[str, Query(min_length=2, max_length=120)],
    limit: Annotated[int, Query(ge=1, le=10)] = 5,
) -> ResultatContacts:
    terme = _fold(q.strip().casefold())
    if len(terme) < 2 or any(unicodedata.category(caractere) == "Cc" for caractere in q):
        raise ErreurBot(422, "CHAMPS_INVALIDES", "La demande contient des champs invalides.")

    resultat = await session.stream(_carnet_general().order_by(col(Contact.id)).execution_options(yield_per=100))
    contacts = []
    try:
        async for contact in resultat.scalars():
            if not identifiant_valide(contact.id):
                continue
            nom = " ".join(partie for partie in (contact.first_name, contact.last_name) if partie)
            champs = (nom, contact.company, contact.email)
            if any(terme in _fold(champ.casefold()) for champ in champs if champ):
                contacts.append(_identite(contact))
                if len(contacts) > limit:
                    break
    finally:
        await resultat.close()
    return ResultatContacts(contacts=contacts[:limit], tronque=len(contacts) > limit)


@router.get("/contacts/{id}")
async def lire_contact(id: str, session: Session, _autorisation: LectureContacts) -> FicheContact:
    if not identifiant_valide(id):
        raise ErreurBot(422, "CHAMPS_INVALIDES", "La demande contient des champs invalides.")
    contact = await _contact_autorise(session, id)
    fiche = await fiche_selon_le_contrat(contact, session, carnet_general=True)
    return FicheContact(
        **_identite(contact).model_dump(), etat_courant=fiche["etat_courant"],
        traces=[{k: v for k, v in trace.items() if k != "remplacee_par"} for trace in fiche["traces"]],
        consigne=CONSIGNE_DE_LECTURE,
    )


async def _contact_autorise(session: AsyncSession, id: str) -> Contact:
    resultat = await session.execute(_carnet_general().where(col(Contact.id) == id))
    contact = resultat.scalar_one_or_none()
    if contact is None:
        raise ErreurBot(404, "CONTACT_INTROUVABLE", "Le contact est introuvable.")
    return contact


class DemandeTache(EcritureContact):
    titre: TitreBot
    description: Annotated[str, Field(max_length=1200), AfterValidator(verifier_multiligne)] | None = None
    echeance: DateCivile | None = None


@router.post("/taches", status_code=201)
async def creer_tache(
    demande: DemandeTache, request: Request, reponse: Response, session: Session,
) -> RecuEcriture:
    async def muter(transaction: AsyncSession) -> tuple[str, datetime]:
        await _contact_autorise(transaction, demande.contact_id)
        tache = Task(
            title=demande.titre,
            description=demande.description,
            contact_id=demande.contact_id,
            due_date=datetime.combine(demande.echeance, time.min) if demande.echeance else None,
        )
        transaction.add(tache)
        return tache.id, tache.created_at

    return await ecrire_avec_recu(
        request, reponse, session, "taches:creer", demande, "Création de tâche par THÉRÈSE Bot", muter,
    )


EtapeNote = Annotated[str, Field(min_length=1, max_length=300), AfterValidator(verifier_ligne)]


class DemandeNote(EcritureContact):
    date: DateCivile
    titre: TitreBot
    texte: Annotated[str, Field(min_length=1, max_length=1200), AfterValidator(verifier_corps)]
    prochaines_etapes: list[EtapeNote] = Field(default_factory=list, max_length=10)


@router.post("/notes", status_code=201)
async def creer_note(
    demande: DemandeNote, request: Request, reponse: Response, session: Session,
) -> RecuEcriture:
    async def muter(transaction: AsyncSession) -> tuple[str, datetime]:
        await _contact_autorise(transaction, demande.contact_id)
        try:
            note = await enregistrer_note_datee(transaction, NoteDatee(
                fiche_id=demande.contact_id,
                date=demande.date,
                titre=demande.titre,
                texte=demande.texte,
                prochaines_etapes=demande.prochaines_etapes,
            ))
        except HTTPException as erreur:
            if erreur.status_code != 422:
                raise
            raise ErreurBot(
                422, "CHAMPS_INVALIDES", "La note contient une donnée qui ne peut pas être enregistrée.",
            ) from None
        return note.id, note.created_at

    return await ecrire_avec_recu(
        request, reponse, session, "notes:creer", demande, "Création de note par THÉRÈSE Bot", muter,
    )


class DemandeBrouillon(EcritureContact, ContenuBrouillonCourrielLocal):
    pass


@router.post("/brouillons", status_code=201)
async def creer_brouillon(
    demande: DemandeBrouillon, request: Request, reponse: Response, session: Session,
) -> RecuEcriture:
    async def muter(transaction: AsyncSession) -> tuple[str, datetime]:
        await _contact_autorise(transaction, demande.contact_id)
        if not database.chiffrement_base_actif():
            raise ErreurBot(503, "BOT_INDISPONIBLE", "Le stockage chiffré des brouillons est indisponible.")
        brouillon = BrouillonCourrielLocal(
            contact_id=demande.contact_id, destinataires=demande.destinataires, objet=demande.objet, texte=demande.texte,
        )
        transaction.add(brouillon)
        await transaction.flush()
        return brouillon.id, brouillon.created_at

    return await ecrire_avec_recu(
        request, reponse, session, "brouillons:creer", demande, "Création de brouillon par THÉRÈSE Bot", muter,
    )
