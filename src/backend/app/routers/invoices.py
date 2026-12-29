"""
THÉRÈSE v2 - Invoices Router

REST API pour la gestion de facturation.
Phase 4 - Invoicing
"""

import hashlib
import json
import logging
import os
import re
import time
import uuid
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any

from app.models.database import get_session
from app.models.entities import Contact, Invoice, InvoiceLine, Preference, SerieFacturation
from app.models.schemas import (
    ConvertDevisRequest,
    CreateInvoiceRequest,
    InvoiceLineRequest,
    InvoiceLineResponse,
    InvoiceResponse,
    MarkPaidRequest,
    PremierNumero,
    RetirerVersementRequest,
    UpdateInvoiceRequest,
)
from app.services import reglements, solde_devis
from app.services.civil_time import date_civile_paris
from app.services.encryption import decrypt_value, encrypt_value
from app.services.error_handler import message_pour_ecran
from app.services.iban import normaliser_iban
from app.services.invoice_pdf import (
    PENALITES_DEFAUT_EUR,
    InvoicePDFGenerator,
    chemin_pdf_a_ouvrir,
    mention_penalite_taux,
)
from app.services.invoice_status import statut_effectif_facture
from app.services.origines_documentaires import documents_par_fiche
from app.services.user_profile import UserProfile, get_cached_profile
from fastapi import APIRouter, Depends, HTTPException, Query
from pypdf import PdfReader
from pypdf.errors import PdfReadError
from sqlalchemy import and_, or_, text
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from sqlmodel import col, select

logger = logging.getLogger(__name__)

router = APIRouter(tags=["invoices"])

# B-160 : nombre de numéros essayés avant de rendre la main (409). Large
# devant le nombre de créations qu'un poste unique lance en parallèle.
_REPRISES_DE_NUMERO = 10


async def _get_invoice_output_dir(session: AsyncSession) -> str:
    """Résout le répertoire de sortie des PDFs factures (dossier de travail ou défaut).

    Priorité : dossier de travail configuré + sous-dossier 'factures'.
    Fallback : {data_dir}/invoices (suit THERESE_DATA_DIR).
    """
    import os
    from pathlib import Path

    from app.config import settings

    result = await session.execute(
        select(Preference).where(Preference.key == "working_directory")
    )
    pref = result.scalar_one_or_none()
    if pref and pref.value:
        output_dir = os.path.join(pref.value, "factures")
        logger.info("Répertoire factures résolu depuis les préférences : %s", output_dir)
        return output_dir
    # Finding 9 (30/08) : le fallback ignorait THERESE_DATA_DIR et écrivait
    # toujours dans ~/.therese/invoices, y compris pour un second profil.
    fallback = str(Path(settings.data_dir) / "invoices")
    logger.info("Répertoire factures : aucun dossier de travail configuré, fallback %s", fallback)
    return fallback


async def _verrouiller_emission(session: AsyncSession) -> None:
    """B-1746 : réserve l'écriture SQLite avant la première lecture de la pièce.

    PUT et mark-paid doivent lire l'état issu du commit précédent, même dans
    deux processus. La contrainte unique ne protège pas deux UPDATE de la même
    ligne. Un verrou pris après lecture laisserait les dates et le booléen de
    première émission calculés sur une instance périmée. Le commit/rollback
    de la session libère cette réservation ; busy_timeout borne l'attente.
    """
    try:
        await session.execute(text("BEGIN IMMEDIATE"))
    except OperationalError as erreur:
        if "database is locked" not in str(erreur.orig).casefold():
            raise
        raise HTTPException(
            status_code=409,
            detail="La base de facturation est occupée. Réessaie dans quelques secondes.",
        ) from erreur


@asynccontextmanager
async def reservation_de_carte(session: AsyncSession) -> AsyncIterator[None]:
    """Lever le verrou avant que le journal inscrive un refus dans une autre session."""
    await _verrouiller_emission(session)
    try:
        yield
    except BaseException:
        await session.rollback()
        raise


async def _get_invoice_with_lines(session: AsyncSession, invoice_id: str) -> Invoice | None:
    """Load an invoice with its lines eagerly loaded (async-safe)."""
    statement = (
        select(Invoice)
        .where(Invoice.id == invoice_id)
        .options(selectinload(Invoice.lines), selectinload(Invoice.contact))
    )
    result = await session.execute(statement)
    return result.scalar_one_or_none()


async def _debut_de_serie(session: AsyncSession, annee: int) -> int:
    choix = await session.get(SerieFacturation, annee)
    return choix.rang if choix else 1


async def _generate_invoice_number(
    session: AsyncSession, document_type: str = "facture", *, emission: datetime | None = None,
) -> str:
    """
    Génère le prochain numéro de document.

    Format selon le type :
    - devis : DEV-YYYY-NNN
    - facture et avoir : FACT-YYYY-NNN, séquence commune à l'émission

    B-159 (02/09/2026) : le rang se compare en NOMBRE, pas en texte.
    `invoice_number` est une colonne texte, et `MAX()` y range
    « DEV-2026-1000 » AVANT « DEV-2026-999 ». Passé le millième document de
    l'année, le maximum restait donc bloqué sur 999, le numéro calculé valait
    toujours 1000 — déjà pris — et la création tombait en erreur
    définitivement. Les suffixes sont désormais relus et comparés en entier.

    Ce numéro reste une LECTURE : deux requêtes simultanées peuvent calculer
    le même (B-160). C'est l'insertion qui tranche, par la contrainte
    d'unicité et la reprise de `create_invoice`.
    """
    prefix_map = {
        "devis": "DEV",
        "facture": "FACT",
        "avoir": "FACT",
    }
    prefix = prefix_map.get(document_type, "FACT")
    # B-1757 : l'année et la date imprimée viennent du même instant, même
    # lorsqu'une première émission traverse minuit le 31 décembre.
    current_year = date_civile_paris(emission if emission is not None else datetime.now(UTC)).year

    statement = select(Invoice.invoice_number).where(
        Invoice.invoice_number.like(f"{prefix}-{current_year}-%")
    )
    result = await session.execute(statement)

    next_number = await _debut_de_serie(session, current_year) if prefix == "FACT" else 1
    for numero in result.scalars().all():
        try:
            rang = int(numero.rsplit("-", 1)[-1])
        except (ValueError, AttributeError):
            # Numéro d'une autre convention (import, saisie manuelle) : ignoré
            # plutôt que de faire échouer toute la série.
            continue
        next_number = max(next_number, rang + 1)

    return f"{prefix}-{current_year}-{next_number:03d}"


async def _inserer_avec_numero_frais(
    session: AsyncSession,
    document_type: str,
    fabrique: Callable[[str], Invoice],
) -> Invoice:
    """Lit un numéro, insère la pièce, et reprend avec un numéro frais si un
    concurrent a pris celui-ci entre la lecture et l'insertion.

    B-160 (02/09/2026) : le numéro se LIT puis s'INSÈRE, sans transaction
    verrouillante entre les deux. Huit créations simultanées lisaient le même
    maximum, calculaient le même numéro, et six sur huit finissaient en 500
    « erreur inattendue » sur la contrainte d'unicité. La lecture ne peut pas
    trancher ; l'insertion, elle, tranche pour de bon.

    B-338 (05/09/2026) : cette reprise vivait dans `create_invoice` seulement.
    La conversion de type et la conversion d'un devis en facture inséraient
    sans reprise, et rendaient 500 sur le même défaut. Les trois chemins
    passent ici. `fabrique` ne doit lire que des valeurs déjà en mémoire : le
    rollback d'une reprise expire les objets chargés, et une session async
    interdit de les recharger paresseusement.
    """
    for _ in range(_REPRISES_DE_NUMERO):
        invoice_number = await _generate_invoice_number(session, document_type)
        candidat = fabrique(invoice_number)
        session.add(candidat)
        try:
            await session.flush()  # Pour avoir l'ID de la pièce
        except IntegrityError as collision:
            await session.rollback()
            if "invoice_number" not in str(collision.orig):
                # Une autre contrainte : ce n'est pas la course au numéro, et
                # la reprise n'y changerait rien.
                raise
            logger.warning("Numéro %s pris par un concurrent, reprise", invoice_number)
            continue
        return candidat

    raise HTTPException(
        status_code=409,
        detail="Numérotation occupée par d'autres créations simultanées, réessaie.",
    )


# B-1615 : ces statuts quittent le brouillon et émettent la pièce. `cancelled`
# ne le fait pas : un brouillon annulé ne consomme pas de numéro.
_STATUTS_QUI_EMETTENT = frozenset((*reglements.OUVERTES, "paid"))


def _jeton_provisoire() -> str:
    """Hors série FACT. La colonne est NOT NULL et unique."""
    return f"PROV-{uuid.uuid4().hex}"


def _numero_provisoire(numero: str) -> bool:
    return numero.startswith("PROV-")


async def _inserer_piece(
    session: AsyncSession,
    document_type: str,
    fabrique: Callable[[str], Invoice],
) -> Invoice:
    """Devis : numéro DEV dès la création. Facture et avoir : jeton PROV.

    Le 7° du I de l'article 242 nonies A et le § 90 du
    BOI-TVA-DECLA-30-20-20-10 numérotent la facture au fur et à mesure de
    l'émission. Supprimer un brouillon ne doit pas retirer un numéro de la
    série. Ces textes ne visent pas le devis.
    """
    if document_type == "devis":
        return await _inserer_avec_numero_frais(session, document_type, fabrique)

    for _ in range(_REPRISES_DE_NUMERO):
        jeton = _jeton_provisoire()
        candidat = fabrique(jeton)
        session.add(candidat)
        try:
            await session.flush()
        except IntegrityError as collision:
            await session.rollback()
            if "invoice_number" not in str(collision.orig):
                raise
            logger.warning("Jeton %s déjà pris, reprise", jeton)
            continue
        return candidat

    raise HTTPException(
        status_code=409,
        detail="Numérotation occupée par d'autres créations simultanées, réessaie.",
    )


def _rang_de_numero(numero: str) -> int | None:
    try:
        return int(numero.rsplit("-", 1)[-1])
    except (ValueError, AttributeError):
        return None


async def _est_le_dernier_de_sa_serie(session: AsyncSession, numero: str) -> bool:
    """Vrai si ce numéro est le plus haut de son préfixe et de son année.

    Une convention illisible est laissée en place : on ne la renumérote pas.
    """
    morceaux = numero.split("-")
    rang = _rang_de_numero(numero)
    if rang is None or len(morceaux) < 3:
        return True
    prefixe = "-".join(morceaux[:-1])
    statement = select(Invoice.invoice_number).where(Invoice.invoice_number.like(f"{prefixe}-%"))
    # Un ancien brouillon peut déjà porter un FACT. Après reprise, il ne
    # doit pas contourner le rang de départ, même si sa série locale était vide.
    if morceaux[0] == "FACT" and morceaux[1].isdigit() and rang < await _debut_de_serie(session, int(morceaux[1])):
        return False
    maximum = rang
    for autre in (await session.execute(statement)).scalars().all():
        autre_rang = _rang_de_numero(autre)
        if autre_rang is not None:
            maximum = max(maximum, autre_rang)
    return rang == maximum


def _numero_de_la_serie_courante(numero: str, emission: datetime) -> bool:
    """Seul un FACT de l'année d'émission peut conserver son rang au brouillon.

    P160 : les anciens AV et les conventions importées ne sont plus prolongés.
    Une pièce déjà émise reste conservée avant que cette règle soit consultée.
    """
    reconnu = re.fullmatch(rf"FACT-{date_civile_paris(emission).year}-([0-9]+)", numero)
    if reconnu is None:
        return False
    rang = int(reconnu.group(1))
    return rang > 0 and reconnu.group(1) == f"{rang:03d}"


async def _attribuer_numero_definitif(
    session: AsyncSession,
    invoice: Invoice,
    nouveau_statut: str | None,
    *, emission: datetime | None = None,
) -> Invoice:
    """Pose un FACT commun aux factures et avoirs à la première émission.

    Un brouillon annulé n'est plus « draft », mais son jeton PROV- n'a jamais
    été émis : cette première sortie le numérote. Un brouillon qui porte déjà
    un numéro définitif hérité le garde s'il est un FACT de l'année courante,
    encore dernier de sa série. Sinon il en reçoit un nouveau, à la suite : l'émettre tel quel
    après un numéro plus haut casserait l'ordre du § 90. L'ancien numéro,
    inférieur au maximum, n'est pas réattribué.

    Appelé avant les autres écritures. Une collision annule seulement son
    SAVEPOINT, pour conserver la réservation SQLite jusqu’au commit final.
    Le numéro proposé est journalisé avant le flush, parce que l'objet expire
    si l'insertion est refusée.
    """
    if nouveau_statut is None or nouveau_statut not in _STATUTS_QUI_EMETTENT:
        return invoice
    if invoice.document_type not in ("facture", "avoir"):
        return invoice
    if _facture_emise(invoice):
        return invoice
    if emission is None:
        emission = datetime.now(UTC)
    if _numero_de_la_serie_courante(invoice.invoice_number, emission) and await _est_le_dernier_de_sa_serie(
        session, invoice.invoice_number
    ):
        return invoice

    identifiant = invoice.id
    type_document = invoice.document_type
    for _ in range(_REPRISES_DE_NUMERO):
        numero = await _generate_invoice_number(session, type_document, emission=emission)
        logger.info("Numéro définitif proposé %s pour %s", numero, identifiant)
        try:
            async with session.begin_nested():
                invoice.invoice_number = numero
                await session.flush()
        except IntegrityError as collision:
            if "invoice_number" not in str(collision.orig):
                raise
            logger.warning("Numéro %s pris par un concurrent, reprise", numero)
            rechargee = await _get_invoice_with_lines(session, identifiant)
            if rechargee is None:
                raise HTTPException(status_code=404, detail="Pièce introuvable.") from collision
            invoice = rechargee
            if _facture_emise(invoice):
                return invoice
            if _numero_de_la_serie_courante(invoice.invoice_number, emission) and await _est_le_dernier_de_sa_serie(
                session, invoice.invoice_number
            ):
                return invoice
            type_document = invoice.document_type
            continue
        return invoice

    raise HTTPException(
        status_code=409,
        detail="Numérotation occupée par d'autres créations simultanées, réessaie.",
    )


