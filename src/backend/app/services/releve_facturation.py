"""Ce que THÉRÈSE sait dire de ses propres pièces de facturation (0.93).

La recherche ne rendait que le TTC. « Combien de TVA ai-je collectée ? » finissait
donc par « 5 001 €, si tout est à 20 % » pour 3 406,60 € réels, le classeur pour la
comptable sortait avec des colonnes HT et TVA vides, et une relance réclamait des
factures qui n'étaient pas échues. HT, TVA par taux, échéance, paiement et totaux
se lisent ici, sur les montants enregistrés, sans aucun calcul du modèle.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from fractions import Fraction
from typing import Any

from app.services import reglements
from app.services.civil_time import date_civile_paris
from app.services.invoice_pdf import libelle_statut_pdf
from app.services.telechargement_web import cellule_pour_classeur

EMISES = reglements.EMISES
#: Pièces listées une par une ; au-delà, les totaux portent sur toutes.
LISTEES = 10
#: Jusqu'à ce nombre, chaque ligne de la pièce est donnée : de quoi préparer un acompte.
DETAILLEES = 3
_TYPES = {"facture": "Facture", "devis": "Devis", "avoir": "Avoir"}
_MOTS_DE_LIAISON = {"la", "le", "les", "l", "de", "du", "des", "d", "et", "a", "au", "chez", "pour", "facture", "factures", "devis", "avoir",
                    "avoirs", "n", "no", "numero"}


def _dec(valeur: Any) -> Decimal:
    return Decimal(str(valeur or 0)).quantize(Decimal("0.01"))


def _taux(valeur: Any) -> str:
    return f"{Decimal(str(valeur)).normalize():f}".replace(".", ",") + " %"


def _s(nombre: int) -> str:
    return "s" if nombre > 1 else ""


def _plat(texte: Any) -> str:
    replie = unicodedata.normalize("NFKD", str(texte or "").casefold())
    return "".join(c for c in replie if not unicodedata.combining(c)).replace("’", "'")


# --- Retrouver ---------------------------------------------------------------------------------------

def correspond(piece: Any, contact: Any, demande: str) -> bool:
    """La référence ou le client, sans tenir compte des accents ni de l'ordre des mots.

    « Mme Faure », « etienne roux » et « la facture 7 » désignent une pièce ; SQLite
    ne replie que l'ASCII et ne lisait que la suite exacte des lettres.
    """
    from app.services.civilite_contact import retirer_civilite

    foin = _plat(" ".join(str(x or "") for x in (
        piece.invoice_number, piece.client_name, piece.client_company,
        *((contact.first_name, contact.last_name, contact.company) if contact is not None else ()))))
    if (entiere := _plat(demande).strip()) and entiere in foin:
        return True
    mots = [m for m in re.findall(r"[a-z0-9@._-]+", _plat(retirer_civilite(demande))) if m not in _MOTS_DE_LIAISON]
    rang = re.search(r"(\d+)$", piece.invoice_number or "")
    return bool(mots) and all(
        mot in foin or (mot.isdigit() and rang is not None and len(mot) <= 4 and int(mot) == int(rang[1])) for mot in mots)


def prix_pratiques(pieces: Sequence[Any], noms: dict[str, str], demande: str) -> str:
    """« Main d'œuvre », « distribution » : ce qui a déjà été facturé sous ce nom, et à quel prix. Vide : jamais facturé.

    0.93 (Plateau, passe 7) : « Fais les trois devis, 1,5 h de main d'œuvre » demandait le taux horaire, écrit sur cent factures."""
    mots = [m for m in re.findall(r"[a-z0-9]+", _plat(demande).replace("œ", "oe")) if m not in _MOTS_DE_LIAISON and len(m) > 1]
    if not mots:
        return ""
    # 0.93 (passe 8) : « à mes prix habituels » reprenait les 9,00 € d'un devis resté en brouillon, contre 9,50 € sur cinq ans de factures. Ce qui a été
    # facturé passe avant ce qui a été proposé, et un brouillon ne dit un prix que si rien d'autre ne le dit.
    def rang(p: Any) -> int:
        statut = getattr(p, "status", "sent")
        return 0 if p.document_type != "devis" and statut in EMISES else 1 if p.document_type == "devis" and statut != "draft" else 2

    rangees = sorted(sorted(pieces, key=lambda p: p.issue_date.replace(tzinfo=None), reverse=True), key=rang)

    def chercher(voulus: list[str]) -> str:
        groupes: dict[tuple[str, Decimal, str], list[tuple[Any, str]]] = {}
        for piece in rangees:
            for ligne in piece.lines:
                dite = " ".join(str(ligne.description or "").split())
                plate = _plat(dite).replace("œ", "oe")
                if all(re.search(rf"\b{re.escape(m)}", plate) for m in voulus) and _dec(ligne.unit_price_ht) > 0:
                    groupes.setdefault((dite[:80], _dec(ligne.unit_price_ht), _taux(ligne.tva_rate)), []).append((piece, noms.get(piece.id, "")))
        lignes = []
        if any(rang(vus[0][0]) < 2 for vus in groupes.values()):
            groupes = {cle: gardes for cle, vus in groupes.items() if (gardes := [v for v in vus if rang(v[0]) < 2])}
        for (dite, prix, taux), vus in list(groupes.items())[:8]:
            derniere, client = vus[0]
            lignes.append(f"- « {dite} » : {prix} {derniere.currency} HT l'unité, TVA {taux} ; {len(vus)} pièce{_s(len(vus))}, "
                          f"la dernière {numero(derniere)} du {_jour(derniere.issue_date)}{f' ({client})' if client else ''}"
                          + ("" if rang(derniere) == 0 else ", proposé, jamais facturé"))
        return "\n".join(lignes)

    if trouvees := chercher(mots):
        return trouvees
    # « La courroie de distribution » s'écrit « Kit distribution et pompe à eau » sur la facture : le mot le plus long qui s'y trouve.
    for mot in sorted({m for m in mots if len(m) >= 6}, key=len, reverse=True):
        if proches := chercher([mot]):
            return f"(Libellés proches, avec « {mot} » seulement : dis lequel tu retiens.)\n{proches}"
    return ""


