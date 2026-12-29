"""Une pièce de facturation locale sur la carte du mail. Seul l'accord peut l'émettre."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime
from decimal import Decimal
from html import unescape
from pathlib import Path
from typing import Any

from app.models.entities import Conversation, Invoice, InvoiceLine
from app.models.schemas import UpdateInvoiceRequest
from app.services import changements_factures, reglements, relances_factures
from app.services.changements import Refus
from app.services.dates_du_mail import dates_ecrites
from app.services.iban import IBAN_DU_PROFIL, compte_dans_le_texte
from app.services.invoice_pdf import InvoicePDFGenerator, chemin_pdf_a_ouvrir
from app.services.memory_cards import normaliser
from app.services.origines_documentaires import noter_lecture
from app.services.releve_facturation import nom_du_client
from fastapi import HTTPException
from sqlalchemy import func, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from sqlmodel import col, select

CHAMP = "piece_facturation"
GENRE = "joindre_pdf"
PRIVE = "_pdf_confirme"
ECRAN = "_piece_ecran"
_A_REFAIRE = "La pièce ou ton profil a changé depuis cette carte. Vérifie une nouvelle carte."
_AUTRE_ADRESSE = "L’adresse de la fiche client a changé depuis cette carte. Vérifie le destinataire sur une nouvelle carte."
_MANQUE = ("Aucun mail préparé. Pour joindre le PDF d’un devis ou d’une facture locale, rappelle send_email "
           "avec piece_facturation, référence exacte de search_invoices ou ce_brouillon pour le dernier créé ou corrigé dans ce fil. "
           "Utilise to=client pour sa propre adresse. Ne propose jamais un mail sans la pièce demandée.")
_A_QUI = "Vérifie à qui envoyer le PDF et les adresses en copie."
#: Dit au modèle une fois, puis sur la carte s'il représente le même mail : la personne tranche.
SANS_PIECE = "Ce mail parle d’une pièce jointe, il n’en porte aucune."
_A_JOINDRE = f"{SANS_PIECE} {_MANQUE} Si cette pièce est celle du destinataire, reçue ou demandée, rappelle send_email avec le même texte."
_REFERENCE = re.compile(r"\b(?:FACT|DEV|PROV)-[\w-]+", re.I)
_ADRESSE = re.compile(r"[^@,;<>\s]+@[^@,;<>\s]+\.[^@,;<>\s]+")


@dataclass(frozen=True)
class PdfConfirme:
    """Reste dans l'action en attente, inaccessible aux arguments JSON du modèle."""

    fil: str
    projet: str | None
    identifiant: str
    version: tuple[Any, ...]
    adresse: str
    empreinte: str
    dossier: str
    nom: str
    emission: bool
    contenu: bytes = field(repr=False)
    donnees: dict[str, Any] = field(repr=False)
    client: str | None = None
    #: Le total et l'échéance imprimés, pour la carte et pour le reçu.
    dit: str = ""


@dataclass
class _Rendu:
    donnees: dict[str, Any]
    original: dict[str, Any] | None = None
    contenu: bytes | None = None

    def empreinte(self, piece: Invoice) -> str:
        """Ce qui s'imprime, jamais l'état du fichier : l'ouvrir ou l'envoyer à quelqu'un d'autre l'archive sans le changer."""
        from app.routers import invoices

        empreinte: str = invoices._empreinte_donnees_pdf(piece, self.donnees)
        return empreinte

    def composer(self, piece: Invoice, dossier: str) -> bytes:
        from app.routers import invoices

        if self.contenu is not None:
            return self.contenu
        d = self.donnees
        empreinte = invoices._empreinte_donnees_pdf(piece, d) if piece.document_type == "facture" and not self.original else None
        contenu = InvoicePDFGenerator(output_dir=dossier, creer_dossier=False).composer_pdf(
            d["invoice_data"], d["contact_data"], d["user_profile"], d["currency"], empreinte,
        )
        if not isinstance(contenu, bytes) or not contenu.startswith(b"%PDF-"):
            raise Refus("La pièce n’a pas pu être générée au format PDF. Vérifie-la dans Devis et factures.")
        return contenu

    def archiver(self, piece: Invoice, pdf: PdfConfirme) -> None:
        from app.routers import invoices

        if self.contenu is not None or piece.document_type != "facture":
            return
        d = self.donnees
        original = self.original
        statut = d["statut"]

        def verifier(chemin: Path) -> None:
            if original:
                invoices._verifier_edition_pdf(chemin, piece, original, statut)
            else:
                invoices._verifier_archive_pdf(chemin, piece)

        numero = invoices._numero_pdf_pour_statut(piece, original, statut) if original else piece.invoice_number
        preuve = invoices._preuve_edition(piece, original, statut) if original else d
        invoices._publier_pdf_atteste(
            pdf.dossier, piece, preuve, numero, donnees=d["invoice_data"], contact=d["contact_data"],
            profil=d["user_profile"], currency=d["currency"], verifier=verifier, contenu_confirme=pdf.contenu,
        )


