"""Régler, lire et arrêter le point qui revient et les rappels à l'heure dite (0.93)."""

from datetime import UTC, date, datetime, time
from typing import Any

from app.models.database import get_session
from app.models.entities import Programmation
from app.services import programmations
from app.services.memory_tools import ecritures_de_fond_suspendues
from app.services.point_du_jour import composer_le_point
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter()
_HEURE = r'^(?:[01][0-9]|2[0-3]):[0-5][0-9]$'
#: Au-delà, un rappel est presque toujours une faute d'année.
RAPPELS_AU_PLUS = 50


class ReglagePoint(BaseModel):
    id: str | None = Field(default=None, min_length=1)
    message_id: str | None = Field(default=None, min_length=1)
    version: str | None = None
    heure: str = Field(pattern=_HEURE)
    jours: str = Field(pattern=r'^[1-7]{1,7}$')


class DemandeRappel(BaseModel):
    texte: str = Field(min_length=1, max_length=500)
    le: date
    heure: str = Field(pattern=_HEURE)

    @field_validator('texte')
    @classmethod
    def _une_phrase(cls, valeur: str) -> str:
        propre = ' '.join(valeur.split())
        if not propre:
            raise ValueError('Écris ce dont tu veux te souvenir.')
        return propre


def _refuser_pendant_une_operation() -> None:
    if ecritures_de_fond_suspendues():
        raise HTTPException(503, 'Une opération sur tes données est en cours. Réessaie ensuite.')


@router.get('')
async def lister(reponse: Response, session: AsyncSession = Depends(get_session)) -> list[dict[str, Any]]:
    reponse.headers['Cache-Control'] = 'no-store'
    maintenant = datetime.now()
    return [programmations.resume(p, maintenant) for p in await programmations.programmations_actives(session)]


@router.put('/point')
async def regler_le_point(reglage: ReglagePoint, session: AsyncSession = Depends(get_session)) -> dict[str, Any]:
    _refuser_pendant_une_operation()
    # Vérifier le doublon et enregistrer dans la même transaction, même après deux clics.
    await session.execute(text('BEGIN IMMEDIATE'))
    try:
        prog = await programmations.regler_le_point(
            session, reglage.heure, reglage.jours, identifiant=reglage.id, version=reglage.version,
        )
        if reglage.message_id:
            await programmations.lier_la_carte(session, reglage.message_id, prog.id)
    except HTTPException:
        await session.rollback()
        raise
    await session.commit()
    await session.refresh(prog)
    regle: dict[str, Any] = programmations.resume(prog)
    return regle


@router.post('/point/maintenant')
async def preparer_le_point_maintenant(
    session: AsyncSession = Depends(get_session), programmation_id: str | None = None,
) -> dict[str, str]:
    """« Voir le point maintenant » dans le fil choisi, sans décaler la prochaine échéance."""
    _refuser_pendant_une_operation()
    points = await programmations.points_actifs(session)
    if programmation_id is None and len(points) > 1:
        raise HTTPException(409, 'Choisis le point que tu veux voir.')
    choisi = next((p for p in points if programmation_id is None or p.id == programmation_id), None)
    if choisi is None:
        raise HTTPException(404, 'Ce point n’est pas programmé.')
    identifiant = choisi.id
    maintenant = datetime.now()
    contenu = await composer_le_point(session, maintenant)
    # La boîte peut répondre lentement. Ne pas ressusciter un point arrêté entre-temps,
    # ni créer un deuxième fil si le passage automatique a eu lieu pendant la lecture.
    await session.rollback()
    _refuser_pendant_une_operation()
    await session.execute(text('BEGIN IMMEDIATE'))
    prog = await session.get(Programmation, identifiant, populate_existing=True)
    if prog is None or not prog.actif or prog.genre != programmations.POINT:
        raise HTTPException(404, 'Ce point est déjà arrêté.')
    fil = await programmations.deposer_le_point(session, prog, contenu, maintenant, 'Mon point, maintenant')
    await session.commit()
    return {'conversation_id': fil.id}


@router.post('/rappels')
async def poser_un_rappel(demande: DemandeRappel, session: AsyncSession = Depends(get_session)) -> dict[str, Any]:
    _refuser_pendant_une_operation()
    maintenant = datetime.now()
    if datetime.combine(demande.le, time.fromisoformat(demande.heure)) <= maintenant:
        raise HTTPException(422, 'Choisis une date et une heure à venir.')
    actives = await programmations.programmations_actives(session)
    if sum(p.genre == programmations.RAPPEL for p in actives) >= RAPPELS_AU_PLUS:
        raise HTTPException(409, f'Tu as déjà {RAPPELS_AU_PLUS} rappels en attente.')
    prog = Programmation(
        genre=programmations.RAPPEL, texte=demande.texte, heure=demande.heure, le=demande.le.isoformat(),
        derniere_echeance=maintenant.strftime('%Y-%m-%dT%H:%M'),
    )
    session.add(prog)
    await session.commit()
    await session.refresh(prog)
    pose: dict[str, Any] = programmations.resume(prog, maintenant)
    return pose


@router.put('/rappels/{programmation_id}')
async def deplacer_un_rappel(
    programmation_id: str, demande: DemandeRappel, session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """Le même rappel, à un autre moment ou avec un autre texte : jamais deux rappels, ni zéro."""
    _refuser_pendant_une_operation()
    maintenant = datetime.now()
    if datetime.combine(demande.le, time.fromisoformat(demande.heure)) <= maintenant:
        raise HTTPException(422, 'Choisis une date et une heure à venir.')
    prog = await session.get(Programmation, programmation_id)
    if prog is None or not prog.actif or prog.genre != programmations.RAPPEL:
        raise HTTPException(404, 'Ce rappel est déjà passé ou annulé.')
    prog.texte, prog.heure, prog.le = demande.texte, demande.heure, demande.le.isoformat()
    prog.derniere_echeance, prog.updated_at = maintenant.strftime('%Y-%m-%dT%H:%M'), datetime.now(UTC)
    session.add(prog)
    await session.commit()
    await session.refresh(prog)
    deplace: dict[str, Any] = programmations.resume(prog, maintenant)
    return deplace


@router.delete('/{programmation_id}')
async def arreter(
    programmation_id: str, session: AsyncSession = Depends(get_session), version: str | None = None,
) -> dict[str, bool]:
    _refuser_pendant_une_operation()
    await session.execute(text('BEGIN IMMEDIATE'))
    prog = await session.get(Programmation, programmation_id, populate_existing=True)
    if prog is None or not prog.actif:
        await session.rollback()
        raise HTTPException(404, 'Cette programmation est déjà arrêtée.')
    if version is not None and (prog.genre != programmations.POINT or version != f'{prog.jours} {prog.heure}'):
        await session.rollback()
        raise HTTPException(409, 'Ce point a changé depuis cette carte. Vérifie son nouvel horaire.')
    prog.actif = False
    prog.updated_at = datetime.now(UTC)
    session.add(prog)
    await session.commit()
    return {'arrete': True}
