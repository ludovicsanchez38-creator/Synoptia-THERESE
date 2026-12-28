"""Une adresse en pointillés sur un document repris pour une société du carnet."""

from __future__ import annotations

import re

from app.models.entities import Contact
from app.services.retouche.commun import cellules, cle, permis
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import col, select

_A_VERIFIER = "L’adresse reste en pointillés. Vérifie-la avant d’utiliser la copie."


async def adresse_de_la_fiche(session: AsyncSession, contenu: str, message: str, autorise: bool) -> tuple[str, str]:
    """N’utiliser qu’une fiche globale unique, pour le client que la personne a elle-même cité."""
    lignes = contenu.splitlines(keepends=True)
    societes: list[tuple[int, str]] = []
    blancs: list[int] = []
    for i, ligne in enumerate(lignes):
        if not ligne.lstrip().startswith("|"):
            continue
        cases = cellules(ligne)
        if len(cases) != 2:
            continue
        nom, valeur = cle(cases[0]).rstrip(":").casefold(), cases[1]
        if nom in ("client", "société", "destinataire") and valeur:
            societes.append((i, cle(valeur)))
        if nom in ("adresse", "adresse postale") and re.fullmatch(r"[.…\s]+", valeur):
            blancs.append(i)
    if not blancs:
        return contenu, ""
    if not autorise or permis(message).vide or len(societes) != 1 or len(blancs) != 1:
        return contenu, _A_VERIFIER
    rang, societe = societes[0]
    adresse = blancs[0]
    if not all(ligne.lstrip().startswith("|") for ligne in lignes[min(rang, adresse):max(rang, adresse)]):
        return contenu, _A_VERIFIER
    if not societe or not re.search(rf"(?<!\w){re.escape(societe.casefold())}(?!\w)", cle(message).casefold()):
        return contenu, _A_VERIFIER
    # NOCASE de SQLite ne reconnaît pas « É » et « é » comme la même lettre.
    # Comparer les noms avant de lire l’adresse de la seule fiche retenue.
    fiches = await session.execute(select(Contact.id, Contact.company).where(
        Contact.scope == "global", col(Contact.company).is_not(None),
    ))
    ids = [identifiant for identifiant, nom in fiches if nom and cle(nom).casefold() == societe.casefold()]
    if len(ids) != 1:
        return contenu, _A_VERIFIER
    resultat = await session.execute(select(Contact.address).where(Contact.id == ids[0], Contact.scope == "global"))
    valeur = " ".join((resultat.scalar_one_or_none() or "").split())
    if not valeur or "|" in valeur or "<" in valeur:
        return contenu, _A_VERIFIER
    ligne = lignes[adresse]
    debut = ligne.index("|", ligne.index("|") + 1) + 1
    fin = ligne.find("|", debut)
    lignes[adresse] = ligne[:debut] + " " + valeur + (" " + ligne[fin:] if fin >= 0 else "\n")
    return "".join(lignes), "Adresse reprise de la fiche du client. Vérifie qu’elle convient pour ce document."