def _poser_echeance(invoice: Invoice, echeance: datetime) -> None:
    """B-1760 : garder la date auto-générée cohérente avec l'échéance.

    Seule la première ligne reconnue est remplacée. Les conditions négociées
    et les mentions personnalisées restent intactes, sans recalcul du taux.
    """
    mentions = invoice.legal_mentions
    ancienne_ligne = f"Date d'échéance : {invoice.due_date:%d/%m/%Y}."
    if mentions and (mentions == ancienne_ligne or mentions.startswith(ancienne_ligne + "\n")):
        nouvelle_ligne = f"Date d'échéance : {echeance:%d/%m/%Y}."
        invoice.legal_mentions = nouvelle_ligne + mentions[len(ancienne_ligne):]
    invoice.due_date = echeance


#: Délai posé quand personne n'a parlé d'échéance.
DELAI_PAR_DEFAUT = 30


def _echeance_choisie(demande: bool | None, emission: datetime, echeance: datetime) -> bool:
    """La conversation et l'écran disent si la personne a donné cette date. D'un appel qui ne le dit pas,
    seul le délai par défaut se reconnaît."""
    return demande if demande is not None else (echeance.date() - emission.date()).days != DELAI_PAR_DEFAUT


def _poser_dates_demission(invoice: Invoice, emission: datetime) -> None:
    """La date imprimée est celle de la délivrance (BOFiP § 140).

    Un délai se décale du même nombre de jours. Une date que la personne a demandée
    reste la sienne ; si l'envoi l'a dépassée, la facture est due le jour de l'envoi.
    Appelé après la copie des champs : une date ancienne envoyée
    avec le changement de statut ne reste pas sur la pièce émise.
    """
    jour = _date_demission(emission)
    jours = (jour.date() - invoice.issue_date.date()).days
    invoice.issue_date = jour
    _poser_echeance(invoice, max(invoice.due_date, jour) if invoice.echeance_choisie else invoice.due_date + timedelta(days=jours))


def _date_demission(instant: datetime | None = None) -> datetime:
    """B-1164 : date civile stockée telle qu'imprimée, sans heure UTC.

    Les horodatages d'audit (sent_at, updated_at) restent des instants UTC.
    """
    jour = date_civile_paris(instant if instant is not None else datetime.now(UTC))
    return datetime.combine(jour, datetime.min.time())


def _premiere_emission(invoice: Invoice, nouveau_statut: str | None) -> bool:
    """Première sortie d'une facture ou d'un avoir vers un statut émis."""
    return (
        nouveau_statut in _STATUTS_QUI_EMETTENT
        and invoice.document_type in ("facture", "avoir")
        and not _facture_emise(invoice)
    )


def _verifier_numero_attendu(invoice: Invoice, attendu: str | None, emission: bool) -> None:
    """Contrôler le résultat de l'attribution, y compris après une reprise de collision."""
    if attendu is not None and (not emission or invoice.invoice_number != attendu):
        raise HTTPException(409, "La pièce ou le numéro prévu a changé. Rouvre la facture et vérifie une nouvelle carte.")


async def _iban_du_profil(session: AsyncSession) -> str:
    """Relire le compte sur le poste, y compris au clic après un changement de profil."""
    from app.services.user_profile import ProfilIllisible, get_user_profile

    try:
        profil = await get_user_profile(session, erreur_si_illisible=True)
        return normaliser_iban(profil.iban) if profil and profil.iban else ""
    except (ProfilIllisible, ValueError, TypeError) as exc:
        raise HTTPException(409, "Impossible de vérifier l’IBAN. Vérifie ton profil avant de facturer.") from exc


async def _figer_iban(session: AsyncSession, invoice: Invoice) -> None:
    """Seule la première émission fixe les coordonnées, même sans PDF immédiat."""
    if invoice.document_type == "facture":
        compte = await _iban_du_profil(session)
        invoice.iban_emission = encrypt_value(compte) if compte else None


def _iban_emis(invoice: Invoice) -> str:
    if invoice.iban_emission is None:
        return ""
    try:
        compte = normaliser_iban(decrypt_value(invoice.iban_emission))
        if not isinstance(compte, str) or not compte:
            raise ValueError
        return compte
    except Exception as exc:
        raise HTTPException(409, "L’IBAN de cette facture ne peut pas être vérifié. Consulte ton original.") from exc


def _verifier_adresse_avant_emission(adresse: str | None) -> None:
    if not (adresse or "").strip():
        raise HTTPException(
            status_code=409,
            detail="Renseigne l'adresse du client dans le brouillon avant d'émettre cette pièce.",
        )


def _preuve_pdf(chemin: Path) -> Path:
    return chemin.with_name(f"{chemin.name}.therese.json")


def _prefixe_apercu_pdf(invoice_id: str, numero: str) -> str:
    identite = json.dumps([invoice_id, numero], ensure_ascii=False).encode("utf-8")
    return f"APERCU-{hashlib.sha256(identite).hexdigest()}-"


def _apercus_pdf(dossier: str, invoice_id: str, numero: str) -> list[Path]:
    prefixe = _prefixe_apercu_pdf(invoice_id, numero)
    return [
        chemin for chemin in Path(dossier).glob(f"{prefixe}*.pdf")
        if not chemin.is_symlink() and chemin.is_file()
        and not _preuve_pdf(chemin).exists() and not _preuve_pdf(chemin).is_symlink()
    ]


def _dernier_apercu_pdf(dossier: str, invoice_id: str, numero: str) -> Path | None:
    apercus = _apercus_pdf(dossier, invoice_id, numero)
    if not apercus:
        return None
    chemin: Path = chemin_pdf_a_ouvrir(dossier, max(apercus, key=lambda chemin: chemin.name).stem)
    return chemin


