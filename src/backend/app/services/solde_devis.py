"""Une facture de solde reprend le devis et retranche les pièces déjà facturées.

Le paiement d'une facture est indépendant de sa déduction. Ni le modèle ni le
formulaire ne fournissent de montant négatif. On reprend les centimes conservés
sur chaque pièce, y compris les arrondis de TVA et les prix initialement TTC.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from app.models.entities import Invoice, InvoiceLine
from app.models.schemas import ApercuSolde, LigneDeSolde, RefusSolde
from app.services import reglements
from app.services.releve_facturation import EMISES, tva_par_taux
from fastapi import HTTPException
from sqlalchemy import func, or_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from sqlmodel import col, select

_DEVISES = "Le client, la devise et le régime de TVA doivent être ceux du devis."
_CHANGE = "Le devis ou ses acomptes ont changé. Rouvre le devis pour vérifier le solde."
REFERENCE = re.compile(r"\bDEV-\d{4}-\d+\b", re.I)


def references(texte: str) -> set[str]:
    return {r.upper() for r in REFERENCE.findall(texte)}


def est_acompte(descriptions: list[str]) -> bool:
    return bool(descriptions) and all(re.match(r"^\s*(?:facture d['’])?acompte\b", d, re.I) for d in descriptions)


async def chercher(session: AsyncSession, numero: str, client: str | None = None) -> Invoice:
    requete = select(Invoice).where(Invoice.document_type == "devis", func.upper(Invoice.invoice_number) == numero.strip().upper())
    if client:
        requete = requete.where(Invoice.contact_id == client)
    trouves = (await session.execute(requete.options(selectinload(Invoice.lines)).limit(2))).scalars().all()
    if len(trouves) != 1 or not trouves[0].contact_id:
        raise HTTPException(409, "Devis introuvable ou ambigu pour ce client. Vérifie la référence avec search_invoices.")
    devis = trouves[0]
    if devis.status in ("converted", "cancelled", "refused", "expired"):
        raise HTTPException(409, "Le devis est déjà converti, annulé, refusé ou expiré. Vérifie son statut.")
    return devis


def _verifier_piece(devis: Invoice, piece: Invoice) -> None:
    if (not devis.contact_id or piece.contact_id != devis.contact_id or piece.currency != devis.currency
            or piece.tva_applicable != devis.tva_applicable):
        raise HTTPException(409, _DEVISES)
    ht = sum(Decimal(str(ligne.total_ht)) for ligne in piece.lines)
    ttc = sum(Decimal(str(ligne.total_ttc)) for ligne in piece.lines)
    if (not piece.lines or ttc <= 0 or ht != Decimal(str(piece.subtotal_ht)) or ttc != Decimal(str(piece.total_ttc))
            or ttc - ht != Decimal(str(piece.total_tax)) or (not piece.tva_applicable and ht != ttc)):
        raise HTTPException(409, f"Les lignes de {piece.invoice_number} ne permettent pas de vérifier le solde.")


@dataclass
class Facturation:
    acomptes: list[Invoice] = field(default_factory=list)
    avoirs: dict[str, list[Invoice]] = field(default_factory=dict)
    finale: Invoice | None = None

    def calculer(self, devis: Invoice, *, finale_id: str | None = None) -> ApercuSolde | None:
        if self.finale and self.finale.id != finale_id:
            raise HTTPException(409, "Ce devis a déjà été facturé. Ouvre la facture existante.")
        if not self.acomptes:
            return None
        if devis.status in ("cancelled", "refused", "expired"):
            raise HTTPException(409, "Ce devis est annulé, refusé ou expiré. Vérifie son statut avant de facturer le solde.")
        _verifier_piece(devis, devis)
        disponibles = tva_par_taux([devis])
        deductions = []
        suivi = []
        for acompte in self.acomptes:
            if acompte.status not in EMISES or acompte.invoice_number.startswith("PROV-"):
                raise HTTPException(409, "Un acompte est encore en brouillon. Émets-le ou retire ce brouillon avant de facturer le solde.")
            reglements.verifier_suivi(acompte)
            _verifier_piece(devis, acompte)
            avoirs = self.avoirs.get(acompte.id, [])
            libelle = f"Acompte {acompte.invoice_number} déduit sur {devis.invoice_number}"
            if avoirs:
                suivi.append(f"{acompte.invoice_number} a été corrigée par avoir. Vérifie ses règlements séparément.")
            elif reglements.reste_du(acompte):
                from app.services.brouillon_facture import _euros

                reste = _euros(Decimal(str(reglements.reste_du(acompte))), devis.currency)
                suivi.append(f"Il reste {reste} à encaisser sur {acompte.invoice_number}, en plus du solde.")
            for avoir in avoirs:
                _verifier_piece(devis, avoir)
                libelle += f", après avoir {avoir.invoice_number}"
            for taux, (ht, taxe) in tva_par_taux([acompte, *avoirs]).items():
                base, tva = disponibles.get(taux, (Decimal(0), Decimal(0)))
                if not (0 <= ht <= base and 0 <= taxe <= tva) or (ht == 0 and taxe) or (base == ht and tva != taxe):
                    raise HTTPException(409, f"Vérifie l’acompte {acompte.invoice_number} et ses avoirs. "
                                        "Les montants ne correspondent pas au devis à ce taux de TVA.")
                if ht:
                    disponibles[taux] = (base - ht, tva - taxe)
                    deductions.append(LigneDeSolde(description=libelle, quantity=1, unit_price_ht=-float(ht),
                                                   tva_rate=float(taux), total_ht=-float(ht), total_ttc=-float(ht + taxe)))
        if not deductions:
            return None
        reste_ht = sum(h for h, _ in disponibles.values())
        reste_tva = sum(t for _, t in disponibles.values())
        if reste_ht + reste_tva <= 0:
            raise HTTPException(409, "Ce devis est déjà entièrement facturé. Il ne reste aucun solde à facturer.")
        # Avant le clic, le reste à encaisser affiché doit encore être juste.
        information = " ".join(suivi)
        pieces = self.empreinte_des_pieces(devis, deductions)
        empreinte = hashlib.sha256((pieces + information).encode()).hexdigest()
        return ApercuSolde(empreinte=empreinte, deductions=deductions, suivi_acomptes=information,
                           subtotal_ht=float(reste_ht), total_tax=float(reste_tva), total_ttc=float(reste_ht + reste_tva))

    def empreinte_des_pieces(self, devis: Invoice, deductions: list[LigneDeSolde]) -> str:
        """Une fois le solde confirmé, un encaissement ne change plus les lignes facturées."""
        # L'état « Converti » change au clic, le contenu de la pièce reste vérifiable à l'émission.
        contenu = [devis.id, devis.invoice_number, devis.contact_id, devis.client_name, devis.client_company,
                   devis.client_address, devis.client_billing_address, devis.service_date, devis.purchase_order,
                   devis.notes, devis.currency, devis.tva_applicable, [ligne.model_dump() for ligne in lignes_devis(devis)],
                   [a.id for a in self.acomptes], [d.model_dump() for d in deductions]]
        return hashlib.sha256(json.dumps(contenu, sort_keys=True, default=str).encode()).hexdigest()

    def lien(self, devis: Invoice, apercu: ApercuSolde) -> str:
        return json.dumps({"avant": devis.status, "acomptes": [a.id for a in self.acomptes],
                           "empreinte": self.empreinte_des_pieces(devis, apercu.deductions)})


def lignes_devis(devis: Invoice) -> list[LigneDeSolde]:
    return [LigneDeSolde.model_validate(ligne, from_attributes=True) for ligne in devis.lines]


async def recenser(session: AsyncSession, devis: Sequence[Invoice]) -> dict[str, Facturation]:
    """Recherche groupée pour toute la page. Une ancienne pièce doit nommer précisément le devis."""
    lots = {d.id: Facturation() for d in devis}
    if not lots:
        return lots
    par_numero = {(d.contact_id, d.invoice_number.upper()): d.id for d in devis}
    anciennes = select(InvoiceLine.invoice_id).where(func.lower(InvoiceLine.description).contains("acompte"))
    requete = select(Invoice).where(
        Invoice.document_type == "facture", Invoice.status != "cancelled",
        or_(col(Invoice.acompte_sur_id).in_(list(lots)), col(Invoice.converted_from_id).in_(list(lots)),
            (col(Invoice.contact_id).in_([d.contact_id for d in devis]) & col(Invoice.id).in_(anciennes))),
    ).options(selectinload(Invoice.lines)).order_by(Invoice.invoice_number)
    avance_par_id: dict[str, Facturation] = {}
    for piece in (await session.execute(requete)).scalars():
        if piece.converted_from_id:
            if piece.converted_from_id in lots:
                lots[piece.converted_from_id].finale = piece
            continue
        origine = piece.acompte_sur_id
        if not origine:
            descriptions = [ligne.description for ligne in piece.lines]
            refs = references(" ".join(descriptions))
            if len(refs) == 1 and est_acompte(descriptions):
                origine = par_numero.get((piece.contact_id, refs.pop()))
        if origine and origine in lots:
            lots[origine].acomptes.append(piece)
            avance_par_id[piece.id] = lots[origine]
    if avance_par_id:
        lies = select(Invoice).where(
            Invoice.document_type == "avoir", col(Invoice.converted_from_id).in_(list(avance_par_id)), col(Invoice.status).in_(EMISES),
        ).options(selectinload(Invoice.lines)).order_by(Invoice.invoice_number)
        for avoir in (await session.execute(lies)).scalars():
            origine = avoir.converted_from_id
            if origine:
                avance_par_id[origine].avoirs.setdefault(origine, []).append(avoir)
    return lots


async def facturation(session: AsyncSession, devis: Invoice) -> Facturation:
    return (await recenser(session, [devis]))[devis.id]


async def en_attente(session: AsyncSession | None, client: str | None) -> bool:
    """Ce client a-t-il un devis ouvert dont un acompte est déjà facturé ? Sans client connu, tous comptent."""
    if session is None:
        return True
    requete = select(Invoice).where(Invoice.document_type == "devis", col(Invoice.status).not_in(("converted", "cancelled")))
    if client:
        requete = requete.where(Invoice.contact_id == client)
    lots = await recenser(session, (await session.execute(requete)).scalars().all())
    return any(lot.acomptes and not lot.finale for lot in lots.values())


async def apercus(session: AsyncSession, pieces: Sequence[Invoice]) -> dict[str, ApercuSolde | RefusSolde | None]:
    devis = [d for d in pieces if d.document_type == "devis" and d.status not in ("converted", "cancelled")]
    lots = await recenser(session, devis)
    resultat: dict[str, ApercuSolde | RefusSolde | None] = {}
    for d in devis:
        try:
            resultat[d.id] = lots[d.id].calculer(d)
        except HTTPException as erreur:
            resultat[d.id] = RefusSolde(erreur=erreur.detail)
    return resultat


async def sans_acompte(session: AsyncSession, devis: Invoice) -> None:
    if (await facturation(session, devis)).calculer(devis):
        raise HTTPException(409, "Un acompte a déjà été facturé. Vérifie le solde avec solde_devis avant de convertir.")


def lire_lien(piece: Invoice) -> dict[str, Any]:
    try:
        lien = json.loads(piece.solde_devis or "{}")
        if (isinstance(lien, dict) and lien.get("avant") in ("draft", "accepted", "sent", "expired", "refused")
                and isinstance(lien.get("acomptes"), list) and lien["acomptes"]
                and all(isinstance(ref, str) and ref for ref in lien["acomptes"]) and lien.get("empreinte")):
            return lien
    except (TypeError, ValueError):
        pass
    raise HTTPException(409, "Impossible de relire les acomptes déduits. Vérifie cette facture.")


async def verifier_facture(session: AsyncSession, piece: Invoice) -> None:
    """Après toute retouche et avant la première émission, y compris depuis un mail."""
    from app.routers.invoices import _get_invoice_with_lines

    if not piece.acompte_sur_id and not piece.solde_devis:
        return
    devis = await _get_invoice_with_lines(session, piece.acompte_sur_id or piece.converted_from_id or "")
    if not devis or devis.document_type != "devis":
        raise HTTPException(409, _CHANGE)
    _verifier_piece(devis, piece)
    lot = await facturation(session, devis)
    if piece.acompte_sur_id:
        if lot.finale or devis.status in ("converted", "cancelled", "refused", "expired"):
            raise HTTPException(409, "Ce devis ne peut plus recevoir d’acompte.")
        cites = references(" ".join(ligne.description for ligne in piece.lines))
        if cites and cites != {devis.invoice_number.upper()}:
            raise HTTPException(409, "La référence dans l’acompte diffère du devis.")
        # Vérifier les bases de chaque taux dès la préparation, avant que la pièce ait un numéro.
        cumul = tva_par_taux([piece, *(a for a in lot.acomptes if a.id != piece.id),
                              *(a for groupe in lot.avoirs.values() for a in groupe)])
        bases = tva_par_taux([devis])
        for taux, (base, taxe) in cumul.items():
            ht_max, tva_max = bases.get(taux, (Decimal(0), Decimal(0)))
            if not (0 <= base <= ht_max and 0 <= taxe <= tva_max):
                raise HTTPException(409, "L’acompte dépasse le devis à ce taux de TVA. Vérifie les montants par taux.")
        return
    lien = lire_lien(piece)
    apercu = lot.calculer(devis, finale_id=piece.id)
    if (not apercu or devis.status != "converted" or not lot.finale or lot.finale.id != piece.id
            or lot.empreinte_des_pieces(devis, apercu.deductions) != lien["empreinte"]
            or lien["acomptes"] != [a.id for a in lot.acomptes]
            or lignes_devis(piece) != [*lignes_devis(devis), *apercu.deductions]):
        raise HTTPException(409, _CHANGE)


async def proteger_devis(session: AsyncSession, devis: Invoice, *, retirer: bool = False) -> None:
    if devis.document_type != "devis":
        return
    lot = await facturation(session, devis)
    if lot.finale and lot.finale.solde_devis:
        raise HTTPException(409, "Ce devis a déjà une facture de solde. Ouvre cette facture.")
    if retirer and lot.acomptes:
        raise HTTPException(409, "Ce devis est lié à une facture d’acompte. Conserve-le pour le solde.")


async def liberer_devis(session: AsyncSession, piece: Invoice) -> None:
    """L'abandon d'un solde provisoire rend le devis disponible dans la même transaction."""
    if piece.solde_devis and piece.status == "draft":
        devis = await session.get(Invoice, piece.converted_from_id)
        if devis and devis.status == "converted":
            devis.status = lire_lien(piece)["avant"]
