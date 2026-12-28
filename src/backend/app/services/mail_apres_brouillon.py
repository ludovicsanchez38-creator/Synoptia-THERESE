"""Le mail demandé avec la pièce attend ce qui la crée ou la change, puis son propre accord.

« Mets 10 % de remise et envoie-le-lui » posait deux cartes, celle du mail la première, avec l'ancien prix : le client
le recevait, puis la remise acceptée était refusée. « Il m'a versé 120 €, relance-le pour le reste » : le reste juste
était refusé au modèle, la base ne connaissant pas encore le versement. Le mail se prépare donc après le oui sur le
changement, avec la pièce à jour."""

from __future__ import annotations

import json
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from app.models.entities import Invoice
from app.models.schemas import InvoiceLineRequest
from app.services import (
    changements_factures,
    origines_documentaires,
    pdf_au_mail,
    reglements,
    relances_factures,
    venu_d_ailleurs,
)
from app.services.changements import OUTIL, Refus
from app.services.changements_factures import MAILS, CorrectionsDuTour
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

logger = logging.getLogger(__name__)

CLE = "_mail_apres_brouillon"
SUITE = ("Le mail avec le PDF sera proposé après confirmation du brouillon. "
         "Il faudra un autre accord pour émettre la pièce et l’envoyer.")
SUITE_DE_PLUSIEURS = ("Les mails avec le PDF seront proposés après confirmation du brouillon. "
                      "Il faudra un accord pour chacun. Le premier émet la pièce.")
SUITE_DU_CHANGEMENT = "Le mail au client sera proposé après ce changement, avec la pièce à jour. Il aura son propre accord."
SUITES_DU_CHANGEMENT = "Les mails seront proposés après ce changement, avec la pièce à jour. Chacun aura son propre accord."
SUITE_DE_L_ADRESSE = "Le mail sera proposé après ce changement, à la nouvelle adresse. Il aura son propre accord."
NUMERO_A_L_ENVOI = "Le numéro se fixe à l’envoi. Si une autre facture part avant, celle-ci prend le suivant."


@dataclass
class Envoi:
    """Uniquement dans la carte en mémoire. Aucun argument du modèle ne crée cet objet."""

    mail: dict[str, Any]
    demande: str
    tour: int
    automatique: bool = False
    #: La pièce jointe, quand le mail attend un changement déjà en carte.
    piece: str | None = None
    #: Les adresses dictées pour une autre carte de la même réponse : elles n'interdisent pas celle du client.
    ailleurs: frozenset[str] = frozenset()


def attendus(carte: dict[str, Any], cle: str = CLE) -> list[Envoi]:
    """Les mails qui suivront cette carte."""
    mails = carte.get(cle)
    return [e for e in mails if isinstance(e, Envoi)] if isinstance(mails, list) else []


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
    ailleurs: frozenset[str] = frozenset(),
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
    carte[CLE] = [Envoi(mail, demande, tour_du_fil(fil), automatique=True, ailleurs=ailleurs)]