def _empreinte_donnees_pdf(invoice: Invoice, donnees: dict[str, Any]) -> str:
    contenu = {
        "invoice_id": invoice.id,
        "invoice_number": invoice.invoice_number,
        "issue_date": invoice.issue_date.isoformat(),
        "document_type": invoice.document_type,
        **{cle: donnees[cle] for cle in ("statut", "invoice_data", "contact_data", "user_profile", "currency")},
    }
    serialise = json.dumps(contenu, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(serialise.encode("utf-8")).hexdigest()


def _verifier_preuve_pdf(chemin: Path, invoice: Invoice) -> dict[str, Any]:
    """Un ancien fichier au même nom ne prouve pas son origine."""
    preuve = _preuve_pdf(chemin)
    try:
        if preuve.is_symlink():
            raise ValueError("Lien de preuve interdit")
        donnees: dict[str, Any] = json.loads(preuve.read_text(encoding="utf-8"))
        valide = (
            donnees.get("invoice_id") == invoice.id
            and donnees.get("invoice_number") == invoice.invoice_number
            and donnees.get("issue_date") == invoice.issue_date.isoformat()
            and donnees.get("document_type") == invoice.document_type
            and donnees.get("sha256") == hashlib.sha256(chemin.read_bytes()).hexdigest()
        )
    except (OSError, ValueError, TypeError, AttributeError):
        valide = False
    if not valide:
        raise HTTPException(
            409,
            "L'origine de ce PDF ne peut pas être vérifiée. Conserve le fichier et consulte ton archive d'origine.",
        )
    return donnees


def _verifier_archive_pdf(chemin: Path, invoice: Invoice) -> dict[str, Any]:
    archive = _verifier_preuve_pdf(chemin, invoice)
    try:
        # Le fichier compagnon ne contient pas une deuxième copie du compte en clair.
        # L’empreinte du PDF porte sur la valeur exacte, retrouvée dans la pièce émise.
        if not isinstance(archive["user_profile"], dict) or "iban" in archive["user_profile"]:
            raise ValueError
        if compte := _iban_emis(invoice):
            archive["user_profile"]["iban"] = compte
        empreinte = _empreinte_donnees_pdf(invoice, archive)
        metadonnees = PdfReader(chemin).metadata
        valide = (
            isinstance(archive["invoice_data"], dict)
            and archive["invoice_data"].get("status") == archive["statut"]
            and archive["invoice_data"].get("invoice_number") == invoice.invoice_number
            and metadonnees is not None
            and metadonnees.subject == f"THERESE-ARCHIVE-SHA256:{empreinte}"
        )
    except (KeyError, TypeError, ValueError, OSError, PdfReadError):
        valide = False
    if not valide:
        raise HTTPException(409, "Les informations de l'archive PDF ne peuvent pas être vérifiées.")
    return archive


def _enregistrer_preuve_pdf(chemin: Path, invoice: Invoice, details: dict[str, Any]) -> None:
    donnees = {
        **details,
        "invoice_id": invoice.id,
        "invoice_number": invoice.invoice_number,
        "issue_date": invoice.issue_date.isoformat(),
        "document_type": invoice.document_type,
        "sha256": hashlib.sha256(chemin.read_bytes()).hexdigest(),
    }
    if "user_profile" in donnees:
        donnees["user_profile"] = {k: v for k, v in donnees["user_profile"].items() if k != "iban"}
    # Une preuve antérieure ou un lien ne doit jamais être remplacé.
    descripteur = os.open(_preuve_pdf(chemin), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descripteur, "w", encoding="utf-8") as fichier:
        json.dump(donnees, fichier, ensure_ascii=False)


def _paiement_du_pdf(invoice: Invoice) -> dict[str, float] | None:
    """Ce que le papier retranche du total. Sans avoir, la forme des éditions déjà archivées ne change pas."""
    avoir = reglements.avoirs_emis(invoice)
    if invoice.status != "partial" and not (avoir and _facture_emise(invoice)):
        return None
    bilan = reglements.bilan(invoice)
    # Payée avant l'avoir : le papier dit ce qui revient au client, sans quoi ses lignes ne tombent pas juste.
    trop = round(bilan["montant_regle"] * 100) + avoir - round(invoice.total_ttc * 100)
    return {"recu": bilan["montant_regle"], **({"avoir": avoir / 100} if avoir else {}), "reste": bilan["reste_du"],
            **({"trop": trop / 100} if trop > 0 else {})}


def _donnees_edition(invoice: Invoice, archive: dict[str, Any], statut: str) -> dict[str, Any]:
    return {**archive["invoice_data"], "status": statut, "paiement": _paiement_du_pdf(invoice)}


def _preuve_edition(invoice: Invoice, archive: dict[str, Any], statut: str) -> dict[str, Any]:
    return {"statut": statut, "archive_sha256": archive["sha256"], "paiement": _paiement_du_pdf(invoice)}


def _numero_pdf_pour_statut(invoice: Invoice, archive: dict[str, Any], statut: str) -> str:
    if not isinstance(archive.get("statut"), str):
        raise HTTPException(409, "Les informations de l'archive PDF sont incomplètes.")
    # Deux acomptes successifs ont le même statut mais pas le même reste dû.
    paiement = _paiement_du_pdf(invoice)
    if statut == archive["statut"] and paiement == archive["invoice_data"].get("paiement"):
        numero: str = invoice.invoice_number
        return numero
    cle = statut if not paiement else statut + json.dumps(paiement, sort_keys=True)
    empreinte = hashlib.sha256(cle.encode("utf-8")).hexdigest()[:16]
    return f"{invoice.invoice_number}--etat-{empreinte}"


def _verifier_edition_pdf(chemin: Path, invoice: Invoice, archive: dict[str, Any], statut: str) -> None:
    edition = _verifier_preuve_pdf(chemin, invoice)
    if any(edition.get(cle) != valeur for cle, valeur in _preuve_edition(invoice, archive, statut).items()):
        raise HTTPException(409, "L'origine de cette édition PDF ne peut pas être vérifiée.")


def _prefixe_publication_pdf(invoice: Invoice, chemin: Path) -> str:
    identite = json.dumps([invoice.id, chemin.name], ensure_ascii=False).encode("utf-8")
    return f".therese-publication-{hashlib.sha256(identite).hexdigest()}-"


def _nettoyer_publication_pdf(provisoire: Path) -> None:
    for fichier in (_preuve_pdf(provisoire), provisoire):
        try:
            fichier.unlink(missing_ok=True)
        except OSError:
            logger.warning("Impossible de retirer un fichier provisoire de publication PDF")
            return


def _meme_fichier(premier: Path, second: Path) -> bool:
    try:
        return os.path.samefile(premier, second)
    except OSError:
        return False


def _lier_preuve_pdf(provisoire: Path, chemin: Path) -> None:
    """Ne finalise que le PDF publié depuis ce fichier provisoire précis."""
    if not _meme_fichier(provisoire, chemin):
        raise HTTPException(409, "Le PDF a changé pendant sa publication.")
    preuve_provisoire = _preuve_pdf(provisoire)
    preuve = _preuve_pdf(chemin)

    def verifier_apres_lien() -> None:
        if not _meme_fichier(provisoire, chemin):
            if _meme_fichier(preuve_provisoire, preuve):
                preuve.unlink()
            raise HTTPException(409, "Le PDF a changé pendant sa publication.")

    try:
        os.link(preuve_provisoire, preuve)
    except BaseException:
        verifier_apres_lien()
        raise
    verifier_apres_lien()


def _reprendre_preuve_pdf(chemin: Path, invoice: Invoice, verifier: Callable[[Path], object]) -> None:
    preuve = _preuve_pdf(chemin)
    if preuve.is_symlink():
        return
    preuve_presente = preuve.exists()
    prefixe = _prefixe_publication_pdf(invoice, chemin)
    for provisoire in chemin.parent.glob(f"{prefixe}*.pdf"):
        if provisoire.is_symlink():
            continue
        try:
            identique = os.path.samefile(provisoire, chemin)
        except OSError:
            continue
        if not identique:
            continue
        preuve_provisoire = _preuve_pdf(provisoire)
        if preuve_presente and (
            preuve_provisoire.is_symlink() or not _meme_fichier(preuve_provisoire, preuve)
        ):
            continue
        verifier(provisoire)
        if preuve_presente:
            if _meme_fichier(provisoire, chemin) and _meme_fichier(preuve_provisoire, preuve):
                _nettoyer_publication_pdf(provisoire)
            return
        try:
            _lier_preuve_pdf(provisoire, chemin)
        except FileExistsError:
            # Une autre reprise a publié le compagnon ; l'appelant le vérifie.
            return
        _nettoyer_publication_pdf(provisoire)
        return


def _publier_pdf_atteste(
    output_dir: str, invoice: Invoice, details: dict[str, Any], numero: str, *,
    donnees: dict[str, Any], contact: dict[str, str | None], profil: dict[str, Any], currency: str,
    verifier: Callable[[Path], object], empreinte_archive: str | None = None, contenu_confirme: bytes | None = None,
) -> str:
    generateur = InvoicePDFGenerator(output_dir=output_dir)
    chemin = Path(output_dir).expanduser().resolve() / f"{numero}.pdf"
    numero_provisoire = f"{_prefixe_publication_pdf(invoice, chemin)}{uuid.uuid4().hex}"
    if contenu_confirme is not None:
        provisoire = Path(generateur.publier_pdf(numero_provisoire, contenu_confirme))
    else:
        provisoire = Path(generateur.generate_invoice_pdf(
            invoice_data=donnees, contact_data=contact, user_profile=profil, currency=currency,
            conserver_existant=True, numero_fichier=numero_provisoire, empreinte_archive=empreinte_archive,
        ))
    try:
        _enregistrer_preuve_pdf(provisoire, invoice, details)
        verifier(provisoire)
        os.link(provisoire, chemin)
        _lier_preuve_pdf(provisoire, chemin)
    except BaseException:
        try:
            publie = os.path.samefile(provisoire, chemin)
        except OSError:
            publie = False
        if not publie:
            _nettoyer_publication_pdf(provisoire)
        raise
    _nettoyer_publication_pdf(provisoire)
    return str(chemin)


def _generer_edition_pdf(output_dir: str, invoice: Invoice, archive: dict[str, Any], statut: str, numero: str) -> str:
    try:
        donnees = _donnees_edition(invoice, archive, statut)
        return _publier_pdf_atteste(
            output_dir, invoice, _preuve_edition(invoice, archive, statut), numero,
            donnees=donnees,
            contact=archive["contact_data"],
            profil=archive["user_profile"],
            currency=archive["currency"],
            verifier=lambda chemin: _verifier_edition_pdf(chemin, invoice, archive, statut),
        )
    except HTTPException:
        raise
    except (KeyError, TypeError) as exc:
        raise HTTPException(409, "Les informations de l'archive PDF sont incomplètes.") from exc
    except FileExistsError as exc:
        raise HTTPException(409, "Un fichier existe déjà : conserve-le et consulte ton archive d'origine.") from exc
    except Exception as exc:
        logger.error("Erreur génération édition PDF facture %s: %s", invoice.id, exc, exc_info=True)
        raise HTTPException(500, message_pour_ecran(exc, ou="pendant la génération du PDF de la facture")) from exc


async def _verifier_absence_pdf_avant_emission(session: AsyncSession, invoice: Invoice) -> None:
    """Un PDF présent avant l'émission ne prouve pas le contenu de la pièce émise."""
    dossier = await _get_invoice_output_dir(session)
    try:
        chemin_pdf_a_ouvrir(dossier, invoice.invoice_number)
    except FileNotFoundError:
        preuve = _preuve_pdf(Path(dossier).expanduser() / f"{invoice.invoice_number}.pdf")
        if preuve.exists() or preuve.is_symlink():
            raise HTTPException(
                409,
                "Un fichier compagnon porte déjà ce numéro. Déplace-le avant d'émettre cette pièce, "
                "pour conserver les deux documents.",
            )
        if not _apercus_pdf(dossier, invoice.id, invoice.invoice_number):
            return
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    raise HTTPException(
        409,
        "Un PDF porte déjà ce numéro. Déplace-le avant d'émettre cette pièce, "
        "pour conserver les deux documents.",
    )


def _date_du_client(valeur: str, champ: str) -> datetime:
    """B-558 (05/09/2026) : « 2026-02-30 » faisait lever ValueError jusqu'au 500.

    Les autres entités (contacts, tâches, agenda, planning) refusent déjà une
    date impossible en 422 ; la facturation était la seule à tomber en 500.
    """
    try:
        return datetime.fromisoformat(valeur.replace("Z", ""))
    except ValueError as invalide:
        raise HTTPException(
            status_code=422,
            detail=f"{champ} invalide : attendu une date au format AAAA-MM-JJ.",
        ) from invalide


ECHEANCE_AVANT_EMISSION = "La date d’échéance doit être le jour de l’émission ou après."


def _verifier_l_echeance(emission: datetime, echeance: datetime) -> None:
    """0.92, troisième vague (N-09) : une échéance avant l'émission rendait la
    facture « en retard » dès son envoi (une année fausse, acceptée telle quelle)."""
    if echeance.date() < emission.date():
        raise HTTPException(422, ECHEANCE_AVANT_EMISSION)


def _validite_du_devis(
    emission: datetime, echeance: datetime | None, duree: int | None,
) -> tuple[datetime, int]:
    if echeance is not None:
        intervalle = (echeance.date() - emission.date()).days
        if intervalle < 1:
            raise HTTPException(422, "La fin de validité doit être après la date d’émission.")
        if duree is not None and duree != intervalle:
            raise HTTPException(422, "La durée du devis et sa date de fin de validité ne correspondent pas.")
        return echeance, intervalle
    jours = 30 if duree is None else duree
    if jours < 1:
        raise HTTPException(422, "La durée de validité du devis doit être positive.")
    try:
        return emission + timedelta(days=jours), jours
    except OverflowError as invalide:
        raise HTTPException(422, "La date de fin de validité du devis est hors limites.") from invalide


def _au_centime(valeur: float) -> float:
    """B-1428 : arrondi commercial au centime, demi-centime vers le haut (en
    valeur absolue), comme l'écran. `round` de Python arrondit au pair sur la
    représentation binaire : 2,5 × 1,25 = 3,125 donnait 3,12 ici et 3,13 à
    l'écran. On passe par la représentation décimale courte du nombre."""
    return float(Decimal(repr(valeur)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


#: Au-delà, un prix HT n'a pas été saisi : il sort d'une division.
DECIMALES_D_UN_PRIX_SAISI = 4


def _montants_de_ligne(
    ligne: InvoiceLineRequest, tva_applicable: bool = True
) -> tuple[float, float]:
    """Le HT et le TTC d'une ligne, arrondis au centime a la SOURCE.

    B-345 (05/09/2026) : l'exonération (art. 293 B du CGI) est un attribut de
    la PIÈCE. Le taux de la ligne était appliqué sans la regarder : une facture
    en franchise valait 120 en base, dans la liste et dans l'encours, pendant
    que le PDF remis au client imprimait 100. Le PDF est la pièce juridique :
    c'est la base qui mentait. En franchise, le TTC d'une ligne EST son HT.

    F1 (0.55) : `total_ttc` etait stocke non arrondi. Trois lignes de 33,33 EUR
    a 20 % donnaient 119.98799999999999 en base, pendant que le PDF imprimait
    119,99, que l'encours disait 119,99 et que la somme des lignes affichees
    faisait 119,99. Un client qui additionne les lignes de son PDF ne
    retrouvait pas le total du document.

    L'argent n'a pas de troisieme decimale : on arrondit ou le montant NAIT,
    pas a chaque affichage. Les totaux du document somment ensuite des lignes
    deja arrondies, donc la somme des parts egale toujours le tout.
    """
    total_ht = _au_centime(ligne.quantity * ligne.unit_price_ht)
    if not tva_applicable:
        return total_ht, total_ht
    # 0.93 : « 9,99 € TTC » devenait 10,00 € : aucun HT au centime ne donne 9,99 à 20 %. Un prix converti d'un TTC
    # porte plus de quatre décimales (`brouillon_facture`) ; le TTC se calcule alors sur lui. Un prix HT saisi, même
    # au millième, suit la règle de B-1428. L'écran fait pareil (`montantsDeLigne`).
    exact = ligne.quantity * ligne.unit_price_ht
    vient_du_ttc = round(ligne.unit_price_ht, DECIMALES_D_UN_PRIX_SAISI) != ligne.unit_price_ht and abs(exact - total_ht) > 1e-6
    total_ttc = _au_centime((exact if vient_du_ttc else total_ht) * (1 + ligne.tva_rate / 100))
    return total_ht, total_ttc


def _lignes_calculees(invoice: Invoice, lignes: list[InvoiceLineRequest]) -> list[InvoiceLine]:
    """La carte avant accord et l'écriture du brouillon partagent les mêmes arrondis."""
    resultat = []
    for ligne in lignes:
        ht, ttc = _montants_de_ligne(ligne, invoice.tva_applicable)
        resultat.append(InvoiceLine(
            invoice_id=invoice.id, description=ligne.description, quantity=ligne.quantity,
            unit_price_ht=ligne.unit_price_ht, tva_rate=ligne.tva_rate, total_ht=ht, total_ttc=ttc,
        ))
    return resultat


def _calculate_invoice_totals(lines: list[InvoiceLine]) -> tuple[float, float, float]:
    """
    Calcule les totaux d'une facture, a partir de lignes DEJA arrondies.

    Returns:
        (subtotal_ht, total_tax, total_ttc)
    """
    subtotal_ht = _au_centime(sum(line.total_ht for line in lines))
    total_ttc = _au_centime(sum(line.total_ttc for line in lines))
    total_tax = _au_centime(total_ttc - subtotal_ht)

    return subtotal_ht, total_tax, total_ttc


def _invoice_to_response(invoice: Invoice) -> InvoiceResponse:
    """Convertit Invoice entity en InvoiceResponse schema."""
    lines = [
        InvoiceLineResponse(
            id=line.id,
            invoice_id=line.invoice_id,
            description=line.description,
            quantity=line.quantity,
            unit_price_ht=line.unit_price_ht,
            tva_rate=line.tva_rate,
            total_ht=line.total_ht,
            total_ttc=line.total_ttc,
        )
        for line in invoice.lines
    ]

    # Le contact n'est présent que si l'appelant a chargé la relation
    # (`selectinload`). On ne le force pas ici : un accès paresseux dans un
    # contexte async lèverait.
    nom_du_client = invoice.client_name
    contact = invoice.__dict__.get("contact")
    if nom_du_client is None and contact is not None:
        nom_du_client = (
            getattr(contact, "display_name", None)
            or " ".join(
                filter(None, [getattr(contact, "first_name", None),
                              getattr(contact, "last_name", None)])
            ).strip()
            or getattr(contact, "company", None)
        )

    societe = invoice.client_company or getattr(contact, "company", None)
    anomalie = reglements.anomalie(invoice)
    return InvoiceResponse(
        id=invoice.id,
        invoice_number=invoice.invoice_number,
        contact_id=invoice.contact_id,
        contact_name=nom_du_client,
        contact_company=societe if societe and societe != nom_du_client else None,
        client_address=invoice.client_address,
        client_billing_address=invoice.client_billing_address,
        service_date=invoice.service_date.isoformat() if invoice.service_date else None,
        purchase_order=invoice.purchase_order,
        document_type=invoice.document_type,
        tva_applicable=invoice.tva_applicable,
        currency=invoice.currency,
        issue_date=invoice.issue_date.isoformat(),
        due_date=invoice.due_date.isoformat(),
        echeance_choisie=invoice.echeance_choisie,
        status=statut_effectif_facture(
            invoice.status, invoice.document_type, invoice.due_date
        ) if anomalie else reglements.statut_vu(invoice),
        subtotal_ht=invoice.subtotal_ht,
        total_tax=invoice.total_tax,
        total_ttc=invoice.total_ttc,
        notes=invoice.notes,
        payment_terms=invoice.payment_terms,
        payment_method=invoice.payment_method,
        late_penalty_rate=invoice.late_penalty_rate,
        legal_mentions=invoice.legal_mentions,
        converted_from_id=invoice.converted_from_id,
        acompte_sur_id=invoice.acompte_sur_id,
        acomptes_deduits=solde_devis.lire_lien(invoice)["acomptes"] if invoice.solde_devis and not anomalie else [],
        validite_jours=invoice.validite_jours,
        payment_date=None if anomalie else reglements.solde_le(invoice),
        envoi_non_confirme=invoice.envoi_non_confirme,
        anomalie=anomalie,
        **({} if anomalie else reglements.bilan(invoice)),
        # P-139 : toujours en UTC explicite (relue de SQLite, la date perd son fuseau).
        sent_at=(invoice.sent_at if invoice.sent_at.tzinfo else invoice.sent_at.replace(tzinfo=UTC)).isoformat() if invoice.sent_at else None,
        created_at=invoice.created_at.isoformat(),
        updated_at=invoice.updated_at.isoformat(),
        lines=lines,
    )


async def _adresse_de_sa_derniere_piece(session: AsyncSession, contact_id: str) -> str | None:
    """L'adresse écrite sur le devis vaut pour la facture : la fiche ne la porte pas toujours."""
    adresse: str | None = (await session.execute(
        select(Invoice.client_address).where(
            Invoice.contact_id == contact_id, col(Invoice.client_address).is_not(None), Invoice.client_address != "",
        ).order_by(col(Invoice.created_at).desc()).limit(1)
    )).scalar_one_or_none()
    return adresse


def _snapshot_du_contact(contact: Contact) -> dict[str, str | None]:
    """Copie l'identité utilisée par une pièce, une seule fois."""
    return {
        "client_name": contact.display_name,
        "client_company": contact.company,
        "client_email": contact.email,
        "client_phone": contact.phone,
        "client_address": contact.address,
    }


def _snapshot_de_la_piece(invoice: Invoice) -> dict[str, str | None]:
    """Refuse de fabriquer un document quand son destinataire n'est pas figé."""
    if not invoice.client_name:
        raise HTTPException(
            status_code=409,
            detail=(
                "Destinataire historique absent : génération refusée pour ne pas "
                "produire une pièce comptable fausse."
            ),
        )
    return {
        "name": invoice.client_name,
        "company": invoice.client_company or "",
        "email": invoice.client_email or "",
        "phone": invoice.client_phone or "",
        "address": invoice.client_address or "",
        "billing_address": invoice.client_billing_address or "",
    }


def _snapshot_de_ligne(line: InvoiceLine) -> dict[str, str | float]:
    """Les valeurs d'une ligne, copiées avant qu'un rollback ne l'expire."""
    return {
        "description": line.description,
        "quantity": line.quantity,
        "unit_price_ht": line.unit_price_ht,
        "tva_rate": line.tva_rate,
        "total_ht": line.total_ht,
        "total_ttc": line.total_ttc,
    }


# Routes "collection" exposees avec ET sans slash final pour eviter la
# redirection 307 (le frontend appelle sans slash, les tests avec slash).
@router.get("", response_model=list[InvoiceResponse], include_in_schema=False)
@router.get("/", response_model=list[InvoiceResponse])
async def list_invoices(
    status: str | None = Query(None, description="Filtrer par status (draft, sent, partial, paid, overdue, cancelled)"),
    contact_id: str | None = Query(None, description="Filtrer par contact"),
    document_type: str | None = Query(None, description="Filtrer par type (devis, facture, avoir)"),
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
    session: AsyncSession = Depends(get_session),
):
    """
    Liste les factures avec pagination et filtres.
    """
    statement = select(Invoice).options(selectinload(Invoice.lines), selectinload(Invoice.contact))

    # Filtres
    if status:
        soldees = await reglements.soldees_par_avoir(session)
        # B-315 : « en retard » est un état calendaire, pas seulement une
        # valeur qu'un scheduler aurait eu le temps d'écrire en base.
        aujourd_hui = date_civile_paris(datetime.now(UTC))
        debut_du_jour = datetime.combine(aujourd_hui, datetime.min.time())
        if status == "overdue":
            statement = statement.where(
                Invoice.document_type == "facture", col(Invoice.id).not_in(soldees),
                or_(
                    Invoice.status == "overdue",
                    and_(Invoice.status.in_(("sent", "partial")), Invoice.due_date < debut_du_jour),
                ),
            )
        elif status == "sent":
            statement = statement.where(
                Invoice.status == "sent", col(Invoice.id).not_in(soldees),
                or_(
                    Invoice.document_type != "facture",
                    Invoice.due_date >= debut_du_jour,
                ),
            )
        else:
            voulues = [identifiant for identifiant, vu in soldees.items() if vu == status]
            statement = statement.where(or_(
                and_(Invoice.status == status, col(Invoice.id).not_in(soldees)), col(Invoice.id).in_(voulues)))
    if contact_id:
        statement = statement.where(Invoice.contact_id == contact_id)
    if document_type:
        statement = statement.where(Invoice.document_type == document_type)

    # Ordre anti-chronologique
    statement = statement.order_by(Invoice.created_at.desc())

    # Pagination
    statement = statement.offset(skip).limit(limit)

    result = await session.execute(statement)
    invoices = result.scalars().all()

    origines = await documents_par_fiche(session, "invoice", [invoice.id for invoice in invoices])
    soldes = await solde_devis.apercus(session, invoices)
    a_rembourser = await reglements.a_rembourser(session, invoices)
    return [_invoice_to_response(invoice).model_copy(update={"documents_d_origine": origines.get(invoice.id, []),
                                                            "solde": soldes.get(invoice.id), "a_rembourser": a_rembourser.get(invoice.id)})
            for invoice in invoices]


@router.get("/{invoice_id}", response_model=InvoiceResponse)
async def get_invoice(
    invoice_id: str,
    session: AsyncSession = Depends(get_session),
):
    """
    Récupère une facture par ID.
    """
    invoice = await _get_invoice_with_lines(session, invoice_id)

    if not invoice:
        raise HTTPException(status_code=404, detail="Pièce introuvable.")

    origines = await documents_par_fiche(session, "invoice", [invoice.id])
    soldes = await solde_devis.apercus(session, [invoice])
    a_rembourser = await reglements.a_rembourser(session, [invoice])
    return _invoice_to_response(invoice).model_copy(update={"documents_d_origine": origines.get(invoice.id, []),
                                                          "solde": soldes.get(invoice.id), "a_rembourser": a_rembourser.get(invoice.id)})


# Les statuts, par type de document. Un devis s'accepte ou se refuse ; une
# facture s'envoie, se paie ou tombe en retard. Melanger les deux fait sortir
# une creance de l'encours (`sent`/`overdue` seulement).
STATUTS_DE_DEVIS = frozenset(
    {"draft", "sent", "accepted", "refused", "expired", "converted", "cancelled"}
)
STATUTS_DE_FACTURE = frozenset({"draft", "sent", "paid", "overdue", "cancelled"})


def _facture_citee_emise(origine: Invoice) -> bool:
    """Une facture déjà émise, avec un numéro définitif. Le § 220 cite
    la facture initiale, pas un brouillon PROV-."""
    return (
        origine.document_type == "facture"
        and _facture_emise(origine)
        and not _numero_provisoire(origine.invoice_number)
    )


async def _verifier_la_facture_d_origine(
    session: AsyncSession, document_type: str, origine_id: str | None,
    *, avoir_a_emettre: tuple[float, str] | None = None,
) -> None:
    """P-154 : un avoir peut désigner la facture qu'il corrige ; la pièce
    désignée doit exister, être une facture, et être déjà émise."""
    if origine_id is None:
        if avoir_a_emettre is not None:
            raise HTTPException(
                status_code=409,
                detail="Sélectionne la facture d'origine avant d'émettre cet avoir.",
            )
        return
    if document_type != "avoir":
        raise HTTPException(status_code=400, detail="La facture d'origine est réservée aux avoirs.")
    origine = await session.get(Invoice, origine_id)
    if origine is None or origine.document_type != "facture":
        raise HTTPException(status_code=400, detail="La pièce d'origine d'un avoir doit être une facture existante.")
    if not _facture_citee_emise(origine):
        raise HTTPException(status_code=400, detail="Un avoir ne peut citer qu'une facture déjà émise.")
    if avoir_a_emettre is None:
        return
    total_ttc, devise = avoir_a_emettre
    if devise != origine.currency:
        raise HTTPException(
            status_code=409,
            detail="Pour émettre cet avoir, choisis la même devise que la facture d’origine.",
        )
    if _au_centime(total_ttc) > _au_centime(origine.total_ttc):
        raise HTTPException(
            status_code=409,
            detail="Le montant TTC de l’avoir dépasse le montant de la facture d’origine. Corrige ses lignes avant de l’émettre.",
        )
    # Les deux voies d’émission ont déjà pris le verrou avant la lecture.
    # Les autres brouillons ne réservent aucune part de la facture.
    lies = await session.execute(select(Invoice).where(
        Invoice.document_type == "avoir", Invoice.converted_from_id == origine_id,
    ))
    deja_emis = sum(piece.total_ttc for piece in lies.scalars() if _facture_emise(piece))
    if _au_centime(deja_emis + total_ttc) > _au_centime(origine.total_ttc):
        raise HTTPException(
            status_code=409,
            detail="Avec les avoirs déjà émis, le total dépasse le montant TTC de la facture d’origine. Corrige cet avoir avant de l’émettre.",
        )


@router.post("", response_model=InvoiceResponse, include_in_schema=False)
@router.post("/", response_model=InvoiceResponse)
async def create_invoice(
    request: CreateInvoiceRequest,
    session: AsyncSession = Depends(get_session),
):
    """
    Crée une nouvelle facture.

    - Facture et avoir : jeton provisoire, numéro définitif à l'émission
    - Devis : numéro DEV-YYYY-NNN dès la création
    - Calcule les totaux automatiquement
    - Dates par défaut: issue_date=aujourd'hui, due_date=+30 jours
    """
    return await _creer_piece(request, session)


async def _creer_piece(
    request: CreateInvoiceRequest, session: AsyncSession, *, devis_id: str | None = None, version_acompte: list[str] | None = None,
) -> InvoiceResponse:
    origine = None
    if request.acompte_sur is not None or devis_id:
        if request.document_type != "facture" or (request.acompte_sur is not None and devis_id):
            raise HTTPException(400, "Seule une facture peut reprendre un devis ou en être l’acompte.")
        await _verrouiller_emission(session)
        if request.acompte_sur is not None:
            origine = await solde_devis.chercher(session, request.acompte_sur, request.contact_id)
            if version_acompte is not None and version_acompte != [origine.id, origine.updated_at.isoformat()]:
                raise HTTPException(409, "Le devis a changé. Vérifie à nouveau l’acompte.")
        else:
            origine = await _get_invoice_with_lines(session, devis_id or "")
            if (not origine or origine.document_type != "devis" or origine.status in ("converted", "cancelled")
                    or origine.contact_id != request.contact_id or origine.currency != request.currency):
                raise HTTPException(409, "Le devis a changé. Vérifie-le avant de le facturer.")
            await solde_devis.sans_acompte(session, origine)
    contact = await session.get(Contact, request.contact_id)
    if not contact:
        raise HTTPException(status_code=404, detail="Contact introuvable.")

    # Valider le type de document
    document_type = request.document_type
    if document_type not in ("devis", "facture", "avoir"):
        raise HTTPException(status_code=400, detail="document_type doit être : devis, facture ou avoir")
    await _verifier_la_facture_d_origine(session, document_type, request.converted_from_id)

    # Dates par défaut
    issue_date = _date_du_client(request.issue_date, "Date d'émission") if request.issue_date else _date_demission()
    echeance_saisie = _date_du_client(request.due_date, "Date d'échéance") if request.due_date else None
    validite_jours = request.validite_jours
    if document_type == "devis":
        due_date, validite_jours = _validite_du_devis(issue_date, echeance_saisie, validite_jours)
    else:
        due_date = echeance_saisie if echeance_saisie is not None else issue_date + timedelta(days=DELAI_PAR_DEFAUT)
        _verifier_l_echeance(issue_date, due_date)

    # Le rollback d'une reprise expire les objets chargés : le contact serait
    # relu paresseusement au tour suivant, ce qu'une session async interdit.
    snapshot_client = _snapshot_du_contact(contact)
    if request.client_address is not None:
        snapshot_client['client_address'] = request.client_address.strip()
    elif document_type != 'avoir' and not (snapshot_client['client_address'] or '').strip():
        snapshot_client['client_address'] = await _adresse_de_sa_derniere_piece(session, request.contact_id)
    date_prestation = _date_du_client(request.service_date, "Date de livraison ou de prestation") if request.service_date else None

    invoice = await _inserer_piece(
        session,
        document_type,
        lambda numero: Invoice(
            invoice_number=numero,
            contact_id=request.contact_id,
            **snapshot_client,
            client_billing_address=request.client_billing_address,
            service_date=date_prestation,
            purchase_order=request.purchase_order,
            document_type=document_type,
            tva_applicable=request.tva_applicable,
            currency=request.currency,
            issue_date=issue_date,
            due_date=due_date,
            echeance_choisie=document_type == "facture" and echeance_saisie is not None and _echeance_choisie(
                request.echeance_choisie, issue_date, due_date),
            status="draft",
            notes=request.notes,
            validite_jours=validite_jours,
            converted_from_id=devis_id or request.converted_from_id,
            acompte_sur_id=origine.id if origine and request.acompte_sur else None,
        ),
    )
    invoice_number = invoice.invoice_number

    # Créer les lignes
    db_lines = []
    for line_req in request.lines:
        total_ht, total_ttc = _montants_de_ligne(line_req, invoice.tva_applicable)

        line = InvoiceLine(
            invoice_id=invoice.id,
            description=line_req.description,
            quantity=line_req.quantity,
            unit_price_ht=line_req.unit_price_ht,
            tva_rate=line_req.tva_rate,
            total_ht=total_ht,
            total_ttc=total_ttc,
        )
        session.add(line)
        db_lines.append(line)

    # Calculer les totaux a partir des lignes en memoire (evite lazy load)
    subtotal_ht, total_tax, total_ttc = _calculate_invoice_totals(db_lines)
    invoice.subtotal_ht = subtotal_ht
    invoice.total_tax = total_tax
    invoice.total_ttc = total_ttc
    invoice.updated_at = datetime.now(UTC)

    session.add(invoice)
    if invoice.acompte_sur_id:
        await session.flush()
        await session.refresh(invoice, ["lines"])
        await solde_devis.verifier_facture(session, invoice)
    elif devis_id and origine:
        origine.status = "converted"
        origine.updated_at = datetime.now(UTC)
    await session.commit()

    # Recharger avec eager loading
    invoice = await _get_invoice_with_lines(session, invoice.id)

    logger.info(f"Invoice created: {invoice_number}")

    return _invoice_to_response(invoice)


@router.put("/{invoice_id}", response_model=InvoiceResponse)
async def update_invoice(
    invoice_id: str,
    request: UpdateInvoiceRequest,
    session: AsyncSession = Depends(get_session),
) -> InvoiceResponse:
    """
    Met à jour une facture.

    - Si les lignes sont modifiées, recalcule les totaux
    """
    await _verrouiller_emission(session)
    invoice = await _get_invoice_with_lines(session, invoice_id)

    if not invoice:
        raise HTTPException(status_code=404, detail="Pièce introuvable.")

    return await _modifier_piece_verrouillee(invoice, request, session)


async def _modifier_piece_verrouillee(
    invoice: Invoice, request: UpdateInvoiceRequest, session: AsyncSession,
) -> InvoiceResponse:
    """L'écran et la carte écrivent après la même réservation et la lecture de la pièce à jour."""
    reglements.verifier_suivi(invoice)
    invoice = await _appliquer_modification(invoice, request, session)
    await session.commit()

    # Recharger avec eager loading
    relue = await _get_invoice_with_lines(session, invoice.id)
    if relue is None:
        raise HTTPException(status_code=404, detail="Pièce introuvable après la mise à jour.")
    logger.info(f"Invoice updated: {relue.invoice_number}")

    return _invoice_to_response(relue)


async def _appliquer_modification(
    invoice: Invoice, request: UpdateInvoiceRequest, session: AsyncSession,
) -> Invoice:
    """L'appelant détient la réservation et valide la transaction après ses contrôles."""
    await solde_devis.proteger_devis(session, invoice)
    if invoice.solde_devis or invoice.acompte_sur_id:
        if ("converted_from_id" in request.model_fields_set
                or (request.contact_id is not None and request.contact_id != invoice.contact_id)
                or (request.currency is not None and request.currency != invoice.currency)):
            raise HTTPException(409, "Le devis fixe le client et la devise de cette facture.")
        if invoice.solde_devis and request.lines is not None:
            raise HTTPException(409, "Les lignes du solde reprennent le devis et ses acomptes. Repars du devis pour les modifier.")
        if invoice.solde_devis and request.status == "cancelled":
            await solde_devis.liberer_devis(session, invoice)
    # 0.55 : `status` etait une chaine LIBRE sur cette route generique. Poser
    # « accepted » (un statut de DEVIS) sur une facture la sortait de l'encours,
    # qui ne regarde que `sent` et `overdue` : une creance de 1 200 EUR
    # disparaissait par un clic de menu, sans passer par le chat. La route
    # dediee `/devis-status` etait deja protegee ; c'est la porte generique qui
    # manquait. Un statut invente passait aussi - exactement ce que THERESE
    # avait halluciné en 0.53 (« en attente », « partiellement paye »).
    if request.status is not None:
        if invoice.versements and request.status != invoice.status:
            raise HTTPException(409, "Des paiements sont notés sur cette facture. Retire le dernier pour revenir en arrière, ou enregistre le solde.")
        autorises = (
            STATUTS_DE_DEVIS if invoice.document_type == "devis" else STATUTS_DE_FACTURE
        )
        if request.status not in autorises:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Statut « {request.status} » invalide pour un document de type "
                    f"« {invoice.document_type} ». Valeurs acceptées : "
                    f"{', '.join(sorted(autorises))}"
                ),
            )
        if request.status == "draft" and _facture_emise(invoice):
            raise HTTPException(
                status_code=409,
                detail=(
                    "Une pièce émise ne repasse pas en brouillon. "
                    + _conseil_pour_rectifier(invoice)
                ),
            )
        # B-1671 : un statut « Annulée » sort la créance de l'encours sans
        # document nouveau. Le § 210 du BOI-TVA-DECLA-30-20-20-20 rectifie
        # par une facture de remplacement ou une note d'avoir. L'article 289,
        # I, 5 assimile l'avoir émis à une facture : même garde.
        if (
            request.status == "cancelled"
            and invoice.document_type in ("facture", "avoir")
            and _facture_emise(invoice)
        ):
            detail = (
                "Un avoir émis ne s'annule pas. Demande à ton expert-comptable "
                "comment établir le document rectificatif adapté."
                if invoice.document_type == "avoir"
                else "Une facture émise ne s'annule pas. Pour l'annuler, émets un avoir."
            )
            raise HTTPException(status_code=409, detail=detail)

    # B-1744 : l’immuabilité se décide sur la pièce chargée, avant qu’un
    # PROV annulé reçoive son premier numéro définitif.
    deja_emise = _facture_emise(invoice)

    # B-1615 : le numéro définitif naît ici, avant toute autre écriture.
    # La date du jour se pose après la copie des champs (plus bas).
    emet_maintenant = _premiere_emission(invoice, request.status)
    instant_emission = datetime.now(UTC) if emet_maintenant else None
    if emet_maintenant and invoice.document_type == "avoir":
        origine_id = (
            request.converted_from_id
            if "converted_from_id" in request.model_fields_set
            else invoice.converted_from_id
        )
        total_ttc = invoice.total_ttc
        if request.lines is not None:
            total_ttc = sum(_montants_de_ligne(ligne, invoice.tva_applicable)[1] for ligne in request.lines)
        await _verifier_la_facture_d_origine(
            session, "avoir", origine_id,
            avoir_a_emettre=(total_ttc, request.currency or invoice.currency),
        )
    if emet_maintenant:
        adresse = invoice.client_address
        if request.contact_id is not None:
            contact_emission = await session.get(Contact, request.contact_id)
            if contact_emission is None:
                raise HTTPException(status_code=404, detail="Contact introuvable.")
            adresse = contact_emission.address
        if "client_address" in request.model_fields_set:
            adresse = request.client_address
        _verifier_adresse_avant_emission(adresse)
    invoice = await _attribuer_numero_definitif(
        session, invoice, request.status, emission=instant_emission,
    )
    _verifier_numero_attendu(invoice, request.numero_attendu, emet_maintenant)
    if emet_maintenant:
        await _verifier_absence_pdf_avant_emission(session, invoice)

    # Mise à jour des champs
    # B-1614 : une pièce émise est figée (B-1506, numérotation continue) ;
    # seul son statut change encore, jamais vers le brouillon.
    if deja_emise:
        champs = {
            champ for champ in request.model_fields_set
            if champ != "status" and (getattr(request, champ) is not None or champ in {"converted_from_id", "client_address", "client_billing_address", "service_date", "purchase_order"})
        }
        if champs:
            raise HTTPException(
                status_code=409,
                detail=(
                    "Une pièce émise ne se modifie pas : seul son statut change. "
                    + _conseil_pour_rectifier(invoice)
                ),
            )

    if invoice.document_type == "avoir" and (
        request.contact_id is not None or "converted_from_id" in request.model_fields_set
    ):
        origine_id = (
            request.converted_from_id
            if "converted_from_id" in request.model_fields_set
            else invoice.converted_from_id
        )
        if origine_id:
            origine = await session.get(Invoice, origine_id)
            if origine and origine.contact_id != (request.contact_id or invoice.contact_id):
                raise HTTPException(
                    status_code=409,
                    detail="La facture d’origine appartient à un autre client. Choisis une facture de ce client.",
                )

    if request.contact_id is not None and not (invoice.solde_devis or invoice.acompte_sur_id):
        # Vérifier que le nouveau contact existe
        contact = await session.get(Contact, request.contact_id)
        if not contact:
            raise HTTPException(status_code=404, detail="Contact introuvable.")
        invoice.contact_id = request.contact_id
        for field, value in _snapshot_du_contact(contact).items():
            setattr(invoice, field, value)

    if request.currency is not None:
        invoice.currency = request.currency

    for champ in ('client_address', 'client_billing_address', 'purchase_order'):
        if champ in request.model_fields_set:
            valeur = getattr(request, champ)
            setattr(invoice, champ, valeur.strip() if valeur else None)
    if 'service_date' in request.model_fields_set:
        invoice.service_date = _date_du_client(request.service_date, "Date de livraison ou de prestation") if request.service_date else None

    emission = _date_du_client(request.issue_date, "Date d'émission") if request.issue_date is not None else invoice.issue_date
    echeance = _date_du_client(request.due_date, "Date d'échéance") if request.due_date is not None else None
    duree = request.validite_jours
    if invoice.document_type == "devis":
        # Un ancien devis peut porter une durée et des dates différentes. Une
        # retouche sans changement de ces trois valeurs conserve son historique.
        dates_modifiees = (
            emission.date() != invoice.issue_date.date()
            or (echeance is not None and echeance.date() != invoice.due_date.date())
            or (duree is not None and duree != invoice.validite_jours)
        )
        if dates_modifiees:
            if echeance is None and duree is None:
                duree = invoice.validite_jours
            echeance, duree = _validite_du_devis(emission, echeance, duree)
        else:
            echeance, duree = None, None
    elif echeance is not None or request.issue_date is not None:
        _verifier_l_echeance(emission, echeance if echeance is not None else invoice.due_date)
    if invoice.document_type == "facture" and echeance is not None and (
            request.echeance_choisie is not None or echeance.date() != invoice.due_date.date()):
        invoice.echeance_choisie = _echeance_choisie(request.echeance_choisie, emission, echeance)
    if request.issue_date is not None:
        invoice.issue_date = emission
    if echeance is not None:
        _poser_echeance(invoice, echeance)

    if request.status is not None:
        _dater_le_premier_envoi(invoice, request.status, emission=instant_emission)
        invoice.status = request.status

    if "converted_from_id" in request.model_fields_set:
        await _verifier_la_facture_d_origine(session, invoice.document_type, request.converted_from_id)
        invoice.converted_from_id = request.converted_from_id

    if request.notes is not None:
        invoice.notes = request.notes

    if duree is not None:
        invoice.validite_jours = duree

    # Mise à jour des lignes
    if request.lines is not None:
        # BUG-147 : détacher la collection AVANT la suppression. Sinon
        # invoice.lines garde les instances en état « deleted » et le
        # session.add(invoice) plus bas re-cascade dessus ->
        # InvalidRequestError « Instance '<InvoiceLine ...>' has been
        # deleted » (500 « Failed to fetch » côté UI).
        old_lines = list(invoice.lines)
        invoice.lines = []
        for line in old_lines:
            await session.delete(line)
        await session.flush()

        # Créer les nouvelles lignes
        db_lines = _lignes_calculees(invoice, request.lines)
        session.add_all(db_lines)

        # La session tourne en expire_on_commit=False : la relecture finale
        # repasse par l'identity map et ne repeuple PAS une relation déjà
        # chargée. La collection en mémoire doit donc refléter les nouvelles
        # lignes, sinon la réponse renvoie une facture sans lignes.
        invoice.lines = db_lines

        # Recalculer les totaux a partir des lignes en memoire
        subtotal_ht, total_tax, total_ttc = _calculate_invoice_totals(db_lines)
        invoice.subtotal_ht = subtotal_ht
        invoice.total_tax = total_tax
        invoice.total_ttc = total_ttc

    if not deja_emise and invoice.status != "cancelled":
        await solde_devis.verifier_facture(session, invoice)
    if instant_emission is not None:
        await _figer_iban(session, invoice)
        _poser_dates_demission(invoice, instant_emission)

    invoice.updated_at = datetime.now(UTC)

    session.add(invoice)
    return invoice


@router.delete("/{invoice_id}")
async def delete_invoice(
    invoice_id: str,
    session: AsyncSession = Depends(get_session),
):
    """
    Supprime une facture et son PDF associé.
    """
    await _verrouiller_emission(session)
    invoice = await _get_invoice_with_lines(session, invoice_id)

    if not invoice:
        raise HTTPException(status_code=404, detail="Pièce introuvable.")

    reglements.verifier_suivi(invoice)
    if _facture_emise(invoice):
        raise HTTPException(
            status_code=409,
            detail=(
                "Une pièce émise ne se supprime pas : sa numérotation doit "
                "rester continue. " + _conseil_pour_rectifier(invoice)
            ),
        )

    # Un brouillon hérité porte déjà FACT- ou AV-. L'effacer sortirait ce
    # numéro du maximum, et la prochaine émission le reprendrait.
    if invoice.document_type in ("facture", "avoir") and not _numero_provisoire(invoice.invoice_number):
        raise HTTPException(
            status_code=409,
            detail=(
                "Ce brouillon porte déjà un numéro de la série. Le supprimer "
                "permettrait de le donner à une autre pièce. Annule-le si tu "
                "ne veux plus l'émettre."
            ),
        )

    invoice_number = invoice.invoice_number

    await solde_devis.proteger_devis(session, invoice, retirer=True)
    await solde_devis.liberer_devis(session, invoice)
    # Ne supprimer que les aperçus de cette pièce, jamais une archive au même numéro.
    output_dir = await _get_invoice_output_dir(session)
    pdf_generator = InvoicePDFGenerator(output_dir=output_dir)
    for apercu in _apercus_pdf(output_dir, invoice.id, invoice_number):
        pdf_generator.delete_invoice_pdf(apercu.stem)

    # Supprimer la facture (cascade sur lignes)
    await session.delete(invoice)
    await session.commit()

    logger.info(f"Invoice deleted: {invoice_number}")

    return {"message": "Pièce supprimée."}


def _conseil_pour_rectifier(invoice: Invoice) -> str:
    """Le formulaire référence une facture, pas encore un avoir antérieur."""
    if invoice.document_type == "avoir":
        return "Demande à ton expert-comptable comment établir le document rectificatif adapté."
    return "Pour la corriger, émets un avoir."


def _facture_emise(invoice: Invoice) -> bool:
    """Une pièce réellement émise reste figée, quel que soit son statut.

    Sa numérotation appartient à une séquence chronologique et continue
    (BOFiP, BOI-TVA-DECLA-30-20-20-10) : on ne le supprime pas et il ne
    repasse pas en brouillon, on l'annule par un avoir. Un devis n'entre pas
    dans cette séquence.

    B-1743/B-1744 : un PROV- annulé sans envoi n'a jamais été émis.
    Une ancienne pièce annulée avec numéro définitif reste conservée comme
    émise, même si son horodatage d'envoi n'avait pas été enregistré.
    """
    return invoice.document_type in ("facture", "avoir") and (
        invoice.sent_at is not None
        or invoice.status in _STATUTS_QUI_EMETTENT
        or (invoice.status == "cancelled" and not _numero_provisoire(invoice.invoice_number))
    )


def _dater_le_premier_envoi(
    invoice: Invoice, nouveau_statut: str, *, emission: datetime | None = None,
) -> None:
    """P-139 : la date du premier passage à « envoyé » est gardée, jamais
    réécrite (un renvoi ou un aller-retour de statut ne la déplace pas)."""
    if nouveau_statut == "sent" and invoice.sent_at is None and not invoice.envoi_non_confirme:
        invoice.sent_at = emission if emission is not None else datetime.now(UTC)


@router.patch("/{invoice_id}/mark-paid", response_model=InvoiceResponse)
async def mark_invoice_paid(
    invoice_id: str,
    request: MarkPaidRequest,
    session: AsyncSession = Depends(get_session),
):
    """
    Marque une facture comme payée.
    """
    await _verrouiller_emission(session)
    invoice = await _get_invoice_with_lines(session, invoice_id)

    if not invoice:
        raise HTTPException(status_code=404, detail="Pièce introuvable.")

    # B-162 (02/09/2026) : la porte generique `PUT` refuse « paid » sur un
    # devis depuis la 0.55 ; cette porte laterale posait le meme statut sans
    # jamais regarder le type de document. Un devis marque paye sortait des
    # filtres de devis par statut tout en restant compte dans la liste des
    # devis. Meme garde, meme table de reference.
    autorises = (
        STATUTS_DE_DEVIS if invoice.document_type == "devis" else STATUTS_DE_FACTURE
    )
    if "paid" not in autorises:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Statut « paid » invalide pour un document de type "
                f"« {invoice.document_type} ». Valeurs acceptées : "
                f"{', '.join(sorted(autorises))}"
            ),
        )

    reglements.verifier_suivi(invoice)
    jour = reglements.jour_du_paiement(request.payment_date)
    if {"montant", "reste_attendu"} & request.model_fields_set:
        _verifier_numero_attendu(invoice, request.numero_attendu, False)
        # Une saisie explicite ne peut pas emprunter la voie historique qui émet un brouillon.
        await reglements.enregistrer(session, invoice, jour, reglements.centimes(request.montant),
                                     reglements.centimes(request.reste_attendu))
        return _invoice_to_response(invoice)
    if invoice.versements:
        raise HTTPException(409, "Vérifie le reste dû avant de confirmer ce paiement.")
    if invoice.status in reglements.OUVERTES and reglements.avoirs_emis(invoice):
        # « Payée » vaut pour ce qui restait dû, avoir déduit, et non pour le TTC.
        reste = round(reglements.reste_du(invoice) * 100)
        await reglements.enregistrer(session, invoice, jour, reste, reste)
        return _invoice_to_response(invoice)
    payment_date = datetime.combine(jour, datetime.min.time())

    # B-1615 : marquer payé un brouillon, c'est l'émettre.
    emet_maintenant = _premiere_emission(invoice, "paid")
    instant_emission = datetime.now(UTC) if emet_maintenant else None
    if emet_maintenant and invoice.document_type == "avoir":
        await _verifier_la_facture_d_origine(
            session, "avoir", invoice.converted_from_id,
            avoir_a_emettre=(invoice.total_ttc, invoice.currency),
        )
    if emet_maintenant:
        await solde_devis.verifier_facture(session, invoice)
        _verifier_adresse_avant_emission(invoice.client_address)
    invoice = await _attribuer_numero_definitif(session, invoice, "paid", emission=instant_emission)
    _verifier_numero_attendu(invoice, request.numero_attendu, emet_maintenant)
    if emet_maintenant:
        await _verifier_absence_pdf_avant_emission(session, invoice)
    if instant_emission is not None:
        await _figer_iban(session, invoice)
        _poser_dates_demission(invoice, instant_emission)
    invoice.status = "paid"
    invoice.payment_date = payment_date
    invoice.updated_at = datetime.now(UTC)

    session.add(invoice)
    await session.commit()

    # Recharger avec eager loading
    invoice = await _get_invoice_with_lines(session, invoice.id)

    logger.info(f"Invoice marked as paid: {invoice.invoice_number}")

    return _invoice_to_response(invoice)


