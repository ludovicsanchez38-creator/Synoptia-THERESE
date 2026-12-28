"""Ce que le modèle demande pour un brouillon, rendu juste avant la carte (0.93).

« Avec une remise de 10 % sur le tout » : le modèle écrivait une ligne « Remise » à prix
négatif, le module la refusait sans dire pourquoi, et la personne ne voyait jamais le devis
annoncé. « 3 spots à 100 € TTC pièce » devenait un « lot » d'une seule unité pour tomber
juste. La remise se répartit et le prix TTC se convertit ici, au centime ; ce qui reste
impossible est expliqué au modèle, sans carte, pour qu'il corrige ou pose la question.
"""

from __future__ import annotations

import json
import re
import unicodedata
from datetime import date, timedelta
from decimal import ROUND_FLOOR, ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

from app.models.entities import Invoice, InvoiceLine
from app.models.schemas import CreateInvoiceRequest, InvoiceLineRequest
from app.services import solde_devis
from app.services.civil_time import date_civile_paris
from app.services.iban import IBAN_DU_PROFIL, compte_dans_le_texte
from app.services.outils_metier import regime_du_profil
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

_CENTIME = Decimal("0.01")
# BOI-ANNX-000514 du 07/10/2026, XVI, § 160. Taux particuliers compris.
# Existence du taux seulement. Le choix du taux de la prestation reste à vérifier sur la carte.
_TAUX_TVA = frozenset(map(Decimal, ("0", "0.9", "1.05", "1.75", "2.1", "5.5", "8.5", "10", "13", "20")))
_REMISE_RE = re.compile(r"remise|rabais|reduction|ristourne|geste|promo|discount|offert", re.IGNORECASE)
#: Dans la ligne qu'écrit le modèle : cet acompte-là se déduit bien.
_DEJA_RECU_RE = re.compile(r"\bdeja\b|\bverse|\bregle|\bpaye|\brecu\b|\bencaisse|\bfacture\b|\bfact-")
_TAUX_DIT_RE = re.compile(r"(\d+(?:[.,]\d+)?)\s*%")
_CHAMPS_DE_LIGNE = {"description", "quantity", "unit_price_ht", "unit_price_ttc", "tva_rate"}
_MOTS_COURANTS = {"total", "totale", "sur", "tout", "toute", "ensemble", "commerciale", "commercial", "exceptionnelle", "fidelite", "client",
                  "lignes", "ligne", "devis", "facture", "taux", "montant", "global", "globale", "deduite", "deduction"}
REFUS = "Aucune carte préparée pour ce brouillon : {motif} Corrige et rappelle create_invoice, ou pose la question à la personne."


def plusieurs_echeances(notes: Any) -> bool:
    """Un paiement fractionné ne se résume pas à la date d'échéance de la pièce."""
    return bool(re.search(
        r"\b(?:paiement|payable|reglement|a regler)\s+en\s+(?:[2-9]|\d{2}|deux|trois|quatre|plusieurs)\s+(?:fois|echeances|versements)\b",
        _plat(str(notes or ""))))


def delai_dit(notes: Any) -> int | None:
    """Le délai de paiement que dit une note : 0 à réception ou comptant, 45 pour « payable à 45 jours ».

    « Escompte de 2 % pour paiement comptant » ou « acompte réglé comptant » disent autre chose : la facture, elle, garde son délai."""
    propositions = re.split(r"[.\n;]|:(?=[^:]*\b(?:paiement|payable|regl))", _plat(str(notes or "")))
    plat = "\n".join(p for p in propositions if not re.search(r"\b(?:escompte|acomptes?|arrhes|pas de|pas d)\b", p))
    if re.search(r"\b(?:paiement|payable|regl\w+|a regler)\b[^.\n]{0,30}?\b(?:a (?:la )?reception(?! (?:du|des|de la) (?:chantier|travaux|commande|livraison|marchandise))|comptant|immediat\w*)\b|\bcomptant\b", plat):
        return 0
    dit = re.search(r"\b(?:paiement|payable|regl\w+|a regler)\b[^.\n]{0,20}?\b(\d{1,3}) ?j(?:ours?)?\b(?! fin)", plat)
    return int(dit[1]) if dit else None