def _lire(chemin: Path, preuve: dict[str, Any]) -> bytes:
    contenu = chemin.read_bytes()
    if hashlib.sha256(contenu).hexdigest() != preuve["sha256"]:
        raise Refus("Le PDF a changé pendant sa lecture. Vérifie ton archive.")
    return contenu


async def _rendu(session: AsyncSession, piece: Invoice, dossier: str, emission: bool) -> _Rendu:
    """Une facture archivée conserve son émetteur. Une édition peut changer le seul statut."""
    from app.routers import invoices

    if piece.document_type == "facture" and not emission:
        try:
            chemin = chemin_pdf_a_ouvrir(dossier, piece.invoice_number)
        except FileNotFoundError:
            await invoices._verifier_absence_pdf_avant_emission(session, piece)
        else:
            archive = invoices._verifier_archive_pdf(chemin, piece)
            donnees = archive["invoice_data"]
            if (archive["currency"] != piece.currency or
                    any(donnees.get(cle) != getattr(piece, cle) for cle in ("total_ttc", "subtotal_ht", "total_tax"))):
                raise Refus("Les montants du PDF diffèrent de la facture. Vérifie ton archive.")
            statut = reglements.statut_vu(piece)
            numero = invoices._numero_pdf_pour_statut(piece, archive, statut)
            if numero == piece.invoice_number:
                return _Rendu(archive, archive, _lire(chemin, archive))
            edition = {**archive, "statut": statut, "invoice_data": invoices._donnees_edition(piece, archive, statut)}
            try:
                chemin = chemin_pdf_a_ouvrir(dossier, numero)
            except FileNotFoundError:
                return _Rendu(edition, archive)
            invoices._verifier_edition_pdf(chemin, piece, archive, statut)
            return _Rendu(edition, archive, _lire(chemin, invoices._verifier_preuve_pdf(chemin, piece)))
    if invoices._calculate_invoice_totals(piece.lines) != (piece.subtotal_ht, piece.total_tax, piece.total_ttc):
        raise Refus("La somme des lignes ne correspond pas au total. Vérifie la pièce dans Devis et factures.")
    return _Rendu(await invoices._donnees_du_pdf(session, piece))


async def _piece(session: AsyncSession, fil: str, projet: str | None, reference: str, *, par_id: bool = False) -> Invoice:
    client = await changements_factures._client(session, projet, fil)
    if not par_id and reference == "ce_brouillon":
        reference = await changements_factures._piece_du_fil(session, fil)
        par_id = True
    cible = Invoice.id == reference if par_id else func.upper(Invoice.invoice_number) == reference.upper()
    recherche = select(Invoice).where(cible).options(selectinload(Invoice.lines), selectinload(Invoice.contact))
    if client:
        recherche = recherche.where(Invoice.contact_id == client)
    pieces = (await session.execute(recherche.execution_options(populate_existing=True).limit(2))).scalars().all()
    if len(pieces) != 1 or pieces[0].document_type not in ("devis", "facture"):
        raise Refus("Référence absente ou ambiguë dans ce dossier. " + _MANQUE)
    piece = pieces[0]
    if raison := reglements.anomalie(piece):
        raise Refus(raison)
    if piece.status in {"cancelled", "refused", "expired"} or (piece.status == "draft" and (piece.sent_at or piece.payment_date)):
        raise Refus("Le statut de cette pièce ne permet pas de l’envoyer. Vérifie-la dans Devis et factures.")
    if not piece.lines:
        raise Refus("La pièce n’a aucune ligne. Vérifie-la dans Devis et factures.")
    noter_lecture("invoice", [piece.id])
    return piece


