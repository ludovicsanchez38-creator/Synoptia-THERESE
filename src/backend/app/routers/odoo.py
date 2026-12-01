"""Recherche et consultation Odoo, et confirmation à usage unique d’une écriture préparée."""

import asyncio
import hashlib
import re
from dataclasses import dataclass
from secrets import compare_digest, token_urlsafe
from typing import Annotated, Self

import httpx
from app.services.odoo import (
    ClientOdoo,
    ErreurOdoo,
    FicheClientOdoo,
    IdentifiantOdoo,
    NatureEcriture,
    PontOdoo,
)
from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

router = APIRouter(prefix="/odoo")


class DestinationOdoo(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    serveur: str = Field(max_length=400)
    base: str = Field(default="", max_length=128, pattern=r"^[!-~]*$")

    @field_validator("serveur")
    @classmethod
    def valider_serveur(cls, valeur: str) -> str:
        try:
            url = httpx.URL(valeur)
            if (
                url.scheme == "https" and url.host and not url.userinfo
                and url.raw_path == b"/" and not any(marque in valeur for marque in "?#\\@")
            ):
                return str(url).rstrip("/")
        except httpx.InvalidURL:
            pass
        raise ValueError("Indique l’adresse HTTPS du serveur, sans chemin ni identifiants.")


class RechercheOdoo(DestinationOdoo):
    recherche: str = Field(min_length=2, max_length=120)


class ConsultationOdoo(DestinationOdoo):
    client_id: IdentifiantOdoo


class PreparationOdoo(ConsultationOdoo):
    nature: NatureEcriture
    texte: str = Field(min_length=1, max_length=12000)

    @model_validator(mode="after")
    def verifier_titre(self) -> Self:
        if self.nature == "opportunite" and len(self.texte) > 200:
            raise ValueError("Le titre de l’opportunité doit contenir au plus 200 caractères.")
        return self


class ApercuOdoo(BaseModel):
    jeton: str
    serveur: str
    base: str
    client: ClientOdoo
    nature: NatureEcriture
    texte: str


class ConfirmationOdoo(BaseModel):
    model_config = ConfigDict(extra="forbid")

    jeton: str = Field(min_length=1, max_length=64)


@dataclass
class _ApercuEnAttente:
    apercu: ApercuOdoo
    empreinte_cle: bytes
    expiration: asyncio.TimerHandle


_apercus: dict[str, _ApercuEnAttente] = {}
_duree_apercu = 300
_max_apercus = 128
_entete_cle = Annotated[str | None, Header(alias="Authorization")]


def _cle_odoo(authorization: str | None) -> str:
    schema, _, cle = (authorization or "").partition(" ")
    if schema.lower() != "bearer" or not re.fullmatch(r"[!-~]{1,256}", cle):
        raise HTTPException(400, "Renseigne une clé API Odoo valide.")
    return cle


def _empreinte(cle: str) -> bytes:
    return hashlib.sha256(cle.encode("ascii")).digest()


def _retirer_apercu(jeton: str) -> None:
    attente = _apercus.pop(jeton, None)
    if attente:
        attente.expiration.cancel()


def _consommer_apercu(jeton: str, cle: str) -> ApercuOdoo:
    attente = _apercus.get(jeton)
    if attente is None or not compare_digest(attente.empreinte_cle, _empreinte(cle)):
        raise HTTPException(
            409, "Cet aperçu est indisponible. Si tu as déjà confirmé l’envoi, vérifie dans Odoo.",
        )
    # Aucun await entre la lecture et le retrait sur la boucle du moteur.
    _retirer_apercu(jeton)
    return attente.apercu


@router.post("/clients")
async def chercher_clients(
    demande: RechercheOdoo, authorization: _entete_cle = None,
) -> list[ClientOdoo]:
    pont = PontOdoo(demande.serveur, demande.base, _cle_odoo(authorization))
    try:
        clients: list[ClientOdoo] = await pont.chercher_clients(demande.recherche)
    except ErreurOdoo as erreur:
        raise HTTPException(erreur.statut, str(erreur)) from None
    return clients


@router.post("/fiche")
async def consulter_client(
    demande: ConsultationOdoo, authorization: _entete_cle = None,
) -> FicheClientOdoo:
    pont = PontOdoo(demande.serveur, demande.base, _cle_odoo(authorization))
    try:
        return await pont.consulter_client(demande.client_id)
    except ErreurOdoo as erreur:
        raise HTTPException(erreur.statut, str(erreur)) from None


@router.post("/apercus")
async def preparer_ecriture(
    demande: PreparationOdoo, authorization: _entete_cle = None,
) -> ApercuOdoo:
    cle = _cle_odoo(authorization)
    pont = PontOdoo(demande.serveur, demande.base, cle)
    try:
        client = await pont.lire_client(demande.client_id)
    except ErreurOdoo as erreur:
        raise HTTPException(erreur.statut, str(erreur)) from None

    if len(_apercus) >= _max_apercus:
        _retirer_apercu(next(iter(_apercus)))

    jeton = token_urlsafe(24)
    apercu = ApercuOdoo(
        jeton=jeton, serveur=demande.serveur, base=demande.base,
        client=client, nature=demande.nature, texte=demande.texte,
    )
    expiration = asyncio.get_running_loop().call_later(_duree_apercu, _retirer_apercu, jeton)
    _apercus[jeton] = _ApercuEnAttente(apercu, _empreinte(cle), expiration)
    return apercu


@router.post("/confirmations")
async def confirmer_ecriture(
    demande: ConfirmationOdoo, authorization: _entete_cle = None,
) -> dict[str, int]:
    cle = _cle_odoo(authorization)
    apercu = _consommer_apercu(demande.jeton, cle)
    pont = PontOdoo(apercu.serveur, apercu.base, cle)
    try:
        identifiant = await pont.ecrire(apercu.client.id, apercu.nature, apercu.texte)
    except ErreurOdoo as erreur:
        raise HTTPException(erreur.statut, str(erreur)) from None
    return {"id": identifiant}


@router.post("/annulations")
async def annuler_ecriture(
    demande: ConfirmationOdoo, authorization: _entete_cle = None,
) -> dict[str, bool]:
    _consommer_apercu(demande.jeton, _cle_odoo(authorization))
    return {"annule": True}
