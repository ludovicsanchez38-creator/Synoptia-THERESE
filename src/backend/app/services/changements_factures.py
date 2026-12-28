"""Modifier le brouillon désigné, à partir de ses prix en base. Aucune émission."""

from __future__ import annotations

import json
import re
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import TYPE_CHECKING, Any

from app.models.entities import Conversation, Invoice, InvoiceLine, Message, Project
from app.models.schemas import InvoiceLineRequest, PremierNumero, UpdateInvoiceRequest
from app.services import reglements
from app.services.memory_cards import normaliser
from app.services.origines_documentaires import noter_lecture
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import func
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from sqlmodel import col, select

if TYPE_CHECKING:
    from app.services.changements import _Carte

_OPERATION: dict[str, Any] = {
    "remise_pourcent": {"type": "number", "description": (
        "Brouillon de devis ou facture : 10 pour 10 % sur le tout, ou sur la seule ligne désignée. "
        "Ne recalcule aucun prix. Pour le dernier brouillon créé ou corrigé dans ce fil, cible=ce_brouillon.")},
    "ligne": {"type": "string", "description": "Libellé actuel de la ligne à changer, ou son rang à partir de 1."},
    "operation_ligne": {"type": "string", "enum": ["modifier", "ajouter", "retirer"]},
    "description": {"type": "string", "description": "Nouveau libellé de la ligne du brouillon."},
    "quantity": {"type": "number"},
    "unit_price_ht": {"type": "number"},
    "unit_price_ttc": {"type": "number", "description": "Au lieu du prix HT quand le prix est donné TTC."},
    "tva_rate": {"type": "number", "description": "Taux en pourcentage. Indispensable sur une ligne ajoutée avec TVA."},
}
_MENTIONS = {
    "due_date": "Échéance", "service_date": "Date de prestation ou de livraison",
    "purchase_order": "Bon de commande", "notes": "Notes",
}
PROPRIETES: dict[str, Any] = {
    "due_date": {"type": "string", "description": (
        "Nouvelle fin de validité d’un devis, même déjà envoyé, ou échéance d’une facture en brouillon, AAAA-MM-JJ. "
        "Ce champ seul suffit, sans réécrire les lignes.")},
    "service_date": {"type": "string", "description": "Date de prestation ou de livraison du brouillon, AAAA-MM-JJ."},
    "purchase_order": {"type": "string", "description": "Nouveau numéro du bon de commande du client."},
    "notes": {"type": "string", "description": "Texte complet des notes imprimées sur le brouillon après correction."},
    "premier_numero": {"type": "integer", "description": (
        "Avec quoi=facture et cible=numerotation, premier rang demandé en chiffres pour cette année, avant sa première émission.")},
    "remise_pourcent": _OPERATION["remise_pourcent"],
    "ligne": _OPERATION["ligne"],
    "operations": {
        "type": "array", "minItems": 1,
        "description": (
            "Tous les changements du même brouillon en un appel. Une entrée par ligne. "
            "Utilise les rangs ou libellés AVANT modification. Pour un retrait, seulement ligne et operation_ligne=retirer."),
        "items": {"type": "object", "properties": _OPERATION, "additionalProperties": False},
    },
}
_CHAMPS = {"description", "quantity", "unit_price_ht", "unit_price_ttc", "tva_rate"}
_CENTIME = Decimal("0.01")
#: Sur la carte d'un changement : les mails à préparer après elle (`mail_apres_brouillon`).
MAILS = "_mails_apres_changement"


def verifier_numero_demande(arguments: dict[str, Any], message: str) -> None:
    """Le dernier message fixe le départ. Ni un montant ni une ancienne référence ne le fixent."""
    from app.services.changements import Refus
    from app.services.civil_time import date_civile_paris
    from app.services.reglements import MONTANTS

    texte = " ".join(normaliser(message).split())
    rang = arguments.get("premier_numero")
    # Le choix est porté par la cible de l’outil. Vérifier la provenance du
    # rang sans imposer une tournure ni confondre le prix avec le numéro.
    if (arguments.get("quoi") != "facture" or arguments.get("cible") != "numerotation"
            or MONTANTS.search(texte) or re.search(r"[€$%]|\bfacture\s+\d+\s*\?", texte)):
        raise Refus("Indique le premier numéro voulu pour tes factures, par exemple « Commence mes factures au numéro 42 ».")
    if re.search(r"\b(?:pas|jamais|dernier|derniere)\b[^.!?;]*?\d", texte):
        raise Refus("Le numéro refusé ou déjà utilisé ne peut pas servir de départ. Précise le prochain numéro.")
    annee = date_civile_paris().year
    texte = texte.replace(f"fact-{annee}-", "")
    nombres = re.findall(r"[0-9]+", texte)
    # Le rang et l’année peuvent être donnés dans les deux ordres.
    if len(nombres) == 2 and str(annee) in nombres and not re.search(r"\d[.,/]\d", texte):
        nombres.remove(str(annee))
    if (type(rang) is not int or len(nombres) != 1 or len(nombres[0]) > 9 or int(nombres[0]) != rang
            or re.search(r"[-+]\s*\d", texte)):
        raise Refus("Précise un seul numéro de départ en chiffres pour cette année, sans le numéro précédent.")


def refus_de_double(arguments: dict[str, Any]) -> str | None:
    """Le choix du premier numéro ne crée jamais de pièce. Les champs le disent, pas la phrase :
    « les factures du début du mois » n'a rien à voir avec la numérotation."""
    if arguments.get("document_type") not in ("devis", "facture"):
        return None
    if "premier_numero" in arguments or "invoice_number" in arguments:
        return ("Le premier numéro se choisit avant la première émission de chaque année. Aucune pièce créée. Pour un choix explicite, "
                "utilise modifier_ou_annuler, geste=modifier, quoi=facture, cible=numerotation, premier_numero en chiffres.")
    return None