async def _devis_de_l_acompte(session: AsyncSession, piece: Invoice) -> str | None:
    """Seul le lien enregistré vers un devis du même client fait foi."""
    if piece.document_type != "facture" or not piece.acompte_sur_id or not piece.contact_id:
        return None
    numero = (await session.execute(select(Invoice.invoice_number).where(
        Invoice.id == piece.acompte_sur_id, Invoice.document_type == "devis", Invoice.contact_id == piece.contact_id,
    ))).scalar_one_or_none()
    return numero.casefold() if numero else None


def _piece_demandee(
    demande: str, piece: Invoice, origine: str | None, genres: set[str], references: set[str],
) -> bool:
    """Une référence désigne sa pièce. Le lien en base seul ne permet pas de lui en substituer une autre."""
    numero = piece.invoice_number.casefold()
    autres = references - {numero, origine}
    if autres and numero not in references:
        return False
    # « Envoie FACT-…-001 et FACT-…-002 à Zoé » : l'autre numéro désigne une autre pièce, il ne refuse pas celle-ci.
    references = references - autres
    texte = " ".join(normaliser(demande).split())
    devis = numero if piece.document_type == "devis" else origine
    if devis and devis in references:
        if len(references) == 2:
            # La facture et son devis sont tous deux identifiés et leur lien a été relu.
            return True
        # Rattacher la référence à la pièce qui la porte. Dans « le devis DEV-… »,
        # une facture évoquée après le numéro ou dans une autre proposition ne suffit pas.
        for segment in re.split(r"[.!?;]", texte):
            avant, ref, _ = segment.partition(devis)
            if not ref:
                continue
            objet = avant.rsplit(",", 1)[-1].strip()
            if re.search(r"\bdevis$", objet):
                facture = bool(re.search(r"\bfacture\b", objet))
                # L’objet peut être nommé sans le mot « facture ». Identifier le nom
                # auquel le devis est rattaché, en conservant la référence de ce dernier.
                lien = re.search(r"\b(\w+) (?:sur \w+|du) devis$", objet)
                if lien:
                    from app.services.solde_devis import est_acompte

                    nom = lien[1]
                    facture = facture or nom == "avance" or est_acompte([nom])
            else:
                facture = bool(re.search(r"\bfacture\b", segment))
            if piece.document_type != ("facture" if facture else "devis"):
                return False
        return True
    return len(genres) != 1 or piece.document_type in genres


def _version(piece: Invoice, devis: str | None) -> tuple[Any, ...]:
    """Ce que le papier ne dit pas et dont la carte dépend : à qui est la pièce, et le devis que le mail peut citer."""
    return piece.contact_id, piece.acompte_sur_id, devis


def _adresse_du_client(piece: Invoice) -> str:
    # L'adresse imprimée reste dans l'archive, y compris si on l'a retirée du carnet.
    return ((piece.contact and piece.contact.email) or "").strip()


async def _projection(session: AsyncSession, piece: Invoice) -> Invoice:
    """Prévoir le numéro sans le réserver, sans changer l'instance suivie par la session."""
    from app.routers import invoices

    if piece.status != "draft":
        return piece
    from app.services.solde_devis import verifier_facture

    await verifier_facture(session, piece)
    copie = Invoice(**piece.model_dump())
    copie.lines = [InvoiceLine(**ligne.model_dump()) for ligne in piece.lines]
    maintenant = datetime.now(UTC)
    if piece.document_type == "facture":
        if not (invoices._numero_de_la_serie_courante(copie.invoice_number, maintenant)
                and await invoices._est_le_dernier_de_sa_serie(session, copie.invoice_number)):
            copie.invoice_number = await invoices._generate_invoice_number(session, emission=maintenant)
        await invoices._verifier_absence_pdf_avant_emission(session, copie)
        await invoices._figer_iban(session, copie)
        invoices._poser_dates_demission(copie, maintenant)
    copie.status = "sent"
    copie.envoi_non_confirme = True
    return copie


