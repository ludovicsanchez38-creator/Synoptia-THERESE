"""Modifier le brouillon désigné, à partir de ses prix en base. Aucune émission."""

from __future__ import annotations

import json
import re
from decimal import ROUND_HALF_UP, Decimal
from typing import TYPE_CHECKING, Any

from app.models.entities import Conversation, Invoice, InvoiceLine, Message, Project
from app.models.schemas import InvoiceLineRequest, PremierNumero, UpdateInvoiceRequest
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
PROPRIETES: dict[str, Any] = {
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


_REPRISE = re.compile(
    r"\b(?:premier numero (?:de |des |de mes |de nos )?factur|numerotation (?:de |des |de mes |de nos )?factur|"
    r"premiere facture.{0,42}(?:numero|\bn[°o]\s*\d|fact-)|"
    r"(?:commenc|demarr|debut)\w*.{0,35}factures?\b.{0,20}(?:numero|n[°o]\s*\d|fact-)|"
    r"(?:commenc|demarr|debut)\w*.{0,35}factures\b +a +\d|"
    r"(?:commenc|demarr|debut)\w* a (?:partir de )?\d+ .{0,18}factures\b|"
    r"factures\b.{0,35}(?:commenc|demarr|debut|a partir du numero))"
)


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


def refus_de_double(message: str, arguments: dict[str, Any]) -> str | None:
    """Le choix du premier numéro ne crée jamais de pièce."""
    if arguments.get("document_type") not in ("devis", "facture"):
        return None
    plat = normaliser(message).strip()
    if "premier_numero" in arguments or "invoice_number" in arguments or _REPRISE.search(plat):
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


def _verifier_brouillon(piece: Invoice) -> None:
    from app.services.changements import Refus

    if piece.status == "draft" and piece.sent_at is None and piece.payment_date is None:
        if piece.solde_devis:
            raise Refus("Ce solde reprend le devis et ses acomptes. Retire le brouillon de solde avant de corriger le devis.")
        return
    if piece.document_type == "facture" and (piece.status != "cancelled" or piece.sent_at):
        raise Refus("Cette facture est déjà émise. Elle ne se modifie plus. Pour la corriger, prépare un avoir.")
    raise Refus("Cette pièce n’est plus un brouillon. Aucune modification possible, rien n’a été créé.")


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
            from app.services.reglements import OUVERTES

            pieces = pieces.where(Invoice.status.in_(OUVERTES))
        if mots:
            for piece in (await session.execute(pieces)).scalars():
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
        _verifier_brouillon(trouvee)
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
        raise Refus("La remise doit être un pourcentage positif de 100 % au maximum.")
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


def operations(arguments: dict[str, Any]) -> list[dict[str, Any]]:
    """Accepte aussi les anciens appels qui ne désignaient qu'une ligne."""
    from app.services.changements import Refus

    simple = {k: v for k, v in arguments.items() if k in _OPERATION}
    lot = arguments.get("operations", [simple])
    if ("operations" in arguments and simple) or not isinstance(lot, list) or not lot or any(
        not isinstance(op, dict) or not op or op.keys() - _OPERATION.keys()
        or any(v is None or isinstance(v, bool) for k, v in op.items() if k != "remise_pourcent") for op in lot
    ):
        raise Refus("Regroupe tous les changements du brouillon dans operations, avec une entrée par ligne.")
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


def _corriger(piece: Invoice, arguments: dict[str, Any]) -> list[InvoiceLineRequest]:
    """Les rangs sont toujours ceux de la pièce initiale. La remise vient en dernier."""
    from app.services.changements import Refus

    lignes = [InvoiceLineRequest.model_validate(ligne, from_attributes=True) for ligne in piece.lines]
    retraits: set[int] = set()
    modifications: dict[int, dict[str, Any]] = {}
    remises: dict[int | None, Any] = {}
    conflit = "Deux changements se contredisent sur la même ligne. Vérifie le brouillon et regroupe les corrections."
    for op in operations(arguments):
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
                raise Refus(conflit)
            retraits.add(rang)
        elif action == "modifier" and valeurs:
            changements = modifications.setdefault(rang, {})
            if rang in retraits or any(cle in changements and changements[cle] != v for cle, v in valeurs.items()):
                raise Refus(conflit)
            changements.update(valeurs)
        else:
            raise Refus("Indique la ligne à ajouter, à modifier ou à retirer et ce qui change.")

    if len(retraits) == len(lignes):
        raise Refus("Il doit rester au moins une ligne.")
    if retraits.intersection(remises):
        raise Refus(conflit)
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
    lot = arguments.get("operations")
    return est_correction(arguments) and isinstance(lot, list) and any(
        changements.texte_venu_d_ailleurs({"geste": "modifier", "description": op.get("description")}, message)
        for op in lot if isinstance(op, dict)
    )


class CorrectionsDuTour:
    """Une seule carte par pièce, publiée une fois la réponse finie, jamais entre deux appels."""

    def __init__(self) -> None:
        self.cartes: dict[str, dict[str, Any]] = {}
        self._lots: dict[str, list[dict[str, Any]]] = {}

    async def preparer(
        self, arguments: dict[str, Any], session: AsyncSession, fil: str, scope: str | None, projet: str | None,
    ) -> dict[str, Any]:
        from app.services import changements

        precedent = None
        if self.cartes:
            if scope == "project" and not projet:
                raise changements.Refus("Dossier introuvable. Aucune pièce accessible.")
            # La référence, le nom du client et ce_brouillon peuvent désigner la même pièce.
            client = await _client(session, projet if scope == "project" else None, fil)
            piece = await _retrouver(arguments, session, client, fil)
            # Une seconde correction impossible ne doit pas laisser valider la première seule.
            precedent = self.cartes.pop(piece.id, None)
        lot = operations(arguments)
        if precedent:
            identifiant = precedent["_cible"]["id"]
            ancien = self._lots[identifiant]
            lot = [*ancien, *(op for op in lot if op not in ancien)]
            arguments = {"geste": arguments.get("geste"), "quoi": arguments["quoi"], "cible": identifiant, "operations": lot}
        carte: dict[str, Any] = await changements.preparer(arguments, session, fil, scope, projet)
        if precedent and (precedent["_cible"] != carte["_cible"] or precedent["avant"] != carte["avant"]):
            raise changements.Refus("Le brouillon a changé entre les deux corrections. Vérifie ses lignes avant de reprendre.")
        self._lots[carte["_cible"]["id"]] = lot
        return carte


async def preparer(arguments: dict[str, Any], geste: str, session: AsyncSession, perimetre: Any) -> _Carte:
    from app.routers import invoices
    from app.services.brouillon_facture import verifier_taux_repris
    from app.services.changements import Refus, _Carte
    from app.services.releve_facturation import nom_du_client

    if "premier_numero" in arguments:
        if perimetre.scope == "project":
            raise Refus("Le numéro de départ concerne tous les clients. Ouvre Devis et factures hors de ce dossier.")
        if (arguments.get("quoi") != "facture" or arguments.get("cible") != "numerotation"
                or set(arguments) - {"quoi", "geste", "cible", "premier_numero"}):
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
    nom = f"Brouillon de {piece.document_type}{numero} pour {nom_du_client(piece, piece.contact)}"
    cible = {"id": piece.id, "version": piece.updated_at.isoformat(), "projet": projet, "fil": fil}
    try:
        lignes = _corriger(piece, arguments)
    except (ValidationError, ArithmeticError, ValueError) as erreur:
        raise Refus("Vérifie la quantité, le prix et le taux de TVA. Aucun montant négatif n’est accepté.") from erreur
    if piece.tva_applicable:
        for ligne in lignes:
            verifier_taux_repris(ligne.tva_rate, ligne.description)
    apres = invoices._lignes_calculees(piece, lignes)
    return _Carte(nom, cible, avant=_resume(piece, piece.lines), apres=_resume(piece, apres),
                  valeurs={"lines": [ligne.model_dump() for ligne in lignes]})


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
        _verifier_brouillon(piece)
        if piece.updated_at.isoformat() != cible["version"] or _resume(piece, piece.lines) != carte["avant"]:
            raise Refus(f"{carte['element']} {_A_CHANGE}")
        demande = UpdateInvoiceRequest(lines=valeurs["lines"])
        if not demande.lines or _resume(piece, invoices._lignes_calculees(piece, demande.lines)) != carte["apres"]:
            raise Refus("Le calcul du brouillon a changé. Vérifie une nouvelle carte.")
        resultat = await invoices._modifier_piece_verrouillee(piece, demande, session)
        return f"{carte['element']} modifié. Total : {_montant(resultat.total_ttc, piece)}. Il reste en brouillon."