async def verifier_brouillon_distinct(session: AsyncSession, arguments: dict[str, Any]) -> None:
    """Comparer le travail déjà chiffré, même si les prix ou l’ordre des lignes ont changé."""
    from app.services.changements import Refus

    client = arguments.get("contact_id")
    genre = arguments.get("document_type")
    if not client or genre not in ("devis", "facture") or arguments.get("devis_origine") or arguments.get("acompte_sur"):
        return
    requete = select(Invoice).where(
        Invoice.contact_id == client, Invoice.document_type == genre, Invoice.status == "draft",
        col(Invoice.converted_from_id).is_(None), col(Invoice.acompte_sur_id).is_(None),
        col(Invoice.solde_devis).is_(None),
    ).options(selectinload(Invoice.lines))

    def libelle(texte: str) -> str:
        return " ".join(normaliser(texte).split())

    lignes = sorted(libelle(ligne["description"]) for ligne in arguments["lines"])
    for piece in (await session.execute(requete)).scalars():
        if piece.purchase_order and arguments.get("purchase_order") and piece.purchase_order != arguments["purchase_order"]:
            continue
        if piece.service_date and arguments.get("service_date") and piece.service_date.date().isoformat() != arguments["service_date"]:
            continue
        if lignes == sorted(libelle(ligne.description) for ligne in piece.lines):
            raise Refus(
                "Un brouillon du même type existe pour ce client avec les mêmes prestations. Pour le corriger, utilise "
                "modifier_ou_annuler avec sa référence ou ce_brouillon pour celui du fil. Pour une remise, donne remise_pourcent. "
                "Seulement si la personne demande une pièce distincte, rappelle create_invoice avec piece_distincte=true."
            )


def repere_du_recu(resultat: str) -> str | None:
    """Le reçu garde localement la pièce créée, même sans numéro définitif."""
    try:
        recu = json.loads(resultat)
    except (ValueError, TypeError):
        return None
    if isinstance(recu, dict) and recu.get("success") is True and isinstance(recu.get("invoice_id"), str):
        return json.dumps({"brouillon_id": recu["invoice_id"]})
    return None


async def _piece_du_fil(session: AsyncSession, fil: str | None) -> str:
    from app.routers.chat import MODELE_RECU_CONFIRME
    from app.services.changements import Refus

    if fil:
        recus = await session.execute(select(Message.extra_data).where(
            Message.conversation_id == fil, Message.role == "assistant", Message.model == MODELE_RECU_CONFIRME,
            col(Message.extra_data).is_not(None),
        ).order_by(col(Message.created_at).desc()))
        for extra in recus.scalars():
            try:
                donnees = json.loads(extra or "{}")
            except ValueError:
                continue
            if isinstance(donnees, dict) and isinstance(donnees.get("brouillon_id"), str):
                return str(donnees["brouillon_id"])
    raise Refus("Aucun brouillon créé ou corrigé dans ce fil. Retrouve la pièce avec search_invoices ou demande sa référence.")


def _est_un_brouillon(piece: Invoice) -> bool:
    return piece.status == "draft" and piece.sent_at is None and piece.payment_date is None


def _verifier_brouillon(piece: Invoice, *, lignes: bool = True) -> None:
    """Sans toucher aux lignes, une échéance ou une note se corrige aussi sur un solde, et la validité sur un devis déjà envoyé."""
    from app.services.changements import Refus

    if _est_un_brouillon(piece):
        if piece.solde_devis and lignes:
            raise Refus("Les lignes de ce solde reprennent le devis et ses acomptes. Retire le brouillon de solde avant de corriger le devis.")
        return
    if piece.document_type == "facture" and (piece.status != "cancelled" or piece.sent_at):
        raise Refus("Cette facture est déjà émise. Elle ne se modifie plus. Pour la corriger, prépare un avoir.")
    if piece.document_type == "devis" and piece.status in ("draft", "sent", "accepted"):
        if not lignes:
            return
        raise Refus("Ce devis n’est plus un brouillon. Ses lignes se corrigent dans Devis et factures, puis il faut le renvoyer. Rien n’a changé.")
    raise Refus("Cette pièce est annulée, refusée, expirée ou déjà convertie. Vérifie son statut dans Devis et factures. Rien n’a changé.")


async def _client(session: AsyncSession, projet: str | None, fil: str | None) -> str | None:
    """La cloison est vérifiée aussi au clic, après une éventuelle réaffectation du dossier."""
    from app.services.changements import Refus

    if fil:
        conversation = await session.get(Conversation, fil, populate_existing=True)
        if not conversation or conversation.project_id != projet:
            raise Refus("Le dossier de cette conversation a changé ou est introuvable. Rien n’a été fait.")
    if not projet:
        return None
    dossier = await session.get(Project, projet, populate_existing=True)
    if not dossier or not isinstance(dossier.contact_id, str) or not dossier.contact_id:
        raise Refus("Ce dossier n’est rattaché à aucun client. Aucune pièce accessible.")
    return dossier.contact_id