def _est_un_delai(echeance: Any, demande: str) -> bool:
    """« À 45 jours », dont le modèle a fait une date : la personne a donné un délai, qui se compte à partir de l'envoi."""
    try:
        jours = (date.fromisoformat(str(echeance)[:10]) - date_civile_paris()).days
    except ValueError:
        return False
    return re.search(rf"(?<!\d){jours} ?j(?:ours?)?\b", _plat(demande)) is not None


def _plat(texte: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", texte.casefold()) if not unicodedata.combining(c))


def _nombre(valeur: Any) -> Decimal | None:
    """« 1 450,50 € » comme 1450.5 ; None si ce n'est pas un nombre."""
    if isinstance(valeur, bool) or valeur is None:
        return None
    texte = re.sub(r"[\s  €]|EUR|HT|TTC|%", "", str(valeur)).replace(",", ".")
    try:
        nombre = Decimal(texte)
    except InvalidOperation:
        return None
    return nombre if nombre.is_finite() else None


def _euros(valeur: Decimal, devise: str = "EUR") -> str:
    entier, centimes = f"{valeur:,.2f}".split(".")
    return f"{entier.replace(',', chr(0xA0))},{centimes}{chr(0xA0)}{'€' if devise == 'EUR' else devise}"


def _total(ligne: dict[str, Any]) -> Decimal:
    quantite: Decimal = ligne["quantity"]
    prix: Decimal = ligne["unit_price_ht"]
    return (quantite * prix).quantize(_CENTIME, ROUND_HALF_UP)


def _ttc(ligne: dict[str, Any]) -> Decimal:
    quantite: Decimal = ligne["quantity"]
    prix: Decimal = ligne["unit_price_ht"]
    taux: Decimal = ligne["tva_rate"]
    return (quantite * prix * (1 + taux / 100)).quantize(_CENTIME, ROUND_HALF_UP)


def _prix_marque(ligne: dict[str, Any]) -> Decimal:
    """9,99 € TTC à 20 % tombe juste sur 8,325 € HT, comme un prix HT saisi au millième, qui ne s'arrondit pas pareil
    (B-1428). Un prix converti d'un TTC garde donc plus de quatre décimales : `_montants_de_ligne` le reconnaît."""
    prix: Decimal = ligne["unit_price_ht"]
    if ligne["_du_ttc"] and prix == prix.quantize(Decimal("0.0001")) and prix != prix.quantize(_CENTIME):
        prix += Decimal("0.00000001")
    return prix


def _taux_impossible(taux: Decimal, nom: str) -> str | None:
    if taux in _TAUX_TVA:
        return None
    return f"Le taux de TVA de « {nom} » ({str(taux).replace('.', ',')} %) n’existe pas en France."


def verifier_taux_repris(taux: float, nom: str) -> None:
    """Un brouillon plus ancien peut déjà comporter une erreur de taux."""
    from app.services.changements import Refus

    if motif := _taux_impossible(Decimal(str(taux)), nom):
        raise Refus(f"{motif} Vérifie le taux sur la pièce d’origine avant de continuer.")


def _lire_les_lignes(brutes: Any) -> tuple[list[dict[str, Any]], str | None]:
    if isinstance(brutes, str):
        try:
            brutes = json.loads(brutes)
        except ValueError:
            return [], "« lines » n’est pas une liste."
    if not isinstance(brutes, list) or not brutes:
        return [], "il n’a aucune ligne."
    lignes = []
    for rang, brute in enumerate(brutes, 1):
        if not isinstance(brute, dict):
            return [], f"la ligne {rang} n’est pas lisible."
        if inconnu := next((cle for cle in brute if cle not in _CHAMPS_DE_LIGNE and _REMISE_RE.search(_plat(str(cle)))), None):
            return [], (f"« {inconnu} » n’existe pas. Écris la remise comme une ligne de plus, à prix négatif, "
                        "avec son taux de TVA ; THÉRÈSE la répartit.")
        nom = str(brute.get("description") or "").strip()
        if compte_dans_le_texte(nom):
            return [], IBAN_DU_PROFIL
        quantite = _nombre(brute.get("quantity", 1))
        taux = _nombre(brute.get("tva_rate", 20))
        ht, ttc = _nombre(brute.get("unit_price_ht")), _nombre(brute.get("unit_price_ttc"))
        if not nom:
            return [], f"la ligne {rang} n’a pas de description."
        if quantite is None or quantite == 0:
            return [], f"la quantité de « {nom} » manque ou vaut zéro."
        if taux is None or not 0 <= taux <= 100:
            return [], f"le taux de TVA de « {nom} » n’est pas lisible."
        if motif := _taux_impossible(taux, nom):
            return [], (f"{motif} Distingue prix et pourcentage. Reprends le taux de la demande, du document ou du profil. "
                        "S’il est connu, refais directement le brouillon. Sinon, demande le taux sans le deviner.")
        if ttc is not None and ttc != 0:
            converti = ttc / (1 + taux / 100)
            if ht is not None and ht != 0 and abs(ht - converti) > Decimal("0.02") and abs(ht - ttc) > _CENTIME:
                return [], (f"« {nom} » porte un prix HT ({_euros(ht)}) et un prix TTC ({_euros(ttc)}) qui ne correspondent pas à "
                            f"{str(taux.normalize()).replace('.', ',')} % de TVA. Ne garde que celui que la personne a donné.")
            ht = converti
        if ht is None:
            return [], f"le prix de « {nom} » manque. Demande-le, n’en suppose aucun."
        lignes.append({"description": nom, "quantity": quantite, "unit_price_ht": ht, "tva_rate": taux, "_du_ttc": ttc is not None and ttc != 0})
    return lignes, None


def _lignes_visees(deduction: dict[str, Any], lignes: list[dict[str, Any]], montant: Decimal) -> list[dict[str, Any]]:
    """Où va la remise : la ligne qu'elle nomme, tout le document si son pourcentage le dit, sinon son taux de TVA."""
    mots = {m for m in re.findall(r"[a-z]{4,}", _plat(deduction["description"])) if m not in _MOTS_COURANTS and not _REMISE_RE.search(m)}
    nommees = [ligne for ligne in lignes if mots & set(re.findall(r"[a-z]{4,}", _plat(ligne["description"])))]
    if len(nommees) == 1 and _total(nommees[0]) >= montant:
        return nommees
    du_taux = [ligne for ligne in lignes if ligne["tva_rate"] == deduction["tva_rate"]]
    if (dit := _TAUX_DIT_RE.search(deduction["description"])) and (part := _nombre(dit[1])):
        for groupe in (du_taux, lignes):
            if groupe and abs(sum(map(_total, groupe)) * part / 100 - montant) <= Decimal("0.02"):
                return groupe
    return du_taux if sum(map(_total, du_taux)) >= montant else lignes


def repartir_au_centime(montant: Decimal, avants: list[Decimal]) -> list[Decimal]:
    """Prorata sur les lignes visées. Les plus grands restes reçoivent les derniers centimes."""
    base = sum(avants, Decimal(0))
    parts = [(montant * avant / base).quantize(_CENTIME, ROUND_FLOOR) for avant in avants]
    reste = int((montant - sum(parts)) / _CENTIME)
    for rang in sorted(range(len(avants)), key=lambda r: montant * avants[r] / base - parts[r], reverse=True)[:reste]:
        parts[rang] += _CENTIME
    return parts


def _deduire(deduction: dict[str, Any], lignes: list[dict[str, Any]], devise: str, hors_taxe: str) -> str | None:
    """Répartit une ligne négative au prorata, au centime près, et l'écrit sur chaque ligne touchée."""
    montant = -_total(deduction)
    visees = [ligne for ligne in _lignes_visees(deduction, lignes, montant) if _total(ligne) > 0]
    base = sum(map(_total, visees), Decimal(0))
    if montant > base:
        return (f"« {deduction['description']} » ({_euros(montant, devise)} HT) dépasse ce qu’il y a à facturer ({_euros(base, devise)} HT). "
                "Un montant à rendre au client est un avoir : document_type avoir, avec facture_origine.")
    en_ttc = all(ligne["_du_ttc"] for ligne in visees)
    avants = [_total(ligne) for ligne in visees]
    if en_ttc:
        # Des prix TTC : répartir le HT donnait 387,59 € pour 408 € moins 5 %. C'est le TTC qui se partage.
        avants = [_ttc(ligne) for ligne in visees]
        base, montant = sum(avants, Decimal(0)), -_ttc(deduction)
        dit = _TAUX_DIT_RE.search(deduction["description"])
        if dit and (part_dite := _nombre(dit[1])) and abs(base * part_dite / 100 - montant) <= Decimal("0.03"):
            montant = (base * part_dite / 100).quantize(_CENTIME, ROUND_HALF_UP)
    parts = repartir_au_centime(montant, avants)
    # « Remise de 10 % sur la pose d'une borne » : la ligne dit déjà la pose. Un acompte garde sa référence.
    entier = deduction["description"].strip(" .")
    libelle = re.split(r"\s+(?:sur|appliquée|appliqué|accordée|accordé)\b|\s+[—–-]\s+", entier, flags=re.IGNORECASE)[0].strip(" :,-") or entier
    if (piece := re.search(r"\b(?:FACT|DEV)-\d{4}-\d+\b", entier)) and piece[0] not in libelle:
        libelle += f", {piece[0]}"
    for ligne, avant, part in zip(visees, avants, parts, strict=True):
        ligne["unit_price_ht"] = (avant - part) / ligne["quantity"] / (1 + ligne["tva_rate"] / 100 if en_ttc else 1)
        ligne["description"] += f" ({_euros(avant, devise)}{hors_taxe.replace('HT', 'TTC') if en_ttc else hors_taxe}, {libelle[:1].lower() + libelle[1:]} : -{_euros(part, devise)})"
    return None


def preparer(arguments: dict[str, Any]) -> tuple[dict[str, Any], str | None]:
    """(arguments prêts pour la carte, None), ou (arguments, ce qu'il faut dire au modèle)."""
    demande = regime_du_profil(arguments)
    champs_imprimes = ("notes", "purchase_order", "client_address")
    if "iban" in demande or any(compte_dans_le_texte(str(demande.get(cle, ""))) for cle in champs_imprimes):
        return demande, REFUS.format(motif=IBAN_DU_PROFIL)
    if inconnu := next((cle for cle in demande if not cle.startswith("_") and _REMISE_RE.search(_plat(cle))), None):
        return demande, REFUS.format(motif=(f"« {inconnu} » n’existe pas. Écris la remise comme une ligne de plus dans lines, à prix "
                                            "négatif, avec son taux de TVA ; THÉRÈSE la répartit."))
    if "lines" not in demande:
        return demande, None  # Rien à préparer ; l'outil dit lui-même qu'il manque une ligne.
    lignes, motif = _lire_les_lignes(demande["lines"])
    if motif is None and demande.get("tva_applicable") is False:
        for ligne in lignes:
            ligne["tva_rate"] = Decimal(0)
    if motif is None:
        if demande.get("document_type") == "avoir" and all(_total(ligne) <= 0 for ligne in lignes):
            # « Remboursement : -100 » : un avoir s'écrit en montants positifs, c'est son type qui le retranche.
            for ligne in lignes:
                ligne["quantity"], ligne["unit_price_ht"] = abs(ligne["quantity"]), abs(ligne["unit_price_ht"])
        deductions = [ligne for ligne in lignes if _total(ligne) < 0]
        lignes = [ligne for ligne in lignes if _total(ligne) >= 0]
        if not lignes:
            motif = "il ne porte que des montants négatifs. Un montant à rendre au client est un avoir : document_type avoir, avec facture_origine."
        if escompte := next((d for d in deductions if "escompte" in _plat(d["description"])), None):
            # « 3 % si elle paie comptant » : la condition n'est pas remplie, le prix entier reste dû.
            motif = (f"« {escompte['description']} » dépend du paiement et ne se déduit pas d’avance. Garde le prix entier, sans cette ligne, "
                     "et écris l’escompte et sa condition dans notes.")
        if motif is None and demande.get("document_type") == "facture" and (acompte := next((
                d for d in deductions if "acompte" in (dit := _plat(d["description"])) and not _DEJA_RECU_RE.search(dit)), None)):
            # « Une facture d'acompte de 30 % », écrite commande entière moins l'acompte, réclamait les 70 % restants (Mistral Large, passe 10).
            motif = (f"« {acompte['description']} » retire {_euros(abs(_total(acompte)))} HT de la commande : la facture réclamerait le reste. Pour une facture "
                     "d’acompte, écris une seule ligne positive, le montant de l’acompte et le devis concerné, sans la commande. Si l’acompte est déjà "
                     "payé ou facturé, dis-le dans la ligne : « Acompte déjà réglé ».")
        for deduction in deductions:
            motif = motif or _deduire(deduction, lignes, str(demande.get("currency") or "EUR"),
                                       "" if demande.get("tva_applicable") is False else " HT")
    if motif is not None:
        return demande, REFUS.format(motif=motif)
    pretes = [{"description": ligne["description"], "quantity": _simple(ligne["quantity"]), "unit_price_ht": _simple(_prix_marque(ligne)),
               "tva_rate": _simple(ligne["tva_rate"])} for ligne in lignes]
    prets = {**demande, "lines": pretes}
    if demande.get("document_type") == "facture" and not str(demande.get("due_date") or "").strip() and (
            (delai := delai_dit(demande.get("notes"))) is not None):
        # « Payable à réception » restait une note au-dessus d'une échéance à 30 jours.
        prets["due_date"] = (date_civile_paris() + timedelta(days=delai)).isoformat()
        prets["_echeance_du_delai"] = True  # Un délai se compte à partir de l'envoi : la date glissera avec lui.
    try:
        CreateInvoiceRequest.model_validate({**{c: v for c, v in prets.items() if not c.startswith("_")},
                                             "contact_id": prets.get("contact_id") or "fiche-en-attente"})
    except ValidationError as erreur:
        detail = " ; ".join(f"{'.'.join(str(x) for x in e['loc'])} : {e['msg']}" for e in erreur.errors()[:3])
        return demande, REFUS.format(motif=f"un champ n’est pas valable ({detail}).")
    return prets, None


def _lignes_acompte(devis: Invoice, taux: Decimal) -> list[dict[str, Any]]:
    """Ventiler le pourcentage demandé sur les bases HT par taux, avec le même arrondi que le devis."""
    from app.services.changements import Refus
    from app.services.releve_facturation import tva_par_taux

    if not 0 < taux < 100 or devis.subtotal_ht <= 0:
        raise Refus("Indique un pourcentage d’acompte entre 0 et 100, hors limites.")
    groupes = tva_par_taux([devis])
    montant = (Decimal(str(devis.subtotal_ht)) * taux / 100).quantize(_CENTIME, ROUND_HALF_UP)
    parts = repartir_au_centime(montant, [h for h, _ in groupes.values()])
    dit = format(taux.normalize(), "f").replace(".", ",")
    return [{"description": f"Acompte de {dit} % sur {devis.invoice_number}", "quantity": 1,
             "unit_price_ht": _simple(part), "tva_rate": _simple(tva)}
            for tva, part in zip(groupes, parts, strict=True) if part]


def _preparer_acompte(
    arguments: dict[str, Any], devis: Invoice, demande: str,
) -> None:
    from app.services.changements import Refus

    if (arguments.get("currency", devis.currency) != devis.currency
            or arguments.get("tva_applicable", devis.tva_applicable) != devis.tva_applicable):
        raise Refus("Vérifie la devise et le régime de TVA du devis avant de préparer l’acompte.")
    partie = arguments.pop("pourcentage_acompte", None)
    pourcents = _TAUX_DIT_RE.findall(demande)
    if partie is not None or (len(pourcents) == 1 and "acompte" in _plat(demande) and "tva" not in _plat(demande)):
        taux = _nombre(partie if partie is not None else pourcents[0])
        if taux is None or (pourcents and taux not in [_nombre(v) for v in pourcents]):
            raise Refus("Le pourcentage d’acompte ne correspond pas à la demande.")
        arguments["lines"] = _lignes_acompte(devis, taux)
    arguments.pop("devis_origine", None)
    arguments.pop("lier_au_contact_en_attente", None)
    arguments.update(acompte_sur=devis.invoice_number, contact_id=devis.contact_id, currency=devis.currency,
                     tva_applicable=devis.tva_applicable, _version_acompte=[devis.id, devis.updated_at.isoformat()])
    if devis.client_address:
        arguments["client_address"] = devis.client_address


async def preparer_dans_le_fil(
    bruts: dict[str, Any], session: AsyncSession | None, demande: str, fil: str | None,
) -> tuple[dict[str, Any], str | None]:
    """La référence désigne le devis. Les montants du solde viennent exclusivement de la base."""
    from app.models.entities import Conversation
    from app.services import changements_factures
    from app.services.changements import Refus
    from app.services.origines_documentaires import noter_lecture

    arguments = {k: v for k, v in bruts.items() if not k.startswith("_") and k != "converted_from_id"}
    if refus := changements_factures.refus_de_double(arguments):
        return arguments, refus
    facture = arguments.get("document_type") == "facture"
    delai = {"_echeance_du_delai": True} if facture and _est_un_delai(arguments.get("due_date"), demande) else {}
    arguments.update(delai)
    # « Le solde à 30 jours » se dit aussi d'une facture ordinaire : c'est le devis désigné, ou un acompte
    # déjà facturé à ce client, qui en fait la facture du solde. Le mot seul ne suffit pas.
    solde = "solde_devis" in arguments or bool(facture and re.search(
        r"\b(?:le|du|un|de|mon) (?:solde|reliquat)\b|\breste a facturer\b", _plat(demande)) and (
        arguments.get("devis_origine") or solde_devis.references(demande) or await solde_devis.en_attente(session, arguments.get("contact_id"))))
    brutes = arguments.get("lines")
    noms = [str(ligne.get("description", "")) for ligne in brutes if isinstance(ligne, dict)] if isinstance(brutes, list) else []
    acompte = arguments.get("acompte_sur")
    # « Facture 30 % d’acompte » reste une demande d’acompte même si le modèle
    # a recopié toutes les prestations et leur prix au lieu de libeller l’avance.
    demande_acompte = re.search(
        r"\bfactur(?:e|er)\s+(?:(?:\d+(?:[.,]\d+)?\s*%\s*)?d['’]|un\s+|l['’])acompte\b", _plat(demande))
    if facture and not solde and not acompte and (demande_acompte or solde_devis.est_acompte(noms) or "pourcentage_acompte" in arguments):
        refs = solde_devis.references(" ".join(noms)) | solde_devis.references(demande)
        if len(refs) > 1:
            return arguments, REFUS.format(motif="Précise un seul devis pour cet acompte.")
        acompte = arguments.get("devis_origine") or (refs.pop() if len(refs) == 1 else None)
    if not acompte and ("pourcentage_acompte" in arguments or (demande_acompte and re.search(r"\bdevis\b", _plat(demande)) and not solde)):
        return arguments, REFUS.format(motif="Indique la référence du devis dans acompte_sur.")
    if (solde or acompte) and (not facture or not session or (solde and acompte)):
        return arguments, REFUS.format(motif="Distingue la facture d’acompte et la facture de solde du devis.")
    try:
        if facture and session and (solde or acompte or arguments.get("devis_origine")):
            conversation = await session.get(Conversation, fil) if fil else None
            if conversation and conversation.memory_scope == "project" and not conversation.project_id:
                raise Refus("Ce dossier n’est plus accessible.")
            projet = conversation.project_id if conversation else None
            client = await changements_factures._client(session, projet, fil)
            numeros = {str(r).strip().upper() for r in (arguments.get("devis_origine"), arguments.get("solde_devis"),
                                                       acompte) if r} | solde_devis.references(demande)
            if len(numeros) != 1 or (client and arguments.get("contact_id") not in (None, client)):
                raise Refus("Précise un seul devis pour ce client. Cherche sa référence avec search_invoices.")
            numero = numeros.pop()
            if acompte:
                devis = await solde_devis.chercher(session, numero, client or arguments.get("contact_id"))
                _preparer_acompte(arguments, devis, demande)
            if solde:
                devis = await solde_devis.chercher(session, numero, client or arguments.get("contact_id"))
                lot = await solde_devis.facturation(session, devis)
                apercu = lot.calculer(devis)
                if not apercu:
                    raise Refus("Aucun acompte facturé à déduire sur ce devis. Vérifie la référence et les factures d’acompte.")
                if devis.tva_applicable and regime_du_profil({}).get("tva_applicable") is False:
                    raise Refus("Le régime de TVA du profil a changé depuis ce devis. Vérifie-le avant de facturer le solde.")
                lignes = [*solde_devis.lignes_devis(devis), *apercu.deductions]
                if devis.tva_applicable:
                    for ligne in lignes:
                        verifier_taux_repris(ligne.tva_rate, ligne.description)
                noter_lecture("invoice", [devis.id, *(a.id for a in lot.acomptes)])
                return {
                    "document_type": "facture", "solde_devis": devis.invoice_number, "contact_id": devis.contact_id,
                    "currency": devis.currency, "tva_applicable": devis.tva_applicable,
                    "client_address": devis.client_address, "notes": devis.notes,
                    "suivi_acomptes": apercu.suivi_acomptes, "purchase_order": devis.purchase_order,
                    "service_date": devis.service_date.date().isoformat() if devis.service_date else None,
                    "lines": [ligne.model_dump() for ligne in lignes],
                    # Tout vient du devis, sauf l'échéance que la personne donne à cette facture.
                    **({"due_date": arguments["due_date"], **delai} if arguments.get("due_date") else {}),
                    "_devis_origine_id": devis.id, "_solde_attendu": apercu.empreinte,
                }, None
            if client:
                arguments["contact_id"] = client
        distincte = arguments.pop("piece_distincte", False)
        prets, refus = preparer(arguments)
        if refus or not session:
            return prets, refus
        if not prets.get("lines"):
            raise Refus("Il manque les lignes du brouillon.")
        if distincte is not True:
            await changements_factures.verifier_brouillon_distinct(session, prets)
        rattacher = rattacher_l_avoir if prets.get("document_type") == "avoir" else rattacher_le_devis
        return prets, await rattacher(prets, session)
    except (HTTPException, Refus) as erreur:
        motif = erreur.detail if isinstance(erreur, HTTPException) else str(erreur)
        return arguments, REFUS.format(motif=motif)


async def rattacher_le_devis(arguments: dict[str, Any], session: AsyncSession) -> str | None:
    """La facture d'un devis entier : le devis visé, vérifié avant la carte. Un acompte n'y touche pas."""
    from app.routers.invoices import (
        _au_centime,
        _calculate_invoice_totals,
        _lignes_calculees,
        _montants_de_ligne,
    )

    arguments.pop("_devis_origine_id", None)
    reference = str(arguments.get("acompte_sur") or arguments.get("devis_origine") or "").strip()
    if arguments.get("document_type") != "facture" or not reference:
        arguments.pop("devis_origine", None)
        return None
    devis = (await session.execute(
        select(Invoice).where(func.lower(Invoice.invoice_number) == reference.lower(), Invoice.document_type == "devis")
        .options(selectinload(Invoice.lines)))).scalar_one_or_none()
    if devis is None or arguments.get("contact_id") not in (None, devis.contact_id):
        return REFUS.format(motif=f"« {reference} » n’est pas un devis enregistré. Cherche sa référence avec search_invoices, ou retire devis_origine.")
    if devis.status in ("converted", "cancelled"):
        etat = "déjà converti en facture" if devis.status == "converted" else "annulé"
        return REFUS.format(motif=f"le devis {devis.invoice_number} est {etat}. Dis-le ; retire devis_origine seulement si la personne veut quand même une facture.")
    total = _au_centime(sum(_montants_de_ligne(InvoiceLineRequest(**ligne), arguments.get("tva_applicable") is not False)[1] for ligne in arguments["lines"]))
    if arguments.get("acompte_sur"):
        if not 0 < total < _au_centime(devis.total_ttc):
            return REFUS.format(motif="Vérifie le montant de l’acompte.")
        simulation = Invoice(invoice_number="Acompte", contact_id=devis.contact_id, currency=devis.currency,
                             tva_applicable=arguments["tva_applicable"], due_date=devis.due_date, acompte_sur_id=devis.id)
        simulation.lines = _lignes_calculees(simulation, [InvoiceLineRequest(**ligne) for ligne in arguments["lines"]])
        simulation.subtotal_ht, simulation.total_tax, simulation.total_ttc = _calculate_invoice_totals(simulation.lines)
        await solde_devis.verifier_facture(session, simulation)
        return None
    await solde_devis.sans_acompte(session, devis)
    if total < _au_centime(devis.total_ttc) - 0.02:
        # Acompte ou facture partielle : le devis garde son statut, il reste à facturer.
        arguments.pop("devis_origine")
        return None
    arguments.update(devis_origine=devis.invoice_number, contact_id=devis.contact_id, currency=devis.currency, _devis_origine_id=devis.id)
    arguments.pop("lier_au_contact_en_attente", None)
    if devis.client_address:
        arguments["client_address"] = devis.client_address
    return None


async def rattacher_l_avoir(arguments: dict[str, Any], session: AsyncSession) -> str | None:
    """Pose sur l'avoir le client et la facture qu'il corrige, ou dit au modèle ce qui l'empêche.

    « Fais un avoir de 100 € à Mme Delmas » finissait par un Word à la place, sans numéro ni lien
    avec la facture. Les vérifications sont celles de l'émission, faites avant la carte."""
    from app.routers.invoices import _au_centime, _facture_citee_emise, _montants_de_ligne

    reference = str(arguments.get("facture_origine") or "").strip()
    if not reference:
        return REFUS.format(motif="un avoir corrige une facture : donne sa référence dans facture_origine. Cherche-la avec search_invoices.")
    origine = (await session.execute(
        select(Invoice).where(func.lower(Invoice.invoice_number) == reference.lower(), Invoice.document_type == "facture"))).scalar_one_or_none()
    if origine is None or not _facture_citee_emise(origine):
        return REFUS.format(motif=(f"« {reference} » n’est pas une facture émise. Un brouillon se corrige ou se supprime dans Devis et factures, sans avoir. "
                                   "Sinon, cherche la bonne référence avec search_invoices."))
    lies = (await session.execute(select(Invoice).where(Invoice.document_type == "avoir", Invoice.converted_from_id == origine.id))).scalars().all()
    deja = sum(piece.total_ttc for piece in lies if piece.status in ("sent", "paid", "overdue"))
    lignes = [InvoiceLineRequest(**ligne) for ligne in arguments["lines"]]
    total = _au_centime(sum(_montants_de_ligne(ligne, arguments.get("tva_applicable") is not False)[1] for ligne in lignes))
    if (reste := _au_centime(origine.total_ttc - deja)) < total:
        return REFUS.format(motif=(f"cet avoir ({total:.2f} TTC) dépasse ce qui reste à corriger sur {origine.invoice_number} ({reste:.2f} TTC"
                                   f"{', avoirs déjà émis déduits' if deja else ''})."))
    arguments.update(facture_origine=origine.invoice_number, converted_from_id=origine.id, contact_id=origine.contact_id, currency=origine.currency)
    if origine.client_address:
        arguments["client_address"] = origine.client_address
    arguments.pop("lier_au_contact_en_attente", None)
    return None


def note_pour_le_modele(ecrits: dict[str, Any], prets: dict[str, Any]) -> str:
    """Ce que la carte montre, dit au modèle.

    Il relisait ses lignes transformées, croyait s'être trompé et écrivait « la première carte est
    incorrecte, ne la valide pas » devant la seule carte, qui était juste."""
    from app.routers.invoices import _calculate_invoice_totals, _montants_de_ligne

    if prets.get("solde_devis"):
        ttc_solde = sum((Decimal(str(ligne["total_ttc"])) for ligne in prets["lines"]), Decimal(0))
        date_prestation = prets.get("service_date")
        precision = (f"La date de prestation reprise du devis est le {date_prestation}. "
                     "Elle ne confirme pas le jour de la pose." if date_prestation else
                     "Aucune date de prestation sur cette facture. N’annonce aucune date de pose ou de livraison.")
        return (f" Solde du devis {prets['solde_devis']} sur la carte : {_euros(ttc_solde, prets['currency'])} TTC. "
                f"Les factures d’acompte y sont déjà déduites. Ne recalcule rien. {precision}")
    try:
        montants = [_montants_de_ligne(InvoiceLineRequest(**ligne), prets.get("tva_applicable") is not False) for ligne in prets["lines"]]
        ht, _, ttc = _calculate_invoice_totals([InvoiceLine(description="", unit_price_ht=0, tva_rate=0, invoice_id="", total_ht=h, total_ttc=t)
                                                for h, t in montants])
    except (ValidationError, KeyError, TypeError):
        return ""
    note = f" Total de la carte calculé par THÉRÈSE : {ht:.2f} HT, {ttc:.2f} TTC."
    lues, _ = _lire_les_lignes(ecrits.get("lines"))
    if any(_total(ligne) < 0 for ligne in lues) and ecrits.get("document_type") != "avoir":
        note += " La déduction y est déjà répartie sur les lignes, le prix d’origine écrit sur chacune : c’est la forme voulue."
    return note + " Ne propose pas de doublon. Signale tout écart avec la demande avant l’accord."


def _simple(valeur: Decimal) -> int | float:
    """1450 reste 1450 sur la carte ; une conversion garde assez de décimales pour retomber sur le centime."""
    return int(valeur) if valeur == valeur.to_integral_value() else float(round(valeur, 8))