@dataclass
class BrouillonsDuTour:
    """Finir les appels du même tour avant de rendre le brouillon cliquable."""

    cartes: list[tuple[dict[str, Any], list[str]]] = field(default_factory=list)
    creation_demandee: bool = False
    #: Le mail prêt à montrer, et le même avant sa préparation : un changement de sa pièce peut encore arriver.
    envois: list[tuple[dict[str, Any], Envoi]] = field(default_factory=list)

    def rattacher(self, mail: dict[str, Any], fil: str, demande: str, sans_fiche: dict[str, Any] | None = None,
                  ailleurs: frozenset[str] = frozenset()) -> bool:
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
        # Le mail écrit par le modèle remplace celui qui allait à la même personne. « À elle et à ma comptable » en fait deux.
        for carte in attendues:
            gardes = [e for e in attendus(carte) if _vers(e.mail) != _vers(mail)]
            carte.pop(CLE, None)
            if gardes:
                carte[CLE] = gardes
        acceptes = {"to", "subject", "body", "is_html", "cc", "prevenir_sans_reponse_le", pdf_au_mail.CHAMP, pdf_au_mail.GENRE,
                    pdf_au_mail.ECRAN, pdf_au_mail.PRIVE,
                    "_confirmation_destination", "_compte_ecran", "_ai_provenance", "_provenance_documents",
                    "_crochets_repris"}  # Posé par le moteur : l'objet d'un mail reçu peut porter des crochets.
        if mail.keys() - acceptes or mail.get("to") == "tous_mes_clients":
            raise Refus("Un seul destinataire pour ce PDF. Vérifie le mail après création du brouillon.")
        pdf_au_mail.adresses_sans_les_copies(mail, demande)
        for carte in attendues:
            carte.setdefault(CLE, []).append(Envoi(dict(mail), demande, tour_du_fil(fil), ailleurs=ailleurs))
        return True

    def a_montrer(self, corrections: CorrectionsDuTour) -> list[tuple[str, dict[str, Any], list[str]]]:
        """Chaque carte gardée, une seule fois : son outil, ses arguments, ses documents d'origine."""
        for carte, _ in self.cartes:
            dire_la_suite(carte)
        seuls, changees = [], corrections.par_piece()
        for mail, envoi in self.envois:
            pdf, client = mail.get(pdf_au_mail.PRIVE), None
            try:
                if isinstance(pdf, pdf_au_mail.PdfConfirme):
                    siennes, client = [pdf.identifiant], pdf.client
                else:
                    siennes = relances_factures.pieces(mail)
                envoi.piece = next((piece for piece in siennes if piece in changees), siennes[0])
                attend = _attendre_un_changement(envoi, client, corrections) is not None
            except Exception:
                # Sa carte se montre telle qu'elle est prête : le oui relit la pièce. Les autres ne se perdent pas avec elle.
                logger.exception("Mail gardé dont la pièce ne se lit pas")
                attend = False
            if not attend:
                seuls.append(mail)
        if len({*filter(None, map(_prend_un_numero, seuls))}) > 1:
            for mail in filter(_prend_un_numero, seuls):
                _ajouter(mail, NUMERO_A_L_ENVOI)
        changes = corrections.a_montrer()
        for carte in changes:
            if mails := attendus(carte, MAILS):
                suite = SUITE_DU_CHANGEMENT if len(mails) == 1 else SUITES_DU_CHANGEMENT
                _ajouter(carte, SUITE_DE_L_ADRESSE if carte["_cible"]["quoi"] == "contact" else suite)
        # La fiche d'abord : l'adresse sert à la suite. Les mails à la fin.
        fiches = [carte for carte in changes if carte["_cible"]["quoi"] == "contact"]
        restantes: list[tuple[str, dict[str, Any], list[str]]] = [(OUTIL, carte, []) for carte in fiches]
        restantes += [("create_invoice", carte, documents) for carte, documents in self.cartes]
        restantes += [(OUTIL, carte, []) for carte in changes if carte["_cible"]["quoi"] != "contact"]
        restantes += [("send_email", mail, []) for mail in seuls]
        self.cartes, self.envois = [], []
        return restantes


def _vers(mail: dict[str, Any]) -> str:
    return str(mail.get("to") or "client").strip().casefold()


def _ajouter(carte: dict[str, Any], phrase: str) -> None:
    carte["a_savoir"] = " ".join(filter(None, (carte.get("a_savoir"), phrase)))


def _prend_un_numero(mail: dict[str, Any]) -> str | None:
    """La facture que cette carte émet : deux factures côte à côte annoncent le même numéro prévu."""
    pdf = mail.get(pdf_au_mail.PRIVE)
    emet = isinstance(pdf, pdf_au_mail.PdfConfirme) and pdf.emission and mail[pdf_au_mail.ECRAN]["genre"] == "facture"
    return pdf.identifiant if emet and pdf else None


def dire_la_suite(carte: dict[str, Any]) -> None:
    """La carte du brouillon annonce le mail qui la suivra."""
    if mails := attendus(carte):
        _ajouter(carte, SUITE if len(mails) == 1 else SUITE_DE_PLUSIEURS)


