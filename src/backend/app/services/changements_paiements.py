"""Une carte de règlement. Ni émission, ni mouvement bancaire."""

from __future__ import annotations

import re
from datetime import date, timedelta
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from app.models.entities import Invoice
from app.services import changements_factures, reglements
from app.services.memory_cards import normaliser
from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

if TYPE_CHECKING:
    from app.services.changements import _Carte

PROPRIETES = {
    "montant": {"type": "number", "description": (
        "Paiement reçu sur une facture émise. Montant TTC de ce versement dans la devise de la facture. "
        "Sans montant, tout le reste dû. Date du paiement dans date, par défaut aujourd’hui.")},
}


def verifier_demande(arguments: dict[str, Any], message: str) -> None:
    """Un montant ou une date lisible dans la demande prime sur le choix du modèle."""
    from app.services.changements import Refus

    texte = normaliser(message)
    montants = re.findall(r"(?<![\w.,])([-+]?\d+(?: \d{3})*(?:[.,]\d+)?)\s*(€|euros?\b|eur\b|chf\b|usd\b|gbp\b|cad\b|\$|£)", texte)
    try:
        if montants:
            montant = reglements.centimes(arguments.get("montant"))
            if not any(reglements.centimes(brut.replace(" ", "")) == montant for brut, _ in montants):
                raise Refus("Le montant ne correspond pas à la demande. Vérifie le versement, sans solder la facture.")
        elif "montant" not in arguments and re.search(
            r"\b(?:acompte|partie|partiel\w*|moitie|avance)\b|\d\s*%|\b(?:regle|paye|verse|recu)\s+\d", texte
        ):
            raise Refus("Quel montant a été reçu ? Donne montant pour ce paiement partiel, sans solder la facture.")
        jour = reglements.jour_du_paiement(arguments.get("date"))
    except HTTPException as erreur:
        raise Refus(str(erreur.detail)) from erreur
    attendu = None
    if re.search(r"\bavant[- ]hier\b", texte):
        attendu = date.today() - timedelta(days=2)
    elif re.search(r"\bhier\b", texte):
        attendu = date.today() - timedelta(days=1)
    elif re.search(r"\baujourd.hui\b", texte):
        attendu = date.today()
    elif lu := re.search(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b", texte):
        try:
            attendu = date(int(lu[3]), int(lu[2]), int(lu[1]))
        except ValueError as erreur:
            raise Refus("Vérifie la date du versement.") from erreur
    if attendu and attendu != jour:
        raise Refus("La date ne correspond pas à la demande. Vérifie la date du versement.")
    if len(montants) == 1:
        devise = montants[0][1]
        arguments["_devise_dite"] = {"€": "EUR", "euro": "EUR", "euros": "EUR", "£": "GBP", "$": "USD"}.get(devise, devise.upper())


def _texte(piece: Invoice, jour: date, montant: int, avant: int) -> tuple[str, str, str]:
    from app.services.brouillon_facture import _euros
    from app.services.releve_facturation import nom_du_client

    def prix(n: int) -> str:
        return str(_euros(Decimal(n) / 100, piece.currency))

    total = reglements.centimes(piece.total_ttc)
    etat = "Payée" if montant == avant else "Partiellement payée"
    return (
        f"Paiement de la facture {piece.invoice_number} de {nom_du_client(piece, piece.contact)}",
        f"Total TTC {prix(total)} · Déjà reçu {prix(total - avant)}\nReste dû {prix(avant)}",
        f"Reçu le {jour:%d/%m/%Y} : {prix(montant)}\n{etat} · Reste dû {prix(avant - montant)}",
    )


async def preparer(arguments: dict[str, Any], geste: str, session: AsyncSession, perimetre: Any) -> _Carte:
    from app.services.changements import Refus, _Carte

    projet = perimetre.scope_id if perimetre.scope == "project" else None
    if perimetre.scope == "project" and not projet:
        raise Refus("Dossier introuvable. Aucun paiement possible.")
    fil = perimetre.conversation_id
    client = await changements_factures._client(session, projet, fil)
    if not str(arguments.get("cible") or "").strip():
        raise Refus("Retrouve la facture avec search_invoices et donne sa référence exacte.")
    piece = await changements_factures._retrouver({**arguments, "quoi": "facture"}, session, client, fil, paiement=True)
    if piece.status == "paid":
        raise Refus("Cette facture est déjà payée. Aucun autre paiement à enregistrer.")
    if piece.status not in reglements.OUVERTES:
        raise Refus("Seule une facture déjà émise peut recevoir un paiement. Aucun brouillon n’a été émis.")
    if arguments.get("_devise_dite", piece.currency) != piece.currency:
        raise Refus("La devise de la demande diffère de celle de la facture. Vérifie le versement.")
    if await reglements.avoirs_ouverts(session, [piece.id]):
        raise Refus("Un avoir non remboursé est lié à cette facture. Vérifie ce qu’il reste à encaisser dans Devis et factures.")
    try:
        avant = reglements.centimes(reglements.reste_du(piece))
        montant = reglements.centimes(arguments["montant"]) if "montant" in arguments else avant
        jour = reglements.jour_du_paiement(arguments.get("date"))
        reglements.verifier(piece, montant, avant)
    except HTTPException as erreur:
        raise Refus(str(erreur.detail)) from erreur
    element, maintenant, ensuite = _texte(piece, jour, montant, avant)
    cible = {"id": piece.id, "fil": fil, "projet": projet, "version": piece.updated_at.isoformat(), "client": piece.contact_id}
    return _Carte(element, cible, avant=maintenant, apres=ensuite,
                  valeurs={"jour": jour.isoformat(), "centimes": montant, "avant": avant})


async def faire(geste: str, cible: dict[str, Any], valeurs: dict[str, Any], carte: dict[str, Any], session: AsyncSession) -> str:
    from app.routers import invoices
    from app.services.changements import _A_CHANGE, Refus

    await invoices._verrouiller_emission(session)
    client = await changements_factures._client(session, cible["projet"], cible["fil"])
    piece = await invoices._get_invoice_with_lines(session, cible["id"])
    if not piece or (client and client != piece.contact_id) or piece.contact_id != cible["client"]:
        raise Refus("La facture n’est plus accessible dans ce dossier. Rien n’a été enregistré.")
    jour = reglements.jour_du_paiement(valeurs["jour"])
    montant, avant = valeurs["centimes"], valeurs["avant"]
    if (piece.updated_at.isoformat() != cible["version"]
            or _texte(piece, jour, montant, avant) != (carte["element"], carte["avant"], carte["apres"])
            or await reglements.avoirs_ouverts(session, [piece.id])):
        raise Refus(f"{carte['element']} {_A_CHANGE}")
    await reglements.enregistrer(session, piece, jour, montant, avant)
    return f"{carte['element']} enregistré. {carte['apres']}"