async def _retrouver(
    arguments: dict[str, Any], session: AsyncSession, client: str | None, fil: str | None, *, paiement: bool = False,
    statuts: tuple[str, ...] = reglements.OUVERTES,
) -> Invoice:
    from app.services import changements, releve_facturation
    from app.services.civilite_contact import retirer_civilite

    cible = str(arguments.get("cible") or "").strip()
    quoi = arguments["quoi"]
    requete = select(Invoice).where(Invoice.document_type == quoi)
    if client:
        requete = requete.where(Invoice.contact_id == client)
    if cible == "ce_brouillon":
        requete = requete.where(Invoice.id == await _piece_du_fil(session, fil))
    else:
        requete = requete.where((Invoice.id == cible) | (func.upper(Invoice.invoice_number) == cible.upper()))
    candidates = list((await session.execute(requete.limit(2))).scalars())
    if not candidates and cible and cible != "ce_brouillon" and not re.search(r"(?i)^(?:dev|fact|prov)-|^\d+$", cible):
        # Aucune référence partielle : DEV-2026-01 ne doit jamais désigner DEV-2026-010.
        nom = re.sub(r"\b(?:brouillon|devis|facture|le|la|de|du|pour)\b", " ", normaliser(cible))
        mots = set(re.findall(r"\w+", retirer_civilite(" ".join(nom.split()))))
        pieces = select(Invoice).where(Invoice.document_type == quoi).options(selectinload(Invoice.contact))
        if client:
            pieces = pieces.where(Invoice.contact_id == client)
        if paiement:
            pieces = pieces.where(col(Invoice.status).in_(statuts))
        if mots:
            for piece in (await session.execute(pieces)).scalars():
                if paiement and statuts == reglements.OUVERTES and reglements.soldee_par_avoir(piece):
                    continue  # Plus rien n'y est dû : elle ne rend pas « Zoé m'a payé » ambigu.
                client_facture = normaliser(releve_facturation.nom_du_client(piece, piece.contact))
                if mots <= set(re.findall(r"\w+", client_facture)):
                    candidates.append(piece)
                    if len(candidates) > 1:
                        break
    if len(candidates) > 1:
        if paiement:
            raise changements.Refus("Plusieurs factures correspondent. Demande laquelle régler avant de préparer la carte.")
        raise changements.Refus("Plusieurs pièces correspondent. Retrouve les références avec search_invoices "
                                "et demande laquelle modifier. Ne crée aucun double.")
    trouvee = next(iter(candidates), None)
    if trouvee is None:
        raise changements.Refus("Pièce introuvable. Vérifie le client et la référence exacte avec search_invoices, sans rien créer.")
    noter_lecture("invoice", [trouvee.id])
    if not paiement:
        _verifier_brouillon(trouvee, lignes=bool(arguments.keys() & {"operations", *_OPERATION}))
    await session.refresh(trouvee, ["lines", "contact"])
    return trouvee


def _nombre(valeur: Decimal | float) -> str:
    return f"{Decimal(str(valeur)).normalize():f}".replace(".", ",")


def _montant(valeur: float | Decimal, piece: Invoice) -> str:
    from app.services.brouillon_facture import _euros

    montant: str = _euros(Decimal(str(valeur)), piece.currency)
    return montant


def _resume(piece: Invoice, lignes: list[InvoiceLine]) -> str:
    from app.routers.invoices import _calculate_invoice_totals

    ht, taxe, ttc = _calculate_invoice_totals(lignes)
    texte = (f"{_montant(ttc, piece)} TTC ({_montant(ht, piece)} HT, TVA {_montant(taxe, piece)})"
             if piece.tva_applicable else f"{_montant(ttc, piece)} sans TVA")
    for ligne in lignes:
        taux = f", TVA {_nombre(ligne.tva_rate)} %" if piece.tva_applicable else ""
        prix = _montant(ligne.unit_price_ht, piece)
        if round(ligne.unit_price_ht, 2) != ligne.unit_price_ht:
            prix = f"{_nombre(ligne.unit_price_ht)} {'€' if piece.currency == 'EUR' else piece.currency}"
        nature = " HT" if piece.tva_applicable else ""
        texte += f"\n{ligne.description}, {_nombre(ligne.quantity)} × {prix}{nature}{taux} : {_montant(ligne.total_ttc, piece)}"
    return texte


def _rangs(lignes: list[InvoiceLine], cible: Any) -> list[int]:
    from app.services.changements import Refus

    if cible is None:
        return list(range(len(lignes)))
    nom = normaliser(str(cible).strip())
    indices = [i for i, ligne in enumerate(lignes) if nom == normaliser(ligne.description.strip()) or nom == str(i + 1)]
    if not indices and nom and not nom.isdigit():
        mots = set(re.findall(r"\w+", nom))
        indices = [i for i, ligne in enumerate(lignes) if mots and mots <= set(re.findall(r"\w+", normaliser(ligne.description)))]
    if len(indices) != 1:
        raise Refus("La ligne à modifier est introuvable ou ambiguë. Vérifie son libellé ou son rang avec search_invoices.")
    return indices