def lire_la_periode(arguments: dict[str, Any]) -> tuple[date | None, date | None] | str:
    """(du, au), ou la phrase à rendre au modèle quand une date ne se lit pas."""
    bornes: list[date | None] = []
    for cle in ("du", "au"):
        brut = str(arguments.get(cle) or "").strip()
        try:
            bornes.append(date.fromisoformat(brut[:10]) if brut else None)
        except ValueError:
            return f"Erreur : la date « {brut} » de {cle} ne se lit pas. Écris AAAA-MM-JJ."
    du, au = bornes
    return (au, du) if du and au and du > au else (du, au)


def dans_la_periode(colonne: Any, du: date | None, au: date | None) -> list[Any]:
    debut = datetime.combine(du, datetime.min.time()) if du else None
    fin = datetime.combine(au + timedelta(days=1), datetime.min.time()) if au else None
    return [*([colonne >= debut] if debut else []), *([colonne < fin] if fin else [])]


# --- Dire --------------------------------------------------------------------------------------------

def statut_reel(piece: Any) -> str:
    """Une facture envoyée et échue est en retard, quel que soit le mot gardé en base."""
    return str(reglements.statut_vu(piece))


def libelle_de_la_piece(piece: Any) -> str:
    statut = statut_reel(piece)
    libelle: str = "Annulée par avoir" if statut == "cancelled" and piece.status != "cancelled" else libelle_statut_pdf(statut, piece.document_type)
    if getattr(piece, "envoi_non_confirme", False):
        if statut == "sent":
            libelle = "Émis" if piece.document_type == "devis" else "Émise"
        return f"{libelle}, envoi non confirmé"
    return libelle