_PAPIER = r"(?:devis|factures?|avoir|attestation|contrat|bon|releve|rib|plan|dossier|document|fichier|tableau|programme|proposition|photos?|recu|compte[- ]rendu)"
#: « Je te remets la facture », « voici le devis » : la pièce est promise sans le mot « joint ».
_ANNONCE = re.compile(
    r"\b(?:ci[- ]joint\w*|pieces? jointes?|en pj|joint(?:e|s|es)? (?:a ce|au present) (?:mail|message|courriel)|je (?:vous |te |le |la |les )*joins|"
    rf"je (?:vous |te )(?:remets|renvoie|envoie|transmets|adresse|laisse|glisse|mets) (?:de nouveau |a nouveau |aussi |donc )?(?:le |la |les |l[’']|un |une |mon |ma |mes |votre |ton |ta |notre )*{_PAPIER}|"
    rf"voici (?:le |la |les |l[’']|un |une |mon |ma |mes |votre |ton |ta |notre )*{_PAPIER})\b")
#: Le texte d'un autre, rapporté : entre guillemets, ou à la suite d'un message transféré.
_CITATION = re.compile(r"«[^»]*»|“[^”]*”|^\s*>.*$", re.MULTILINE)
_DEBUT_DU_TRANSFERT = re.compile(
    r"-{3,}\s*(?:message|debut)|\bmessage (?:transfere|d[’']origine|original|initial)\b.*:?\s*$|\b(?:a|m[’']a) ecrit\s*:|\bm[’']ecrit\s*:|^de\s*:\s*\S.*$",
    re.MULTILINE)


def _corps_et_citation(mail: dict[str, Any]) -> tuple[str, str]:
    """Ce que la personne écrit, et ce qu'elle rapporte d'un autre message."""
    corps = str(mail.get("body") or "")
    if mail.get("is_html"):
        from app.services.gmail_service import _texte_depuis_html

        corps = _texte_depuis_html(corps)
    corps = normaliser(corps)
    if transfert := _DEBUT_DU_TRANSFERT.search(corps):
        corps, cite = corps[:transfert.start()], corps[transfert.start():]
    else:
        cite = ""
    return _CITATION.sub(" ", corps), " ".join([*_CITATION.findall(corps), cite])


def _piece_annoncee(mail: dict[str, Any]) -> bool:
    """Le mail parle-t-il d'une pièce jointe ? « Merci de nous retourner le devis ci-joint signé » en promet une, « merci de me renvoyer
    le bon signé en pièce jointe » en demande une : la phrase ne se devine pas, la carte le dit. Le texte d'un autre ne compte pas."""
    return any(_ANNONCE.search(" ".join(texte.split())) for texte in (normaliser(str(mail.get("subject"))), _corps_et_citation(mail)[0]))


def laisser_partir_sans_piece(mail: dict[str, Any]) -> None:
    """Le modèle, prévenu, représente un mail qui parle d'une pièce jointe sans en porter : la carte s'affiche et le dit."""
    if CHAMP not in mail and _piece_annoncee(mail):
        mail["a_savoir"] = " ".join(filter(None, (mail.get("a_savoir"), SANS_PIECE)))


def piece_restee_au_mail_d_origine(mail: dict[str, Any]) -> str:
    """Transférer un mail n'emporte que son texte : la carte le dit quand ce texte annonçait une pièce."""
    if PRIVE in mail or not _ANNONCE.search(_corps_et_citation(mail)[1]):
        return ""
    return "Le message d’origine avait une pièce jointe : elle ne part pas avec ce mail."


def noms_en_attente(mail: dict[str, Any]) -> bool:
    """Des noms simples peuvent distinguer deux propositions incomplètes.
    Aucun fichier n'est ouvert. Le champ attachments reste sur la carte
    pour interdire l'envoi, y compris au retour dans le fil.
    """
    noms = mail.get("attachments")
    if not isinstance(noms, list) or not noms or any(
        not isinstance(nom, str) or not nom.strip() or nom in (".", "..") or len(nom) > 255
        or re.search(r"[/\\:\x00-\x1f\x7f]", nom) for nom in noms
    ):
        return False
    # Une pièce promise ou une référence de facturation doit toujours
    # passer le contrôle complet. Ne jamais présenter un PDF de substitution.
    return (not any(cle in mail for cle in (CHAMP, GENRE, PRIVE, ECRAN, "attachment", "piece_jointe"))
            and mail.get("to") != "client" and not _piece_annoncee(mail))