def _remiser(piece: Invoice, lignes: list[InvoiceLineRequest], rangs: list[int], brut: Any) -> None:
    from app.routers.invoices import DECIMALES_D_UN_PRIX_SAISI, _montants_de_ligne
    from app.services.brouillon_facture import _prix_marque, repartir_au_centime
    from app.services.changements import Refus

    texte = str(brut).strip().removesuffix("%").strip().replace(",", ".")
    if not re.fullmatch(r"\d{1,3}(?:\.\d{1,6})?", texte) or not 0 < (taux := Decimal(texte)) <= 100:
        raise Refus("La remise (remise_pourcent) doit être un pourcentage positif de 100 % au maximum.")
    montants = {i: _montants_de_ligne(lignes[i], piece.tva_applicable) for i in rangs}
    visees = [i for i in rangs if montants[i][1] > 0]
    # Les prix convertis d'un TTC gardent plus de quatre décimales (même règle que le formulaire).
    ttc = piece.tva_applicable and all(round(lignes[i].unit_price_ht, DECIMALES_D_UN_PRIX_SAISI) != lignes[i].unit_price_ht for i in visees)
    bases = [Decimal(str(montants[i][int(ttc)])) for i in visees]
    montant = (sum(bases, Decimal(0)) * taux / 100).quantize(_CENTIME, ROUND_HALF_UP)
    if not montant:
        raise Refus("Cette remise est inférieure à un centime. Le brouillon reste inchangé.")
    nature = (" TTC" if ttc else " HT") if piece.tva_applicable else ""
    for i, avant, part in zip(visees, bases, repartir_au_centime(montant, bases), strict=True):
        if not part:
            continue
        ligne = lignes[i]
        prix = (avant - part) / Decimal(str(ligne.quantity))
        if ttc:
            prix /= 1 + Decimal(str(ligne.tva_rate)) / 100
        ligne.unit_price_ht = float(_prix_marque({"unit_price_ht": prix, "_du_ttc": ttc}))
        if Decimal(str(_montants_de_ligne(ligne, piece.tva_applicable)[int(ttc)])) != avant - part:
            raise Refus("Cette remise ne tombe pas au centime avec cette quantité. Vérifie la ligne avant de la modifier.")
        ligne.description += f" ({_montant(avant, piece)}{nature}, remise {_nombre(taux)} % : -{_montant(part, piece)})"


def verifier_champs(inconnus: set[str], ou: str) -> None:
    from app.services.changements import Refus

    if inconnus:
        champs = ", ".join(sorted(inconnus))
        raise Refus(f"Champs non traités {ou} : {champs}. Aucune modification. Reprends la demande avec les champs prévus.")


def _mentions(arguments: dict[str, Any]) -> dict[str, str]:
    """Les champs de la pièce restent séparés de ses opérations de lignes."""
    from app.services.changements import Refus
    from app.services.iban import IBAN_DU_PROFIL, compte_dans_le_texte

    resultat: dict[str, str] = {}
    for cle in ("date", *_MENTIONS):
        if cle not in arguments or (cle == "due_date" and arguments.get("echeance_choisie") is False):
            continue  # Une échéance tirée de la note se recalcule avec elle, elle n'a pas été demandée.
        valeur = arguments[cle]
        if not isinstance(valeur, str) or not (valeur := valeur.strip()):
            raise Refus(f"Le champ {cle} est vide ou illisible. Précise la valeur à inscrire sur le brouillon.")
        if cle in ("date", "due_date", "service_date"):
            try:
                if date.fromisoformat(valeur).isoformat() != valeur:
                    raise ValueError
            except ValueError:
                raise Refus(f"Date invalide pour {cle}. Indique une date au format AAAA-MM-JJ.") from None
        elif compte_dans_le_texte(valeur):
            raise Refus(f"Champ {cle}. {IBAN_DU_PROFIL}")
        champ = "due_date" if cle == "date" else cle
        if champ in resultat and resultat[champ] != valeur:
            raise Refus("Les champs date et due_date se contredisent. Indique une seule date.")
        resultat[champ] = valeur
    return resultat


def _apercus(piece: Invoice, demande: UpdateInvoiceRequest) -> tuple[str, str]:
    """Même lecture en préparation et sous verrou au clic, sans toucher à la pièce."""
    from app.routers import invoices
    from app.services.changements import Refus

    devis = piece.document_type == "devis"
    if demande.due_date is not None:
        echeance = invoices._date_du_client(demande.due_date, "Date d’échéance")
        try:
            if devis:
                invoices._validite_du_devis(piece.issue_date, echeance, None)
            else:
                invoices._verifier_l_echeance(piece.issue_date, echeance)
        except HTTPException as erreur:
            raise Refus(f"Champ due_date. {erreur.detail}") from erreur

    avant, apres = [], []
    for champ, libelle in _MENTIONS.items():
        voulu = getattr(demande, champ)
        if voulu is None:
            continue
        actuel = getattr(piece, champ)
        if champ == "due_date" and devis:
            libelle = "Fin de validité"
        if champ in ("due_date", "service_date"):
            actuel = actuel.strftime("%d/%m/%Y") if actuel else None
            voulu = date.fromisoformat(voulu).strftime("%d/%m/%Y")
        else:
            actuel = f"« {actuel} »" if actuel else None
            voulu = f"« {voulu} »"
        avant.append(f"{libelle} : {actuel or 'non renseigné'}")
        apres.append(f"{libelle} : {voulu}")
    if demande.lines:
        avant.append(_resume(piece, piece.lines))
        apres.append(_resume(piece, invoices._lignes_calculees(piece, demande.lines)))
    return "\n".join(avant), "\n".join(apres)