def _jour(valeur: datetime | None) -> str:
    return valeur.date().isoformat() if valeur else ""


def tva_par_taux(pieces: Iterable[Any]) -> dict[Decimal, tuple[Decimal, Decimal]]:
    """{taux: (base HT, TVA)}, sur les montants enregistrés ligne à ligne ; un avoir se retranche."""
    groupes: dict[Decimal, tuple[Decimal, Decimal]] = {}
    for piece in pieces:
        signe = -1 if piece.document_type == "avoir" else 1
        for ligne in piece.lines:
            taux = Decimal(str(ligne.tva_rate)).normalize() if piece.tva_applicable else Decimal(0)
            base, taxe = groupes.get(taux, (Decimal(0), Decimal(0)))
            groupes[taux] = (base + signe * _dec(ligne.total_ht), taxe + signe * (_dec(ligne.total_ttc) - _dec(ligne.total_ht)))
    return dict(sorted(groupes.items()))


def _montants(piece: Any) -> str:
    texte = f"{piece.total_ttc:.2f} {piece.currency} TTC ({_dec(piece.subtotal_ht)} HT, TVA {_dec(piece.total_tax)}"
    taux = tva_par_taux([piece])
    if len(taux) == 1:
        texte += f" à {_taux(next(iter(taux)))}"
    elif taux:
        texte += " : " + ", ".join(f"{abs(taxe)} à {_taux(t)} sur {abs(base)} HT" for t, (base, taxe) in taux.items())
    return texte + ")"


def _dates(piece: Any) -> str:
    emise = piece.document_type != "devis" and piece.status in EMISES
    if piece.document_type == "devis":
        texte = f"daté du {_jour(piece.issue_date)}, valable jusqu’au {_jour(piece.due_date)}"
    elif emise:
        texte = f"émise le {_jour(piece.issue_date)}" if piece.document_type == "facture" else f"émis le {_jour(piece.issue_date)}"
    else:
        texte = f"préparée le {_jour(piece.issue_date)}, jamais émise" if piece.document_type == "facture" else (
            f"préparé le {_jour(piece.issue_date)}, jamais émis")
    if piece.document_type == "facture":
        texte += f", échéance le {_jour(piece.due_date)}"
        if reglements.en_retard(piece) and (jours := (date_civile_paris(datetime.now(UTC)) - piece.due_date.date()).days) > 0:
            texte += f" ({jours} jour{_s(jours)} de retard)"
        elif piece.status in ("sent", "partial") and not reglements.soldee_par_avoir(piece):
            texte += " (pas encore échue)"
    avoir = reglements.avoirs_emis(piece)
    if getattr(piece, "versements", None):
        texte += ", versements reçus : " + ", ".join(
            f"{v.centimes / 100:.2f} {piece.currency} le {v.jour.isoformat()}" for v in reglements.historique(piece))
    if avoir:
        texte += f", avoirs déduits : {avoir / 100:.2f} {piece.currency}"
    if avoir or getattr(piece, "versements", None):
        texte += f", reste dû : {reglements.reste_du(piece):.2f} {piece.currency}"
    if piece.payment_date and piece.status == "paid":
        texte += f", {'remboursé' if piece.document_type == 'avoir' else 'payée'} le {_jour(piece.payment_date)}"
    return texte


def nom_du_client(piece: Any, contact: Any) -> str:
    """L'entreprise facturée d'abord, la personne ensuite : « La Table des Lices (Sandrine Coustet) »."""
    personne = str(piece.client_name or (contact.display_name if contact is not None else "") or "").strip()
    societe = str(piece.client_company or (contact.company if contact is not None else "") or "").strip()
    if societe and personne and societe.casefold() not in personne.casefold():
        return f"{societe} ({personne})"
    return societe or personne or "client inconnu"