def _montants_du_premier_envoi(mail: dict[str, Any], piece: Invoice) -> None:
    """Avant émission, le brouillon est la seule source des montants du mail."""
    corps = mail["body"]
    if mail.get("is_html"):
        corps = unescape(re.sub(r"<[^>]*>", "", corps))
    texte = " ".join(normaliser(f"{mail['subject']} {corps}").split())
    for montant in reglements.MONTANTS.finditer(texte):
        brut, devise = montant.groups()
        suite = texte[montant.end():]
        attendu = piece.total_ttc
        if re.match(r"\s*h\.?\s*t\b", suite):
            attendu = piece.subtotal_ht
        elif re.match(r"\s*de tva\b", suite):
            attendu = piece.total_tax
        valeur = Decimal(brut.replace(" ", "").replace(",", "."))
        if valeur != Decimal(str(attendu)) or reglements.devise_de(devise) != piece.currency:
            raise Refus("Le montant du mail diffère de la nouvelle pièce. Vérifie le total et la devise.")


def adresses_sans_les_copies(mail: dict[str, Any], demande: str) -> set[str]:
    """Les adresses dictées pour le destinataire. Une copie vient toujours des mots de la personne."""
    dictees = set(re.findall(r"[\w.+-]+@[\w.-]+\w", demande.casefold()))
    copies = {copie.strip().casefold() for copie in str(mail.get("cc") or "").split(",") if copie.strip()}
    if copies - dictees or not all(map(_ADRESSE.fullmatch, copies)):
        raise Refus(_A_QUI)
    return dictees - copies


