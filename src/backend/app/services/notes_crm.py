"""Enregistrement des notes datées dans la chronologie d'une fiche CRM."""

import datetime
import json
import re
from typing import Annotated, Any

from app.models.entities import Activity, Contact
from app.services.action_journal import verifier_texte
from fastapi import HTTPException
from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
)
from sqlalchemy import case, func
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement
from sqlmodel import col, select

_DATE_CIVILE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_CONTROLES_INTERDITS = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")


def _nettoyer_texte(valeur: Any) -> Any:
    if isinstance(valeur, str):
        if _CONTROLES_INTERDITS.search(valeur):
            raise ValueError("Le texte contient un caractère de contrôle.")
        return valeur.strip()
    return valeur


_Etape = Annotated[str, StringConstraints(min_length=1, max_length=300), BeforeValidator(_nettoyer_texte)]
_Titre = Annotated[str, StringConstraints(min_length=1, max_length=160), BeforeValidator(_nettoyer_texte)]


def _date_civile(valeur: Any) -> datetime.date:
    if type(valeur) is datetime.date:
        return valeur
    if not isinstance(valeur, str) or not _DATE_CIVILE.fullmatch(valeur):
        raise ValueError("Saisis un jour civil au format AAAA-MM-JJ.")
    try:
        return datetime.date.fromisoformat(valeur)
    except ValueError:
        raise ValueError("Ce jour n’existe pas dans le calendrier.") from None


DateCivile = Annotated[datetime.date, BeforeValidator(_date_civile)]


class NoteDatee(BaseModel):
    """Saisie validée, avec le jour civil de l'échange et l'identifiant de la fiche."""

    model_config = ConfigDict(extra="forbid")

    fiche_id: str = Field(min_length=1)
    date: DateCivile
    titre: _Titre
    texte: str = Field(min_length=1, max_length=1200)
    prochaines_etapes: list[_Etape] = Field(default_factory=list, max_length=10)

    @field_validator("fiche_id")
    @classmethod
    def _fiche_identifiee(cls, valeur: str) -> str:
        if not valeur.strip():
            raise ValueError("Choisis une fiche CRM.")
        return valeur

    @field_validator("texte", mode="before")
    @classmethod
    def _texte_saisi(cls, valeur: Any) -> Any:
        return _nettoyer_texte(valeur)


class RappelDeNote(BaseModel):
    model_config = ConfigDict(extra="forbid")

    titre: _Titre
    date: DateCivile


class SaisieNoteRendezVous(NoteDatee):
    rappel: RappelDeNote | None = None


def metadonnees_note_datee(extra: dict[str, Any]) -> dict[str, Any]:
    """Extrait les champs réservés à la note datée pour la lecture ou la correction."""
    note = extra.get("note_datee")
    if not isinstance(note, dict):
        return {}
    date_metier = note.get("date_metier")
    etapes = note.get("prochaines_etapes")
    if not isinstance(date_metier, str) or not isinstance(etapes, list):
        return {}
    if not all(isinstance(etape, str) for etape in etapes):
        return {}
    try:
        _date_civile(date_metier)
    except ValueError:
        return {}
    return {"date_metier": date_metier, "prochaines_etapes": etapes}


def jour_chronologique_activite() -> ColumnElement[str]:
    """Jour de l’échange pour une note datée, jour de saisie pour les autres activités."""
    donnees = col(Activity.extra_data)
    extra = case((func.json_valid(donnees), donnees), else_="{}")
    jour_note = func.json_extract(extra, "$.note_datee.date_metier")
    note_datee = (
        (col(Activity.type) == "note")
        & (func.json_type(extra, "$.note_datee.prochaines_etapes") == "array")
        & jour_note.between("0001-01-01", "9999-12-31")
        & (jour_note == func.date(jour_note, "+0 days"))
    )
    return case((note_datee, jour_note), else_=func.date(col(Activity.created_at)))


async def enregistrer_note_datee(
    session: AsyncSession, note: NoteDatee, *, activite_id: str | None = None,
) -> Activity:
    """Écrit la note dans la transaction dont l'appelant possède le commit.

    L'appelant prend le verrou d'écriture SQLite avant de vérifier la portée
    de la cible et d'appeler ce service. Une fiche au nom d'une entreprise se
    sélectionne aussi par son identifiant.
    """
    if await session.scalar(select(col(Contact.id)).where(col(Contact.id) == note.fiche_id)) is None:
        raise HTTPException(404, "Fiche CRM introuvable.")
    extra = json.dumps(
        {"note_datee": {"date_metier": note.date.isoformat(), "prochaines_etapes": note.prochaines_etapes}},
        ensure_ascii=False,
    )
    verifier_texte(note.titre, note.texte, extra)
    activite = Activity(
        contact_id=note.fiche_id,
        type="note",
        title=note.titre,
        description=note.texte,
        extra_data=extra,
    )
    if activite_id is not None:
        activite.id = activite_id
    session.add(activite)
    await session.flush()
    return activite