def numero(piece: Any) -> str:
    """Un brouillon n'a pas encore de numéro ; son jeton sert à le retrouver, il ne se cite pas à la personne."""
    if str(piece.invoice_number).startswith("PROV-"):
        return f"sans numéro avant l’émission (repère interne {piece.invoice_number}, à ne jamais citer)"
    return str(piece.invoice_number)


def en_une_ligne(piece: Any, contact: Any, *, detail: bool) -> str:
    texte = (f"- {_TYPES.get(piece.document_type, piece.document_type)} {numero(piece)} : {nom_du_client(piece, contact)}, "
             f"{_montants(piece)}, statut : {libelle_de_la_piece(piece).lower()}, {_dates(piece)}")
    if (piece.client_address or "").strip():
        texte += f", adresse du client : {' '.join(piece.client_address.split())[:160]}"
    if detail:
        texte += "".join(
            f"\n    · {' '.join(ligne.description.split())[:160]} : {ligne.quantity:g} × {ligne.unit_price_ht:.10g} HT, "
            f"TVA {_taux(ligne.tva_rate)}, {_dec(ligne.total_ht)} HT, {_dec(ligne.total_ttc)} TTC" for ligne in piece.lines[:20])
        if (piece.notes or "").strip():
            texte += f"\n    · Notes : {' '.join(piece.notes.split())[:300]}"
    return texte


def liste_a_verifier(
    lignes: Sequence[tuple[Any, Any]], anomalies: dict[str, str], paiement: tuple[date | None, date | None] | None,
) -> str:
    """Signaler aussi une anomalie au-delà des premières lignes de la liste."""
    from app.services.prompt_security import get_prompt_security

    avis = [f"- {numero(p)}, {nom_du_client(p, c)} · à vérifier. {anomalies[p.id]}"
            for p, c in lignes if p.id in anomalies]
    saines = [(p, c) for p, c in lignes if p.id not in anomalies and (not paiement or reglements.pendant(p, *paiement))]
    texte = avis[:LISTEES] + [en_une_ligne(p, c, detail=False) for p, c in saines[:LISTEES]]
    contenu = get_prompt_security().sanitize_for_context("\n".join(texte), source="factures")
    return (f"{len(avis)} pièce(s) à vérifier dans Devis et factures. Paiements incertains. "
            f"Aucun total ni relance à proposer. {len(saines)} autre(s) pièce(s) pour ce filtre.\n{contenu}")


def _sommes(pieces: Sequence[Any]) -> str:
    """« 1524.00 EUR TTC (1270.00 HT, TVA 254.00) », avoirs retranchés."""
    signees = [(-1 if p.document_type == "avoir" else 1, p) for p in pieces]
    ht, tva, ttc = (sum((s * _dec(getattr(p, champ)) for s, p in signees), Decimal(0)) for champ in ("subtotal_ht", "total_tax", "total_ttc"))
    return f"{ttc:.2f} {pieces[0].currency} TTC ({ht:.2f} HT, TVA {tva:.2f})"


def _par_groupe(titre: str, pieces: Sequence[Any], cle: Any, *, limite: int) -> str:
    groupes: dict[tuple[str, str], list[Any]] = {}
    for piece in pieces:
        groupes.setdefault((cle(piece), piece.currency), []).append(piece)
    if len(groupes) < 2:
        return ""
    ordre = sorted(groupes.items()) if titre.startswith("Par mois") else sorted(
        groupes.items(), key=lambda g: -sum(_dec(p.total_ttc) * (-1 if p.document_type == "avoir" else 1) for p in g[1]))
    lignes = [f"- {nom} : {len(lot)} pièce{_s(len(lot))}, {_sommes(lot)}" for (nom, _), lot in ordre[:limite]]
    reste = len(ordre) - len(lignes)
    return f"\n{titre} :\n" + "\n".join(lignes) + (f"\n- et {reste} autre{_s(reste)}" if reste > 0 else "")