async def preparer(
    mail: dict[str, Any], session: AsyncSession, fil: str | None, demande: str, *, brouillon_id: str | None = None,
    signer: bool = False, piece_id: str | None = None, ailleurs: frozenset[str] = frozenset(),
) -> None:
    """Remplace la référence du modèle par les seules données relues sur le poste.

    `piece_id` : la pièce que la personne vient de changer, dont le mail attendait ce oui.
    `ailleurs` : les adresses dictées pour une autre carte du même tour, un second mail ou une fiche."""
    from app.routers import invoices

    if any(cle in mail for cle in (PRIVE, ECRAN, "attachments", "attachment", "piece_jointe")):
        raise Refus(_MANQUE)
    if CHAMP not in mail:
        if GENRE in mail or mail.get("to") == "client":
            raise Refus(_MANQUE)
        if _piece_annoncee(mail) and SANS_PIECE not in str(mail.get("a_savoir") or ""):
            raise Refus(_A_JOINDRE)
        return
    if any(not isinstance(mail.get(cle), str) or not mail[cle].strip() for cle in ("subject", "body")):
        raise Refus("Précise l’objet et le texte du mail avant de joindre la pièce.")
    if any(not isinstance(mail.get(cle, ""), str) or re.search(r"[\r\n]", mail.get(cle, "")) for cle in ("subject", "cc")):
        raise Refus("Vérifie l’objet et les adresses en copie avant l’envoi.")
    if any(compte_dans_le_texte(mail[cle]) for cle in ("subject", "body")):
        raise Refus(IBAN_DU_PROFIL)
    reference = mail.pop(CHAMP)
    if not fil or not isinstance(reference, str) or not reference.strip():
        raise Refus(_MANQUE)
    destination = mail.get("_confirmation_destination") or {}
    if not destination.get("account_id") or not destination.get("account") or destination.get("error"):
        raise Refus("Choisis un compte d’envoi dans Mail avant d’envoyer cette pièce.")
    conversation = await session.get(Conversation, fil)
    if conversation is None or (conversation.memory_scope == "project" and not conversation.project_id):
        raise Refus("La conversation ou son dossier est introuvable.")
    projet = conversation.project_id
    if brouillon_id is not None:
        piece = await _piece(session, fil, projet, brouillon_id, par_id=True)
        if reference != "ce_brouillon" or piece.status != "draft":
            raise Refus(_A_REFAIRE)
    else:
        piece = await _piece(session, fil, projet, piece_id or reference.strip(), par_id=piece_id is not None)
    if mail.pop(GENRE, piece.document_type) != piece.document_type:
        raise Refus("Le PDF ne correspond pas au type de pièce annoncé. Vérifie la référence avec search_invoices.")
    genres = set(re.findall(r"\b(?:devis|facture)\b", normaliser(demande)))
    references = {ref.casefold() for ref in _REFERENCE.findall(demande)}
    devis = await _devis_de_l_acompte(session, piece)
    if not _piece_demandee(demande, piece, devis, genres, references):
        raise Refus("Cette pièce ne correspond pas à la demande. Vérifie le type et le numéro avec search_invoices.")
    adresse = _adresse_du_client(piece)
    if "to" not in mail or mail["to"] == "client":
        mail["to"] = adresse
    cible = mail["to"]
    if not isinstance(cible, str) or not _ADRESSE.fullmatch(cible):
        raise Refus("Indique l’adresse e-mail du destinataire ou complète sa fiche avant l’envoi.")
    dictees = adresses_sans_les_copies(mail, demande)
    # « À Zoé et à ma comptable, cabinet@… » : l'adresse dictée sert à l'autre mail, celui-ci va au client.
    if cible.casefold() not in dictees | (set() if dictees - ailleurs else {adresse.casefold()}):
        raise Refus(_A_QUI)
    emission = piece.status == "draft"
    prevue = await _projection(session, piece)
    numero = prevue.invoice_number
    if not re.fullmatch(r"[\w.-]+", numero) or invoices._numero_provisoire(numero):
        raise Refus("Vérifie le numéro de cette pièce avant l’envoi.")
    dossier = await invoices._get_invoice_output_dir(session)
    rendu = await _rendu(session, prevue, dossier, emission)
    if signer:
        # Seul le texte automatique se signe. La carte et le PDF partagent
        # l’identité vérifiée de l’émetteur, même après un changement de profil.
        profil = rendu.donnees["user_profile"]
        nom = (profil.get("name") or "").strip() or (profil.get("company") or "").strip()
        if not nom or len(nom.splitlines()) != 1:
            raise Refus("Vérifie le nom ou la raison sociale dans ton profil pour signer le mail.")
        if compte_dans_le_texte(nom):
            raise Refus(IBAN_DU_PROFIL)
        mail["body"] += f"\n\nBien cordialement,\n{nom}"
    if piece.status == "draft":
        _montants_du_premier_envoi(mail, piece)
    texte = f"{mail['subject']} {mail['body']}"
    attendu = reglements.reste_du(piece) if (piece.status == "partial" or reglements.avoirs_emis(piece)) and relances_factures.est_une_relance(demande, mail) else piece.total_ttc
    for montant, devise in re.findall(r"\b(\d+(?:[ \u00a0\u202f]\d{3})*(?:[.,]\d+)?)\s*(€|EUR|CHF|USD|GBP)\s*TTC\b", texte, re.I):
        total = Decimal("".join(montant.split()).replace(",", "."))
        if total != Decimal(str(attendu)) or devise.upper().replace("€", "EUR") != piece.currency:
            raise Refus("Le montant TTC du mail diffère de la pièce. Vérifie le total et la devise.")
    if any(ref.casefold() not in {numero.casefold(), devis} for ref in _REFERENCE.findall(texte)):
        raise Refus("Le numéro dans le mail ne correspond pas à la pièce. Rappelle send_email sans numéro dans le texte.")
    contenu = rendu.composer(prevue, dossier)
    pdf = PdfConfirme(fil, projet, piece.id, _version(piece, devis), adresse, rendu.empreinte(prevue),
                      dossier, numero + ".pdf", emission, contenu, rendu.donnees, piece.contact_id, _dit(prevue, rendu.donnees))
    mail[PRIVE] = pdf
    mail[ECRAN] = {"nom": pdf.nom, "genre": piece.document_type, "client": nom_du_client(piece, piece.contact),
                   "montant": pdf.dit, "emission": emission}
    if emission and piece.echeance_choisie and piece.due_date.date() < prevue.due_date.date():
        mail["a_savoir"] = " ".join(filter(None, (mail.get("a_savoir"), (
            f"L’échéance demandée, le {piece.due_date:%d/%m/%Y}, est passée : la facture sera à régler le jour de l’envoi."))))


def _dit(piece: Invoice, donnees: dict[str, Any]) -> str:
    """Ce que le papier dira, sans avoir à l'ouvrir : le total, et le jour où la facture est à régler."""
    total: str = changements_factures._montant(piece.total_ttc, piece) + " TTC"
    if piece.document_type != "facture" or donnees["statut"] == "paid":
        return total
    return f"{total}, échéance le {_jours_imprimes(donnees)[1]:%d/%m/%Y}"


