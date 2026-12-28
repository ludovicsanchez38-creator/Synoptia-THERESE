"""Solde d'une facture et encaissements datés, indépendants du contenu émis."""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from app.models.entities import Invoice
from app.services.invoice_status import statut_effectif_facture
from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import col, select

OUVERTES = ("sent", "overdue", "partial")
#: Statuts d'une pièce sortie du brouillon.
EMISES = (*OUVERTES, "paid")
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


def _en_centimes(valeur: Any) -> int:
    return round(float(valeur or 0) * 100)


def avoirs_emis(piece: Any) -> int:
    """Ce que les avoirs émis retirent à cette facture. Un avoir en brouillon ne retire rien."""
    if piece.document_type != "facture":
        return 0
    return sum(_en_centimes(a.total_ttc) for a in getattr(piece, "avoirs", None) or () if a.status in EMISES)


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
        # Un avoir émis avant ou après le dernier versement abaisse la somme qui solde la facture.
        if (lignes and all(type(v.centimes) is int and v.centimes > 0 for v in lignes)
                and ((piece.status == "partial" and recu < total)
                     or (piece.status == "paid" and total - avoirs_emis(piece) <= recu <= total))):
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
    """Le seul calcul du reste dû : TTC, moins les versements, moins les avoirs émis.

    La fiche, la liste, l'accueil, les relances, le papier et la conversation lisent cette valeur."""
    statut = getattr(piece, "status", None)
    if statut == "paid":
        return 0
    avoirs = avoirs_emis(piece) if statut in OUVERTES else 0
    if statut != "partial" and not avoirs:
        return float(piece.total_ttc or 0)
    recu = sum(v.centimes for v in historique(piece)) if statut == "partial" else 0
    return max(0, _en_centimes(piece.total_ttc) - recu - avoirs) / 100


def soldee_par_avoir(piece: Any) -> bool:
    """Plus rien n'est dû alors que le statut en base est encore « envoyée » ou « partiellement payée »."""
    try:
        return piece.status in OUVERTES and avoirs_emis(piece) > 0 and reste_du(piece) == 0
    except HTTPException:
        return False  # Versements illisibles : l'anomalie se dit ailleurs, le statut ne change pas.


def statut_vu(piece: Any, *, aujourd_hui: date | None = None) -> str:
    """Le statut montré partout. Payée si la personne a reçu le reste, annulée si l'avoir a tout repris."""
    if soldee_par_avoir(piece):
        return "paid" if piece.status == "partial" else "cancelled"
    statut: str = statut_effectif_facture(piece.status, piece.document_type, piece.due_date, aujourd_hui=aujourd_hui)
    return statut


def solde_le(piece: Any) -> str | None:
    """Le jour du règlement montré avec le statut « Payée »."""
    if piece.payment_date:
        jour: str = piece.payment_date.isoformat()
        return jour
    if soldee_par_avoir(piece) and (lignes := historique(piece)):
        return datetime.combine(max(v.jour for v in lignes), datetime.min.time()).isoformat()
    return None


async def soldees_par_avoir(session: AsyncSession) -> dict[str, str]:
    """{facture: statut montré} pour celles qu'un avoir a soldées sans que leur statut en base ait bougé."""
    corrigees = select(Invoice.converted_from_id).where(Invoice.document_type == "avoir", col(Invoice.status).in_(EMISES))
    requete = select(Invoice).where(
        Invoice.document_type == "facture", col(Invoice.status).in_(OUVERTES), col(Invoice.id).in_(corrigees))
    return {p.id: statut_vu(p) for p in (await session.execute(requete)).scalars() if soldee_par_avoir(p)}


def en_retard(piece: Any) -> bool:
    statut = "sent" if piece.status == "partial" else piece.status
    return bool(statut_effectif_facture(statut, piece.document_type, piece.due_date) == "overdue") and not soldee_par_avoir(piece)


def bilan(piece: Invoice) -> dict[str, Any]:
    """Détail pour l'écran, sans toucher à la valeur de la facture."""
    if piece.document_type != "facture" or piece.status not in EMISES:
        return {}
    lignes = historique(piece)
    return {
        "versements": [{"date": v.jour.isoformat(), "montant": v.centimes / 100} for v in lignes],
        "montant_regle": sum(v.centimes for v in lignes) / 100 if lignes or piece.status != "paid" else piece.total_ttc,
        "avoirs_deduits": avoirs_emis(piece) / 100,
        "reste_du": reste_du(piece), "en_retard": en_retard(piece),
    }