def _avec_la_fiche(fil: str) -> list[dict[str, Any]]:
    """Le brouillon d'un client sans fiche, joint à la carte de cette fiche."""
    from app.services import devis_du_contact

    return [carte[devis_du_contact.CLE] for _, outil, carte in cartes_soeurs(fil, tour_du_fil(fil))
            if outil == "create_contact" and isinstance(carte.get(devis_du_contact.CLE), dict)]


def _attendre_un_changement(envoi: Envoi, client: str | None, corrections: CorrectionsDuTour) -> dict[str, Any] | None:
    """La carte derrière laquelle ce mail attend : celle qui change sa pièce, sinon celle qui change l'adresse du client."""
    carte: dict[str, Any] | None = corrections.par_piece().get(str(envoi.piece))
    if carte is None and client and envoi.mail.get("to") == "client":
        carte = corrections.adresses().get(client)
    if carte is not None:
        mails = carte.setdefault(MAILS, [])
        if all((e.mail.get("to"), e.mail.get("subject"), e.mail.get("body")) != (
                envoi.mail.get("to"), envoi.mail.get("subject"), envoi.mail.get("body")) for e in mails):
            mails.append(envoi)
    return carte


async def rattacher_au_changement(
    mail: dict[str, Any], corrections: CorrectionsDuTour, session: AsyncSession, fil: str, demande: str,
    ailleurs: frozenset[str] = frozenset(),
) -> str | None:
    """Ce que le modèle doit savoir si le mail attend une carte de cette réponse, qui change sa pièce ou son destinataire.

    Les sommes du mail se lisent déjà sur la pièce changée, pour que le modèle les corrige tant qu'il le peut."""
    changements, adresses = corrections.par_piece(), corrections.adresses()
    if not changements and not adresses:
        return None
    reference = str(mail.get(pdf_au_mail.CHAMP) or mail.get(relances_factures.CHAMP) or "").strip()
    pieces = (await session.execute(select(Invoice).where(
        col(Invoice.id).in_(changements) | col(Invoice.contact_id).in_(adresses)).options(
        selectinload(Invoice.lines), selectinload(Invoice.contact)))).scalars().all()
    if reference == "ce_brouillon":
        voulu = next(iter(corrections.cartes)) if len(corrections.cartes) == 1 else await _brouillon_du_fil(session, fil)
        siennes = [p for p in pieces if p.id == voulu]
    elif reference:
        siennes = [p for p in pieces if reference.casefold() in (p.id, p.invoice_number.casefold())]
    elif relances_factures.est_une_relance(demande, mail):
        vers = str(mail.get("to") or "").strip().casefold()
        # « Zoé a réglé la pose, note-le et relance-la pour la dépose » : ce mail parle de l'autre facture, il n'attend rien.
        citees = relances_factures.citees(mail)
        siennes = [p for p in pieces if p.id in changements and p.document_type == "facture" and vers
                   and vers == pdf_au_mail._adresse_du_client(p).casefold() and (not citees or p.invoice_number.casefold() in citees)]
    else:
        siennes = []
    if len(siennes) != 1:
        return None
    piece = siennes[0]
    change = changements.get(piece.id)
    if change is None and (mail.get("to") != "client" or piece.contact_id not in adresses):
        return None
    if pdf_au_mail.CHAMP not in mail:
        await pdf_au_mail.preparer(dict(mail), session, fil, demande, ailleurs=ailleurs)  # Une pièce promise sans référence revient au modèle.
    if change is not None:
        autres = await _autres_factures_a_regler(session, piece, mail) if pdf_au_mail.CHAMP not in mail else []
        _verifier_les_sommes(mail, demande, piece, change.get("_valeurs") or {}, autres)
    _attendre_un_changement(
        Envoi(dict(mail), demande, tour_du_fil(fil), piece=piece.id, ailleurs=ailleurs), piece.contact_id, corrections)
    return SUITE_DU_CHANGEMENT if change is not None else SUITE_DE_L_ADRESSE


async def _brouillon_du_fil(session: AsyncSession, fil: str) -> str | None:
    try:
        identifiant: str = await changements_factures._piece_du_fil(session, fil)
    except Refus:
        return None
    return identifiant


