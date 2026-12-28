"""Solde d'une facture et encaissements datés, indépendants du contenu émis."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from app.models.entities import Invoice
from app.services.invoice_status import statut_effectif_facture
from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select

OUVERTES = ("sent", "overdue", "partial")
# Sur le texte normalisé (accents, capitales et espaces insécables repliés).
MONTANTS = re.compile(r"(?<![\w.,])([-+]?\d+(?: \d{3})*(?:[.,]\d+)?)\s*(€|euros?\b|eur\b|chf\b|usd\b|gbp\b|cad\b|ca\$|\$|£)")


def devise_de(symbole: str) -> str:
    return {"€": "EUR", "euro": "EUR", "euros": "EUR", "£": "GBP", "$": "USD", "ca$": "CAD"}.get(symbole, symbole.upper())


def centimes(valeur: Any) -> int:
    """Ne pas arrondir un montant saisi, ni accepter un booléen comme 1 €."""
    texte = str(valeur).strip().replace(",", ".")
    if not re.fullmatch(r"[0-9]{1,14}(?:\.[0-9]{1,2})?", texte) or Decimal(texte) <= 0:
        raise HTTPException(400, "Indique un montant positif avec deux décimales au maximum.")
    return int(Decimal(texte) * 100)


def jour_du_paiement(brut: str | None) -> date:
    """Date civile du poste, sans conversion de minuit vers une autre journée."""
    if brut is None:
        return date.today()
    try:
        jour = datetime.fromisoformat(brut).date()
    except (ValueError, TypeError) as erreur:
        raise HTTPException(400, "Indique la date du paiement au format AAAA-MM-JJ.") from erreur
    if jour > date.today():
        raise HTTPException(400, "La date du paiement ne peut pas être dans le futur.")
    return jour


@dataclass(frozen=True)
class Versement:
    jour: date
    centimes: int


def historique(piece: Any) -> list[Versement]:
    """Les règlements uniques antérieurs se lisent sans leur inventer une date."""
    journal = getattr(piece, "versements", None)
    if journal is None and piece.status != "partial":
        if piece.status == "paid" and piece.payment_date:
            return [Versement(piece.payment_date.date(), round(piece.total_ttc * 100))]
        return []
    try:
        if not isinstance(journal, str):
            raise ValueError
        lignes = [Versement(date.fromisoformat(jour), n) for jour, n in json.loads(journal)]
        recu = sum(v.centimes for v in lignes)
        total = centimes(piece.total_ttc)
        if (lignes and all(type(v.centimes) is int and v.centimes > 0 for v in lignes)
                and ((piece.status == "partial" and recu < total) or (piece.status == "paid" and recu == total))):
            return lignes
    except (TypeError, ValueError):
        pass
    raise HTTPException(409, "Les paiements de cette facture sont incohérents. Vérifie les règlements avant de poursuivre.")


def anomalie(piece: Any) -> str | None:
    """Isoler les seules incohérences connues sans masquer une erreur de lecture de la base."""
    if piece.document_type != "facture":
        return None
    if getattr(piece, "solde_devis", None):
        from app.services.solde_devis import lire_lien

        try:
            lire_lien(piece)
        except HTTPException as erreur:
            if erreur.status_code != 409:
                raise
            return str(erreur.detail)
    if piece.status == "partial" or getattr(piece, "versements", None) is not None:
        try:
            historique(piece)
        except HTTPException as erreur:
            if erreur.status_code not in (400, 409):
                raise
            if piece.status == "paid":
                return "Facture marquée payée, mais les versements ne confirment pas le règlement intégral. Vérifie tes relevés."
            return "Les versements ne concordent pas avec la facture. Vérifie tes relevés."
    return None


def verifier_suivi(piece: Invoice) -> None:
    if raison := anomalie(piece):
        raise HTTPException(409, raison)


def reste_du(piece: Any) -> float:
    if getattr(piece, "status", None) == "partial":
        return (centimes(piece.total_ttc) - sum(v.centimes for v in historique(piece))) / 100
    if getattr(piece, "status", None) == "paid":
        return 0
    return float(piece.total_ttc or 0)


def en_retard(piece: Any) -> bool:
    statut = "sent" if piece.status == "partial" else piece.status
    return bool(statut_effectif_facture(statut, piece.document_type, piece.due_date) == "overdue")


def bilan(piece: Invoice) -> dict[str, Any]:
    """Détail pour l'écran, sans toucher à la valeur de la facture."""
    if piece.document_type != "facture" or piece.status not in (*OUVERTES, "paid"):
        return {}
    lignes = historique(piece)
    return {
        "versements": [{"date": v.jour.isoformat(), "montant": v.centimes / 100} for v in lignes],
        "montant_regle": piece.total_ttc if piece.status == "paid" else sum(v.centimes for v in lignes) / 100,
        "reste_du": reste_du(piece), "en_retard": en_retard(piece),
    }


def pendant(piece: Any, du: date | None, au: date | None) -> list[Versement]:
    return [v for v in historique(piece) if (du is None or du <= v.jour) and (au is None or v.jour <= au)]


async def avoirs_ouverts(session: AsyncSession, ids: list[str]) -> set[str]:
    """Un avoir non remboursé est déjà déduit de l'encours, jamais l'imputer d'office."""
    if not ids:
        return set()
    requete = select(Invoice.converted_from_id).where(
        Invoice.document_type == "avoir", Invoice.status.in_(OUVERTES), Invoice.converted_from_id.in_(ids))
    return {i for i in (await session.execute(requete)).scalars() if i}


def verifier(piece: Invoice, montant: int, avant: int) -> None:
    verifier_suivi(piece)
    if piece.document_type != "facture" or piece.status not in OUVERTES or piece.invoice_number.startswith("PROV-"):
        raise HTTPException(409, "Seule une facture émise et non soldée peut recevoir ce paiement.")
    if avant != centimes(reste_du(piece)):
        raise HTTPException(409, "Le reste dû a changé. Vérifie la facture avant d’enregistrer ce paiement.")
    if montant <= 0 or montant > avant:
        raise HTTPException(400, "Le montant du paiement doit être positif et ne peut pas dépasser le reste dû.")


async def enregistrer(session: AsyncSession, piece: Invoice, jour: date, montant: int, avant: int) -> None:
    """Après réservation SQLite et relecture. Le dernier paiement solde exactement le reliquat."""
    verifier(piece, montant, avant)
    lignes = [*historique(piece), Versement(jour, montant)]
    soldee = montant == avant
    # Une facture réglée en une fois garde le format historique et son sélecteur de statut.
    if len(lignes) > 1 or not soldee:
        piece.versements = json.dumps([(v.jour.isoformat(), v.centimes) for v in lignes])
    piece.status = "paid" if soldee else "partial"
    piece.payment_date = datetime.combine(max(v.jour for v in lignes), datetime.min.time()) if soldee else None
    piece.updated_at = datetime.now(UTC)
    session.add(piece)
    await session.commit()
