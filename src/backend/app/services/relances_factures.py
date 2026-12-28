"""Ne pas réclamer à un client ce qu'il vient de payer."""

from __future__ import annotations

import re
from dataclasses import dataclass
from html import unescape
from typing import Any

from app.models.entities import Contact, Conversation, Invoice
from app.services import changements_factures, reglements
from app.services.changements import Refus
from app.services.memory_cards import normaliser
from sqlalchemy import func, or_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select

GARDE = "_solde_relance"
CHAMP = "relance_facture"
_REFERENCE = re.compile(r"\bfact-[0-9]{4}-[0-9]+\b")
_REVOIR = "Le règlement a changé. Vérifie le reste dû avant de refaire la relance."
_CIBLE = "Vérifie le numéro de la facture et l’adresse du client avant de relancer."


@dataclass(frozen=True)
class Relance:
    fil: str
    projet: str | None
    facture: str
    client: str
    devise: str
    reste: int
    adresse: str


def _texte(mail: dict[str, Any]) -> str:
    corps = str(mail.get("body") or "")
    if mail.get("is_html"):
        corps = unescape(re.sub(r"<[^>]*>", "", corps))
    return " ".join(normaliser(f"{mail.get('subject')} {corps}").split())


def est_une_relance(demande: str, mail: dict[str, Any]) -> bool:
    """La demande peut aussi contenir un rappel personnel, indépendant du mail."""
    if CHAMP in mail:
        return True
    # Compatibilité avec les mails qui réclament un règlement sans donner la référence.
    texte = _texte(mail)
    if not re.search(r"\b(?:factures?|fact-|paiement|reglement|solde|payer|regler)", texte):
        return False
    if re.search(r"\b(?:reste (?:du|a (?:regler|payer))|impay\w*|"
                 r"(?:merci de |a |veuillez )(?:regler|payer)|en retard de paiement)\b", texte):
        return True
    # Un simple rappel d’horaire peut aussi préciser les modalités de règlement.
    return bool(re.search(r"\b(?:relanc\w*|rappel\w*)\b", texte)
                and (reglements.MONTANTS.search(texte) or re.search(r"\b(?:factures?\b|fact-)", texte)))


def citees(mail: dict[str, Any]) -> set[str]:
    """Les numéros de facture écrits dans le mail, en minuscules."""
    return set(_REFERENCE.findall(_texte(mail)))


def pieces(mail: dict[str, Any]) -> list[str]:
    """Les factures que ce mail relance : une, ou chacune de celles qu'il cite."""
    garde = mail[GARDE]
    return [une.facture for une in (garde if isinstance(garde, list) else [garde])]


def sommes_justes(mail: dict[str, Any], restes: list[int], devises: set[str]) -> bool:
    """Le mail réclame le reste de chaque facture, leur total, ou aucun montant."""
    lus = reglements.MONTANTS.findall(_texte(mail))
    dits = {reglements.centimes(brut.replace(" ", "")) for brut, _ in lus}
    return (len(devises | {reglements.devise_de(devise) for _, devise in lus}) == 1
            and (dits <= {sum(restes)} or {*restes} <= dits <= {*restes, sum(restes)}))