def operations(arguments: dict[str, Any]) -> list[dict[str, Any]]:
    """Accepte aussi les anciens appels qui ne désignaient qu'une ligne."""
    from app.services.changements import Refus

    verifier_champs(arguments.keys() - {"geste", "quoi", "cible", "date", "operations", *_MENTIONS, *_OPERATION},
                    "sur le brouillon")
    simple = {k: v for k, v in arguments.items() if k in _OPERATION}
    if not simple and "operations" not in arguments and arguments.keys() & {"date", *_MENTIONS}:
        return []
    lot = arguments.get("operations", [simple])
    if "operations" in arguments and simple:
        verifier_champs(set(simple), "en dehors de la liste operations")
    if not isinstance(lot, list) or not lot or any(not isinstance(op, dict) or not op for op in lot):
        raise Refus("Regroupe tous les changements du brouillon dans operations, avec une entrée par ligne.")
    for op in lot:
        verifier_champs(op.keys() - _OPERATION.keys(), "dans operations")
        for cle, valeur in op.items():
            if cle != "remise_pourcent" and (valeur is None or isinstance(valeur, bool)):
                raise Refus(f"Valeur invalide pour {cle} dans operations. Vérifie la ligne avant de reprendre.")
    return lot


def _nouvelle_ligne(piece: Invoice, ligne: dict[str, Any], valeurs: dict[str, Any]) -> InvoiceLineRequest:
    from app.services.brouillon_facture import _lire_les_lignes, _prix_marque
    from app.services.changements import Refus

    if "description" in valeurs and not isinstance(valeurs["description"], str):
        raise Refus("Indique le nouveau libellé de la ligne en toutes lettres.")
    if "unit_price_ttc" in valeurs:
        if "unit_price_ht" in valeurs:
            raise Refus("Indique un seul prix, HT ou TTC.")
        ligne.pop("unit_price_ht", None)
        if valeurs["unit_price_ttc"] == 0:
            valeurs["unit_price_ht"] = 0
    if not piece.tva_applicable:
        if valeurs.get("tva_rate", 0) != 0:
            raise Refus("Ce brouillon est sans TVA. Aucun taux ne peut y être ajouté.")
        valeurs["tva_rate"] = 0
    lues, motif = _lire_les_lignes([ligne | valeurs])
    if motif:
        raise Refus(motif)
    return InvoiceLineRequest.model_validate({**lues[0], "unit_price_ht": _prix_marque(lues[0])})


def _corriger(piece: Invoice, lot: list[dict[str, Any]]) -> list[InvoiceLineRequest]:
    """Les rangs sont toujours ceux de la pièce initiale. La remise vient en dernier."""
    from app.services.changements import Contradiction, Refus

    lignes = [InvoiceLineRequest.model_validate(ligne, from_attributes=True) for ligne in piece.lines]
    retraits: set[int] = set()
    modifications: dict[int, dict[str, Any]] = {}
    remises: dict[int | None, Any] = {}
    conflit = "Deux changements se contredisent sur la même ligne. Vérifie le brouillon et regroupe les corrections."
    for op in lot:
        action = op.get("operation_ligne", "modifier")
        valeurs = {cle: op[cle] for cle in _CHAMPS if op.get(cle) is not None}
        if "remise_pourcent" in op:
            if valeurs or action != "modifier":
                raise Refus("Pour une remise, indique seulement remise_pourcent et éventuellement la ligne, sans recalculer les prix.")
            cible = _rangs(piece.lines, op["ligne"])[0] if op.get("ligne") is not None else None
            if cible in remises or (remises and (cible is None or None in remises)):
                raise Refus("Deux remises sur la même ligne. Précise une seule remise.")
            remises[cible] = op["remise_pourcent"]
            continue
        if action == "ajouter":
            if "ligne" in op or ("tva_rate" not in valeurs and piece.tva_applicable):
                raise Refus("Pour ajouter, donne le libellé, la quantité, le prix et le taux de TVA sans désigner une ligne existante.")
            lignes.append(_nouvelle_ligne(piece, {}, valeurs))
            continue
        rangs = _rangs(piece.lines, op.get("ligne"))
        if len(rangs) != 1:
            raise Refus("Indique la ligne à changer par son libellé ou son rang.")
        rang = rangs[0]
        if action == "retirer":
            if valeurs or rang in modifications:
                raise Contradiction(conflit)
            retraits.add(rang)
        elif action == "modifier" and valeurs:
            changements = modifications.setdefault(rang, {})
            if rang in retraits or any(cle in changements and changements[cle] != v for cle, v in valeurs.items()):
                raise Contradiction(conflit)
            changements.update(valeurs)
        else:
            raise Refus("Indique la ligne à ajouter, à modifier ou à retirer et ce qui change.")

    if len(retraits) == len(lignes):
        raise Refus("Il doit rester au moins une ligne.")
    if retraits.intersection(remises):
        raise Contradiction(conflit)
    for i, ligne in enumerate(lignes):
        if i not in retraits and (i in modifications or i in remises or None in remises):
            if re.search(r"\b(?:remise|rabais|ristourne|reduction)\b.*: *-", normaliser(ligne.description)):
                raise Refus("Une ligne porte déjà une remise. Pour la remplacer, ouvre le brouillon dans Devis et factures "
                            "et corrige ensemble son libellé et son prix. Aucun changement.")
    for i, valeurs in modifications.items():
        lignes[i] = _nouvelle_ligne(piece, lignes[i].model_dump(), valeurs)
    gardees = [i for i in range(len(lignes)) if i not in retraits]
    for cible, taux in remises.items():
        _remiser(piece, lignes, gardees if cible is None else [cible], taux)
    return [lignes[i] for i in gardees]


def est_correction(arguments: dict[str, Any]) -> bool:
    return arguments.get("quoi") in ("devis", "facture") and "premier_numero" not in arguments


