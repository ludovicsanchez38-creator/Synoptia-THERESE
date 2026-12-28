"""Le mail demandé avec la pièce attend ce qui la crée ou la change, puis son propre accord.

« Mets 10 % de remise et envoie-le-lui » posait deux cartes, celle du mail la première, avec l'ancien prix : le client
le recevait, puis la remise acceptée était refusée. « Il m'a versé 120 €, relance-le pour le reste » : le reste juste
était refusé au modèle, la base ne connaissant pas encore le versement. Le mail se prépare donc après le oui sur le
changement, avec la pièce à jour."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from app.models.entities import Invoice
from app.models.schemas import InvoiceLineRequest
from app.services import (
    changements_factures,
    origines_documentaires,
    pdf_au_mail,
    relances_factures,
)
from app.services.changements import OUTIL, Refus
from app.services.changements_factures import CorrectionsDuTour
from app.services.tool_confirmations import (
    _arguments_de_la_carte,
    cartes_soeurs,
    register_pending,
    tour_du_fil,
)
from app.services.user_profile import ProfilIllisible, get_cached_profile, get_user_profile
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from sqlmodel import col, select

CLE = "_mail_apres_brouillon"
#: Sur la carte d'une correction ou d'un versement : les mails à préparer après elle.
MAILS = "_mails_apres_changement"
SUITE = ("Le mail avec le PDF sera proposé après confirmation du brouillon. "
         "Il faudra un autre accord pour émettre la pièce et l’envoyer.")
SUITE_DU_CHANGEMENT = "Le mail au client sera proposé après ce changement, avec la pièce à jour. Il aura son propre accord."


@dataclass
class Envoi:
    """Uniquement dans la carte en mémoire. Aucun argument du modèle ne crée cet objet."""

    mail: dict[str, Any]
    demande: str
    tour: int
    automatique: bool = False


def etat_du_profil() -> str:
    """Renseigner le modèle dès le premier appel quand le profil est déjà chargé."""
    profil = get_cached_profile()
    if not profil:
        return ""
    logo = "Logo présent" if profil.logo_png else "Logo absent"
    iban = "IBAN présent" if profil.iban else "IBAN absent"
    return f"\nProfil de facturation actuel. {logo}. {iban}.\n"


async def mentions_du_pdf(session: AsyncSession, carte: dict[str, Any]) -> str:
    """Lire les seuls indicateurs utiles à la pièce, sans transmettre les valeurs au modèle."""
    genre = carte.get("document_type")
    if genre not in ("devis", "facture"):
        return ""
    try:
        profil = await get_user_profile(session, erreur_si_illisible=True)
    except ProfilIllisible:
        return "Profil illisible. Impossible de vérifier les mentions du PDF."
    logo = bool(profil and profil.logo_png)
    iban = bool(genre == "facture" and profil and profil.iban)
    if logo or iban:
        elements = "ton logo et ton IBAN" if logo and iban else ("ton logo" if logo else "ton IBAN")
        carte["a_savoir"] = f"Avec ton profil actuel, le PDF portera {elements}."
    mentions = "Logo imprimé sur le PDF." if logo else "Aucun logo dans le profil."
    if genre == "devis":
        return mentions + " Aucun IBAN sur un devis."
    return mentions + (" IBAN imprimé sur la facture." if iban else " Aucun IBAN dans le profil.")


async def prevoir(
    carte: dict[str, Any], session: AsyncSession, fil: str, demande: str, provenance: dict[str, str], origine: str,
) -> None:
    """Proposition simple pour le client de la pièce. Aucun numéro ni montant anticipé."""
    from app.services.workspace_tools import get_email_confirmation_destination

    try:
        destination = await get_email_confirmation_destination(session)
    except Exception:
        # Le brouillon reste possible. Le contrôle du PDF indiquera le compte à choisir.
        destination = {}
    genre = "facture" if carte["document_type"] == "facture" else "devis"
    titre = "Votre " + genre
    mail = {
        "subject": titre, "body": f"Bonjour,\n\nVous trouverez votre {genre} en pièce jointe.",
        "to": "client", pdf_au_mail.CHAMP: "ce_brouillon", "_confirmation_destination": destination,
        "_compte_ecran": destination.get("account_id"), "_provenance_documents": origine,
        "_ai_provenance": provenance,
    }
    carte[CLE] = Envoi(mail, demande, tour_du_fil(fil), automatique=True)


@dataclass
class BrouillonsDuTour:
    """Finir les appels du même tour avant de rendre le brouillon cliquable."""

    cartes: list[tuple[dict[str, Any], list[str]]] = field(default_factory=list)
    creation_demandee: bool = False
    #: Le mail prêt à montrer, et le même avant sa préparation : un changement de sa pièce peut encore arriver.
    envois: list[tuple[dict[str, Any], Envoi]] = field(default_factory=list)

    def rattacher(self, mail: dict[str, Any], fil: str, demande: str, sans_fiche: dict[str, Any] | None = None) -> bool:
        """Le mail de la pièce qui naît dans cette réponse attend avec elle.

        `sans_fiche` : le brouillon d'un client neuf, qui attend lui-même l'accord sur la fiche."""
        if mail.get(pdf_au_mail.CHAMP) != "ce_brouillon":
            return False
        lies = _avec_la_fiche(fil) + ([sans_fiche] if sans_fiche is not None else [])
        if not lies and not self.creation_demandee:
            return False
        if not lies and not self.cartes:
            raise Refus("La pièce demandée n’est pas encore prête. Aucun mail préparé.")
        attendues = lies or [carte for carte, _ in self.cartes]
        plusieurs = bool(self.cartes) if lies else len(self.cartes) != 1
        if plusieurs or attendues[0].get("document_type") not in ("devis", "facture"):
            raise Refus("Plusieurs pièces ou un avoir. Précise la pièce à envoyer après sa création.")
        for carte in attendues:
            carte.pop(CLE, None)
        acceptes = {"to", "subject", "body", "is_html", "cc", pdf_au_mail.CHAMP, pdf_au_mail.GENRE,
                    pdf_au_mail.ECRAN, pdf_au_mail.PRIVE,
                    "_confirmation_destination", "_compte_ecran", "_ai_provenance", "_provenance_documents"}
        if mail.keys() - acceptes or mail.get("cc") or mail.get("to") == "tous_mes_clients":
            raise Refus("Un seul destinataire pour ce PDF. Vérifie le mail après création du brouillon.")
        for carte in attendues:
            carte[CLE] = Envoi(dict(mail), demande, tour_du_fil(fil))
        return True

    def a_montrer(self, corrections: CorrectionsDuTour) -> list[tuple[str, dict[str, Any], list[str]]]:
        """Chaque carte gardée, une seule fois : son outil, ses arguments, ses documents d'origine."""
        for carte, _ in self.cartes:
            dire_la_suite(carte)
        changements = corrections.par_piece()
        seuls = []
        for mail, envoi in self.envois:
            pdf = mail.get(pdf_au_mail.PRIVE)
            piece = pdf.identifiant if isinstance(pdf, pdf_au_mail.PdfConfirme) else mail[relances_factures.GARDE].facture
            if carte := changements.get(piece):
                _attendre(carte, envoi)
            else:
                seuls.append(mail)
        for carte in changements.values():
            if carte.get(MAILS):
                carte["a_savoir"] = (carte.get("a_savoir", "") + " " + SUITE_DU_CHANGEMENT).strip()
        restantes = [("create_invoice", carte, documents) for carte, documents in self.cartes]
        restantes += [(OUTIL, carte, []) for carte in changements.values()]
        restantes += [("send_email", mail, []) for mail in seuls]
        self.cartes, self.envois, corrections.cartes, corrections.paiements = [], [], {}, {}
        return restantes


