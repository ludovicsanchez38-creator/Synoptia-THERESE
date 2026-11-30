"""
THERESE v2 - CRM Router

REST API pour les features CRM (pipeline, scoring, activites, livrables, sync Google Sheets).
Phase 5 - CRM Features + Local First Export/Import
"""

import json
import logging
from base64 import b64decode, b64encode
from datetime import UTC, date, datetime, time
from hashlib import sha256
from pathlib import Path
from typing import Any, cast

from app.models.database import get_session
from app.models.entities import (
    Activity,
    CalendarEvent,
    Contact,
    Deliverable,
    EmailAccount,
    Preference,
    Project,
    Task,
)
from app.models.schemas import (
    ActiviteCreeeResponse,
    ActivityResponse,
    ContactResponse,
    ContactScoreUpdate,
    CreateActivityRequest,
    CreateCRMContactRequest,
    CreateDeliverableRequest,
    CRMImportErrorSchema,
    CRMImportPreviewSchema,
    CRMImportResultSchema,
    CRMSyncConfigRequest,
    CRMSyncConfigResponse,
    CRMSyncResponse,
    CRMSyncStatsResponse,
    DeliverableResponse,
    EtatContactApresActivite,
    UpdateContactStageRequest,
    UpdateDeliverableRequest,
)
from app.routers.odoo import router as odoo_router
from app.services.crm_export import CRMExportService, ExportFormat
from app.services.crm_import import CRMImportService, _sanitize_field
from app.services.crm_utils import (
    compute_total_synced,
    libelle_d_etape,
    new_sync_stats,
    update_last_sync_time,
    upsert_contact,
    upsert_deliverable_from_import,
    upsert_project,
    upsert_task,
)
from app.services.error_handler import message_pour_ecran
from app.services.illustrations_notes import (
    CLE_ILLUSTRATION,
    TAILLE_MAX_SOURCE,
    preparer_illustration,
)
from app.services.meeting_notes import liens
from app.services.notes_crm import (
    SaisieNoteRendezVous,
    enregistrer_note_datee,
    jour_chronologique_activite,
    metadonnees_note_datee,
)
from app.services.oauth import (
    GOOGLE_AUTH_URL,
    GOOGLE_TOKEN_URL,
    GSHEETS_SCOPES,
    RUNTIME_PORT,
    OAuthConfig,
    get_oauth_service,
)
from app.services.preparation_rendez_vous import PreparationRendezVous, lire_preparation_rendez_vous
from app.services.scoring import calculate_base_score, update_contact_score
from app.services.syntheses_rendez_vous import (
    DemandeSyntheseRendezVous,
    DestinationSyntheseRendezVous,
    SyntheseRendezVous,
    destination_synthese_rendez_vous,
    proposer_synthese_rendez_vous,
)
from app.services.transcriptions_rendez_vous import TAILLE_MAX_TRANSCRIPTION, lire_transcription
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import Response
from pydantic import UUID4, BaseModel, ValidationError
from sqlalchemy import case
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import col, func, select
from starlette.concurrency import run_in_threadpool

logger = logging.getLogger(__name__)


def _sanitize_row(row: dict) -> dict:
    """Sanitize all string values in an import row (SEC-017)."""
    sanitized = {}
    for key, value in row.items():
        sanitized[key] = _sanitize_field(value, key.lower()) if isinstance(value, str) else value
    return sanitized


def _signaler_ligne_invalide(stats: dict[str, Any], row: dict[str, Any], onglet: str, ligne: int) -> None:
    if any(value is not None and str(value).strip() for value in row.values()):
        stats["errors"].append(f"{onglet}, ligne {ligne} : identifiant manquant ou valeur invalide.")


router = APIRouter(tags=["crm"])
router.include_router(odoo_router)


# =============================================================================
# ACTIVITIES (Timeline)
# =============================================================================


def _activity_to_response(activity: Activity, extra: dict[str, Any] | None = None) -> ActivityResponse:
    """Convertit Activity entity en ActivityResponse schema."""
    if extra is None:
        extra = liens(activity.extra_data)
    note = metadonnees_note_datee(extra) if activity.type == 'note' else {}
    avec_illustration = activity.type == 'note' and isinstance(extra.get(CLE_ILLUSTRATION), str)
    extra_public = activity.extra_data
    if CLE_ILLUSTRATION in extra:
        extra_public = json.dumps({cle: valeur for cle, valeur in extra.items() if cle != CLE_ILLUSTRATION}, ensure_ascii=False)
    return ActivityResponse(
        id=activity.id,
        contact_id=activity.contact_id,
        project_id=activity.project_id,
        conversation_id=activity.conversation_id,
        execution_id=activity.execution_id,
        type=activity.type,
        title=activity.title,
        description=activity.description,
        extra_data=extra_public,
        statut=activity.statut,
        remplace_id=activity.remplace_id,
        date_metier=date.fromisoformat(note['date_metier']) if note else None,
        prochaines_etapes=note.get('prochaines_etapes'),
        avec_illustration=avec_illustration,
        # B-206 : passer le datetime, pas sa forme naïve. Le sérialiseur
        # `HorodatageUTC` lui rattache son fuseau (cf. schemas.py).
        created_at=activity.created_at,
    )


@router.get("/activities", response_model=list[ActivityResponse])
async def list_activities(
    contact_id: str | None = Query(None, description="Filtrer par contact"),
    type: str | None = Query(None, description="Filtrer par type"),
    meeting_notes: bool = Query(False),
    calendar_event_id: str | None = Query(None),
    calendar_id: str | None = Query(None),
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    session: AsyncSession = Depends(get_session),
):
    """
    Liste les activités avec pagination et filtres.
    """
    statement = select(Activity)

    # Filtres
    if contact_id:
        statement = statement.where(Activity.contact_id == contact_id)
    if type:
        statement = statement.where(Activity.type == type)

    extra_json = case((func.json_valid(col(Activity.extra_data)), col(Activity.extra_data)), else_='{}')
    if meeting_notes or calendar_event_id:
        statement = statement.where(col(Activity.type) == 'note', func.json_valid(col(Activity.extra_data)),
            func.json_extract(extra_json, '$.calendar_event_id').is_not(None),
            func.json_extract(extra_json, '$.calendar_id').is_not(None))
    if calendar_event_id:
        if not calendar_id:
            raise HTTPException(422, 'Le calendrier du rendez-vous est obligatoire.')
        statement = statement.where(func.json_extract(extra_json, '$.calendar_event_id') == calendar_event_id,
            func.json_extract(extra_json, '$.calendar_id') == calendar_id)
    # Ordre anti-chronologique
    statement = statement.order_by(
        jour_chronologique_activite().desc(), col(Activity.created_at).desc(), col(Activity.id),
    )

    # Pagination
    statement = statement.offset(skip).limit(limit)

    result = await session.execute(statement)
    activities = result.scalars().all()

    resultat = []
    for activity in activities:
        extra = liens(activity.extra_data)
        reponse = _activity_to_response(activity, extra)
        if activity.type == 'note' and extra.get('calendar_event_id') and extra.get('calendar_id'):
            event = await session.get(CalendarEvent, extra['calendar_event_id'])
            reponse.event_deleted = event is None or event.calendar_id != extra['calendar_id']
        resultat.append(reponse)
    return resultat


@router.post("/activities", response_model=ActiviteCreeeResponse)
async def create_activity(
    request: CreateActivityRequest,
    session: AsyncSession = Depends(get_session),
) -> ActiviteCreeeResponse:
    """
    Crée une nouvelle activité dans la timeline.
    """
    from app.models.database import get_session_context
    from app.services.memory_tools import _proteger_le_geste, generation_des_donnees

    generation = generation_des_donnees()
    async def geste() -> str:
        if generation != generation_des_donnees():
            raise HTTPException(409, 'Les données ont changé. Recharge Mémoire.')
        async with get_session_context() as courte:
            from sqlalchemy import text
            await courte.execute(text('BEGIN IMMEDIATE'))
            resultat = await _creer_activite(request, courte)
            return resultat.model_dump_json()
    resultat = json.loads(await _proteger_le_geste(geste()))
    if 'id' not in resultat:
        raise HTTPException(409, 'Une opération sur tes données est en cours. Réessaie ensuite.')
    return ActiviteCreeeResponse.model_validate(resultat)


