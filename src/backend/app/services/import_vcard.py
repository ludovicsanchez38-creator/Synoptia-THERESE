"""Import de contacts depuis un fichier vCard (.vcf), commun aux deux portes.

B-1381 (persona Nathalie, cycle 13) : le Pipeline (`/api/crm/import/vcf`) et
Contacts (`/api/memory/contacts/import`) avaient chacun leur copie de l'import,
avec deux règles de doublon (e-mail seul d'un côté, e-mail puis prénom et nom
de l'autre) et deux jeux de messages, dont un sans accents. Les deux routes
délèguent ici : une règle, un bilan.
"""

from __future__ import annotations

import logging
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.models.entities import Contact
from app.services.civil_time import date_civile_paris
from app.services.import_service import parse_vcf_avec_ecarts, resume_des_ecarts
from app.services.scoring import calculate_base_score
from sqlalchemy import func
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select

logger = logging.getLogger(__name__)

TAILLE_MAX_OCTETS = 1_000_000
CHAMPS_IMPORTES = ("first_name", "last_name", "company", "phone", "address", "notes")


class ImportRefuse(ValueError):
    """Le fichier est refusé avant toute écriture ; le message va à l'écran."""


class _NomAmbigu:
    """Plusieurs fiches portent ce prénom et ce nom (B-1706)."""


def verifier_le_fichier(nom_du_fichier: str | None, contenu: bytes) -> None:
    if not nom_du_fichier or not nom_du_fichier.lower().endswith(".vcf"):
        raise ImportRefuse("Le fichier doit être au format .vcf")
    if len(contenu) > TAILLE_MAX_OCTETS:
        raise ImportRefuse("Fichier trop volumineux (max 1 Mo)")


def _autre_prenom(carte: dict[str, Any], fiche: Contact) -> bool:
    """Même nom de famille, deux prénoms entiers et différents : deux personnes, comme à la création dans la conversation."""
    from app.services.memory_tools import _meme_prenom, _nom_complet_normalise

    prenom, sien = _nom_complet_normalise(carte.get("first_name"), None), _nom_complet_normalise(fiche.first_name, None)
    famille, sienne = _nom_complet_normalise(None, carte.get("last_name")), _nom_complet_normalise(None, fiche.last_name)
    return bool(prenom and sien and famille and famille == sienne) and not _meme_prenom(prenom, sien)


async def _fiche_existante(
    session: AsyncSession, carte: dict[str, Any]
) -> Contact | _NomAmbigu | None:
    """Même personne : même e-mail, sinon mêmes prénom et nom.

    B-1706 : si plusieurs fiches portent ce prénom et ce nom, l'appariement
    par le nom est ambigu. On n'en retient aucune.
    """
    if carte.get("email"):
        memes = (
            await session.execute(select(Contact).where(Contact.email == carte["email"]))
        ).scalars().all()
        for trouvee in memes:
            # 0.94 : un couple partage souvent une adresse. Paul Martin prenait la fiche d'Anne Martin, nom compris.
            if not _autre_prenom(carte, trouvee):
                return trouvee
    if carte.get("first_name") and carte.get("last_name"):
        homonymes = (
            await session.execute(
                select(Contact)
                .where(
                    Contact.first_name == carte["first_name"],
                    Contact.last_name == carte["last_name"],
                )
                .limit(2)
            )
        ).scalars().all()
        if len(homonymes) > 1:
            return _NomAmbigu()
        if homonymes:
            return homonymes[0]
        return None
    # 0.94 : « Papa », « Point P ». Un seul nom ne dit pas qui c'est, le numéro si ; sans cela, le même carnet importé deux fois doublait ces fiches.
    prenom, nom, societe = (str(carte.get(champ) or "").strip() for champ in ("first_name", "last_name", "company"))
    numero = re.sub(r"\D", "", str(carte.get("phone") or ""))
    if numero and (prenom or nom or societe):
        proches = (await session.execute(select(Contact).where(
            func.coalesce(Contact.first_name, "") == prenom, func.coalesce(Contact.last_name, "") == nom,
            *([] if prenom or nom else [Contact.company == societe])))).scalars().all()
        for fiche in proches:
            if re.sub(r"\D", "", fiche.phone or "") == numero:
                return fiche
    return None