@router.post("/{invoice_id}/retirer-versement", response_model=InvoiceResponse)
async def retirer_versement(
    invoice_id: str, request: RetirerVersementRequest, session: AsyncSession = Depends(get_session),
) -> InvoiceResponse:
    """Retire le dernier versement noté. Le reste dû remonte d'autant, aucun argent ne bouge."""
    await _verrouiller_emission(session)
    invoice = await _get_invoice_with_lines(session, invoice_id)
    if not invoice:
        raise HTTPException(status_code=404, detail="Pièce introuvable.")
    attendu = reglements.Versement(_date_du_client(request.date, "Date du paiement").date(), reglements.centimes(request.montant))
    await reglements.retirer_dernier(session, invoice, attendu)
    return _invoice_to_response(invoice)


@router.post("/{invoice_id}/convert")
async def convert_invoice(
    invoice_id: str,
    request: dict,
    session: AsyncSession = Depends(get_session),
):
    """
    Convertit un document (ex: devis → facture).

    Crée une copie du document avec le nouveau type et un nouveau numéro.
    Le document original est conservé.
    """
    target_type = request.get("target_type", "")
    if target_type not in ("devis", "facture", "avoir"):
        raise HTTPException(status_code=400, detail="target_type doit être 'devis', 'facture' ou 'avoir'")

    if target_type == "facture":
        await _verrouiller_emission(session)
    source = await _get_invoice_with_lines(session, invoice_id)
    if not source:
        raise HTTPException(status_code=404, detail="Pièce introuvable.")

    if source.document_type == "devis" and target_type == "facture":
        await solde_devis.sans_acompte(session, source)
    if source.document_type == target_type:
        raise HTTPException(status_code=400, detail=f"Le document est déjà de type '{target_type}'")

    # Le rollback d'une reprise de numéro expire la pièce source : tout ce
    # qu'on relit après l'insertion est copié ici, en valeurs.
    source_numero, source_type = source.invoice_number, source.document_type
    emission = _date_demission()
    copie = {
        "document_type": target_type,
        "contact_id": source.contact_id,
        "client_name": source.client_name,
        "client_company": source.client_company,
        "client_email": source.client_email,
        "client_phone": source.client_phone,
        "client_address": source.client_address,
        "client_billing_address": source.client_billing_address,
        "service_date": source.service_date,
        "purchase_order": source.purchase_order,
        "currency": source.currency,
        "issue_date": emission,
        # B-545 (05/09/2026) : recopier l'échéance du devis donnait une facture
        # échue avant d'être émise (-218 jours). Même règle que la conversion
        # devis -> facture : émission + délai de paiement (30 jours par défaut).
        "due_date": emission + timedelta(days=_parse_payment_terms_days(source.payment_terms or "")),
        "status": "draft",
        "subtotal_ht": source.subtotal_ht,
        "total_tax": source.total_tax,
        "total_ttc": source.total_ttc,
        "tva_applicable": source.tva_applicable,
        "notes": source.notes or "",
        # P-154 : un avoir tiré d'une facture déjà émise la garde comme origine.
        "converted_from_id": None,
    }
    if target_type == "avoir" and source_type == "facture":
        if not _facture_citee_emise(source):
            raise HTTPException(status_code=400, detail="Un avoir ne peut citer qu'une facture déjà émise.")
        copie["converted_from_id"] = source.id
    lignes_source = [_snapshot_de_ligne(line) for line in source.lines]

    # B-1615 : facture et avoir naissent provisoires ; le devis est numéroté.
    # La reprise d'un numéro double (B-338) a lieu à l'émission.
    new_invoice = await _inserer_piece(
        session, target_type, lambda numero: Invoice(invoice_number=numero, **copie)
    )

    # Copier les lignes
    for ligne in lignes_source:
        session.add(InvoiceLine(invoice_id=new_invoice.id, **ligne))

    await session.commit()

    # Recharger avec eager loading
    new_invoice = await _get_invoice_with_lines(session, new_invoice.id)

    logger.info(f"Converted {source_numero} ({source_type}) → {new_invoice.invoice_number} ({target_type})")

    return _invoice_to_response(new_invoice)