async def _autres_factures_a_regler(session: AsyncSession, piece: Invoice, mail: dict[str, Any]) -> list[Invoice]:
    """« Relance-la pour ses deux factures » : celles que le mail cite à côté de la facture changée. Sans numéro, il doit choisir."""
    ouvertes = (await session.execute(select(Invoice).where(
        Invoice.document_type == "facture", Invoice.contact_id == piece.contact_id, Invoice.id != piece.id,
        col(Invoice.status).in_(reglements.OUVERTES)))).scalars().all()
    restantes = [p for p in ouvertes if not reglements.soldee_par_avoir(p)]
    citees = relances_factures.citees(mail)
    if restantes and not citees:
        raise Refus(f"Ce client doit aussi {', '.join(p.invoice_number for p in restantes)}. Écris dans le mail le numéro de chaque facture à régler.")
    return [p for p in restantes if p.invoice_number.casefold() in citees]


def _verifier_les_sommes(
    mail: dict[str, Any], demande: str, piece: Invoice, valeurs: dict[str, Any], autres: list[Invoice],
) -> None:
    from app.routers import invoices

    if "centimes" in valeurs:
        # Sans « avant », c'est un paiement qu'on retire : le reste se relira en base après le oui.
        if "avant" not in valeurs or not relances_factures.est_une_relance(demande, mail):
            return
        reste = valeurs["avant"] - valeurs["centimes"]
        if not reste:
            raise Refus(f"Ce versement solde la facture {piece.invoice_number}. Il n’y a plus rien à réclamer dessus.")
        restes = [reste, *(reglements.centimes(reglements.reste_du(p)) for p in autres)]
        if not relances_factures.sommes_justes(mail, restes, {p.currency for p in (piece, *autres)}):
            dits = [changements_factures._montant(somme / 100, p) for somme, p in zip(restes, (piece, *autres), strict=True)]
            if not autres:
                raise Refus(f"Après ce versement, il restera {dits[0]} à régler. Réclame seulement cette somme, sans autre montant.")
            detail = " et ".join(f"{dit} sur {p.invoice_number}" for dit, p in zip(dits, (piece, *autres), strict=True))
            raise Refus(f"Après ce versement, il restera {detail}. Réclame le reste de chacune ou leur total, sans autre montant.")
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
) -> tuple[list[dict[str, Any]], str]:
    """La pièce est celle du reçu de cette carte, même si deux brouillons se croisent."""
    envois = attendus(carte)
    if not envois:
        return [], ""
    try:
        recu = json.loads(resultat)
    except ValueError:
        recu = None
    if not isinstance(recu, dict) or recu.get("success") is not True or not isinstance(recu.get("invoice_id"), str):
        return [], " Aucun mail préparé."

    async def preparer(envoi: Envoi, ailleurs: frozenset[str]) -> None:
        # Une question posée entre la carte et son oui ne retire pas le mail promis : il a son propre accord.
        # Le reçu désigne une pièce neuve. Son premier envoi ne peut pas réclamer
        # une dette antérieure du même client, même si le mail explique comment régler.
        await pdf_au_mail.preparer(envoi.mail, session, fil, envoi.demande, brouillon_id=recu["invoice_id"],
                                   signer=envoi.automatique, ailleurs=ailleurs)
    return await _proposer_chacun(
        envois, carte, fil, session, preparer, " Vérifie le destinataire, le mail et le PDF avant de confirmer l’envoi.")


async def _dans_son_echange(envoi: Envoi, session: AsyncSession) -> None:
    """Comme le mail proposé tout de suite : l'objet de l'échange, l'adresse où répondre, et « elle t'a écrit depuis »."""
    from app.services import blancs
    from app.services.workspace_tools import (
        lire_le_courrier,
        message_laisse_sans_reponse,
        repondre_ailleurs,
        reprendre_l_objet,
    )

    mail = envoi.mail
    try:
        courrier = await lire_le_courrier(mail, session)
        if courrier is not None:
            mail.update(await reprendre_l_objet(mail, envoi.demande, session, courrier))
            if repris := blancs.crochets_repris(mail, [m.subject for m in (*courrier.recus, *courrier.envoyes) if m.subject]):
                mail[blancs.REPRIS] = sorted({*mail.get(blancs.REPRIS, []), *repris})
        for avis in filter(None, (repondre_ailleurs(mail, courrier), pdf_au_mail.piece_restee_au_mail_d_origine(mail))):
            _ajouter(mail, avis)
        attend = await message_laisse_sans_reponse(mail, courrier)
        if attend is not None and attend.ecrit_depuis is None and not attend.meme_fil:
            _ajouter(mail, attend.pour_la_carte())
    except Exception:
        # La boîte n'empêche pas la carte : la pièce, l'adresse et les montants sont déjà vérifiés.
        logger.exception("Échange non relu avant la carte du mail")