async def _creer_activite(request: CreateActivityRequest, session: AsyncSession) -> ActiviteCreeeResponse:
    from app.services.action_journal import verifier_texte

    if request.type == 'agent_action':
        raise HTTPException(422, 'Le reçu d’une action est produit uniquement par son exécution.')
    from app.services.meeting_notes import verifier_evenement
    extra = liens(request.extra_data)
    if CLE_ILLUSTRATION in extra:
        raise HTTPException(422, 'Joins l’illustration depuis le formulaire de note datée.')
    projet_id = request.project_id
    if request.type == 'note' and ('calendar_event_id' in extra or 'calendar_id' in extra):
        event = await verifier_evenement(session, extra)
        if projet_id and projet_id != event.project_id:
            raise HTTPException(422, 'La note hérite du dossier du rendez-vous.')
        projet_id = event.project_id
        # Les deux références sont vérifiées, pas traitées comme de la prose.
        texte_extra = {k: v for k, v in extra.items() if k not in ('calendar_event_id', 'calendar_id')}
        verifier_texte(request.title, request.description, json.dumps(texte_extra))
        extra['meeting_note_v'] = 1
        request.extra_data = json.dumps(extra)
    else:
        verifier_texte(request.title, request.description, request.extra_data)
    contact = await session.get(Contact, request.contact_id) if request.contact_id else None
    if request.contact_id and not contact:
        raise HTTPException(404, 'Contact not found')
    if request.project_id and not await session.get(Project, request.project_id):
        raise HTTPException(404, 'Projet introuvable')
    if request.conversation_id:
        raise HTTPException(422, 'La provenance est réservée aux actions exécutées.')
    activity = Activity(contact_id=request.contact_id, project_id=projet_id,
        type=request.type, title=request.title, description=request.description, extra_data=request.extra_data)
    session.add(activity)
    etat_contact = None
    if contact:
        from app.services.relances import GESTES_QUI_SOLDENT, solder_la_relance
        contact.last_interaction = datetime.now(UTC)
        if request.type in GESTES_QUI_SOLDENT:
            solder_la_relance(contact)
        contact.updated_at = datetime.now(UTC)
        session.add(contact)
        if request.type in ['email', 'call', 'meeting']:
            await update_contact_score(session, contact, reason=f'interaction_{request.type}')
        etat_contact = EtatContactApresActivite(
            score=contact.score,
            updated_at=contact.updated_at,
            last_interaction=contact.last_interaction,
            next_follow_up=contact.next_follow_up,
        )
    await session.commit()
    await session.refresh(activity)
    return ActiviteCreeeResponse(**_activity_to_response(activity).model_dump(), etat_contact=etat_contact)


def _metadonnees_de_correction(extra_data: str | None) -> str | None:
    extra = liens(extra_data)
    conservees = {}
    if extra.get('calendar_event_id') and extra.get('calendar_id'):
        conservees = {k: extra[k] for k in ('calendar_event_id', 'calendar_id', 'meeting_note_v') if k in extra}
    if datee := metadonnees_note_datee(extra):
        conservees['note_datee'] = datee
        if isinstance(extra.get(CLE_ILLUSTRATION), str):
            conservees[CLE_ILLUSTRATION] = extra[CLE_ILLUSTRATION]
    return json.dumps(conservees, ensure_ascii=False) if conservees else None


@router.put('/notes-datees/{saisie_id}', response_model=ActivityResponse)
async def saisir_note_datee(saisie_id: UUID4, demande: SaisieNoteRendezVous) -> ActivityResponse:
    return await _saisir_note_datee(saisie_id, demande)


@router.put('/notes-datees/{saisie_id}/avec-image', response_model=ActivityResponse)
async def saisir_note_datee_illustree(
    saisie_id: UUID4, saisie: str = Form(...), image: UploadFile = File(...),
) -> ActivityResponse:
    from app.services.memory_tools import generation_des_donnees

    generation = generation_des_donnees()
    try:
        demande = SaisieNoteRendezVous.model_validate_json(saisie)
    except ValidationError:
        raise HTTPException(422, 'Vérifie les champs de la note et du rappel.') from None
    source = await image.read(TAILLE_MAX_SOURCE + 1)
    if len(source) > TAILLE_MAX_SOURCE:
        raise HTTPException(413, 'La photo ou le croquis dépasse 10 Mo.')
    try:
        illustration = await run_in_threadpool(preparer_illustration, source)
    except (OSError, ValueError):
        raise HTTPException(415, 'Choisis une image JPEG, PNG ou WebP fixe de 25 mégapixels au plus.') from None
    return await _saisir_note_datee(saisie_id, demande, illustration, generation_attendue=generation)


async def _saisir_note_datee(
    saisie_id: UUID4, demande: SaisieNoteRendezVous, illustration: bytes | None = None,
    *, generation_attendue: int | None = None,
) -> ActivityResponse:
    from app.models.database import get_session_context
    from app.services.action_journal import verifier_texte
    from app.services.memory_tools import _proteger_le_geste, generation_des_donnees
    from sqlalchemy import text

    note_id = str(saisie_id)
    empreinte_saisie = sha256(demande.model_dump_json().encode())
    if illustration is not None:
        empreinte_saisie.update(b'\x00')
        empreinte_saisie.update(illustration)
    empreinte = empreinte_saisie.hexdigest()
    generation = generation_des_donnees() if generation_attendue is None else generation_attendue

    async def geste() -> str:
        async with get_session_context() as session:
            await session.execute(text('BEGIN IMMEDIATE'))
            if generation != generation_des_donnees():
                raise HTTPException(409, 'Les données ont changé. Recharge la fiche.')
            existante = await session.get(Activity, note_id)
            if existante is not None:
                if liens(existante.extra_data).get('empreinte_saisie') != empreinte:
                    raise HTTPException(409, 'Une autre version de cette saisie est déjà enregistrée. Consulte l’historique.')
                return cast(str, _activity_to_response(existante).model_dump_json())

            activite = await enregistrer_note_datee(session, demande, activite_id=note_id)
            extra = liens(activite.extra_data)
            extra['empreinte_saisie'] = empreinte
            if illustration is not None:
                extra[CLE_ILLUSTRATION] = b64encode(illustration).decode('ascii')
            activite.extra_data = json.dumps(extra, ensure_ascii=False)
            if demande.rappel:
                verifier_texte(demande.rappel.titre, None, None)
                session.add(Task(
                    contact_id=demande.fiche_id,
                    title=demande.rappel.titre,
                    due_date=datetime.combine(demande.rappel.date, time.min),
                ))
            return cast(str, _activity_to_response(activite).model_dump_json())

    resultat = json.loads(await _proteger_le_geste(geste()))
    if 'id' not in resultat:
        raise HTTPException(409, 'Une opération sur tes données est en cours. Réessaie ensuite.')
    return ActivityResponse.model_validate(resultat)


@router.get('/activities/{activity_id}/illustration')
async def lire_illustration_note(activity_id: str, session: AsyncSession = Depends(get_session)) -> Response:
    activite = await session.get(Activity, activity_id)
    if activite is None or activite.type != 'note':
        raise HTTPException(404, 'Illustration introuvable.')
    illustration = liens(activite.extra_data).get(CLE_ILLUSTRATION)
    if not isinstance(illustration, str):
        raise HTTPException(404, 'Illustration introuvable.')
    try:
        contenu = b64decode(illustration, validate=True)
    except ValueError:
        raise HTTPException(404, 'Illustration illisible.') from None
    return Response(contenu, media_type='image/webp', headers={
        'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff',
    })


@router.get('/syntheses-rendez-vous/destination', response_model=DestinationSyntheseRendezVous)
async def annoncer_destination_synthese() -> DestinationSyntheseRendezVous:
    return cast(DestinationSyntheseRendezVous, destination_synthese_rendez_vous())


@router.post('/syntheses-rendez-vous', response_model=SyntheseRendezVous)
async def proposer_synthese(demande: DemandeSyntheseRendezVous) -> SyntheseRendezVous:
    return cast(SyntheseRendezVous, await proposer_synthese_rendez_vous(demande))