def par_statut(pieces: Sequence[Any]) -> str:
    """« 2 factures (brouillon), 937.50 EUR TTC (…) ; 1 devis (accepté), … »"""
    groupes: dict[tuple[str, str, str], list[Any]] = {}
    for piece in pieces:
        libelle = libelle_de_la_piece(piece).lower()
        groupes.setdefault((_TYPES.get(piece.document_type, piece.document_type).lower(), libelle, piece.currency), []).append(piece)
    # Chaque groupe est d'un seul type : son total se dit positif, avoir compris.
    return " ; ".join(f"{len(lot)} {type_}{_s(len(lot)) if type_ != 'devis' else ''} ({libelle}), {_sommes(lot).replace('-', '')}"
                      for (type_, libelle, _), lot in groupes.items())


def totaux(pieces: Sequence[Any], noms: dict[str, str], *, sur_paiement: bool) -> str:
    """Tous les totaux utiles, sur toutes les pièces trouvées et non sur les dix listées."""
    if len(pieces) < 2:
        return ""
    texte = f"\nTotal, toutes pièces trouvées : {par_statut(pieces)}."
    emises = [p for p in pieces if p.document_type in ("facture", "avoir") and p.status in EMISES]
    for devise in dict.fromkeys(p.currency for p in emises):
        lot = [p for p in emises if p.currency == devise]
        if not any(p.document_type == "facture" for p in lot):
            continue
        texte += (f"\n{'Encaissé' if sur_paiement else 'Facturé'} net (factures émises moins avoirs émis, brouillons et devis exclus) : {_sommes(lot)}. "
                  "TVA par taux : " + " ; ".join(f"{_taux(t)} : {taxe:.2f} sur {base:.2f} HT" for t, (base, taxe) in tva_par_taux(lot).items()) + ".")
    if len(emises) > 1:
        texte += _par_groupe("Par mois (émises, avoirs déduits)", emises, lambda p: (
            f"{(p.payment_date if sur_paiement and p.payment_date else p.issue_date):%Y-%m}"), limite=24)
        if len(pieces) > LISTEES:
            # Dix pièces seulement sont listées : la plus grosse peut ne pas y être.
            grosses = sorted((p for p in emises if p.document_type == "facture"), key=lambda p: -_dec(p.total_ttc))[:3]
            texte += "\nPlus grosses factures : " + " ; ".join(
                f"{numero(p)}, {noms[p.id]}, {_montants(p)}, émise le {_jour(p.issue_date)}" for p in grosses) + "."
            texte += _par_groupe("Par client (émises, avoirs déduits)", emises, lambda p: noms[p.id], limite=12)
    return texte


#: Une consigne au modèle : elle vit hors des données, qui portent des noms de clients.
CONSIGNE_DE_RELANCE = (
    " Pour relancer, tiens-toi aux factures en retard, sans demander lesquelles. Celles qui ne sont pas encore à échéance se citent dans ta réponse, avec leur "
    "date : aucun mail pour elles, et aucune mention dans le mail d'une facture en retard, sauf si l'utilisateur a nommé lui-même "
    "cette facture ou ce client.")


def a_relancer(pieces: Sequence[Any], noms: dict[str, str]) -> str:
    """Pour une relance, le montant à demander est le reste, jamais le TTC initial."""
    dues = [p for p in pieces if p.document_type == "facture" and p.status in reglements.OUVERTES and not reglements.soldee_par_avoir(p)]
    a_venir = [p for p in dues if not reglements.en_retard(p)]
    retards = [p for p in dues if reglements.en_retard(p)]
    if not a_venir and not any(p.status == "partial" or reglements.avoirs_emis(p) for p in dues):
        return ""

    def dire(lot: list[Any]) -> str:
        ordre = sorted(lot, key=lambda p: p.due_date.replace(tzinfo=None))
        return " ; ".join(f"{numero(p)}, {noms[p.id]}, reste dû {reglements.reste_du(p):.2f} {p.currency}, "
                          f"échéance le {_jour(p.due_date)}" for p in ordre[:30])

    texte = f"\nEn retard, à relancer : {dire(retards) if retards else 'aucune'}."
    if a_venir:
        texte += f"\nPas encore à échéance, à citer sans relancer : {dire(a_venir)}."
    return texte