async def preparer(mail: dict[str, Any], session: AsyncSession, fil: str | None, demande: str) -> None:
    """Pour une facture désignée ou la seule en attente à cette adresse, figer le solde de la carte."""
    from app.services import pdf_au_mail

    if GARDE in mail:
        raise Refus("Redemande une carte de relance.")
    pdf = mail.get(pdf_au_mail.PRIVE)
    if isinstance(pdf, pdf_au_mail.PdfConfirme) and pdf.emission:
        # Le numéro affiché est une projection. Le PDF et les montants ont
        # été vérifiés sur le brouillon et seront relus à la confirmation.
        if CHAMP in mail:
            raise Refus("Une relance doit désigner une facture déjà émise.")
        return
    if not fil and CHAMP in mail:
        raise Refus(_CIBLE)
    if not fil or not est_une_relance(demande, mail):
        return
    cible = mail.get("to")
    if isinstance(cible, list) and len(cible) == 1:
        cible = cible[0]
    adresse = str(cible or "").strip().lower()
    texte = _texte(mail)
    # Seuls les numéros servent encore à vérifier l’identité d’une relance.
    references = set(_REFERENCE.findall(texte))
    if isinstance(pdf, pdf_au_mail.PdfConfirme):
        references.update(_REFERENCE.findall(pdf.nom.lower()))
    # « Elle m'a versé 120 € sur FACT-…-001, relance-la pour FACT-…-002 » : le mail dit laquelle, parmi celles de la phrase.
    dites = set(_REFERENCE.findall(normaliser(demande)))
    if not references or not references <= dites:
        references |= dites
    explicite = CHAMP in mail
    if explicite:
        numero = str(mail.pop(CHAMP)).strip().lower()
        if not _REFERENCE.fullmatch(numero) or (references and references != {numero}):
            raise Refus(_CIBLE)
        references = {numero}
    if not re.fullmatch(r"[^,; @]+@[^,; @]+", adresse):
        if references:
            raise Refus(_CIBLE)
        return
    conversation = await session.get(Conversation, fil)
    if not conversation or (conversation.memory_scope == "project" and not conversation.project_id):
        raise Refus("Le dossier de cette conversation est introuvable.")
    projet = conversation.project_id
    client = await changements_factures._client(session, projet, fil)
    # Une référence connue doit appartenir au destinataire, même si sa fiche est la seule à cette adresse.
    # Retrouver aussi une relance sans numéro à l'ancienne adresse pour pouvoir
    # la refuser. Seule l'adresse actuelle de la fiche autorise l'envoi.
    destinataire = func.lower(func.trim(Contact.email))
    historique = func.lower(func.trim(Invoice.client_email))
    correspondance = func.lower(Invoice.invoice_number).in_(references) if references else historique == adresse
    requete = select(Invoice, destinataire).outerjoin(Contact, Contact.id == Invoice.contact_id).where(
        Invoice.document_type == "facture", Invoice.status.in_((*reglements.OUVERTES, "paid")),
        or_(destinataire == adresse, correspondance))
    if client:
        requete = requete.where(Invoice.contact_id == client)
    lignes = (await session.execute(requete.execution_options(populate_existing=True))).all()
    if not lignes:
        if explicite:
            raise Refus(_CIBLE)
        return  # Un rappel sur une facture externe reste un mail simple.
    if any(courriel != adresse for _, courriel in lignes):
        raise Refus(_CIBLE)
    pieces = [p for p, _ in lignes if not references or p.invoice_number.lower() in references]
    if references and len(pieces) != len(references):
        raise Refus(_CIBLE)
    for facture in pieces:
        if raison := reglements.anomalie(facture):
            raise Refus(f"{facture.invoice_number} à vérifier. {raison}")
    ouvertes = [p for p in pieces if p.status in reglements.OUVERTES and not reglements.soldee_par_avoir(p)]
    if not ouvertes or (references and len(ouvertes) < len(pieces)):
        raise Refus("Facture déjà payée. Ne réclame pas cette somme.")
    from app.services.brouillon_facture import plusieurs_echeances

    if any(plusieurs_echeances(p.notes) for p in ouvertes):
        avis = "Paiement en plusieurs fois. Vérifie le montant à réclamer aujourd’hui, le solde inclut aussi les versements à venir."
        mail["a_savoir"] = " ".join(filter(None, (mail.get("a_savoir"), avis)))
    if len(ouvertes) != 1:
        if not references:
            if any(p.status == "partial" or reglements.avoirs_emis(p) for p in ouvertes):
                raise Refus("Plusieurs factures dont une partiellement payée. Précise le numéro de chacune avant de relancer.")
            return
        # « Relance Zoé pour ses deux factures » : chacune est citée, le mail réclame le reste de chacune, leur somme, ou aucun montant.
        restes = {p.id: reglements.centimes(reglements.reste_du(p)) for p in ouvertes}
        if not sommes_justes(mail, [*restes.values()], {p.currency for p in ouvertes}):
            raise Refus("Relis ces factures avec search_invoices et réclame seulement le reste dû de chacune, ou leur total.")
        mail[GARDE] = [Relance(fil, projet, p.id, p.contact_id, p.currency, restes[p.id], adresse) for p in ouvertes]
        return
    piece = ouvertes[0]
    if explicite and isinstance(pdf, pdf_au_mail.PdfConfirme) and pdf.identifiant != piece.id:
        raise Refus("La pièce jointe n’est pas la facture à relancer. Vérifie les deux références.")
    reste = reglements.centimes(reglements.reste_du(piece))
    for brut, devise in reglements.MONTANTS.findall(texte):
        if reglements.centimes(brut.replace(" ", "")) != reste or reglements.devise_de(devise) != piece.currency:
            raise Refus("Relis la facture avec search_invoices et réclame seulement le reste dû dans sa devise.")
    mail[GARDE] = Relance(fil, projet, piece.id, piece.contact_id, piece.currency, reste, adresse)


async def verifier(session: AsyncSession, garde: Any) -> None:
    if isinstance(garde, list) and garde:
        for une in garde:
            await verifier(session, une)
        return
    if not isinstance(garde, Relance):
        raise Refus(_REVOIR)
    client = await changements_factures._client(session, garde.projet, garde.fil)
    piece = await session.get(Invoice, garde.facture, populate_existing=True)
    if (piece is None or (client and piece.contact_id != client) or piece.contact_id != garde.client
            or reglements.anomalie(piece) or piece.status not in reglements.OUVERTES or piece.currency != garde.devise
            or round(reglements.reste_du(piece) * 100) != garde.reste):
        raise Refus(_REVOIR)
    fiche = await session.get(Contact, piece.contact_id, populate_existing=True)
    if ((fiche and fiche.email) or "").strip().lower() != garde.adresse:
        raise Refus(_CIBLE)