@router.post('/transcriptions-rendez-vous')
async def importer_transcription_rendez_vous(fichier: UploadFile = File(...)) -> dict[str, str]:
    extension = Path(fichier.filename or '').suffix.lower()
    if extension not in {'.vtt', '.docx'}:
        raise HTTPException(415, 'Choisis une transcription Teams au format VTT ou DOCX.')
    contenu = await fichier.read(TAILLE_MAX_TRANSCRIPTION + 1)
    if len(contenu) > TAILLE_MAX_TRANSCRIPTION:
        raise HTTPException(413, 'La transcription dépasse 5 Mo.')
    try:
        texte = await run_in_threadpool(lire_transcription, contenu, extension)
    except Exception:
        raise HTTPException(422, 'Impossible de lire la transcription. Vérifie le fichier exporté depuis Teams.') from None
    if not texte:
        raise HTTPException(422, 'La transcription ne contient aucun passage lisible.')
    return {'texte': texte}


class NouvelleNoteDeRendezVous(BaseModel):
    calendar_event_id: str
    calendar_id: str
    contact_id: str | None = None
    description: str


@router.post('/meeting-notes', response_model=ActivityResponse)
async def creer_note_de_rendez_vous(request: NouvelleNoteDeRendezVous, session: AsyncSession = Depends(get_session)) -> ActivityResponse:
    if not request.description.strip() or len(request.description) > 1200:
        raise HTTPException(422, 'Écris une note de 1 à 1 200 caractères.')
    return await create_activity(CreateActivityRequest(type='note', title='Note de rendez-vous',
        contact_id=request.contact_id, description=request.description,
        extra_data=json.dumps({'calendar_event_id': request.calendar_event_id, 'calendar_id': request.calendar_id})), session)


@router.get('/meeting-events')
async def rendez_vous_locaux(query: str = '', skip: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100),
                            session: AsyncSession = Depends(get_session)) -> list[dict[str, Any]]:
    requete = select(CalendarEvent)
    if query:
        requete = requete.where(col(CalendarEvent.summary).contains(query, autoescape=True))
    events = (await session.execute(requete.order_by(col(CalendarEvent.start_datetime).desc(), col(CalendarEvent.id))
        .offset(skip).limit(limit))).scalars().all()
    return [{'id': e.id, 'calendar_id': e.calendar_id, 'summary': e.summary,
             'date': (e.start_datetime.isoformat() if e.start_datetime else e.start_date)} for e in events]


class CorrectionDeTrace(BaseModel):
    description: str


@router.post('/activities/{activity_id}/correction', response_model=ActivityResponse)
async def corriger_trace(activity_id: str, request: CorrectionDeTrace) -> ActivityResponse:
    from app.models.database import get_session_context
    from app.services.action_journal import verifier_texte
    from app.services.memory_tools import _proteger_le_geste, generation_des_donnees
    from sqlalchemy import text

    verifier_texte('Correction', request.description, None)
    if not request.description.strip():
        raise HTTPException(422, 'Écris ta correction.')
    generation = generation_des_donnees()
    async def geste() -> str:
        async with get_session_context() as session:
            await session.execute(text('BEGIN IMMEDIATE'))
            if generation != generation_des_donnees():
                raise HTTPException(409, 'Les données ont changé. Recharge Mémoire.')
            originale = await session.get(Activity, activity_id)
            if originale is None:
                raise HTTPException(404, 'Trace introuvable')
            if originale.statut != 'en_vigueur':
                raise HTTPException(409, 'Cette trace a déjà été remplacée.')
            nouvelle = Activity(type=originale.type if originale.type == 'agent_action' else 'note',
                title='Correction de trace', description=request.description,
                extra_data=json.dumps({'outcome': 'annotation'}) if originale.type == 'agent_action' else _metadonnees_de_correction(originale.extra_data),
                contact_id=originale.contact_id, project_id=originale.project_id,
                conversation_id=originale.conversation_id)
            session.add(nouvelle)
            await session.flush()
            originale.statut, originale.remplace_id = 'annulee', nouvelle.id
            session.add(originale)
            await session.commit()
            await session.refresh(nouvelle)
            return _activity_to_response(nouvelle).model_dump_json()
    resultat = json.loads(await _proteger_le_geste(geste()))
    if 'id' not in resultat:
        raise HTTPException(409, 'Une opération sur tes données est en cours.')
    return ActivityResponse.model_validate(resultat)


class AnnulationDeTrace(BaseModel):
    """Marquer une trace comme annulée, et dire par quoi."""

    statut: str  # en_vigueur | annulee
    remplace_par_id: str | None = None