def _tva_encaissee(mouvements: Sequence[tuple[Any, Any]], devise: str) -> str:
    """La TVA comprise dans l'argent reçu : un versement de 30 % porte 30 % de la TVA de sa facture, taux par taux."""
    recu: dict[Decimal, Fraction] = {}
    taxes: dict[Decimal, Fraction] = {}
    for versement, piece in mouvements:
        if piece.currency != devise or not (ttc := round(float(piece.total_ttc) * 100)):
            continue
        part = Fraction(versement.centimes, ttc)
        for taux, (base, taxe) in tva_par_taux([piece]).items():
            recu[taux] = recu.get(taux, Fraction(0)) + part * Fraction(base + taxe)
            taxes[taux] = taxes.get(taux, Fraction(0)) + part * Fraction(taxe)

    def centime(valeur: Fraction) -> Decimal:
        return (Decimal(valeur.numerator) / Decimal(valeur.denominator)).quantize(Decimal("0.01"), ROUND_HALF_UP)

    return " ; ".join(f"{_taux(t)} : {centime(taxes[t]):.2f} sur {centime(recu[t]) - centime(taxes[t]):.2f} HT" for t in sorted(recu))


def encaissements(
    pieces: Sequence[Any], noms: dict[str, str], periode: tuple[date | None, date | None], fil: str | None,
    corrigees: Mapping[str, Any] | None = None,
) -> str:
    """Une ligne par mouvement, y compris si la facture a depuis été soldée."""
    from app.services.prompt_security import get_prompt_security

    lignes = ["| Date | Pièce | Client | Reçu | Devise |", "| --- | --- | --- | --- | --- |"]
    totaux: dict[str, int] = {}
    mouvements = [(v, p) for p in pieces for v in reglements.pendant(p, *periode, corrigees)]
    for v, p in sorted(mouvements, key=lambda couple: couple[0].jour):
        n = -v.centimes if p.document_type == "avoir" else v.centimes
        totaux[p.currency] = totaux.get(p.currency, 0) + n
        lignes.append(f"| {v.jour:%d/%m/%Y} | {cellule_pour_classeur(numero(p))} | {cellule_pour_classeur(noms[p.id])} | {n / 100:.2f} | {p.currency} |")
    totaux_lus = " ".join(f"Encaissé net : {n / 100:.2f} {devise}. TVA comprise dans ces sommes, par taux : {_tva_encaissee(mouvements, devise)}."
                          for devise, n in totaux.items())
    texte = f"{len(pieces)} document(s), {len(mouvements)} mouvement(s). {totaux_lus}\n"
    texte += str(get_prompt_security().sanitize_for_context("\n".join(lignes[:LISTEES + 2]), source="factures"))
    if len(mouvements) > LISTEES:
        texte += f"\nLes {LISTEES} premiers mouvements sont affichés, tous sont comptés."
    if fil:
        tableau = "\n".join(lignes)
        cle = ranger(fil, (tableau, tableau))
        texte += f"\nPour un fichier, utilise [[pieces:{cle}]] seul sur une ligne pour le détail de tous les versements."
    return texte


# --- Le tableau complet, pour un fichier ---------------------------------------------------------------

MARQUEUR = re.compile(r"\[\[\s*pieces\s*:\s*([\w-]+)\s*\]\]", re.IGNORECASE)
#: Par fil, deux versions du même tableau : (à calculer dans un classeur, à lire dans un PDF, un Word ou une présentation).
_releves: dict[str, dict[str, tuple[str, str]]] = {}
_RELEVES_PAR_FIL, _FILS = 8, 50


