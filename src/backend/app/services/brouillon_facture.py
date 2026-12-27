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
from datetime import timedelta
from decimal import ROUND_FLOOR, ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

from app.models.entities import InvoiceLine
from app.models.schemas import CreateInvoiceRequest, InvoiceLineRequest
from app.services.civil_time import date_civile_paris
from app.services.iban import IBAN_DU_PROFIL, compte_dans_le_texte
from app.services.outils_metier import regime_du_profil
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

_CENTIME = Decimal("0.01")
_REMISE_RE = re.compile(r"remise|rabais|reduction|ristourne|geste|promo|discount|offert", re.IGNORECASE)
#: Dans la ligne qu'écrit le modèle : cet acompte-là se déduit bien.
_DEJA_RECU_RE = re.compile(r"\bdeja\b|\bverse|\bregle|\bpaye|\brecu\b|\bencaisse|\bfacture\b|\bfact-")
_TAUX_DIT_RE = re.compile(r"(\d+(?:[.,]\d+)?)\s*%")
_CHAMPS_DE_LIGNE = {"description", "quantity", "unit_price_ht", "unit_price_ttc", "tva_rate"}
_MOTS_COURANTS = {"total", "totale", "sur", "tout", "toute", "ensemble", "commerciale", "commercial", "exceptionnelle", "fidelite", "client",
                  "lignes", "ligne", "devis", "facture", "taux", "montant", "global", "globale", "deduite", "deduction"}
REFUS = "Aucune carte préparée pour ce brouillon : {motif} Corrige et rappelle create_invoice, ou pose la question à la personne."


def delai_dit(notes: Any) -> int | None:
    """Le délai de paiement que dit une note : 0 à réception ou comptant, 45 pour « payable à 45 jours »."""
    plat = _plat(str(notes or ""))
    if re.search(r"\b(?:paiement|payable|regl\w+|a regler)\b[^.\n]{0,30}?\b(?:a (?:la )?reception|comptant|immediat\w*)\b|\bcomptant\b", plat):
        return 0
    dit = re.search(r"\b(?:paiement|payable|regl\w+|a regler)\b[^.\n]{0,20}?\b(\d{1,3}) ?j(?:ours?)?\b(?! fin)", plat)
    return int(dit[1]) if dit else None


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
    try:
        CreateInvoiceRequest.model_validate({**{c: v for c, v in prets.items() if not c.startswith("_")},
                                             "contact_id": prets.get("contact_id") or "fiche-en-attente"})
    except ValidationError as erreur:
        detail = " ; ".join(f"{'.'.join(str(x) for x in e['loc'])} : {e['msg']}" for e in erreur.errors()[:3])
        return demande, REFUS.format(motif=f"un champ n’est pas valable ({detail}).")
    return prets, None


async def rattacher_le_devis(arguments: dict[str, Any], session: AsyncSession) -> str | None:
    """La facture d'un devis entier : le devis visé, vérifié avant la carte. Un acompte n'y touche pas."""
    from app.models.entities import Invoice
    from app.routers.invoices import _au_centime, _montants_de_ligne

    arguments.pop("_devis_origine_id", None)
    reference = str(arguments.get("devis_origine") or "").strip()
    if arguments.get("document_type") != "facture" or not reference:
        arguments.pop("devis_origine", None)
        return None
    devis = (await session.execute(
        select(Invoice).where(func.lower(Invoice.invoice_number) == reference.lower(), Invoice.document_type == "devis"))).scalar_one_or_none()
    if devis is None:
        return REFUS.format(motif=f"« {reference} » n’est pas un devis enregistré. Cherche sa référence avec search_invoices, ou retire devis_origine.")
    if devis.status in ("converted", "cancelled"):
        etat = "déjà converti en facture" if devis.status == "converted" else "annulé"
        return REFUS.format(motif=f"le devis {devis.invoice_number} est {etat}. Dis-le ; retire devis_origine seulement si la personne veut quand même une facture.")
    total = _au_centime(sum(_montants_de_ligne(InvoiceLineRequest(**ligne), arguments.get("tva_applicable") is not False)[1] for ligne in arguments["lines"]))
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
    from app.models.entities import Invoice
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

    try:
        montants = [_montants_de_ligne(InvoiceLineRequest(**ligne), prets.get("tva_applicable") is not False) for ligne in prets["lines"]]
        ht, _, ttc = _calculate_invoice_totals([InvoiceLine(description="", unit_price_ht=0, tva_rate=0, invoice_id="", total_ht=h, total_ttc=t)
                                                for h, t in montants])
    except (ValidationError, KeyError, TypeError):
        return ""
    note = f" La carte est juste et complète ; son total, calculé par THÉRÈSE : {ht:.2f} HT, {ttc:.2f} TTC."
    lues, _ = _lire_les_lignes(ecrits.get("lines"))
    if any(_total(ligne) < 0 for ligne in lues) and ecrits.get("document_type") != "avoir":
        note += " La déduction y est déjà répartie sur les lignes, le prix d’origine écrit sur chacune : c’est la forme voulue."
    return note + " Ne la prépare pas une seconde fois et n’annonce aucune correction."


def _simple(valeur: Decimal) -> int | float:
    """1450 reste 1450 sur la carte ; une conversion garde assez de décimales pour retomber sur le centime."""
    return int(valeur) if valeur == valeur.to_integral_value() else float(round(valeur, 8))