@router.patch("/activities/{activity_id}")
async def marquer_la_trace(
    activity_id: str,
    request: AnnulationDeTrace,
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """Annule une trace, ou la remet en vigueur.

    Sans cette route, le statut serait un champ que personne ne peut poser :
    c'est exactement le defaut de `next_follow_up` corrige le meme jour.
    """
    if request.statut not in ("en_vigueur", "annulee"):
        raise HTTPException(
            status_code=400,
            detail="statut doit valoir 'en_vigueur' ou 'annulee'",
        )
    trace = await session.get(Activity, activity_id)
    if not trace:
        raise HTTPException(status_code=404, detail="Trace introuvable")
    if request.remplace_par_id and request.remplace_par_id == activity_id:
        raise HTTPException(
            status_code=400, detail="Une trace ne peut pas s'annuler elle-meme"
        )

    if request.remplace_par_id:
        remplacement = await session.get(Activity, request.remplace_par_id)
        if not remplacement or remplacement.contact_id != trace.contact_id or remplacement.project_id != trace.project_id:
            raise HTTPException(422, 'La trace de remplacement doit appartenir au même périmètre.')
    trace.statut = request.statut
    # Le pointeur ne vaut que pour une annulation : remettre en vigueur
    # l'efface, sinon la fiche garderait un lien vers un remplacant caduc.
    trace.remplace_id = request.remplace_par_id if request.statut == "annulee" else None
    session.add(trace)
    await session.commit()
    return {"id": trace.id, "statut": trace.statut, "remplace_id": trace.remplace_id}


@router.delete("/activities/{activity_id}")
async def delete_activity(
    activity_id: str,
    session: AsyncSession = Depends(get_session),
):
    """
    Supprime une activité.
    """
    activity = await session.get(Activity, activity_id)

    if not activity:
        raise HTTPException(status_code=404, detail="Activity not found")

    from sqlalchemy import update
    await session.execute(update(Activity).where(col(Activity.remplace_id) == activity_id).values(remplace_id=None))
    await session.delete(activity)
    await session.commit()

    logger.info(f"Activity deleted: {activity_id}")

    return {"message": "Activity deleted successfully"}


# =============================================================================
# DELIVERABLES (Livrables)
# =============================================================================


def _deliverable_to_response(deliverable: Deliverable) -> DeliverableResponse:
    """Convertit Deliverable entity en DeliverableResponse schema."""
    return DeliverableResponse(
        id=deliverable.id,
        project_id=deliverable.project_id,
        title=deliverable.title,
        description=deliverable.description,
        status=deliverable.status,
        due_date=deliverable.due_date.isoformat() if deliverable.due_date else None,
        # B-206 : mêmes instants d'horloge, même sérialiseur ; l'échéance
        # reste littérale, c'est un jour, pas un instant.
        completed_at=deliverable.completed_at,
        created_at=deliverable.created_at,
        updated_at=deliverable.updated_at,
    )


@router.get("/deliverables", response_model=list[DeliverableResponse])
async def list_deliverables(
    project_id: str | None = Query(None, description="Filtrer par projet"),
    status: str | None = Query(None, description="Filtrer par status"),
    session: AsyncSession = Depends(get_session),
):
    """
    Liste les livrables avec filtres.
    """
    statement = select(Deliverable)

    # Filtres
    if project_id:
        statement = statement.where(Deliverable.project_id == project_id)
    if status:
        statement = statement.where(Deliverable.status == status)

    # Ordre par création
    statement = statement.order_by(Deliverable.created_at.desc())

    result = await session.execute(statement)
    deliverables = result.scalars().all()

    return [_deliverable_to_response(d) for d in deliverables]


@router.post("/deliverables", response_model=DeliverableResponse)
async def create_deliverable(
    request: CreateDeliverableRequest,
    session: AsyncSession = Depends(get_session),
):
    """
    Crée un nouveau livrable.
    """
    # Vérifier que le projet existe
    project = await session.get(Project, request.project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    # Parser due_date si fournie
    due_date = None
    if request.due_date:
        due_date = datetime.fromisoformat(request.due_date.replace("Z", ""))

    # Créer le livrable
    deliverable = Deliverable(
        project_id=request.project_id,
        title=request.title,
        description=request.description,
        status=request.status,
        due_date=due_date,
    )

    session.add(deliverable)
    await session.commit()
    await session.refresh(deliverable)

    logger.info(f"Deliverable created: {deliverable.id} for project {project.id}")

    return _deliverable_to_response(deliverable)


@router.put("/deliverables/{deliverable_id}", response_model=DeliverableResponse)
async def update_deliverable(
    deliverable_id: str,
    request: UpdateDeliverableRequest,
    session: AsyncSession = Depends(get_session),
):
    """
    Met à jour un livrable.
    """
    deliverable = await session.get(Deliverable, deliverable_id)

    if not deliverable:
        raise HTTPException(status_code=404, detail="Deliverable not found")

    # Mise à jour des champs
    if request.title is not None:
        deliverable.title = request.title

    if request.description is not None:
        deliverable.description = request.description

    if request.status is not None:
        # P-048 (revue COCO) : entrer dans « valide » date la validation (une
        # revalidation redate) ; en sortir efface la date, sinon un livrable
        # rouvert puis revalidé garderait l'ancienne date.
        if request.status == "valide" and deliverable.status != "valide":
            deliverable.completed_at = datetime.now(UTC)
        elif request.status != "valide":
            deliverable.completed_at = None
        deliverable.status = request.status

    if request.due_date is not None:
        deliverable.due_date = datetime.fromisoformat(request.due_date.replace("Z", ""))

    deliverable.updated_at = datetime.now(UTC)

    session.add(deliverable)
    await session.commit()
    await session.refresh(deliverable)

    logger.info(f"Deliverable updated: {deliverable_id}")

    return _deliverable_to_response(deliverable)


@router.delete("/deliverables/{deliverable_id}")
async def delete_deliverable(
    deliverable_id: str,
    session: AsyncSession = Depends(get_session),
):
    """
    Supprime un livrable.
    """
    deliverable = await session.get(Deliverable, deliverable_id)

    if not deliverable:
        raise HTTPException(status_code=404, detail="Deliverable not found")

    await session.delete(deliverable)
    await session.commit()

    logger.info(f"Deliverable deleted: {deliverable_id}")

    return {"message": "Deliverable deleted successfully"}


# =============================================================================
# CRM CONTACTS (Create with GSheets sync)
# =============================================================================


@router.post("/contacts", response_model=ContactResponse)
async def create_crm_contact(
    request: CreateCRMContactRequest,
    session: AsyncSession = Depends(get_session),
):
    """
    Cree un contact dans le CRM local et tente de l'ajouter au Google Sheets.

    Le contact est cree avec source='THERESE' s'il n'a pas de source explicite.
    Si la sync CRM est configuree (spreadsheet_id + OAuth token), une ligne est
    ajoutee dans la feuille "Clients" du Google Sheets.
    """
    import uuid

    source = request.source.strip() if request.source else "THERESE"

    contact = Contact(
        id=str(uuid.uuid4()),
        first_name=request.first_name.strip(),
        last_name=request.last_name.strip() if request.last_name else None,
        company=request.company.strip() if request.company else None,
        email=request.email.strip() if request.email else None,
        phone=request.phone.strip() if request.phone else None,
        source=source,
        stage=request.stage,
        # QW1 : notes/address/tags étaient ignorés -> la note métier était perdue
        # (ni stockée, ni indexée dans Qdrant, ni cherchable). 2e passage personas.
        notes=request.notes.strip() if request.notes else None,
        address=request.address.strip() if request.address else None,
        tags=json.dumps(request.tags) if request.tags else None,
        scope="global",
    )
    # P0-PROD-1 : calculer le score depuis les données du contact (email, phone,
    # company, stage, source) au lieu d'un 50 figé qui rendait tous les contacts
    # indistinguables (constat C8 : "tout figé à 60").
    contact.score = calculate_base_score(contact)
    session.add(contact)
    await session.commit()
    await session.refresh(contact)

    # BUG-102 : indexer le contact CRM dans Qdrant pour la recherche sémantique unifiée
    # (le contact créé côté Mémoire l'est déjà ; sans ça les contacts CRM sont introuvables).
    from app.routers.memory import _embed_contact
    await _embed_contact(contact)

    logger.info(f"CRM contact created: {contact.id} ({contact.first_name} {contact.last_name})")

    # Try to push to Google Sheets
    try:
        result = await session.execute(
            select(Preference).where(Preference.key == "crm_spreadsheet_id")
        )
        spreadsheet_pref = result.scalar_one_or_none()

        result = await session.execute(
            select(Preference).where(Preference.key == "crm_sheets_access_token")
        )
        token_pref = result.scalar_one_or_none()

        if spreadsheet_pref and spreadsheet_pref.value and token_pref and token_pref.value:
            from app.services.encryption import decrypt_value
            from app.services.sheets_service import GoogleSheetsService

            access_token = decrypt_value(token_pref.value)
            sheets = GoogleSheetsService(access_token=access_token)

            full_name = f"{contact.first_name or ''} {contact.last_name or ''}".strip()
            row_values = [
                contact.id,
                full_name,
                contact.company or "",
                contact.email or "",
                contact.phone or "",
                source,
                # P-132 : la feuille reçoit le mot de l'écran (« Perdu »), comme
                # l'export tableur (B-1416) ; la synchro le relit
                # (`etape_depuis_cellule`). La synchro n'est donc pas à sens
                # unique : cette ligne-ci part de THÉRÈSE vers le tableur.
                libelle_d_etape(contact.stage),
                str(contact.score),
                "",  # Tags
            ]

            await sheets.append_row(spreadsheet_pref.value, "Clients", row_values)
            logger.info(f"Contact {contact.id} pushed to Google Sheets")
        else:
            logger.debug("CRM sync not configured, contact created locally only")

    except Exception as e:
        # Ne pas bloquer la creation si le push GSheets echoue
        logger.warning(f"Failed to push contact to Google Sheets: {e}")

    from app.routers.memory import _contact_to_response
    return _contact_to_response(contact)


@router.get("/contacts/{contact_id}", response_model=ContactResponse)
async def get_crm_contact(
    contact_id: str,
    session: AsyncSession = Depends(get_session),
):
    """Lit une fiche contact complète par son id (QW3).

    La route CRM par id manquait : les clients qui faisaient GET
    /api/crm/contacts/{id} tombaient sur un 404 (d'où l'impression que les champs
    revenaient vides). On expose désormais la fiche complète (score/stage/notes
    inclus), via le même sérialiseur que la Mémoire.
    """
    contact = await session.get(Contact, contact_id)
    if not contact:
        raise HTTPException(status_code=404, detail="Contact not found")
    from app.routers.memory import _contact_to_response

    return _contact_to_response(contact)


@router.get("/contacts/{contact_id}/preparation-rendez-vous", response_model=PreparationRendezVous)
async def lire_preparation_de_la_fiche(
    contact_id: str,
    response: Response,
    session: AsyncSession = Depends(get_session),
) -> PreparationRendezVous:
    response.headers["Cache-Control"] = "no-store"
    return await lire_preparation_rendez_vous(session, contact_id)


# =============================================================================
# PIPELINE (Stages & Scoring)
# =============================================================================


@router.patch("/contacts/{contact_id}/stage", response_model=ContactResponse)
async def update_contact_stage(
    contact_id: str,
    request: UpdateContactStageRequest,
    session: AsyncSession = Depends(get_session),
):
    """
    Change le stage d'un contact dans le pipeline.

    Crée automatiquement une activité et recalcule le score.
    """
    contact = await session.get(Contact, contact_id)

    if not contact:
        raise HTTPException(status_code=404, detail="Contact not found")

    old_stage = contact.stage
    new_stage = request.stage

    # Mettre à jour le stage
    contact.stage = new_stage
    contact.updated_at = datetime.now(UTC)
    contact.last_interaction = datetime.now(UTC)
    session.add(contact)

    # Créer une activité
    activity = Activity(
        contact_id=contact.id,
        type="stage_change",
        title=f"Stage: {old_stage} -> {new_stage}",
        description="Changement de stage dans le pipeline commercial",
        extra_data=f'{{"old_stage": "{old_stage}", "new_stage": "{new_stage}"}}',
    )
    session.add(activity)

    # Recalculer le score
    await update_contact_score(session, contact, reason=f"stage_change_{new_stage}")

    await session.commit()
    await session.refresh(contact)

    logger.info(f"Contact {contact_id} stage updated: {old_stage} → {new_stage}")

    # Retourner le contact avec le format ContactResponse
    from app.routers.memory import _contact_to_response
    return _contact_to_response(contact)


@router.post("/contacts/{contact_id}/recalculate-score", response_model=ContactScoreUpdate)
async def recalculate_contact_score(
    contact_id: str,
    session: AsyncSession = Depends(get_session),
):
    """
    Recalcule manuellement le score d'un contact.
    """
    contact = await session.get(Contact, contact_id)

    if not contact:
        raise HTTPException(status_code=404, detail="Contact not found")

    result = await update_contact_score(session, contact, reason="manual_recalculation")

    await session.commit()

    return ContactScoreUpdate(**result)


@router.get("/pipeline/stats")
async def get_pipeline_stats(
    session: AsyncSession = Depends(get_session),
):
    """
    Retourne des statistiques sur le pipeline commercial.

    - Nombre de contacts par stage
    - Score moyen par stage
    - Taux de conversion
    """
    # Compter contacts par stage
    stages_count_statement = (
        select(Contact.stage, func.count(Contact.id))
        .group_by(Contact.stage)
    )
    result = await session.execute(stages_count_statement)
    stages_count = result.all()

    # Score moyen par stage
    stages_avg_score_statement = (
        select(Contact.stage, func.avg(Contact.score))
        .group_by(Contact.stage)
    )
    result = await session.execute(stages_avg_score_statement)
    stages_avg_score = result.all()

    # Total contacts
    result = await session.execute(select(func.count(Contact.id)))
    total_contacts = result.scalar_one()

    # Construire la réponse
    stages_data = {}

    for stage, count in stages_count:
        stages_data[stage] = {"count": count}

    for stage, avg_score in stages_avg_score:
        if stage in stages_data:
            stages_data[stage]["avg_score"] = float(avg_score) if avg_score else 0.0

    return {
        "total_contacts": total_contacts,
        "stages": stages_data,
    }


# =============================================================================
# CRM EXPORT (Local First)
# =============================================================================


@router.post("/export/contacts")
async def export_contacts(
    format: ExportFormat = Query("csv", description="Format d'export (csv, xlsx, json)"),
    stage: str | None = Query(None, description="Filtrer par stage"),
    source: str | None = Query(None, description="Filtrer par source"),
    session: AsyncSession = Depends(get_session),
):
    """
    Exporte les contacts au format CSV, Excel ou JSON.

    Retourne le fichier directement (download).
    """
    export_service = CRMExportService(session)
    result = await export_service.export_contacts(format=format, stage=stage, source=source)

    logger.info(f"Exported {result.row_count} contacts to {format}")

    return Response(
        content=result.data,
        media_type=result.content_type,
        headers={
            "Content-Disposition": f'attachment; filename="{result.filename}"',
            "X-Row-Count": str(result.row_count),
        },
    )


@router.post("/export/projects")
async def export_projects(
    format: ExportFormat = Query("csv", description="Format d'export (csv, xlsx, json)"),
    status: str | None = Query(None, description="Filtrer par statut"),
    contact_id: str | None = Query(None, description="Filtrer par contact"),
    session: AsyncSession = Depends(get_session),
):
    """
    Exporte les projets au format CSV, Excel ou JSON.

    Retourne le fichier directement (download).
    """
    export_service = CRMExportService(session)
    result = await export_service.export_projects(format=format, status=status, contact_id=contact_id)

    logger.info(f"Exported {result.row_count} projects to {format}")

    return Response(
        content=result.data,
        media_type=result.content_type,
        headers={
            "Content-Disposition": f'attachment; filename="{result.filename}"',
            "X-Row-Count": str(result.row_count),
        },
    )


@router.post("/export/deliverables")
async def export_deliverables(
    format: ExportFormat = Query("csv", description="Format d'export (csv, xlsx, json)"),
    status: str | None = Query(None, description="Filtrer par statut"),
    project_id: str | None = Query(None, description="Filtrer par projet"),
    session: AsyncSession = Depends(get_session),
):
    """
    Exporte les livrables au format CSV, Excel ou JSON.

    Retourne le fichier directement (download).
    """
    export_service = CRMExportService(session)
    result = await export_service.export_deliverables(format=format, status=status, project_id=project_id)

    logger.info(f"Exported {result.row_count} deliverables to {format}")

    return Response(
        content=result.data,
        media_type=result.content_type,
        headers={
            "Content-Disposition": f'attachment; filename="{result.filename}"',
            "X-Row-Count": str(result.row_count),
        },
    )


@router.post("/export/all")
async def export_all_crm(
    format: ExportFormat = Query("xlsx", description="Format d'export (csv, xlsx, json)"),
    session: AsyncSession = Depends(get_session),
):
    """
    Exporte toutes les donnees CRM (contacts, projets, livrables).

    Pour Excel: cree plusieurs onglets.
    Pour JSON: structure imbriquee.
    Pour CSV: contacts uniquement (utiliser les endpoints individuels pour les autres).
    """
    export_service = CRMExportService(session)
    result = await export_service.export_all(format=format)

    logger.info(f"Exported all CRM data ({result.row_count} total rows) to {format}")

    return Response(
        content=result.data,
        media_type=result.content_type,
        headers={
            "Content-Disposition": f'attachment; filename="{result.filename}"',
            "X-Row-Count": str(result.row_count),
        },
    )


# =============================================================================
# CRM IMPORT (Local First)
# =============================================================================


@router.post("/import/contacts/preview", response_model=CRMImportPreviewSchema)
async def preview_contacts_import(
    file: UploadFile = File(..., description="Fichier CSV, Excel ou JSON"),
    session: AsyncSession = Depends(get_session),
):
    """
    Preview d'import de contacts sans execution.

    Retourne un apercu des donnees et les erreurs de validation.
    """
    content = await file.read()
    import_service = CRMImportService(session)
    preview = await import_service.preview_contacts(content, filename=file.filename)

    return CRMImportPreviewSchema(
        total_rows=preview.total_rows,
        sample_rows=preview.sample_rows,
        detected_columns=preview.detected_columns,
        column_mapping=preview.column_mapping,
        validation_errors=[
            CRMImportErrorSchema(
                row=e.row,
                column=e.column,
                message=e.message,
                data=e.data,
            )
            for e in preview.validation_errors
        ],
        can_import=preview.can_import,
    )


@router.post("/import/contacts", response_model=CRMImportResultSchema)
async def import_contacts(
    file: UploadFile = File(..., description="Fichier CSV, Excel ou JSON"),
    update_existing: bool = Query(True, description="Mettre a jour les contacts existants"),
    session: AsyncSession = Depends(get_session),
):
    """
    Importe des contacts depuis un fichier CSV, Excel ou JSON.

    Supporte le mapping automatique des colonnes en francais et anglais.
    """
    content = await file.read()
    import_service = CRMImportService(session)
    result = await import_service.import_contacts(
        content,
        filename=file.filename,
        update_existing=update_existing,
    )

    logger.info(f"Contacts import: {result.message}")

    return CRMImportResultSchema(
        success=result.success,
        created=result.created,
        updated=result.updated,
        skipped=result.skipped,
        errors=[
            CRMImportErrorSchema(
                row=e.row,
                column=e.column,
                message=e.message,
                data=e.data,
            )
            for e in result.errors
        ],
        total_rows=result.total_rows,
        message=result.message,
    )


@router.post("/import/vcf")
async def import_vcf_contacts(
    file: UploadFile = File(..., description="Fichier .vcf (VCard)"),
    update_existing: bool = Query(True, description="Mettre à jour les contacts existants (même e-mail, sinon mêmes prénom et nom)"),
    session: AsyncSession = Depends(get_session),
):
    """Importe des contacts depuis un fichier VCard (.vcf).

    B-1381 : même import que Contacts (`/api/memory/contacts/import`), par
    `services/import_vcard.py` : une règle de doublon, un bilan.
    """
    from app.services.import_vcard import ImportRefuse, importer_des_vcard

    contenu = await file.read()
    try:
        return await importer_des_vcard(session, file.filename, contenu, mettre_a_jour=update_existing)
    except ImportRefuse as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.post("/import/projects", response_model=CRMImportResultSchema)
async def import_projects(
    file: UploadFile = File(..., description="Fichier CSV, Excel ou JSON"),
    update_existing: bool = Query(True, description="Mettre a jour les projets existants"),
    session: AsyncSession = Depends(get_session),
):
    """
    Importe des projets depuis un fichier CSV, Excel ou JSON.

    Supporte le mapping automatique des colonnes en francais et anglais.
    """
    content = await file.read()
    import_service = CRMImportService(session)
    result = await import_service.import_projects(
        content,
        filename=file.filename,
        update_existing=update_existing,
    )

    logger.info(f"Projects import: {result.message}")

    return CRMImportResultSchema(
        success=result.success,
        created=result.created,
        updated=result.updated,
        skipped=result.skipped,
        errors=[
            CRMImportErrorSchema(
                row=e.row,
                column=e.column,
                message=e.message,
                data=e.data,
            )
            for e in result.errors
        ],
        total_rows=result.total_rows,
        message=result.message,
    )


@router.post("/import/deliverables", response_model=CRMImportResultSchema)
async def import_deliverables(
    file: UploadFile = File(..., description="Fichier CSV, Excel ou JSON"),
    update_existing: bool = Query(True, description="Mettre a jour les livrables existants"),
    session: AsyncSession = Depends(get_session),
):
    """
    Importe des livrables depuis un fichier CSV, Excel ou JSON.

    Supporte le mapping automatique des colonnes en francais et anglais.
    """
    content = await file.read()
    import_service = CRMImportService(session)
    result = await import_service.import_deliverables(
        content,
        filename=file.filename,
        update_existing=update_existing,
    )

    logger.info(f"Deliverables import: {result.message}")

    return CRMImportResultSchema(
        success=result.success,
        created=result.created,
        updated=result.updated,
        skipped=result.skipped,
        errors=[
            CRMImportErrorSchema(
                row=e.row,
                column=e.column,
                message=e.message,
                data=e.data,
            )
            for e in result.errors
        ],
        total_rows=result.total_rows,
        message=result.message,
    )


# =============================================================================
# CRM SYNC (Google Sheets - Connecteur Optionnel)
# =============================================================================


@router.get("/sync/config", response_model=CRMSyncConfigResponse)
async def get_sync_config(
    session: AsyncSession = Depends(get_session),
):
    """
    Récupère la configuration de synchronisation CRM.
    """
    # Get spreadsheet ID
    result = await session.execute(
        select(Preference).where(Preference.key == "crm_spreadsheet_id")
    )
    spreadsheet_pref = result.scalar_one_or_none()
    spreadsheet_id = spreadsheet_pref.value if spreadsheet_pref else None

    # Get last sync time
    result = await session.execute(
        select(Preference).where(Preference.key == "crm_last_sync")
    )
    last_sync_pref = result.scalar_one_or_none()
    last_sync = last_sync_pref.value if last_sync_pref else None

    # Check if token exists
    result = await session.execute(
        select(Preference).where(Preference.key == "crm_sheets_access_token")
    )
    token_pref = result.scalar_one_or_none()
    has_token = token_pref is not None and bool(token_pref.value)

    return CRMSyncConfigResponse(
        spreadsheet_id=spreadsheet_id,
        last_sync=last_sync,
        has_token=has_token,
        configured=bool(spreadsheet_id and has_token),
    )


@router.post("/sync/config", response_model=CRMSyncConfigResponse)
async def set_sync_config(
    request: CRMSyncConfigRequest,
    session: AsyncSession = Depends(get_session),
):
    """
    Configure le spreadsheet ID pour la synchronisation CRM.
    """
    # Validate spreadsheet ID format
    spreadsheet_id = request.spreadsheet_id.strip()
    if not spreadsheet_id:
        raise HTTPException(status_code=400, detail="Spreadsheet ID cannot be empty")

    # Upsert spreadsheet ID preference
    result = await session.execute(
        select(Preference).where(Preference.key == "crm_spreadsheet_id")
    )
    pref = result.scalar_one_or_none()

    if pref:
        pref.value = spreadsheet_id
        pref.updated_at = datetime.now(UTC)
    else:
        pref = Preference(
            key="crm_spreadsheet_id",
            value=spreadsheet_id,
            category="crm",
        )
        session.add(pref)

    await session.commit()

    logger.info(f"CRM sync configured with spreadsheet: {spreadsheet_id[:20]}...")

    # Return updated config
    return await get_sync_config(session)


@router.post("/sync/credentials")
async def save_google_credentials(
    request: dict,
    session: AsyncSession = Depends(get_session),
):
    """
    F-13 : Re-saisie des credentials Google OAuth (client_id, client_secret).

    Utile quand les credentials stockées sont corrompues (perte clé Fernet).
    """
    from app.services.encryption import encrypt_value

    client_id = request.get("client_id", "").strip()
    client_secret = request.get("client_secret", "").strip()

    if not client_id or not client_secret:
        raise HTTPException(status_code=400, detail="client_id et client_secret sont requis")

    # Validation format
    if not client_id.endswith(".apps.googleusercontent.com"):
        raise HTTPException(
            status_code=400,
            detail="Le client_id doit se terminer par .apps.googleusercontent.com",
        )

    if not client_secret.startswith("GOCSPX-"):
        raise HTTPException(
            status_code=400,
            detail="Le client_secret doit commencer par GOCSPX-",
        )

    # Stocker les credentials chiffrées dans preferences
    for pref_key, pref_value in [
        ("google_client_id", client_id),
        ("google_client_secret", client_secret),
    ]:
        result = await session.execute(
            select(Preference).where(Preference.key == pref_key)
        )
        pref = result.scalar_one_or_none()
        encrypted = encrypt_value(pref_value)
        if pref:
            pref.value = encrypted
        else:
            session.add(Preference(key=pref_key, value=encrypted, category="oauth"))

    await session.commit()
    logger.info("Google OAuth credentials saved via F-13 re-entry")

    return {"success": True, "message": "Credentials Google OAuth enregistrées"}


@router.post("/sync/connect")
async def initiate_sheets_oauth(
    session: AsyncSession = Depends(get_session),
):
    """
    Lance le flux OAuth pour connecter Google Sheets.

    Retourne l'URL d'autorisation à ouvrir dans le navigateur.
    Recherche les credentials Google dans :
    1. Serveur MCP Google Workspace configuré
    2. Préférences stockées
    3. EmailAccount Gmail existant (réutilisation des credentials)
    """
    from app.services.encryption import decrypt_value
    from app.services.mcp_service import get_mcp_service

    client_id = None
    client_secret = None

    # Try to get credentials from MCP Google Workspace server
    try:
        mcp_service = get_mcp_service()
        for server in mcp_service.list_servers():
            if server.get("name", "").lower() in ["google-workspace", "google workspace"]:
                env_vars = server.get("env", {})
                cid = env_vars.get("GOOGLE_OAUTH_CLIENT_ID")
                csecret = env_vars.get("GOOGLE_OAUTH_CLIENT_SECRET")

                # Decrypt credentials (they are stored encrypted)
                if cid:
                    try:
                        cid = decrypt_value(cid)
                    except Exception as e:
                        logger.debug("Echec dechiffrement credential CRM: %s", e)
                if csecret:
                    try:
                        csecret = decrypt_value(csecret)
                    except Exception as e:
                        logger.debug("Echec dechiffrement credential CRM: %s", e)

                if cid and csecret:
                    client_id = cid
                    client_secret = csecret
                    logger.info("Using Google credentials from MCP server")
                    break
    except Exception as e:
        logger.warning(f"Could not get credentials from MCP: {e}")

    # Fallback to preferences
    if not client_id or not client_secret:
        result = await session.execute(
            select(Preference).where(Preference.key == "google_client_id")
        )
        client_id_pref = result.scalar_one_or_none()

        result = await session.execute(
            select(Preference).where(Preference.key == "google_client_secret")
        )
        client_secret_pref = result.scalar_one_or_none()

        if client_id_pref and client_secret_pref:
            try:
                client_id = decrypt_value(client_id_pref.value)
                client_secret = decrypt_value(client_secret_pref.value)
                logger.info("Using Google credentials from preferences")
            except Exception as e:
                logger.debug("Echec dechiffrement credential CRM: %s", e)

    # Fallback 3: réutiliser les credentials d'un EmailAccount Google existant
    if not client_id or not client_secret:
        try:

            email_result = await session.execute(
                select(EmailAccount).where(
                    EmailAccount.provider == "gmail",
                    EmailAccount.client_id.isnot(None),
                    EmailAccount.client_secret.isnot(None),
                )
            )
            email_account = email_result.scalar_one_or_none()
            if email_account and email_account.client_id and email_account.client_secret:
                client_id = decrypt_value(email_account.client_id)
                client_secret = decrypt_value(email_account.client_secret)
                logger.info("Using Google credentials from EmailAccount")
        except Exception as e:
            logger.warning(f"Could not get credentials from EmailAccount: {e}")

    if not client_id or not client_secret:
        raise HTTPException(
            status_code=400,
            detail="Credentials Google OAuth introuvables. Configure d'abord ton email Gmail dans THÉRÈSE, ou ajoute un serveur MCP Google Workspace.",
        )

    config = OAuthConfig(
        client_id=client_id,
        client_secret=client_secret,
        auth_url=GOOGLE_AUTH_URL,
        token_url=GOOGLE_TOKEN_URL,
        scopes=GSHEETS_SCOPES,
        redirect_uri=f"http://localhost:{RUNTIME_PORT}/api/crm/sync/callback",
    )

    oauth_service = get_oauth_service()
    result = oauth_service.initiate_flow("gsheets", config)

    return {
        "auth_url": result["auth_url"],
        "state": result["state"],
        "message": "Ouvre cette URL dans ton navigateur pour autoriser l'accès à Google Sheets",
    }


@router.get("/sync/callback")
async def handle_sheets_oauth_callback(
    state: str,
    code: str | None = None,
    error: str | None = None,
    session: AsyncSession = Depends(get_session),
):
    """
    Callback OAuth pour Google Sheets.
    """
    oauth_service = get_oauth_service()

    tokens = await oauth_service.handle_callback(state, code, error)

    # Store tokens + credentials pour le refresh automatique
    from app.services.crm_sync import auto_create_crm_spreadsheet, set_crm_tokens
    await set_crm_tokens(
        session,
        tokens["access_token"],
        tokens.get("refresh_token"),
        client_id=tokens.get("client_id"),
        client_secret=tokens.get("client_secret"),
    )

    # Auto-créer le Google Sheet CRM si aucun n'est configuré
    spreadsheet_info = await auto_create_crm_spreadsheet(
        session,
        tokens["access_token"],
    )

    result = {
        "success": True,
        "message": "Google Sheets connecté avec succès",
    }

    if spreadsheet_info:
        result["spreadsheet_id"] = spreadsheet_info["spreadsheet_id"]
        result["spreadsheet_url"] = spreadsheet_info["spreadsheet_url"]
        result["message"] = (
            "Google Sheets connecté. Une nouvelle feuille CRM vide a été créée. "
            "Si tu as déjà un CRM dans Google Sheets, colle son identifiant dans "
            "Paramètres > Synchronisation CRM puis resynchronise."
        )

    return result


@router.get("/google-sheets/list")
async def list_google_sheets(
    session: AsyncSession = Depends(get_session),
):
    """Liste les feuilles Google Sheets de l'utilisateur pour permettre de choisir
    une feuille existante au lieu de créer automatiquement une feuille vide (BUG-B).

    Utilise l'API Google Drive pour lister les fichiers de type spreadsheet.
    """
    import httpx
    from app.services.crm_sync import ensure_valid_crm_token

    # Vérifier le token OAuth
    access_token = await ensure_valid_crm_token(session)
    if not access_token:
        raise HTTPException(
            status_code=401,
            detail="Authentification Google Sheets requise. Connectez-vous d'abord."
        )

    try:
        # Utiliser l'API Google Drive pour lister les spreadsheets
        async with httpx.AsyncClient(timeout=httpx.Timeout(30.0, connect=5.0)) as client:
            response = await client.get(
                "https://www.googleapis.com/drive/v3/files",
                headers={"Authorization": f"Bearer {access_token}"},
                params={
                    "q": "mimeType='application/vnd.google-apps.spreadsheet' and trashed=false",
                    "fields": "nextPageToken, files(id, name, modifiedTime)",
                    "orderBy": "modifiedTime desc",
                    "pageSize": 20,  # Limiter à 20 feuilles récentes
                },
            )

        if response.status_code == 401:
            raise HTTPException(
                status_code=401,
                detail="Token Google Sheets expiré. Reconnectez-vous."
            )
        elif response.status_code != 200:
            raise HTTPException(
                status_code=response.status_code,
                detail=f"Erreur API Google Drive : {response.text}"
            )

        data = response.json()
        sheets = []

        for file in data.get("files", []):
            sheets.append({
                "id": file["id"],
                "name": file["name"],
                "modified_time": file.get("modifiedTime"),
                "url": f"https://docs.google.com/spreadsheets/d/{file['id']}/edit"
            })

        return {
            "sheets": sheets,
            "total": len(sheets),
            "message": f"{len(sheets)} feuille(s) trouvée(s)"
        }

    except httpx.RequestError as e:
        logger.error(f"Erreur réseau lors de la liste des feuilles Google : {e}")
        raise HTTPException(
            status_code=503,
            detail="Impossible de contacter Google Drive. Vérifiez votre connexion."
        )
    except HTTPException:
        # B-430 (05/09/2026) : les 401/403 levés dans le try étaient rattrapés
        # par le except Exception ci-dessous et rendus en 500 générique.
        raise
    except Exception as e:
        logger.error(f"Erreur interne lors de la liste des feuilles Google : {e}")
        raise HTTPException(
            status_code=500,
            detail="Erreur interne lors de la récupération des feuilles"
        )


@router.post("/sync", response_model=CRMSyncResponse)
async def sync_crm(
    session: AsyncSession = Depends(get_session),
) -> CRMSyncResponse:
    """
    Lance la synchronisation CRM depuis Google Sheets.

    Synchronise: Clients -> Contacts, Projects, Deliverables.

    Modes d'authentification (par ordre de priorité):
    1. Token OAuth CRM dédié
    2. Clé API Gemini (fallback pour spreadsheets accessibles)
    """
    from app.services.encryption import decrypt_value
    from app.services.sheets_service import GoogleSheetsService

    # Get spreadsheet ID
    result = await session.execute(
        select(Preference).where(Preference.key == "crm_spreadsheet_id")
    )
    spreadsheet_pref = result.scalar_one_or_none()

    if not spreadsheet_pref or not spreadsheet_pref.value:
        raise HTTPException(
            status_code=400,
            detail="Spreadsheet ID non configuré. Utilise POST /api/crm/sync/config d'abord."
        )

    spreadsheet_id = spreadsheet_pref.value

    access_token = None
    api_key = None

    # Try OAuth token first (avec refresh automatique si expiré)
    from app.services.crm_sync import build_sync_message, ensure_valid_crm_token
    access_token = await ensure_valid_crm_token(session)
    if access_token:
        logger.info("Using OAuth token for CRM sync (auto-refreshed if needed)")

    # Try Gemini API key as fallback
    if not access_token:
        result = await session.execute(
            select(Preference).where(Preference.key == "gemini_api_key")
        )
        gemini_pref = result.scalar_one_or_none()
        if gemini_pref and gemini_pref.value:
            try:
                api_key = decrypt_value(gemini_pref.value)
                logger.info("Using Gemini API key for CRM sync")
            except Exception:
                logger.warning("Échec déchiffrement clé Gemini pour CRM sync")
                api_key = None

    if not access_token and not api_key:
        raise HTTPException(
            status_code=401,
            detail="Aucune authentification disponible. Connecte Google Sheets (OAuth) ou configure une clé API Gemini."
        )

    # Create sheets service
    try:
        sheets_service = GoogleSheetsService(access_token=access_token, api_key=api_key)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    # Run sync
    stats = new_sync_stats()

    try:
        # Sync Clients
        try:
            clients_data = await sheets_service.get_all_data_as_dicts(spreadsheet_id, "Clients")
            logger.info(f"Found {len(clients_data)} clients in Google Sheets")

            for numero, raw_row in enumerate(clients_data, start=2):
                try:
                    row = _sanitize_row(raw_row)
                    _, created = await upsert_contact(session, row, safe_get=True)
                    if created:
                        stats["contacts_created"] += 1
                    else:
                        stats["contacts_updated"] += 1
                except ValueError:
                    _signaler_ligne_invalide(stats, raw_row, "Clients", numero)
                except Exception as e:
                    logger.error(f"Error syncing contact {row.get('ID', 'unknown')}: {e}")
                    stats["errors"].append(f"Contact {row.get('ID', 'unknown')}: {str(e)}")

        except Exception as e:
            logger.error(f"Error syncing clients: {e}")
            stats["errors"].append(f"Clients: {str(e)}")

        # Sync Projects
        try:
            projects_data = await sheets_service.get_all_data_as_dicts(spreadsheet_id, "Projects")
            logger.info(f"Found {len(projects_data)} projects in Google Sheets")

            for numero, raw_row in enumerate(projects_data, start=2):
                try:
                    row = _sanitize_row(raw_row)
                    _, created = await upsert_project(session, row, safe_get=True)
                    if created:
                        stats["projects_created"] += 1
                    else:
                        stats["projects_updated"] += 1
                except ValueError:
                    _signaler_ligne_invalide(stats, raw_row, "Projets", numero)
                except Exception as e:
                    logger.error(f"Error syncing project {row.get('ID', 'unknown')}: {e}")
                    stats["errors"].append(f"Project {row.get('ID', 'unknown')}: {str(e)}")

        except Exception as e:
            logger.error(f"Error syncing projects: {e}")
            stats["errors"].append(f"Projects: {str(e)}")

        # Sync Tasks
        try:
            tasks_data = await sheets_service.get_all_data_as_dicts(spreadsheet_id, "Tasks")
            logger.info(f"Found {len(tasks_data)} tasks in Google Sheets")

            for numero, raw_row in enumerate(tasks_data, start=2):
                try:
                    row = _sanitize_row(raw_row)
                    _, created = await upsert_task(session, row, safe_get=True)
                    if created:
                        stats["tasks_created"] += 1
                    else:
                        stats["tasks_updated"] += 1
                except ValueError:
                    _signaler_ligne_invalide(stats, raw_row, "Tâches", numero)
                except Exception as e:
                    logger.error(f"Error syncing task {row.get('ID', 'unknown')}: {e}")
                    stats["errors"].append(f"Task {row.get('ID', 'unknown')}: {str(e)}")

        except Exception as e:
            logger.error(f"Error syncing tasks: {e}")
            stats["errors"].append(f"Tasks: {str(e)}")

        # Cycle 6 : la docstring annonçait Deliverables, le corps ne lisait que
        # Clients, Projects et Tasks ; les compteurs restaient à zéro. Même
        # écriture que POST /sync/import.
        try:
            deliverables_data = await sheets_service.get_all_data_as_dicts(spreadsheet_id, "Deliverables")
            logger.info(f"Found {len(deliverables_data)} deliverables in Google Sheets")
            for numero, raw_row in enumerate(deliverables_data, start=2):
                identifiant = raw_row.get("ID", "unknown") if isinstance(raw_row, dict) else "unknown"
                try:
                    row = _sanitize_row(raw_row)
                    _, created = await upsert_deliverable_from_import(session, row, safe_get=True)
                    if created:
                        stats["deliverables_created"] += 1
                    else:
                        stats["deliverables_updated"] += 1
                except ValueError:
                    _signaler_ligne_invalide(stats, raw_row, "Livrables", numero)
                except Exception as e:
                    logger.error(f"Error syncing deliverable {identifiant}: {e}")
                    stats["errors"].append(f"Deliverable {identifiant}: {str(e)}")
        except Exception as e:
            logger.error(f"Error syncing deliverables: {e}")
            stats["errors"].append(f"Deliverables: {str(e)}")

        await session.commit()

        # Mettre a jour le timestamp de derniere synchronisation
        now = await update_last_sync_time(session)

        total_synced = compute_total_synced(stats)

        return CRMSyncResponse(
            success=len(stats["errors"]) == 0,
            message=build_sync_message(total_synced, bool(stats["errors"])),
            stats=CRMSyncStatsResponse(**stats, total_synced=total_synced),
            sync_time=now,
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"CRM sync failed: {e}")
        raise HTTPException(
            status_code=500,
            detail=message_pour_ecran(e, ou="pendant la synchronisation CRM"),
        )


@router.post("/sync/import", response_model=CRMSyncResponse)
async def import_crm_data(
    clients: list[dict[str, Any]] | None = None,
    projects: list[dict[str, Any]] | None = None,
    deliverables: list[dict[str, Any]] | None = None,
    tasks: list[dict[str, Any]] | None = None,
    session: AsyncSession = Depends(get_session),
) -> CRMSyncResponse:
    """
    Importe les donnees CRM directement (sans passer par Google Sheets API).

    Utilise quand l'acces OAuth/API n'est pas disponible mais qu'on a les donnees
    via d'autres moyens (ex: MCP Claude Code).

    Body JSON:
    {
        "clients": [{"ID": "...", "Nom": "...", ...}],
        "projects": [{"ID": "...", "Name": "...", ...}],
        "deliverables": [{"ID": "...", "Title": "...", ...}],
        "tasks": [{"ID": "...", "Title": "...", ...}]
    }
    """
    stats = new_sync_stats()

    # Import Clients
    if clients:
        logger.info(f"Importing {len(clients)} clients")
        for numero, raw_row in enumerate(clients, start=1):
            try:
                row = _sanitize_row(raw_row)
                _, created = await upsert_contact(session, row, safe_get=True)
                if created:
                    stats["contacts_created"] += 1
                else:
                    stats["contacts_updated"] += 1
            except ValueError:
                _signaler_ligne_invalide(stats, raw_row, "Clients", numero)
            except Exception as e:
                logger.error(f"Error importing contact {raw_row.get('ID', 'unknown')}: {e}")
                stats["errors"].append(f"Contact {raw_row.get('ID', 'unknown')}: {str(e)}")

    # Import Projects
    if projects:
        logger.info(f"Importing {len(projects)} projects")
        for numero, raw_row in enumerate(projects, start=1):
            try:
                row = _sanitize_row(raw_row)
                _, created = await upsert_project(session, row, safe_get=True)
                if created:
                    stats["projects_created"] += 1
                else:
                    stats["projects_updated"] += 1
            except ValueError:
                _signaler_ligne_invalide(stats, raw_row, "Projets", numero)
            except Exception as e:
                logger.error(f"Error importing project {raw_row.get('ID', 'unknown')}: {e}")
                stats["errors"].append(f"Project {raw_row.get('ID', 'unknown')}: {str(e)}")

    # Import Deliverables
    if deliverables:
        logger.info(f"Importing {len(deliverables)} deliverables")
        for numero, raw_row in enumerate(deliverables, start=1):
            try:
                row = _sanitize_row(raw_row)
                _, created = await upsert_deliverable_from_import(session, row, safe_get=True)
                if created:
                    stats["deliverables_created"] += 1
                else:
                    stats["deliverables_updated"] += 1
            except ValueError:
                _signaler_ligne_invalide(stats, raw_row, "Livrables", numero)
            except Exception as e:
                logger.error(f"Error importing deliverable {raw_row.get('ID', 'unknown')}: {e}")
                stats["errors"].append(f"Deliverable {raw_row.get('ID', 'unknown')}: {str(e)}")

    # Import Tasks
    if tasks:
        logger.info(f"Importing {len(tasks)} tasks")
        for numero, raw_row in enumerate(tasks, start=1):
            try:
                row = _sanitize_row(raw_row)
                _, created = await upsert_task(session, row, safe_get=True)
                if created:
                    stats["tasks_created"] += 1
                else:
                    stats["tasks_updated"] += 1
            except ValueError:
                _signaler_ligne_invalide(stats, raw_row, "Tâches", numero)
            except Exception as e:
                logger.error(f"Error importing task {raw_row.get('ID', 'unknown')}: {e}")
                stats["errors"].append(f"Task {raw_row.get('ID', 'unknown')}: {str(e)}")

    await session.commit()

    # Mettre a jour le timestamp de derniere synchronisation
    now = await update_last_sync_time(session)

    total_synced = compute_total_synced(stats)

    return CRMSyncResponse(
        success=len(stats["errors"]) == 0,
        message=(
            f"Import incomplet : {total_synced} élément(s) enregistré(s), "
            f"{len(stats['errors'])} ligne(s) à vérifier."
            if stats["errors"] else f"Import terminé : {total_synced} élément(s)."
        ),
        stats=CRMSyncStatsResponse(**stats, total_synced=total_synced),
        sync_time=now,
    )