async def importer_des_vcard(
    session: AsyncSession,
    nom_du_fichier: str | None,
    contenu: bytes,
    *,
    mettre_a_jour: bool,
) -> dict[str, Any]:
    verifier_le_fichier(nom_du_fichier, contenu)
    try:
        cartes, ecartees, nb_cartes = parse_vcf_avec_ecarts(contenu)
    except Exception as e:
        logger.error("Erreur parsing VCF: %s", e)
        # B-552 : le texte brut de vobject (anglais, numéro de ligne interne)
        # ne traverse pas jusqu'à l'écran.
        raise ImportRefuse(
            "Fichier VCF invalide : il ne respecte pas le format vCard attendu. "
            "Vérifie qu'il s'agit bien d'un export de contacts."
        ) from e

    bilan: dict[str, Any] = {
        "created": 0, "updated": 0, "deja_a_jour": 0, "skipped": 0,
        "courriels_gardes": 0, "non_rapprochees": 0, "total": nb_cartes, "ecartees": ecartees,
    }
    if not cartes:
        bilan["message"] = (
            f"Aucun contact importé, {resume_des_ecarts(ecartees)}" if ecartees
            else "Aucun contact trouvé dans le fichier"
        )
        return bilan

    # 0.94 (un testeur, 2 190 fiches d'un coup) : « des contacts fantômes » dont rien ne disait d'où ils venaient.
    origine = f"Import vCard du {date_civile_paris():%d/%m/%Y} : {Path(nom_du_fichier or '').name[:80]}"
    a_indexer: list[Contact] = []
    for carte in cartes:
        existante = await _fiche_existante(session, carte)
        if isinstance(existante, _NomAmbigu):
            # Ni courriel, ni autre champ, ni fiche en plus.
            bilan["non_rapprochees"] += 1
            continue
        if existante is None:
            fiche = Contact(
                first_name=carte.get("first_name", ""),
                last_name=carte.get("last_name", ""),
                company=carte.get("company"),
                email=carte.get("email"),
                phone=carte.get("phone"),
                address=carte.get("address"),
                notes=carte.get("notes"),
            )
            # B-1382 : une fiche neuve reçoit le score de base.
            fiche.score = calculate_base_score(fiche)
            fiche.source = origine
            session.add(fiche)
            a_indexer.append(fiche)
            bilan["created"] += 1
        elif not mettre_a_jour:
            bilan["skipped"] += 1
        else:
            changements = {
                champ: carte[champ]
                for champ in CHAMPS_IMPORTES
                if carte.get(champ) and getattr(existante, champ) != carte[champ]
            }
            # B-1658 : une carte retrouvée par le nom apporte son courriel s'il
            # manque à la fiche ; un courriel différent ne l'écrase pas, il se dit.
            courriel = carte.get("email")
            if courriel and not existante.email:
                changements["email"] = courriel
            elif courriel and existante.email.strip().lower() != courriel.strip().lower():
                bilan["courriels_gardes"] += 1
            if not changements:
                # nathalie-04 : une fiche identique n'est pas « mise à jour ».
                bilan["deja_a_jour"] += 1
                continue
            for champ, valeur in changements.items():
                setattr(existante, champ, valeur)
            existante.updated_at = datetime.now(UTC)
            session.add(existante)
            a_indexer.append(existante)
            bilan["updated"] += 1

    await session.commit()
    # B-1180 : chaque fiche créée ou modifiée rejoint l'index sémantique.
    from app.routers.memory import indexer_fiches_en_arriere_plan

    indexer_fiches_en_arriere_plan(a_indexer)
    logger.info(
        "Import vCard : %s créés, %s mis à jour, %s déjà à jour, %s ignorés",
        bilan["created"], bilan["updated"], bilan["deja_a_jour"], bilan["skipped"],
    )

    morceaux = [f"{bilan['created']} contact(s) créé(s)"]
    if bilan["updated"]:
        morceaux.append(f"{bilan['updated']} mis à jour")
    if bilan["deja_a_jour"]:
        morceaux.append(f"{bilan['deja_a_jour']} déjà à jour")
    if bilan["skipped"]:
        morceaux.append(f"{bilan['skipped']} doublon(s) ignoré(s)")
    if bilan["courriels_gardes"]:
        morceaux.append(
            f"{bilan['courriels_gardes']} fiche(s) gardent leur courriel, différent de celui de la carte"
        )
    if bilan["non_rapprochees"] == 1:
        morceaux.append("1 carte non rapprochée : plusieurs fiches portent ce nom")
    elif bilan["non_rapprochees"]:
        morceaux.append(
            f"{bilan['non_rapprochees']} cartes non rapprochées : plusieurs fiches portent ce nom"
        )
    # B-1380 : l'écarté se dit.
    if ecartees:
        morceaux.append(resume_des_ecarts(ecartees))
    bilan["message"] = ", ".join(morceaux)
    return bilan