async def numerotation(session: AsyncSession) -> dict[str, Any]:
    """Série de l’année civile de Paris, indépendante du filtre de la liste."""
    instant = datetime.now(UTC)
    annee = date_civile_paris(instant).year
    prochain = await _generate_invoice_number(session, emission=instant)
    rang = int(prochain.rsplit("-", 1)[1])
    choix = await session.get(SerieFacturation, annee)
    # La date imprimée fait foi même pour un import sans numéro standard.
    # Une référence déjà émise dans cette série la verrouille aussi si ses dates divergent.
    emise = (await session.execute(select(Invoice.id).where(
        or_(and_(Invoice.issue_date >= datetime(annee, 1, 1), Invoice.issue_date < datetime(annee + 1, 1, 1)),
            col(Invoice.invoice_number).startswith(f"FACT-{annee}-"),
            col(Invoice.invoice_number).startswith(f"AV-{annee}-")),
        col(Invoice.document_type).in_(("facture", "avoir")),
        or_(col(Invoice.sent_at).is_not(None), col(Invoice.status).in_(_STATUTS_QUI_EMETTENT),
            and_(Invoice.status == "cancelled", ~col(Invoice.invoice_number).startswith("PROV-"))),
    ).limit(1))).first()
    premier = choix.rang if choix else 1
    return {
        "annee": annee, "prochain": prochain, "premiere_emission": emise is None,
        "choix_possible": choix is None and emise is None,
        "dernier_conservable": f"FACT-{annee}-{rang - 1:03d}" if rang > premier else None,
    }