def tableau(pieces: Sequence[Any], noms: dict[str, str]) -> str:
    """Une ligne par pièce, de la plus ancienne à la plus récente. Un avoir est négatif : les sommes donnent le net."""
    ordre = sorted(pieces, key=lambda p: (p.issue_date.replace(tzinfo=None), p.invoice_number))
    taux = [t for t in tva_par_taux(ordre) if t]
    devises = len({p.currency for p in ordre}) > 1
    des_devis = all(p.document_type == "devis" for p in ordre)
    entetes = ["Date", "Numéro", "Type", "Client", "Total HT", *(f"TVA {_taux(t)}" for t in taux), *(["TVA totale"] if len(taux) != 1 else []),
               "Total TTC", *(["Devise"] if devises else []), "Statut", *(["Valable jusqu’au"] if des_devis else ["Échéance", "Payée le"])]
    # L'entreprise facturée, au bout : l'export pour la comptable disait « Sandrine Coustet » pour un restaurant (0.93, passe 8).
    societes = {p.id: (p.client_company or "").strip() for p in ordre}
    avec_societe = any(societes[p.id] and societes[p.id] != p.client_name for p in ordre)
    entetes += ["Entreprise"] if avec_societe else []
    lignes = []
    for p in ordre:
        signe = -1 if p.document_type == "avoir" else 1
        des_taux = tva_par_taux([p])
        lignes.append([
            f"{p.issue_date:%d/%m/%Y}", "Brouillon" if str(p.invoice_number).startswith("PROV-") else p.invoice_number,
            _TYPES.get(p.document_type, p.document_type), p.client_name or noms[p.id], f"{signe * _dec(p.subtotal_ht):.2f}",
            *(f"{des_taux.get(t, (Decimal(0), Decimal(0)))[1]:.2f}" for t in taux), *([f"{signe * _dec(p.total_tax):.2f}"] if len(taux) != 1 else []),
            f"{signe * _dec(p.total_ttc):.2f}", *([p.currency] if devises else []),
            libelle_de_la_piece(p), f"{p.due_date:%d/%m/%Y}" if p.document_type != "avoir" else "",
            *([] if des_devis else [f"{p.payment_date:%d/%m/%Y}" if p.payment_date and p.status == "paid" else ""]),
            *([societes[p.id]] if avec_societe else []),
        ])
    if not devises:
        premiere, derniere = entetes.index("Total HT"), entetes.index("Total TTC")
        lignes.append(["Total", "", "", "", *(f"=SUM({chr(65 + c)}2:{chr(65 + c)}{len(ordre) + 1})" for c in range(premiere, derniere + 1)), *[""] * (len(entetes) - derniere - 1)])
    rendu = [entetes, ["---"] * len(entetes), *([cellule_pour_classeur(str(c)) if not str(c).startswith("=SUM(") else c for c in ligne] for ligne in lignes)]
    return "\n".join("| " + " | ".join(ligne) + " |" for ligne in rendu)


def _a_lire(montant: Decimal, devise: str) -> str:
    entier, centimes = f"{montant:,.2f}".split(".")
    return f"{entier.replace(',', chr(0xA0))},{centimes}{chr(0xA0)}{'€' if devise == 'EUR' else devise}"