def texte_venu_d_ailleurs(arguments: dict[str, Any], message: str) -> bool:
    """Une description imbriquée garde la même protection documentaire qu'une ligne seule."""
    from app.services import changements

    if changements.texte_venu_d_ailleurs(arguments, message):
        return True
    if est_correction(arguments) and any(
        changements.texte_venu_d_ailleurs({"geste": "modifier", "description": arguments.get(champ)}, message)
        for champ in ("notes", "purchase_order")
    ):
        return True
    lot = arguments.get("operations")
    return est_correction(arguments) and isinstance(lot, list) and any(
        changements.texte_venu_d_ailleurs({"geste": "modifier", "description": op.get("description")}, message)
        for op in lot if isinstance(op, dict)
    )


class CorrectionsDuTour:
    """Une seule carte par élément changé, publiée une fois la réponse finie, jamais entre deux appels.

    Un second appel la complète, et un mail de la même réponse peut en dépendre."""

    RESTE = "La correction déjà préparée pour ce brouillon reste sur sa carte. Reprends seulement celle-ci."
    RETIREE = "Plus aucune correction n’est préparée pour ce brouillon. Redonne-les toutes, avec une seule valeur chacune."
    INCOMPLETE = "Une autre correction demandée n’a pas pu être préparée. Elle n’est pas sur cette carte."
    DEJA = "Ce changement attend DÉJÀ la validation de l'utilisateur sur sa carte. Ne le redemande pas."
    APRES = "Un autre changement de cette facture attend sa carte. Celui-ci n’est pas préparé : dis-le, et propose-le après cet accord."

    def __init__(self) -> None:
        self.cartes: dict[str, dict[str, Any]] = {}
        self.paiements: dict[str, dict[str, Any]] = {}
        #: Fiche, tâche, rappel, rendez-vous, projet, premier numéro : par genre, élément et geste.
        self.autres: dict[tuple[str, str, str], dict[str, Any]] = {}
        self._lots: dict[str, list[dict[str, Any]]] = {}
        self._demandes: dict[tuple[str, str, str], dict[str, Any]] = {}

    def par_piece(self) -> dict[str, dict[str, Any]]:
        """Les cartes de cette réponse qui changent une pièce, une par pièce : un brouillon se corrige, une facture émise se règle."""
        return {**self.cartes, **self.paiements}

    def adresses(self) -> dict[str, dict[str, Any]]:
        """Les cartes de cette réponse qui changent l'adresse mail d'un client, par contact."""
        return {identifiant: carte for (quoi, identifiant, _), carte in self.autres.items()
                if quoi == "contact" and "email" in (carte.get("_valeurs") or {})}

    def garder(self, carte: dict[str, Any]) -> None:
        """La carte réunie remplace la première, avec les mails qui attendaient déjà derrière elle."""
        cible = carte["_cible"]
        if cible["quoi"] == "paiement":
            avant, self.paiements[cible["id"]] = self.paiements.get(cible["id"]), carte
        elif cible["quoi"] in ("devis", "facture") and cible["id"] != "numerotation":
            avant, self.cartes[cible["id"]] = self.cartes.get(cible["id"]), carte
        else:
            cle = cible["quoi"], cible["id"], carte["geste"]
            avant, self.autres[cle] = self.autres.get(cle), carte
        if avant is not None and avant.get(MAILS):
            carte[MAILS] = avant[MAILS]

    def a_montrer(self) -> list[dict[str, Any]]:
        """Dans l'ordre où elles s'acceptent : la fiche du client, ses pièces, puis le reste."""
        fiches = [carte for (quoi, _, _), carte in self.autres.items() if quoi == "contact"]
        reste = [carte for (quoi, _, _), carte in self.autres.items() if quoi != "contact"]
        toutes = [*fiches, *self.cartes.values(), *self.paiements.values(), *reste]
        self.cartes, self.paiements, self.autres = {}, {}, {}
        return toutes

    async def changer(
        self, arguments: dict[str, Any], session: AsyncSession, fil: str, scope: str | None, projet: str | None,
    ) -> dict[str, Any]:
        """Tout changement hors brouillon. « Son téléphone et son mail ont changé », en deux appels : une carte porte les deux."""
        from app.services import changements

        carte: dict[str, Any] = await changements.preparer(arguments, session, fil, scope, projet)
        cible = carte["_cible"]
        cle = cible["quoi"], cible["id"], carte["geste"]
        deja = self.paiements.get(cible["id"]) if cible["quoi"] == "paiement" else self.autres.get(cle)
        if deja is None:
            self._demandes[cle] = dict(arguments)
            return carte
        if cible["quoi"] == "paiement":
            raise changements.Refus(self.refus_du_second(carte, deja))
        # Chaque séance d'une série a son propre changement.
        if carte["geste"] != "modifier" or deja["_cible"].get("debut") != cible.get("debut"):
            raise changements.Refus(self.DEJA)
        premiers = self._demandes[cle]
        neufs = {champ: v for champ, v in arguments.items()
                 if v not in (None, "") and champ not in ("quoi", "geste", "cible", "moment_actuel") and premiers.get(champ) != v}
        if not neufs:
            raise changements.Refus(self.DEJA)
        if double := next((champ for champ in neufs if premiers.get(champ) not in (None, "")), None):
            deja["a_savoir"] = " ".join(filter(None, (deja.get("a_savoir"), self.INCOMPLETE)))
            raise changements.Refus(f"Deux valeurs différentes pour {double}. La carte garde la première. Demande laquelle est la bonne.")
        fusion = {**premiers, **neufs}
        carte = await changements.preparer(fusion, session, fil, scope, projet)
        self._demandes[cle] = fusion
        return carte

    def refus_du_second(self, carte: dict[str, Any], deja: dict[str, Any]) -> str:
        """Le même appel redit est déjà sur sa carte. Deux paiements, ou un retrait et un paiement, se suivent : l'un change ce que
        l'autre lit, et le second n'est sur aucune carte."""
        def demande(c: dict[str, Any]) -> tuple[Any, Any]:
            return c["geste"], (c.get("_valeurs") or {}).get("demande")

        return self.DEJA if demande(carte) == demande(deja) else self.APRES

    async def preparer(
        self, arguments: dict[str, Any], session: AsyncSession, fil: str, scope: str | None, projet: str | None,
    ) -> dict[str, Any]:
        from app.services import changements

        if not self.cartes:
            return await self._composer(arguments, None, session, fil, scope, projet)
        if scope == "project" and not projet:
            raise changements.Refus("Dossier introuvable. Aucune pièce accessible.")
        # La référence, le nom du client et ce_brouillon peuvent désigner la même pièce.
        client = await _client(session, projet if scope == "project" else None, fil)
        piece = await _retrouver(arguments, session, client, fil)
        precedent = self.cartes.get(piece.id)
        try:
            return await self._composer(arguments, piece if precedent else None, session, fil, scope, projet)
        except changements.Refus as refus:
            if precedent is None:
                raise
            if isinstance(refus, changements.Contradiction):
                del self.cartes[piece.id]
                raise changements.Refus(f"{refus} {self.RETIREE}") from refus
            # La première correction a déjà été dite préparée : elle reste, et sa carte dit ce qui manque.
            if self.INCOMPLETE not in precedent.get("a_savoir", ""):
                precedent["a_savoir"] = " ".join(filter(None, (precedent.get("a_savoir"), self.INCOMPLETE)))
            raise changements.Refus(f"{refus} {self.RESTE}") from refus

    async def _composer(
        self, arguments: dict[str, Any], piece: Invoice | None, session: AsyncSession, fil: str, scope: str | None, projet: str | None,
    ) -> dict[str, Any]:
        """La carte de toutes les corrections de cette pièce, celle-ci comprise."""
        from app.services import changements

        lot = operations(arguments)
        precedent = self.cartes[piece.id] if piece else None
        if piece and precedent:
            ancien = self._lots[piece.id]
            lot = [*ancien, *(op for op in lot if op not in ancien)]
            mentions = _mentions(precedent["_valeurs"])
            for champ, valeur in _mentions(arguments).items():
                if champ in mentions and mentions[champ] != valeur:
                    raise changements.Contradiction(f"Deux valeurs différentes pour {champ}. Vérifie le brouillon avant de reprendre.")
                mentions[champ] = valeur
            arguments = {"geste": arguments.get("geste"), "quoi": arguments["quoi"], "cible": piece.id, **mentions}
            if lot:
                arguments["operations"] = lot
            if _apercus(piece, UpdateInvoiceRequest.model_validate(precedent["_valeurs"]))[0] != precedent["avant"]:
                raise changements.Refus("Le brouillon a changé entre les deux corrections. Vérifie ses lignes avant de reprendre.")
        carte: dict[str, Any] = await changements.preparer(arguments, session, fil, scope, projet)
        if precedent and precedent["_cible"] != carte["_cible"]:
            raise changements.Refus("Le brouillon a changé entre les deux corrections. Vérifie ses lignes avant de reprendre.")
        self._lots[carte["_cible"]["id"]] = lot
        return carte


