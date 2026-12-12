"""Noms de contacts visibles dans les réglages et suggérés à Turbo en local."""

from collections.abc import Callable
from functools import lru_cache
from pathlib import Path

from app.models.entities import Contact
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import col, or_, select

NOMBRE_MAX_NOMS = 40
# La moitié du contexte de décodage de Whisper, moins un jeton.
JETONS_MAX_NOMS = 223


@lru_cache(maxsize=1)
def _compter_jetons(modele: Path) -> Callable[[str], int]:
    from tokenizers import Tokenizer

    tokenizer = Tokenizer.from_file(str(modele / "tokenizer.json"))

    def compter(texte: str) -> int:
        return len(tokenizer.encode(texte, add_special_tokens=False).ids)

    return compter


async def noms_recents(session: AsyncSession, modele: Path) -> list[str]:
    """Lit uniquement les champs du nom des contacts disponibles hors projet."""
    requete = (
        select(Contact.first_name, Contact.last_name, Contact.company)
        .where(or_(col(Contact.scope) == "global", col(Contact.scope).is_(None)))
        .order_by(col(Contact.updated_at).desc(), col(Contact.id))
        .execution_options(yield_per=100)
    )
    compter = _compter_jetons(modele)
    noms: list[str] = []
    deja_vus: set[str] = set()
    lignes = await session.stream(requete)
    try:
        async for prenom, nom, societe in lignes:
            nom_complet = " ".join(f"{prenom or ''} {nom or ''}".split())
            libelle = nom_complet or " ".join((societe or "").split())
            cle = libelle.casefold()
            if not libelle or "<|" in libelle or cle in deja_vus:
                continue
            taille = compter(" " + ", ".join([*noms, libelle]))
            if taille > JETONS_MAX_NOMS:
                continue
            noms.append(libelle)
            deja_vus.add(cle)
            if len(noms) == NOMBRE_MAX_NOMS or taille == JETONS_MAX_NOMS:
                break
    finally:
        await lignes.close()
    return noms