def tableau_a_lire(pieces: Sequence[Any], noms: dict[str, str]) -> str:
    """Hors d'un classeur : sept colonnes, des totaux déjà calculés, puis la TVA par taux."""
    ordre = sorted(pieces, key=lambda p: (p.issue_date.replace(tzinfo=None), p.invoice_number))
    signes = [(-1 if p.document_type == "avoir" else 1, p) for p in ordre]
    rendu = [["Date", "Numéro", "Client", "HT", "TVA", "TTC", "Statut"], ["---"] * 7]
    for signe, p in signes:
        genre = "" if p.document_type == "facture" else f" ({_TYPES.get(p.document_type, p.document_type).lower()})"
        rendu.append([
            f"{p.issue_date:%d/%m/%Y}", ("Brouillon" if str(p.invoice_number).startswith("PROV-") else p.invoice_number) + genre,
            cellule_pour_classeur(noms[p.id]), *(_a_lire(signe * _dec(m), p.currency) for m in (p.subtotal_ht, p.total_tax, p.total_ttc)),
            libelle_de_la_piece(p)])
    for devise in dict.fromkeys(p.currency for p in ordre):
        lot = [(s, p) for s, p in signes if p.currency == devise]
        rendu.append(["**Total**", "", "", *(f"**{_a_lire(sum((s * _dec(getattr(p, c)) for s, p in lot), Decimal(0)), devise)}**"
                                             for c in ("subtotal_ht", "total_tax", "total_ttc")), ""])
    texte = "\n".join("| " + " | ".join(ligne) + " |" for ligne in rendu)
    if len({p.currency for p in ordre}) == 1 and len(taux := tva_par_taux(ordre)) > 1:
        texte += "\n\n| Taux de TVA | Base HT | TVA |\n| --- | --- | --- |\n" + "\n".join(
            f"| {_taux(t)} | {_a_lire(base, ordre[0].currency)} | {_a_lire(taxe, ordre[0].currency)} |" for t, (base, taxe) in taux.items())
    return texte


def deposer(conversation_id: str | None, pieces: Sequence[Any], noms: dict[str, str]) -> str:
    """Le tableau attend son fichier. Rend la phrase qui dit au modèle comment le poser."""
    if not conversation_id or len(pieces) < 2:
        return ""
    # Un brouillon ou un devis additionné aux factures émises fausse le total remis à la comptable.
    emises = [p for p in pieces if p.document_type in ("facture", "avoir") and p.status in EMISES]
    autres = [p for p in pieces if p not in emises]
    reperes = [(lot, ranger(conversation_id, (tableau(lot, noms), tableau_a_lire(lot, noms)))) for lot in (emises, autres) if lot]
    premier, cle = reperes[0]
    quoi = "factures et avoirs émis" if premier is emises else "pièces"
    return (
        f"\n\nPour un fichier (export, tableau pour la comptabilité) : écris la ligne [[pieces:{cle}]] seule dans content de generate_document, sans aucun "
        f"tableau recopié. L’application y place ces {len(premier)} {quoi}, une ligne par pièce, avec HT, TVA par taux, TTC, statut, échéance, date de "
        "paiement et le total. Prépare le fichier sans demander d’autre précision."
        + (f" Les {len(autres)} brouillons ou devis n’y sont pas ; à ajouter seulement sur demande, à part : [[pieces:{reperes[1][1]}]]." if len(reperes) > 1 else "")
    )


def ranger(conversation_id: str, contenu: tuple[str, str]) -> str:
    fil = _releves.setdefault(conversation_id, {})
    cle = str(max((int(c) for c in fil), default=0) + 1)
    fil[cle] = contenu
    while len(fil) > _RELEVES_PAR_FIL:
        fil.pop(next(iter(fil)))
    while len(_releves) > _FILS:
        _releves.pop(next(iter(_releves)))
    return cle


def refus_de_reference(contenu: Any, conversation_id: str | None) -> str | None:
    if not isinstance(contenu, str):
        return None
    fil = _releves.get(conversation_id or "", {})
    if all(m[1] in fil for m in MARQUEUR.finditer(contenu)):
        return None
    return "ce tableau n'est plus disponible : appelle d'abord search_invoices (factures, devis) ou read_contact avec « tous » (clients), puis reprends le repère donné"


def inserer(contenu: str, conversation_id: str | None, *, classeur: bool) -> str:
    """Le repère devient le tableau, sur la carte comme dans le fichier."""
    fil = _releves.get(conversation_id or "", {})
    return MARQUEUR.sub(lambda m: f"\n{fil[m[1]][0 if classeur else 1]}\n" if m[1] in fil else m[0], contenu)