async def _verifier_le_lien_au_devis(piece: Invoice, lignes: list[InvoiceLineRequest], session: AsyncSession) -> None:
    """Le contrôle du clic, fait avant la carte, même pour une simple note : une carte affichée s'exécute."""
    from app.routers import invoices
    from app.services.changements import Refus
    from app.services.solde_devis import verifier_facture

    if not (piece.acompte_sur_id or piece.solde_devis):
        return
    visee = piece
    if lignes:
        visee = Invoice(**piece.model_dump())
        visee.lines = invoices._lignes_calculees(visee, lignes)
        visee.subtotal_ht, visee.total_tax, visee.total_ttc = invoices._calculate_invoice_totals(visee.lines)
    try:
        await verifier_facture(session, visee)
    except HTTPException as erreur:
        raise Refus(str(erreur.detail)) from erreur


async def preparer(arguments: dict[str, Any], geste: str, session: AsyncSession, perimetre: Any) -> _Carte:
    from app.routers import invoices
    from app.services.brouillon_facture import delai_dit, verifier_taux_repris
    from app.services.changements import Refus, _Carte
    from app.services.releve_facturation import nom_du_client

    if "premier_numero" in arguments:
        if perimetre.scope == "project":
            raise Refus("Le numéro de départ concerne tous les clients. Ouvre Devis et factures hors de ce dossier.")
        verifier_champs(arguments.keys() - {"quoi", "geste", "cible", "premier_numero"}, "pour le premier numéro")
        if arguments.get("quoi") != "facture" or arguments.get("cible") != "numerotation":
            raise Refus("Choisis seulement le premier numéro de facture, sans modifier de brouillon.")
        serie = await invoices.numerotation(session)
        try:
            choix = PremierNumero(annee=serie["annee"], rang=arguments["premier_numero"])
            numero = invoices.verifier_premier_numero(choix, serie)
        except ValidationError as erreur:
            raise Refus("Indique un numéro de départ entier de 1 à 9 chiffres.") from erreur
        except HTTPException as erreur:
            raise Refus(str(erreur.detail)) from erreur
        return _Carte(
            "Premier numéro de facture", {"id": "numerotation", "fil": perimetre.conversation_id},
            avant=serie["prochain"], apres=numero, valeurs=choix.model_dump(),
            a_savoir=[f"Choix définitif pour {choix.annee}. Aucune facture ne sera émise.",
                      "Les avoirs suivent la même série. Les devis gardent la leur."],
        )

    projet = perimetre.scope_id if perimetre.scope == "project" else None
    if perimetre.scope == "project" and not projet:
        raise Refus("Dossier introuvable. Aucune pièce accessible.")
    fil = perimetre.conversation_id
    client = await _client(session, projet, fil)
    piece = await _retrouver(arguments, session, client, fil)
    numero = "" if invoices._numero_provisoire(piece.invoice_number) else f" {piece.invoice_number}"
    genre = f"Brouillon de {piece.document_type}" if _est_un_brouillon(piece) else "Devis"
    nom = f"{genre}{numero} pour {nom_du_client(piece, piece.contact)}"
    cible = {"id": piece.id, "version": piece.updated_at.isoformat(), "projet": projet, "fil": fil}
    lot = operations(arguments)
    valeurs: dict[str, Any] = _mentions(arguments)
    try:
        lignes = _corriger(piece, lot) if lot else []
    except (ValidationError, ArithmeticError, ValueError) as erreur:
        raise Refus("Vérifie la quantité, le prix et le taux de TVA. Aucun montant négatif n’est accepté.") from erreur
    if piece.tva_applicable:
        for ligne in lignes:
            verifier_taux_repris(ligne.tva_rate, ligne.description)
    # Une ligne simplement redite ne doit pas recréer les lignes de la pièce.
    if lignes and (not valeurs or lignes != [InvoiceLineRequest.model_validate(ligne, from_attributes=True) for ligne in piece.lines]):
        valeurs["lines"] = [ligne.model_dump() for ligne in lignes]
    await _verifier_le_lien_au_devis(piece, lignes if "lines" in valeurs else [], session)
    avis = []
    if piece.document_type == "facture" and "notes" in valeurs and "due_date" not in valeurs and (delai := delai_dit(valeurs["notes"])) is not None:
        # « Paiement à réception » au-dessus d'une échéance à trente jours : le papier dirait deux choses.
        echeance = piece.issue_date + timedelta(days=delai)
        if echeance.date() != piece.due_date.date():
            valeurs |= {"due_date": echeance.date().isoformat(), "echeance_choisie": False}
            avis.append("L’échéance suit ta note.")
    if not _est_un_brouillon(piece):
        avis.append("Ce devis a déjà été envoyé : renvoie-le pour que ton client ait la bonne version.")
    avant, apres = _apercus(piece, UpdateInvoiceRequest.model_validate(valeurs))
    return _Carte(nom, cible, avant=avant, apres=apres, valeurs=valeurs, a_savoir=avis)