def verifier_premier_numero(choix: PremierNumero, serie: dict[str, Any]) -> str:
    if not serie["choix_possible"]:
        raise HTTPException(409, "La numérotation est déjà fixée pour cette année. Les factures et les avoirs se suivent automatiquement.")
    if choix.annee != serie["annee"]:
        raise HTTPException(409, "L’année a changé. Vérifie le numéro de départ de la nouvelle année.")
    if choix.rang < int(serie["prochain"].rsplit("-", 1)[1]):
        raise HTTPException(409, f"Un numéro est déjà réservé. Choisis au moins {serie['prochain']}.")
    return f"FACT-{choix.annee}-{choix.rang:03d}"


@router.post("/billing/premier-numero")
async def choisir_premier_numero(choix: PremierNumero, session: AsyncSession = Depends(get_session)) -> dict[str, Any]:
    """La reprise et la première émission sont mutuellement exclusives jusqu'au commit."""
    await _verrouiller_emission(session)
    return await _fixer_premier_numero(choix, session)


async def _fixer_premier_numero(choix: PremierNumero, session: AsyncSession) -> dict[str, Any]:
    """Relire sous la même réservation que l'émission, au clic de l'écran ou du fil."""
    session.expire_all()
    serie = await numerotation(session)
    numero = verifier_premier_numero(choix, serie)
    session.add(SerieFacturation(annee=choix.annee, rang=choix.rang))
    await session.commit()
    return {**serie, "choix_possible": False, "prochain": numero, "dernier_conservable": None}