def _jours_imprimes(donnees: dict[str, Any]) -> tuple[date, date]:
    """L'émission et l'échéance écrites sur la pièce."""
    lues = donnees["invoice_data"]
    return date.fromisoformat(lues["issue_date"][:10]), date.fromisoformat(lues["due_date"][:10])


#: Le moteur les pose seul : le numéro au clic, l'accusé après l'envoi.
_DU_MOTEUR = ("invoice_number", "envoi_non_confirme")


def _imprime(donnees: dict[str, Any], sauf: tuple[str, ...]) -> dict[str, Any]:
    """Ce qui se lit sur la pièce, au jour près. « En retard » vient du seul calendrier : la nuit de l'échéance n'y change rien."""
    statut = "sent" if donnees["statut"] == "overdue" else donnees["statut"]
    lues = {cle: None if valeur == "" else valeur for cle, valeur in donnees["invoice_data"].items() if cle not in sauf}
    lues |= {cle: str(lues[cle])[:10] for cle in ("issue_date", "service_date", "due_date") if lues.get(cle)}
    return {**{cle: donnees[cle] for cle in ("contact_data", "user_profile", "currency")}, "invoice_data": {**lues, "status": statut}}


def _emise_ce_jour(donnees: dict[str, Any], piece: Invoice) -> dict[str, Any]:
    """La facture de la carte, datée comme l'envoi l'a datée : un délai suit le jour du clic, une date demandée reste."""
    from app.routers import invoices

    lues = donnees["invoice_data"]
    datee = Invoice(issue_date=datetime.fromisoformat(lues["issue_date"]), due_date=datetime.fromisoformat(lues["due_date"]),
                    echeance_choisie=piece.echeance_choisie,
                    **{cle: lues[cle] for cle in ("document_type", "legal_mentions", "payment_terms", "payment_method", "notes")})
    invoices._poser_dates_demission(datee, piece.issue_date)
    return {**donnees, "invoice_data": {**lues, "issue_date": datee.issue_date.isoformat(), "due_date": datee.due_date.isoformat(),
                                        "legal_mentions": datee.legal_mentions, "reglement": invoices._reglement_convenu(datee)}}


def _telle_qu_elle_part(pdf: PdfConfirme, piece: Invoice, rendu: _Rendu, dossier: str, *, deja_emise: bool) -> PdfConfirme | None:
    """Le PDF à joindre si la pièce dit toujours ce que la personne a vu sur sa carte. Sinon None.

    Ce que le moteur pose seul ne la périme pas : le numéro et la date d'une facture se prennent au clic, la carte d'à côté
    vient de l'émettre (« à Zoé et à ma comptable »), son PDF vient d'être ouvert et donc archivé. L'archive part telle quelle.
    D'une année à l'autre, la personne choisit son premier numéro : la carte de la veille ne le prend pas pour elle."""
    nom = piece.invoice_number + ".pdf"
    numerotee = pdf.emission and piece.document_type == "facture"
    vue = _emise_ce_jour(pdf.donnees, piece) if numerotee else pdf.donnees
    if (nom != pdf.nom and not (numerotee and nom.split("-")[:2] == pdf.nom.split("-")[:2])
            or _imprime(rendu.donnees, _DU_MOTEUR) != _imprime(vue, _DU_MOTEUR)):
        return None
    if rendu.contenu is None and rendu.empreinte(piece) == pdf.empreinte and not deja_emise:
        return pdf
    return replace(pdf, nom=nom, contenu=rendu.composer(piece, dossier), empreinte=rendu.empreinte(piece), donnees=rendu.donnees,
                   dit=_dit(piece, rendu.donnees), emission=pdf.emission and not deja_emise)


