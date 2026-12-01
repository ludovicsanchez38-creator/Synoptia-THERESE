"""Contrat de saisie d’un brouillon stocké dans la base locale."""

from typing import Annotated

from app.models.schemas import adresse_unique_valide
from app.services.ecritures_bot import TitreBot, verifier_corps, verifier_ligne
from pydantic import AfterValidator, BaseModel, ConfigDict, Field


def _verifier_adresse(valeur: str) -> str:
    verifier_ligne(valeur)
    adresse = valeur.strip()
    if not adresse_unique_valide(adresse):
        raise ValueError("Saisis une seule adresse par destinataire.")
    return adresse


AdresseBrouillon = Annotated[str, Field(min_length=1, max_length=254), AfterValidator(_verifier_adresse)]


class ContenuBrouillonCourrielLocal(BaseModel):
    model_config = ConfigDict(extra="forbid")

    destinataires: list[AdresseBrouillon] = Field(min_length=1, max_length=10)
    objet: TitreBot
    texte: Annotated[str, Field(min_length=1, max_length=5000), AfterValidator(verifier_corps)]