@router.get("/billing/profile-status")
async def billing_profile_status(session: AsyncSession = Depends(get_session)):
    """Statut de complétude du profil émetteur (P0-PROD-2).

    Conserve le critère historique de configuration : raison sociale (ou nom),
    SIRET et adresse. Les mentions supplémentaires du PDF sont exposées à
    part, sans déclasser les profils déjà configurés.
    """
    profile = get_cached_profile()
    if profile is None:
        # Cache vide après un démarrage avec profil chiffré : lecture de
        # secours en session (déchiffre et répare le cache au passage).
        from app.services.user_profile import get_user_profile

        profile = await get_user_profile(session)
    if profile is None:
        profile = UserProfile(name="")
    return {
        "is_complete": profile.is_billing_complete(),
        "numerotation": await numerotation(session),
        "missing": profile.missing_billing_fields(),
        "pdf_missing": profile.missing_invoice_identity_fields(),
        # P-136 : le formulaire avertit (sans bloquer) d'une facture avec TVA
        # de plus de 150 € HT sans numéro de TVA de l'émetteur (F31808).
        "tva_intra_renseigne": bool((profile.tva_intra or "").strip()),
        # Franchise ou exonération : une nouvelle ligne commence à 0 %, pas à 20 %.
        "sans_tva": profile.sans_tva(),
    }


_NOTE_DE_REGLEMENT = re.compile(r"\b(?:paiement|r[èe]glement|acompte|solde|comptant|payable|arrhes)\b", re.IGNORECASE)


def _reglement_convenu(invoice: Invoice) -> str | None:
    """La phrase de règlement quand « à 30 jours » contredirait la pièce ; None garde le texte par défaut.

    L'échéance se choisit au formulaire, dans la conversation et après une conversion :
    « Paiement à 30 jours » restait imprimé dessous. Sur un devis, une note qui parle
    déjà de paiement (acompte à la commande) remplace le texte par défaut.
    """
    note_de_reglement = not invoice.payment_terms and bool(_NOTE_DE_REGLEMENT.search(invoice.notes or ""))
    if invoice.document_type == "devis":
        return "" if note_de_reglement else None
    if invoice.document_type != "facture":
        return None
    termes = (invoice.payment_terms or "30 jours").strip()
    annonce = re.fullmatch(r"(\d+)\s*jours?", termes, re.IGNORECASE)
    jours = (invoice.due_date.date() - invoice.issue_date.date()).days
    if annonce is None or (int(annonce.group(1)) == jours and not note_de_reglement):
        return None
    moyen = f", par {invoice.payment_method.strip()}" if (invoice.payment_method or "").strip() else ""
    return f"Paiement à réception de la facture{moyen}." if jours == 0 else f"Paiement au plus tard le {invoice.due_date:%d/%m/%Y}{moyen}."


async def _facture_d_origine_pour_le_pdf(session: AsyncSession, invoice: Invoice) -> dict[str, str] | None:
    """P-154 : numéro et date de la facture qu'un avoir corrige."""
    if invoice.document_type != "avoir" or not invoice.converted_from_id:
        return None
    origine = await session.get(Invoice, invoice.converted_from_id)
    if origine is None or not _facture_citee_emise(origine):
        return None
    return {"numero": origine.invoice_number, "date": origine.issue_date.strftime("%d/%m/%Y")}


@router.get("/{invoice_id}/pdf")
async def generate_invoice_pdf(
    invoice_id: str,
    session: AsyncSession = Depends(get_session),
):
    """
    Génère et retourne le chemin du PDF de la facture.

    - Utilise les données du profil utilisateur pour l'émetteur
    - Récupère les données du contact pour le destinataire
    - Génère un PDF conforme à la réglementation française
    """
    # Un aperçu de brouillon ne doit pas s'écrire après la première émission
    # sous le même numéro historique. Le verrou couvre la lecture et l'écriture.
    await _verrouiller_emission(session)
    invoice = await _get_invoice_with_lines(session, invoice_id)

    if not invoice:
        raise HTTPException(status_code=404, detail="Pièce introuvable.")

    reglements.verifier_suivi(invoice)
    output_dir = await _get_invoice_output_dir(session)
    if _facture_emise(invoice):
        try:
            existant = chemin_pdf_a_ouvrir(output_dir, invoice.invoice_number)
        except FileNotFoundError:
            if _preuve_pdf(Path(output_dir) / f"{invoice.invoice_number}.pdf").exists():
                raise HTTPException(409, "Le PDF archivé est introuvable. Consulte ton archive d'origine.")
            if _apercus_pdf(output_dir, invoice.id, invoice.invoice_number):
                raise HTTPException(409, "L'origine de ce PDF ne peut pas être vérifiée. Consulte ton archive d'origine.")
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        else:
            _reprendre_preuve_pdf(existant, invoice, lambda chemin: _verifier_archive_pdf(chemin, invoice))
            archive = _verifier_archive_pdf(existant, invoice)
            statut = reglements.statut_vu(invoice)
            numero = _numero_pdf_pour_statut(invoice, archive, statut)
            if numero == invoice.invoice_number:
                return {"pdf_path": str(existant), "invoice_number": invoice.invoice_number}
            try:
                edition = chemin_pdf_a_ouvrir(output_dir, numero)
            except FileNotFoundError:
                edition = _generer_edition_pdf(output_dir, invoice, archive, statut, numero)
            except ValueError as exc:
                raise HTTPException(400, str(exc)) from exc
            else:
                _reprendre_preuve_pdf(
                    edition, invoice, lambda chemin: _verifier_edition_pdf(chemin, invoice, archive, statut),
                )
                _verifier_edition_pdf(edition, invoice, archive, statut)
            return {"pdf_path": str(edition), "invoice_number": invoice.invoice_number}

    if not _facture_emise(invoice):
        await solde_devis.verifier_facture(session, invoice)
    donnees = await _donnees_du_pdf(session, invoice)
    invoice_data = donnees["invoice_data"]
    contact_data = donnees["contact_data"]
    user_profile_data = donnees["user_profile"]
    # Générer le PDF (dans le dossier de travail si configuré)
    try:
        details_archive = donnees if _facture_emise(invoice) else None
        if details_archive:
            pdf_path = _publier_pdf_atteste(
                output_dir, invoice, details_archive, invoice.invoice_number,
                donnees=invoice_data, contact=contact_data, profil=user_profile_data, currency=invoice.currency,
                verifier=lambda chemin: _verifier_archive_pdf(chemin, invoice),
                empreinte_archive=_empreinte_donnees_pdf(invoice, details_archive),
            )
        else:
            pdf_path = InvoicePDFGenerator(output_dir=output_dir).generate_invoice_pdf(
                invoice_data=invoice_data, contact_data=contact_data, user_profile=user_profile_data,
                currency=invoice.currency, conserver_existant=True,
                numero_fichier=(
                    f"{_prefixe_apercu_pdf(invoice.id, invoice.invoice_number)}{time.time_ns():020d}-{uuid.uuid4().hex}"
                ),
            )
    except HTTPException:
        raise
    except FileExistsError as e:
        raise HTTPException(409, "Un fichier existe déjà : conserve-le et consulte ton archive d'origine.") from e
    except Exception as e:
        # B-334 (05/09/2026) : le détail HTTP recopiait l'exception brute
        # (adresses mémoire ReportLab, chemins du poste). À la limite de
        # l'écran, seuls les messages localisés passent.
        logger.error(f"Erreur génération PDF facture {invoice_id}: {e}", exc_info=True)
        raise HTTPException(
            status_code=500,
            detail=message_pour_ecran(e, ou="pendant la génération du PDF de la facture"),
        ) from e

    logger.info(f"PDF generated for invoice: {invoice.invoice_number}")

    return {"pdf_path": pdf_path, "invoice_number": invoice.invoice_number}


async def _donnees_du_pdf(session: AsyncSession, invoice: Invoice) -> dict[str, Any]:
    """Données imprimées, garde du profil et liste blanche communes au mail et à l'export."""
    compte = ""
    if invoice.document_type == "facture":
        compte = _iban_emis(invoice) if _facture_emise(invoice) else await _iban_du_profil(session)

    # Récupérer le profil utilisateur (dataclass → dict pour .get())
    _profile = get_cached_profile()
    if _profile is None:
        # B-1616 : cache vide après un démarrage ou une restauration avec un
        # profil chiffré (relu sans trousseau) ; lecture de secours en base,
        # qui déchiffre et répare le cache, comme billing_profile_status.
        from app.services.user_profile import get_user_profile

        _profile = await get_user_profile(session)

    # P0-PROD-2 : garde-fou émetteur. Un document de facturation sans identité
    # émetteur (raison sociale + SIRET + adresse) n'est pas conforme ni opposable
    # (constat C7 : factures sans SIRET, NDA inventé faute de profil).
    missing = (_profile or UserProfile(name="")).missing_invoice_identity_fields()
    if missing:
        raise HTTPException(
            status_code=400,
            detail=(
                "Profil émetteur incomplet. À renseigner dans Paramètres > Profil avant de générer "
                "un document de facturation : " + ", ".join(missing) + "."
            ),
        )

    user_profile = _profile.to_dict() if _profile else {}
    if not (invoice.client_address or '').strip():
        if _facture_emise(invoice):
            raise HTTPException(
                400,
                "Adresse du client absente sur cette pièce déjà émise : elle ne peut plus être modifiée. "
                "Consulte le PDF d’origine si tu l’as conservé. La correction de cette pièce doit être traitée séparément.",
            )
        raise HTTPException(400, "Identité du destinataire incomplète : renseigne l'adresse du client dans le brouillon avant de générer le PDF.")

    # Préparer les données pour le PDF
    invoice_data = {
        "invoice_number": invoice.invoice_number,
        "document_type": invoice.document_type,
        "tva_applicable": invoice.tva_applicable,
        "validite_jours": invoice.validite_jours,
        "issue_date": invoice.issue_date.isoformat(),
        "service_date": invoice.service_date.isoformat() if invoice.service_date else None,
        "purchase_order": invoice.purchase_order,
        "due_date": invoice.due_date.isoformat(),
        "envoi_non_confirme": invoice.envoi_non_confirme,
        "paiement": _paiement_du_pdf(invoice),
        # B-468 : le PDF porte le statut EFFECTIF (une facture envoyée et
        # échue est « En retard »), comme la liste et l'encours.
        "status": reglements.statut_vu(invoice),
        "subtotal_ht": invoice.subtotal_ht,
        "total_tax": invoice.total_tax,
        "total_ttc": invoice.total_ttc,
        "notes": invoice.notes or "",
        # B-339 : les conditions négociées à la conversion d'un devis (échéance,
        # mode de règlement, mentions calculées) n'arrivaient jamais au PDF, qui
        # imprimait « net à 30 jours » sous une échéance à 90 jours.
        "payment_terms": invoice.payment_terms,
        "payment_method": invoice.payment_method,
        "reglement": _reglement_convenu(invoice),
        "late_penalty_rate": invoice.late_penalty_rate,
        "legal_mentions": invoice.legal_mentions,
        "facture_origine": await _facture_d_origine_pour_le_pdf(session, invoice),
        "lines": [
            {
                "description": line.description,
                "quantity": line.quantity,
                "unit_price_ht": line.unit_price_ht,
                "tva_rate": line.tva_rate,
                "total_ht": line.total_ht,
                "total_ttc": line.total_ttc,
            }
            for line in invoice.lines
        ],
    }

    contact_data = _snapshot_de_la_piece(invoice)

    user_profile_data = {
        "name": user_profile.get("name", ""),
        "company": user_profile.get("company", ""),
        "legal_form": user_profile.get("legal_form", ""),
        "share_capital": user_profile.get("share_capital", ""),
        "billing_address": user_profile.get("billing_address", ""),
        "address": user_profile.get("address", ""),
        "siren": user_profile.get("siren", ""),
        "siret": user_profile.get("siret", ""),
        "code_ape": user_profile.get("code_ape", ""),
        "tva_intra": user_profile.get("tva_intra", ""),
        # B-1445 : le régime choisit la mention légale (P-119) ; la liste
        # blanche l'oubliait et le PDF sortait toujours « Aucune TVA facturée ».
        "regime_tva": user_profile.get("regime_tva", "normal"),
    }

    if compte:
        user_profile_data["iban"] = compte

    # Le logo fait partie de l'identité archivée. Une réédition après
    # paiement reprend celui de la pièce, même si le profil a changé.
    if invoice.document_type in ("devis", "facture", "avoir") and user_profile.get("logo_png"):
        user_profile_data["logo_png"] = user_profile["logo_png"]

    # Générer le PDF (dans le dossier de travail si configuré)
    # et le joindre à un mail exigent les mêmes informations d'identité.
    return {
        "statut": invoice_data["status"],
        "invoice_data": invoice_data,
        "contact_data": contact_data,
        "user_profile": user_profile_data,
        "currency": invoice.currency,
    }