def dire_la_suite(carte: dict[str, Any]) -> None:
    """La carte du brouillon annonce le mail qui la suivra."""
    if isinstance(carte.get(CLE), Envoi):
        carte["a_savoir"] = (carte.get("a_savoir", "") + " " + SUITE).strip()


def _avec_la_fiche(fil: str) -> list[dict[str, Any]]:
    """Le brouillon d'un client sans fiche, joint à la carte de cette fiche."""
    from app.services import devis_du_contact

    return [carte[devis_du_contact.CLE] for _, outil, carte in cartes_soeurs(fil, tour_du_fil(fil))
            if outil == "create_contact" and isinstance(carte.get(devis_du_contact.CLE), dict)]


def _attendre(carte: dict[str, Any], envoi: Envoi) -> None:
    mails = carte.setdefault(MAILS, [])
    if all((e.mail.get("to"), e.mail.get("subject"), e.mail.get("body")) != (
            envoi.mail.get("to"), envoi.mail.get("subject"), envoi.mail.get("body")) for e in mails):
        mails.append(envoi)


async def rattacher_au_changement(
    mail: dict[str, Any], corrections: CorrectionsDuTour, session: AsyncSession, fil: str, demande: str,
) -> bool:
    """Vrai si une carte de cette réponse change la pièce de ce mail : il attend avec elle.

    Les sommes du mail se lisent déjà sur la pièce changée, pour que le modèle les corrige tant qu'il le peut."""
    changements = corrections.par_piece()
    if not changements:
        return False
    reference = str(mail.get(pdf_au_mail.CHAMP) or mail.get(relances_factures.CHAMP) or "").strip()
    pieces = (await session.execute(select(Invoice).where(col(Invoice.id).in_(changements)).options(
        selectinload(Invoice.lines), selectinload(Invoice.contact)))).scalars().all()
    if reference == "ce_brouillon":
        siennes = [p for p in pieces if p.id in corrections.cartes]
        siennes = siennes if len(siennes) == 1 else []
    elif reference:
        siennes = [p for p in pieces if reference.casefold() in (p.id, p.invoice_number.casefold())]
    elif relances_factures.est_une_relance(demande, mail):
        vers = str(mail.get("to") or "").strip().casefold()
        siennes = [p for p in pieces if vers and vers == pdf_au_mail._adresse_du_client(p).casefold()]
    else:
        siennes = []
    if len(siennes) != 1:
        return False
    piece, carte = siennes[0], changements[siennes[0].id]
    if pdf_au_mail.CHAMP not in mail:
        await pdf_au_mail.preparer(dict(mail), session, fil, demande)  # Une pièce promise sans référence revient au modèle.
    _verifier_les_sommes(mail, demande, piece, carte.get("_valeurs") or {})
    _attendre(carte, Envoi(dict(mail), demande, tour_du_fil(fil)))
    return True