async def _proposer_chacun(
    envois: list[Envoi], carte: dict[str, Any], fil: str, session: AsyncSession,
    preparer: Callable[[Envoi, frozenset[str]], Awaitable[None]], a_verifier: str,
) -> tuple[list[dict[str, Any]], str]:
    """Chaque mail avec sa propre carte. Celui qui ne se prépare pas se nomme, sans faire taire les autres."""
    prets: dict[tuple[Any, ...], Envoi] = {}
    propositions, refus = [], []

    def ecarter(vers: str, erreur: Exception) -> None:
        refus.append(("au client" if vers == "client" else f"à {vers}", pdf_au_mail.explication(erreur)))

    for envoi in envois:
        vers = _vers(envoi.mail)
        try:
            await preparer(envoi, envoi.ailleurs.union(_vers(e.mail) for e in envois if e is not envoi))
        except Exception as erreur:
            ecarter(vers, erreur)
            continue
        # Le client nommé une fois « client » et une fois par son adresse : une seule carte, avec le texte écrit pour lui.
        meme = (_vers(envoi.mail),) if envoi.piece is None else (_vers(envoi.mail), envoi.mail["subject"], envoi.mail["body"])
        if meme not in prets or prets[meme].automatique:
            prets[meme] = envoi
    for envoi in prets.values():
        await _dans_son_echange(envoi, session)
        await venu_d_ailleurs.poser("send_email", envoi.mail, session, fil)
        try:
            propositions.append(_proposer(envoi, carte, fil))
        except Exception as erreur:
            ecarter(_vers(envoi.mail), erreur)
    if not propositions:
        return [], "".join(dict.fromkeys(f" Aucun mail préparé. {raison}" for _, raison in refus))
    return propositions, "".join(f" Le mail {vers} n’est pas préparé. {raison}" for vers, raison in refus) + a_verifier


def _proposer(envoi: Envoi, carte: dict[str, Any], fil: str) -> dict[str, Any]:
    emise = _prend_un_numero(envoi.mail)
    voisines = {_prend_un_numero(autre) for _, outil, autre in cartes_soeurs(fil, envoi.tour) if outil == "send_email"}
    if emise and voisines - {None, emise}:
        _ajouter(envoi.mail, NUMERO_A_L_ENVOI)
    origines_documentaires.poser_les_champs("send_email", envoi.mail, carte.get(origines_documentaires.DOCUMENTS, []))
    arguments = _arguments_de_la_carte("send_email", envoi.mail)
    identifiant = register_pending("send_email", envoi.mail, fil, tour=envoi.tour)
    return {"confirmation_id": identifiant, "tool_name": "send_email", "arguments": arguments}


async def apres_le_changement(
    carte: dict[str, Any], reussi: bool, fil: str, session: AsyncSession,
) -> tuple[list[dict[str, Any]], str]:
    """La correction, le versement ou l'adresse est enregistré : chaque mail se prépare sur ce qui est vrai maintenant."""
    envois = attendus(carte, MAILS)
    if not envois:
        return [], ""
    if not reussi:
        return [], " Aucun mail préparé."

    async def preparer(envoi: Envoi, ailleurs: frozenset[str]) -> None:
        await pdf_au_mail.preparer(envoi.mail, session, fil, envoi.demande, piece_id=envoi.piece, ailleurs=ailleurs)
        await relances_factures.preparer(envoi.mail, session, fil, envoi.demande)
    return await _proposer_chacun(envois, carte, fil, session, preparer, " Vérifie le mail avant de confirmer l’envoi.")