@router.get("/{invoice_id}/pdf-ouverture")
async def pdf_pour_ouverture(invoice_id: str, session: AsyncSession = Depends(get_session)) -> dict[str, str]:
    """Le bureau demande un identifiant ; seul le moteur résout le fichier autorisé."""
    from app.services.invoice_pdf import chemin_pdf_a_ouvrir

    facture = await _get_invoice_with_lines(session, invoice_id)
    if not facture:
        raise HTTPException(404, "Facture introuvable.")
    output_dir = await _get_invoice_output_dir(session)
    try:
        if _facture_emise(facture):
            chemin = chemin_pdf_a_ouvrir(output_dir, facture.invoice_number)
        else:
            chemin = _dernier_apercu_pdf(output_dir, invoice_id, facture.invoice_number)
            if chemin is None:
                raise FileNotFoundError("Génère le PDF de cette facture avant de l’ouvrir.")
    except FileNotFoundError as exc:
        if _facture_emise(facture) and _apercus_pdf(output_dir, invoice_id, facture.invoice_number):
            raise HTTPException(409, "L'origine de ce PDF ne peut pas être vérifiée. Consulte ton archive d'origine.") from exc
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    if _facture_emise(facture):
        _reprendre_preuve_pdf(chemin, facture, lambda candidat: _verifier_archive_pdf(candidat, facture))
        archive = _verifier_archive_pdf(chemin, facture)
        statut = reglements.statut_vu(facture)
        numero = _numero_pdf_pour_statut(facture, archive, statut)
        if numero != facture.invoice_number:
            try:
                chemin = chemin_pdf_a_ouvrir(await _get_invoice_output_dir(session), numero)
            except FileNotFoundError as exc:
                raise HTTPException(404, str(exc)) from exc
            except ValueError as exc:
                raise HTTPException(400, str(exc)) from exc
            _reprendre_preuve_pdf(
                chemin, facture, lambda candidat: _verifier_edition_pdf(candidat, facture, archive, statut),
            )
            _verifier_edition_pdf(chemin, facture, archive, statut)
    return {"pdf_path": str(chemin)}


def generate_legal_mentions(
    late_penalty_rate: float | None = None,
    due_date_str: str = "",
    currency: str = "EUR",
) -> str:
    """
    Genere les mentions legales d'une facture.

    Args:
        late_penalty_rate: Taux convenu, ou None pour la règle supplétive.
        due_date_str: Date d'echeance formatee
        currency: Devise du document. Les mentions legales francaises (indemnite 40
            EUR, art. L441-10) ne s'appliquent qu'en EUR / droit FR : on ne les met
            pas sur une facture libellee en devise etrangere (test global : 40 EUR
            sur une facture CAD).
    """
    # B-1357 : ce texte est imprimé tel quel sur la facture remise au client,
    # il s'écrit donc en français correct (accents, virgule décimale).
    lines = [
        f"Date d'échéance : {due_date_str}." if due_date_str else "",
    ]
    if currency == "EUR":
        lines += [
            # B-1338 : la parenthèse « 3 fois le taux d'intérêt légal » était
            # fausse (3 x 2,75 % = 8,25 % au 2e semestre 2026). Le taux convenu
            # reste imprimé ; L441-10 fixe seulement son plancher.
            (
                mention_penalite_taux(late_penalty_rate)
                if late_penalty_rate is not None else PENALITES_DEFAUT_EUR
            ),
            "Une indemnité forfaitaire de 40 EUR pour frais de recouvrement sera exigée "
            "(art. L441-10 du Code de commerce).",
            "Escompte pour paiement anticipé : néant.",
        ]
    else:
        lines.append(
            "En cas de retard de paiement, des pénalités pourront être appliquées "
            "conformément aux conditions convenues entre les parties."
        )
    return "\n".join(line for line in lines if line)


def _parse_payment_terms_days(payment_terms: str) -> int:
    """Extrait le nombre de jours depuis une chaine comme '30 jours'."""
    import re

    match = re.search(r"(\d+)", payment_terms)
    return int(match.group(1)) if match else 30


@router.post("/{invoice_id}/convert-to-invoice", response_model=InvoiceResponse)
async def convert_devis_to_invoice(
    invoice_id: str,
    request: ConvertDevisRequest | None = None,
    session: AsyncSession = Depends(get_session),
):
    """
    Convertit un devis accepte en facture.

    - Copie toutes les lignes du devis
    - Crée un brouillon provisoire, numéroté dans FACT à sa première émission
    - Ajoute conditions de paiement et mentions legales
    - Marque le devis source comme "converted"
    """
    await _verrouiller_emission(session)
    # 1. Recuperer le devis
    devis = await _get_invoice_with_lines(session, invoice_id)
    if not devis:
        raise HTTPException(status_code=404, detail="Devis non trouvé")

    # 2. Verifier que c'est un devis
    if devis.document_type != "devis":
        raise HTTPException(
            status_code=400,
            detail=f"Ce document est un(e) {devis.document_type}, pas un devis",
        )

    # 3. Verifier le statut (accepted ou sent, pas deja converti)
    if devis.status == "converted":
        raise HTTPException(status_code=400, detail="Ce devis a déjà été converti en facture")
    if devis.status == "cancelled":
        raise HTTPException(status_code=400, detail="Impossible de convertir un devis annulé")

    # Parametres de conversion
    req = request or ConvertDevisRequest()
    lot = await solde_devis.facturation(session, devis)
    apercu = lot.calculer(devis)
    if (apercu.empreinte if apercu else None) != req.solde_attendu:
        raise HTTPException(409, "Le devis ou ses acomptes ont changé. Vérifie le solde avant de convertir.")
    payment_terms = req.payment_terms
    payment_method = req.payment_method
    payment_days = _parse_payment_terms_days(payment_terms)
    late_penalty_rate = None  # Aucun taux particulier n'est convenu à la conversion.

    # 4. Creer la facture
    issue_date = _date_demission()
    echeance = _date_du_client(req.due_date, "Date d'échéance") if req.due_date else None
    due_date = echeance or issue_date + timedelta(days=payment_days)
    _verifier_l_echeance(issue_date, due_date)

    legal_mentions = generate_legal_mentions(
        late_penalty_rate=late_penalty_rate,
        due_date_str=due_date.strftime("%d/%m/%Y"),
        currency=devis.currency,
    )

    # Le rollback d'une reprise de numéro expire le devis chargé : ses valeurs
    # sont copiées avant l'insertion, et le devis est relu après.
    facture = {
        "contact_id": devis.contact_id,
        "client_name": devis.client_name,
        "client_company": devis.client_company,
        "client_email": devis.client_email,
        "client_phone": devis.client_phone,
        "client_address": devis.client_address,
        "client_billing_address": devis.client_billing_address,
        "service_date": devis.service_date,
        "purchase_order": devis.purchase_order,
        "document_type": "facture",
        "tva_applicable": devis.tva_applicable,
        "currency": devis.currency,
        "issue_date": issue_date,
        "due_date": due_date,
        "echeance_choisie": echeance is not None and req.echeance_choisie is not False,
        "status": "draft",
        "notes": devis.notes,
        "payment_terms": payment_terms,
        "payment_method": payment_method,
        "late_penalty_rate": late_penalty_rate,
        "legal_mentions": legal_mentions,
        "converted_from_id": devis.id,
    }
    lignes_devis = [_snapshot_de_ligne(line) for line in devis.lines]
    if apercu:
        facture["solde_devis"] = lot.lien(devis, apercu)
        lignes_devis.extend(ligne.model_dump() for ligne in apercu.deductions)

    new_invoice = await _inserer_piece(
        session, "facture", lambda numero: Invoice(invoice_number=numero, **facture)
    )
    invoice_number = new_invoice.invoice_number
    devis = await _get_invoice_with_lines(session, invoice_id)
    if devis is None:
        raise HTTPException(status_code=404, detail="Devis non trouvé après la reprise de numéro")

    # 5. Copier les lignes
    db_lines = []
    for ligne in lignes_devis:
        new_line = InvoiceLine(invoice_id=new_invoice.id, **ligne)
        session.add(new_line)
        db_lines.append(new_line)

    # 6. Calculer les totaux
    subtotal_ht, total_tax, total_ttc = _calculate_invoice_totals(db_lines)
    new_invoice.subtotal_ht = subtotal_ht
    new_invoice.total_tax = total_tax
    new_invoice.total_ttc = total_ttc
    new_invoice.updated_at = datetime.now(UTC)

    if apercu and (subtotal_ht, total_tax, total_ttc) != (apercu.subtotal_ht, apercu.total_tax, apercu.total_ttc):
        raise HTTPException(409, "Les centimes ne correspondent pas au solde présenté. Vérifie les pièces.")

    # 7. Marquer le devis comme converti
    devis.status = "converted"
    devis.updated_at = datetime.now(UTC)

    session.add(new_invoice)
    session.add(devis)
    await session.commit()

    # Recharger avec eager loading
    new_invoice = await _get_invoice_with_lines(session, new_invoice.id)

    logger.info(f"Devis {devis.invoice_number} converti en facture {invoice_number}")

    return _invoice_to_response(new_invoice)


@router.patch("/{invoice_id}/devis-status", response_model=InvoiceResponse)
async def update_devis_status(
    invoice_id: str,
    request: dict,
    session: AsyncSession = Depends(get_session),
):
    """
    Met a jour le statut d'un devis (accepte, refuse, expire).

    Statuts valides pour un devis : draft, sent, accepted, refused, expired, converted, cancelled.
    """
    new_status = request.get("status", "")
    valid_devis_statuses = STATUTS_DE_DEVIS

    if new_status not in valid_devis_statuses:
        raise HTTPException(
            status_code=400,
            detail=f"Statut invalide pour un devis. Valeurs acceptées : {', '.join(sorted(valid_devis_statuses))}",
        )

    await _verrouiller_emission(session)
    invoice = await _get_invoice_with_lines(session, invoice_id)
    if not invoice:
        raise HTTPException(status_code=404, detail="Devis non trouvé")

    if invoice.document_type != "devis":
        raise HTTPException(status_code=400, detail="Ce document n'est pas un devis")

    await solde_devis.proteger_devis(session, invoice)
    _dater_le_premier_envoi(invoice, new_status)
    invoice.status = new_status
    invoice.updated_at = datetime.now(UTC)

    session.add(invoice)
    await session.commit()

    invoice = await _get_invoice_with_lines(session, invoice.id)
    logger.info(f"Devis {invoice.invoice_number} : statut mis a jour -> {new_status}")

    return _invoice_to_response(invoice)


@router.post("/{invoice_id}/send")
async def send_invoice_by_email(
    invoice_id: str,
    session: AsyncSession = Depends(get_session),
):
    """
    Envoie la facture par email au contact.

    Nécessite:
    - Un compte email configuré (Phase 1 - Email)
    - Une facture avec un contact ayant un email
    """
    invoice = await _get_invoice_with_lines(session, invoice_id)

    if not invoice:
        raise HTTPException(status_code=404, detail="Pièce introuvable.")

    # Récupérer le contact
    contact = await session.get(Contact,invoice.contact_id)
    if not contact or not contact.email:
        raise HTTPException(status_code=400, detail="Le contact n’a pas d’adresse e-mail.")

    # Un appel direct ne remplace jamais l'accord sur le mail et le PDF dans le fil.
    raise HTTPException(
        status_code=501,
        detail="Dans la conversation, demande l’envoi de cette pièce pour vérifier le mail et le PDF avant de confirmer. "
        "Télécharge le PDF si tu préfères l’envoyer toi-même.",
    )