async def faire(geste: str, cible: dict[str, Any], valeurs: dict[str, Any], carte: dict[str, Any], session: AsyncSession) -> str:
    from app.routers import invoices
    from app.services.changements import _A_CHANGE, Refus

    if cible.get("id") == "numerotation" and cible.get("quoi") == "facture":
        choix = PremierNumero.model_validate(valeurs)
        if carte.get("apres") != f"FACT-{choix.annee}-{choix.rang:03d}":
            raise Refus("Le numéro de départ a changé. Vérifie une nouvelle carte.")
        async with invoices.reservation_de_carte(session):
            await _client(session, None, cible["fil"])
            await invoices._fixer_premier_numero(choix, session)
        return f"Premier numéro de facture fixé à {carte['apres']}. Aucune facture émise."

    async with invoices.reservation_de_carte(session):
        client = await _client(session, cible["projet"], cible["fil"])
        piece = (await session.execute(select(Invoice).where(Invoice.id == cible["id"])
                 .options(selectinload(Invoice.lines)).execution_options(populate_existing=True))).scalar_one_or_none()
        if not piece or (client and client != piece.contact_id) or piece.document_type != cible["quoi"]:
            raise Refus("Ce brouillon n’est plus accessible. Rien n’a été fait.")
        _verifier_brouillon(piece, lignes="lines" in valeurs)
        verifier_champs(valeurs.keys() - {"lines", "echeance_choisie", *_MENTIONS}, "sur la carte")
        lues = {cle: valeur for cle, valeur in valeurs.items() if cle not in ("lines", "echeance_choisie")}
        if _mentions(lues) != lues:
            raise Refus("Les mentions du brouillon ont changé. Vérifie une nouvelle carte.")
        demande = UpdateInvoiceRequest.model_validate(valeurs)
        avant, apres = _apercus(piece, demande)
        if piece.updated_at.isoformat() != cible["version"] or avant != carte["avant"]:
            raise Refus(f"{carte['element']} {_A_CHANGE}")
        if not apres or apres != carte["apres"] or demande.lines == []:
            raise Refus("Le calcul du brouillon a changé. Vérifie une nouvelle carte.")
        brouillon = _est_un_brouillon(piece)
        if demande.due_date and demande.echeance_choisie is None:
            demande.echeance_choisie = True  # La carte a montré cette date : l'envoi ne la déplace pas.
        resultat = await invoices._modifier_piece_verrouillee(piece, demande, session)
        date_modifiee = ""
        if demande.due_date:
            libelle = "Fin de validité" if piece.document_type == "devis" else "Échéance"
            date_modifiee = f" {libelle} : {piece.due_date:%d/%m/%Y}."
        suite = "Il reste en brouillon." if brouillon else "Renvoie-le pour que ton client ait la bonne version."
        return f"{carte['element']} modifié.{date_modifiee} Total : {_montant(resultat.total_ttc, piece)}. {suite}"