def a_rendre(avoir: Any, facture: Any | None) -> int:
    """La part d'un avoir qui revient au client. Le reste est déjà déduit de ce qu'il devait encore.

    Sans facture connue, ou sur une facture payée en entier, c'est tout l'avoir."""
    total = _en_centimes(avoir.total_ttc)
    if facture is None or facture.document_type != "facture" or anomalie(facture):
        return total
    recu = sum(v.centimes for v in historique(facture))
    impaye = 0 if facture.status == "paid" and not recu else max(0, _en_centimes(facture.total_ttc) - recu)
    for autre in sorted((a for a in facture.avoirs if a.status in EMISES), key=lambda a: (a.issue_date, a.invoice_number)):
        impute = min(impaye, _en_centimes(autre.total_ttc))
        if autre.id == avoir.id:
            return total - impute
        impaye -= impute
    return total


async def factures_corrigees(session: AsyncSession, pieces: Iterable[Any]) -> dict[str, Invoice]:
    """{identifiant de l'avoir: sa facture, avec tous ses avoirs}."""
    liens = {p.id: p.converted_from_id for p in pieces if p.document_type == "avoir" and p.converted_from_id}
    if not liens:
        return {}
    factures = {f.id: f for f in (await session.execute(
        select(Invoice).where(col(Invoice.id).in_(set(liens.values())), Invoice.document_type == "facture"))).scalars()}
    return {avoir: factures[origine] for avoir, origine in liens.items() if origine in factures}


async def a_rembourser(session: AsyncSession, pieces: Iterable[Any]) -> dict[str, float]:
    """{avoir émis et pas encore remboursé: ce qui revient au client}."""
    ouverts = [p for p in pieces if p.document_type == "avoir" and p.status in OUVERTES]
    corrigees = await factures_corrigees(session, ouverts)
    return {p.id: a_rendre(p, corrigees.get(p.id)) / 100 for p in ouverts}


def pendant(
    piece: Any, du: date | None, au: date | None, corrigees: Mapping[str, Any] | None = None,
) -> list[Versement]:
    """Les mouvements d'argent de la période. Un avoir n'en est un que pour ce qui a été rendu."""
    lignes = historique(piece)
    if piece.document_type == "avoir" and corrigees and (facture := corrigees.get(piece.id)):
        rendu = a_rendre(piece, facture)
        lignes = [Versement(v.jour, rendu) for v in lignes if rendu]
    return [v for v in lignes if (du is None or du <= v.jour) and (au is None or v.jour <= au)]


def verifier(piece: Invoice, montant: int, avant: int) -> None:
    verifier_suivi(piece)
    if piece.document_type != "facture" or piece.status not in OUVERTES or piece.invoice_number.startswith("PROV-"):
        raise HTTPException(409, "Seule une facture émise et non soldée peut recevoir ce paiement.")
    if soldee_par_avoir(piece):
        raise HTTPException(409, "Plus rien n’est dû sur cette facture, avoir déduit. Aucun paiement à enregistrer.")
    if avant != _en_centimes(reste_du(piece)):
        raise HTTPException(409, "Le reste dû a changé. Vérifie la facture avant d’enregistrer ce paiement.")
    if montant <= 0 or montant > avant:
        raise HTTPException(400, "Le montant du paiement doit être positif et ne peut pas dépasser le reste dû.")


def dernier_versement(piece: Invoice) -> Versement:
    verifier_suivi(piece)
    lignes = historique(piece) if piece.document_type == "facture" and piece.status in ("partial", "paid") else []
    if not lignes:
        raise HTTPException(409, "Aucun paiement daté n’est noté sur cette facture.")
    return lignes[-1]


async def retirer_dernier(session: AsyncSession, piece: Invoice, attendu: Versement) -> None:
    """Une erreur de saisie, un chèque revenu impayé : retirer le dernier versement noté, et lui seul."""
    if dernier_versement(piece) != attendu:
        raise HTTPException(409, "Les paiements de cette facture ont changé. Rouvre-la avant de retirer celui-ci.")
    restants = historique(piece)[:-1]
    piece.versements = json.dumps([(v.jour.isoformat(), v.centimes) for v in restants]) if restants else None
    piece.status = "partial" if restants else "sent"
    piece.payment_date = None
    piece.updated_at = datetime.now(UTC)
    session.add(piece)
    await session.commit()


async def enregistrer(session: AsyncSession, piece: Invoice, jour: date, montant: int, avant: int) -> None:
    """Après réservation SQLite et relecture. Le dernier paiement solde exactement le reliquat."""
    verifier(piece, montant, avant)
    lignes = [*historique(piece), Versement(jour, montant)]
    soldee = montant == avant
    # Une facture réglée en une fois garde le format historique et son sélecteur de statut.
    # Après un avoir, la somme reçue n'est plus le TTC : elle s'écrit.
    if len(lignes) > 1 or not soldee or avoirs_emis(piece):
        piece.versements = json.dumps([(v.jour.isoformat(), v.centimes) for v in lignes])
    piece.status = "paid" if soldee else "partial"
    piece.payment_date = datetime.combine(max(v.jour for v in lignes), datetime.min.time()) if soldee else None
    piece.updated_at = datetime.now(UTC)
    session.add(piece)
    await session.commit()