def _verifier_les_sommes(mail: dict[str, Any], demande: str, piece: Invoice, valeurs: dict[str, Any]) -> None:
    from app.routers import invoices
    from app.services import reglements

    if "centimes" in valeurs:
        if not relances_factures.est_une_relance(demande, mail):
            return
        reste = valeurs["avant"] - valeurs["centimes"]
        if not reste:
            raise Refus("Ce versement solde la facture. Il n’y a plus rien à réclamer.")
        for brut, devise in reglements.MONTANTS.findall(relances_factures._texte(mail)):
            if reglements.centimes(brut.replace(" ", "")) != reste or reglements.devise_de(devise) != piece.currency:
                dit = changements_factures._montant(reste / 100, piece)
                raise Refus(f"Après ce versement, il restera {dit} à régler. Réclame seulement cette somme, sans autre montant.")
    elif valeurs.get("lines"):
        corrigee = Invoice(**piece.model_dump())
        corrigee.lines = invoices._lignes_calculees(piece, [InvoiceLineRequest.model_validate(ligne) for ligne in valeurs["lines"]])
        corrigee.subtotal_ht, corrigee.total_tax, corrigee.total_ttc = invoices._calculate_invoice_totals(corrigee.lines)
        try:
            pdf_au_mail._montants_du_premier_envoi(mail, corrigee)
        except Refus:
            dit = changements_factures._montant(corrigee.total_ttc, piece)
            raise Refus(f"Après ce changement, la pièce fera {dit} TTC. Réécris le mail avec ce seul montant, ou sans montant.") from None


async def apres_creation(
    carte: dict[str, Any], resultat: str, fil: str, session: AsyncSession,
) -> tuple[dict[str, Any] | None, str]:
    """La pièce est celle du reçu de cette carte, même si deux brouillons se croisent."""
    envoi = carte.get(CLE)
    if not isinstance(envoi, Envoi):
        return None, ""
    try:
        recu = json.loads(resultat)
        if not isinstance(recu, dict) or recu.get("success") is not True or not isinstance(recu.get("invoice_id"), str):
            return None, " Aucun mail préparé."
        # Une question posée entre la carte et son oui ne retire pas le mail promis : il a son propre accord.
        mail = envoi.mail
        # Le reçu désigne une pièce neuve. Son premier envoi ne peut pas réclamer
        # une dette antérieure du même client, même si le mail explique comment régler.
        await pdf_au_mail.preparer(
            mail, session, fil, envoi.demande, brouillon_id=recu["invoice_id"], signer=envoi.automatique,
        )
        proposition = _proposer(envoi, carte, fil)
    except Exception as erreur:
        return None, " Aucun mail préparé. " + pdf_au_mail.explication(erreur)
    return proposition, " Vérifie le destinataire, le mail et le PDF avant de confirmer l’envoi."


def _proposer(envoi: Envoi, carte: dict[str, Any], fil: str) -> dict[str, Any]:
    origines_documentaires.poser_les_champs("send_email", envoi.mail, carte.get(origines_documentaires.DOCUMENTS, []))
    arguments = _arguments_de_la_carte("send_email", envoi.mail)
    identifiant = register_pending("send_email", envoi.mail, fil, tour=envoi.tour)
    return {"confirmation_id": identifiant, "tool_name": "send_email", "arguments": arguments}


async def apres_le_changement(
    carte: dict[str, Any], reussi: bool, fil: str, session: AsyncSession,
) -> tuple[list[dict[str, Any]], str]:
    """La correction ou le versement est enregistré : chaque mail se prépare sur la pièce telle qu'elle est maintenant."""
    envois = [e for e in carte.get(MAILS) or [] if isinstance(e, Envoi)]
    if not envois:
        return [], ""
    if not reussi:
        return [], " Aucun mail préparé."
    propositions, motifs = [], []
    for envoi in envois:
        try:
            await pdf_au_mail.preparer(envoi.mail, session, fil, envoi.demande, piece_id=carte["_cible"]["id"])
            await relances_factures.preparer(envoi.mail, session, fil, envoi.demande)
            propositions.append(_proposer(envoi, carte, fil))
        except Exception as erreur:
            motifs.append(" Aucun mail préparé. " + pdf_au_mail.explication(erreur))
    if propositions:
        motifs.append(" Vérifie le mail avant de confirmer l’envoi.")
    return propositions, "".join(dict.fromkeys(motifs))