def _devenu_faux(mail: dict[str, Any], pdf: PdfConfirme, part: PdfConfirme) -> str | None:
    """Le mail cite le numéro prévu ou une date de la carte, et la facture qui part n'a plus les mêmes."""
    texte = relances_factures._texte(mail)
    if part.nom != pdf.nom and (prevu := re.fullmatch(r"(\w+)-(\d{4})-0*(\d+)\.pdf", pdf.nom.casefold())):
        serie, annee, rang = prevu.groups()
        if re.search(rf"(?<!\w)(?:(?:{serie}[-\s]?)?{annee}\s?[-/]\s?|(?:n\s?[°o.]|numero|{serie}|factures?)\s*:?\s*)0*{rang}(?!\w|[/.,-]\d)", texte):
            return "Le mail cite un numéro qu’une autre facture vient de prendre. Vérifie une nouvelle carte."
    emise, echeance = _jours_imprimes(part.donnees)
    if perimees := (dates_ecrites(texte, {*_jours_imprimes(pdf.donnees)}) & {*_jours_imprimes(pdf.donnees)}) - {emise, echeance}:
        return (f"Le mail parle du {min(perimees):%d/%m/%Y}, mais la facture part avec la date du jour : "
                f"émise le {emise:%d/%m/%Y}, échéance le {echeance:%d/%m/%Y}. Redemande ce mail.")
    return None


async def a_jour(session: AsyncSession, pdf: PdfConfirme) -> PdfConfirme | None:
    """Pour l'aperçu : le PDF qui partirait si la personne acceptait maintenant, ou None si le clic le refuserait.

    Il reste borné au client du dossier, même après déplacement du fil."""
    try:
        piece = await _piece(session, pdf.fil, pdf.projet, pdf.identifiant, par_id=True)
        if _version(piece, await _devis_de_l_acompte(session, piece)) != pdf.version:
            return None
        deja_emise = pdf.emission and piece.status != "draft"
        prevue = await _projection(session, piece)
        rendu = await _rendu(session, prevue, pdf.dossier, pdf.emission and not deja_emise)
        return _telle_qu_elle_part(pdf, prevue, rendu, pdf.dossier, deja_emise=deja_emise)
    except (Refus, HTTPException):
        return None


async def valider(session: AsyncSession, mail: dict[str, Any], pdf: PdfConfirme) -> PdfConfirme:
    """Relire sous réservation, émettre et libérer la base avant toute remise au fournisseur. Rend le PDF à joindre."""
    from app.routers import invoices
    from app.services.workspace_tools import get_email_confirmation_destination

    await invoices._verrouiller_emission(session)
    try:
        session.expire_all()
        compte = await get_email_confirmation_destination(session, mail["_compte_ecran"])
        if compte != mail["_confirmation_destination"]:
            raise Refus("Le compte d’envoi a changé. Vérifie une nouvelle carte.")
        piece = await _piece(session, pdf.fil, pdf.projet, pdf.identifiant, par_id=True)
        vers = mail["to"].strip().casefold()
        if vers == pdf.adresse.casefold() != _adresse_du_client(piece).casefold():
            raise Refus(_AUTRE_ADRESSE)
        dossier = await invoices._get_invoice_output_dir(session)
        if dossier != pdf.dossier or _version(piece, await _devis_de_l_acompte(session, piece)) != pdf.version:
            raise Refus(_A_REFAIRE)
        deja_emise = pdf.emission and piece.status != "draft"
        if pdf.emission and not deja_emise:
            piece.envoi_non_confirme = True
            piece = await invoices._appliquer_modification(piece, UpdateInvoiceRequest(status="sent"), session)
        rendu = await _rendu(session, piece, dossier, pdf.emission and not deja_emise)
        part = _telle_qu_elle_part(pdf, piece, rendu, dossier, deja_emise=deja_emise)
        if part is None:
            raise Refus(_A_REFAIRE)
        if faux := _devenu_faux(mail, pdf, part):
            raise Refus(faux)
        await session.flush()
        rendu.archiver(piece, part)
        await session.commit()
        return part
    except BaseException:
        await session.rollback()
        raise


async def noter_recu(session: AsyncSession, pdf: PdfConfirme) -> None:
    """L'accusé peut arriver après un premier échec. Aucun renvoi ne déplace la date."""
    await session.execute(update(Invoice).where(
        col(Invoice.id) == pdf.identifiant, col(Invoice.envoi_non_confirme).is_(True),
    ).values(sent_at=datetime.now(UTC), envoi_non_confirme=False))
    await session.commit()


def explication(erreur: Exception) -> str:
    if isinstance(erreur, Refus):
        return str(erreur)
    if isinstance(erreur, HTTPException) and erreur.status_code < 500:
        return str(erreur.detail)
    return "Le PDF n’a pas pu être vérifié. Contrôle la pièce et son dossier avant de réessayer."
