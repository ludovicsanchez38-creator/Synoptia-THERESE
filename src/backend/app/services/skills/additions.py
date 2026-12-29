"""L'addition du modèle, refaite avant la carte (0.94).

Hors d'une formule d'Excel, personne ne recomptait : « Total HT 560,50 € » sous trois lignes qui font 550,50 € partait dans le
contrat. Chaque tableau et chaque liste de montants du contenu est relu : le total contre ses lignes, la TVA contre son taux,
quantité × prix contre le montant. Un écart revient au modèle ; s'il insiste, la personne le lit.

Le contrôle préfère se taire : un total qui retombe sur une lecture plausible de ses lignes passe, une colonne qui mêle des
textes ou des unités n'est pas jugée."""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from itertools import accumulate, product

from app.services.skills.formules_tableur import lire_nombre
from app.services.skills.markdown_table import cellules_markdown, rang_complet
from app.services.skills.quantites_ecrites import nombre_avec_son_unite

_SEPARATION = re.compile(r"\|?(?:\s*:?-{2,}:?\s*\|?)+")
_VIDE = {"", "-", "–", "—", "/", "x"}
_QUALITE = (r"(?: (?:général|ht|ttc|h\.t\.|t\.t\.c\.|hors taxes?|toutes taxes comprises|net|net ht|net ttc|à payer|à régler|du devis|de la commande|de la facture|des (?:travaux|fournitures|achats|ventes|charges|"
            r"dépenses|recettes|heures|prestations)|recettes|dépenses|charges|achats|ventes|heures|fournitures|matériel|main d['’]œuvre|semaine|mois|année|annuel|"
            r"de l['’]année|de la semaine|du (?:mois|trimestre)|t[1-4]|(?:1er|[2-4]e) trimestre))*")
_TOTAL = re.compile(rf"(?:montant |prix )?(?:sous-|sous )?total{_QUALITE}(?: \([^)]*\))?|(?:montant )?net (?:ht|ttc|à payer|à régler)", re.IGNORECASE)
_TVA = re.compile(r"(?:montant )?(?:de la )?t\.?v\.?a\.?(?: à| au taux de)? ?\(?(?P<taux>\d{1,2}(?:[.,]\d{1,2})?) ?%\)?", re.IGNORECASE)
_AUTRE_TVA = re.compile(r"\bt\.?v\.?a\b", re.IGNORECASE)
_DEJA_VERSE = re.compile(r"^acompte(?:\s+(?:déjà )?(?:versé|payé|reçu|réglé))?\b", re.IGNORECASE)
_SANS_SOMME = re.compile(r"unitaire|\bpu\b|\btaux\b|moyen|%|\bparts?\b|\btarif|n°|numéro|année|\bdate|\bcode|réf|\btél|cumul|solde|\breste à|restant", re.IGNORECASE)
_QUANTITE = re.compile(r"(?:quantités?|qtés?|nombre|nb|heures?|durée|surface|jours?)\b", re.IGNORECASE)
_PRIX = re.compile(r"(?:prix|tarif|taux horaire|pu|p\.u\.?)\b", re.IGNORECASE)
_MONTANT = re.compile(r"(?:montant|total|sous-total)\b", re.IGNORECASE)
_EN_LISTE = re.compile(r"^\s*(?:[-*•]\s+|\d{1,2}[.)]\s+)?(?P<l>[^:|\n]{2,80}?)\s*(?::|\.{3,}|\s[–—-]\s)\s*(?P<v>[^:|\n]{1,24}?)\s*$")
_CENTIME = Decimal("0.021")


@dataclass
class _Case:
    libelle: str
    valeur: Decimal | None
    unite: str
    genre: str = "ligne"
    taux: Decimal | None = None


def _nu(texte: str) -> str:
    return re.sub(r"\*\*|__|`|(?<!\w)\*|\*(?!\w)", "", texte).replace("\u00a0", " ").replace("\u202f", " ").strip()


def _nombre(texte: str) -> tuple[Decimal, str] | None:
    """« 1 250,00 € » -> (1250, « € »), « 85 m² » -> (85, « m² »). None : un texte, ou une formule."""
    lu = lire_nombre(texte)
    if lu is not None:
        try:
            return Decimal(str(lu.valeur)), "€" if "€" in (lu.format or "") else "%" if "%" in (lu.format or "") else ""
        except InvalidOperation:
            return None
    avec = nombre_avec_son_unite(texte)
    return (Decimal(str(avec[0])), avec[1]) if avec else None


def _fr(valeur: Decimal) -> str:
    entier, decimales = f"{abs(valeur):,.2f}".split(".")
    return ("-" if valeur < 0 else "") + entier.replace(",", " ") + (f",{decimales}" if decimales != "00" else "")


def _tableaux(contenu: str) -> list[list[list[str]]]:
    lignes, rendus, i = contenu.split("\n"), [], 1
    while i < len(lignes):
        if "|" in lignes[i] and _SEPARATION.fullmatch(lignes[i].strip()) and "|" in lignes[i - 1]:
            rangs = [[_nu(c) for c in cellules_markdown(lignes[i - 1])]]
            i += 1
            while i < len(lignes) and "|" in lignes[i]:
                if not _SEPARATION.fullmatch(lignes[i].strip()):
                    rangs.append([_nu(c) for c in cellules_markdown(lignes[i])])
                i += 1
            large = max(len(r) for r in rangs)
            rendus.append([rang_complet(r, large) for r in rangs])  # « | Total | 1286 | » se compare aux montants, pas aux quantités
        i += 1
    return rendus


def _listes(contenu: str) -> list[list[list[str]]]:
    """« - Bois : 120 € », « - Colle : 30 € », « Total : 150 € » : un tableau à deux colonnes."""
    rendus: list[list[list[str]]] = []
    courant: list[list[str]] = []
    for ligne in [*contenu.split("\n"), "#"]:
        nue = _nu(ligne)
        if not nue:
            continue
        lue = _EN_LISTE.match(nue)
        if lue and "€" in lue["v"] and _nombre(lue["v"].strip()):
            courant.append([lue["l"].strip(), lue["v"].strip()])
        else:
            if len(courant) >= 3:
                rendus.append([["", "Montant (€)"], *courant])
            courant = []
    return rendus


def _colonne(rangs: list[list[str]], j: int) -> list[_Case] | None:
    """Les cases remplies d'une colonne, ou None quand elle n'est pas faite de nombres."""
    cases = []
    for rang in rangs[1:]:
        texte = rang[j]
        if texte.casefold() in _VIDE:
            continue
        lu = _nombre(texte)
        if lu is None:
            return None
        libelle = next((c for k, c in enumerate(rang) if k != j and c and _nombre(c) is None), "")
        case = _Case(" ".join(libelle.rstrip(" :").split()), *lu)
        if _TOTAL.fullmatch(case.libelle):
            case.genre = "total"
        elif tva := _TVA.fullmatch(case.libelle):
            case.genre, case.taux = "tva", Decimal(tva["taux"].replace(",", ".")) / 100
        elif _AUTRE_TVA.search(case.libelle):
            case.genre = "tva"
        cases.append(case)
    unites = {c.unite for c in cases}
    if len(unites) > 1 or "%" in unites:
        return None
    return cases


def _montant_net(case: _Case) -> Decimal:
    valeur = case.valeur or Decimal(0)
    return -abs(valeur) if _DEJA_VERSE.match(case.libelle) else valeur


def _lectures(avant: list[_Case]) -> set[Decimal]:
    """Toutes les façons ordinaires d'arriver à un total : ses lignes, depuis le dernier total, les sous-totaux, le net plus la TVA."""
    valeurs = [c.valeur for c in avant if c.valeur is not None]
    lues = set(accumulate(reversed(valeurs)))
    lues.add(sum((_montant_net(c) for c in avant if c.genre != "total"), Decimal(0)))
    lues.add(sum((c.valeur or Decimal(0) for c in avant if c.genre == "ligne"), Decimal(0)))
    lues.add(sum((c.valeur or Decimal(0) for c in avant if c.genre == "total"), Decimal(0)))
    lues.add(sum((c.valeur or Decimal(0) for c in avant if c.genre != "total"), Decimal(0)))
    rang = max((i for i, c in enumerate(avant) if c.genre == "total"), default=None)
    if rang is not None:
        suite = [c.valeur or Decimal(0) for c in avant[rang + 1:]][:5]
        for signes in product((1, -1, 0), repeat=len(suite)):
            lues.add((avant[rang].valeur or Decimal(0)) + sum((s * v for s, v in zip(signes, suite, strict=True)), Decimal(0)))
    if len(valeurs) == 2:
        lues.add(valeurs[0] * valeurs[1])  # « Quantité 12 », « Prix 8,50 € », « Total 102 € »
    return lues


def _totaux(cases: list[_Case]) -> list[str]:
    dits = []
    taxes = sum(c.genre == "tva" for c in cases)
    # Un total général isolé peut précéder le détail ou s'intercaler entre deux lignes.
    if not taxes and len(cases) >= 3 and sum(c.genre == "total" for c in cases) == 1:
        for i, c in enumerate(cases[:-1]):
            if c.genre == "total" and c.libelle.casefold() == "total général":
                cases = [*cases[:i], *cases[i + 1:], c]
                break
    for i, case in enumerate(cases):
        avant = cases[:i]
        if case.valeur is None or not avant:
            continue
        if case.genre == "total" and len(avant) >= 2:
            rang = max((k for k, c in enumerate(avant) if c.genre == "total"), default=None)
            suite = avant[rang + 1:] if rang is not None else avant
            # Un net explicite déduit les acomptes, même écrits sans signe.
            # Un relevé de seuls acomptes en donne au contraire la somme.
            acomptes = [c for c in suite if _DEJA_VERSE.match(c.libelle)]
            net = re.search(r"à (?:payer|régler)$", case.libelle, re.IGNORECASE)
            if acomptes and len(acomptes) == len(avant):
                juste = sum((c.valeur or Decimal(0) for c in avant), Decimal(0))
            elif net and acomptes and (rang is None or len(acomptes) == len(suite)):
                juste = sum((_montant_net(c) for c in avant[rang or 0:]), Decimal(0))
            elif (rang is not None and avant[rang].libelle.casefold() == "total ht" and case.libelle.casefold() == "total ttc"
                  and suite and all(c.genre == "tva" and c.taux is not None for c in suite)):
                # Aucun taux ne peut être omis pour retrouver le TTC d'un récapitulatif.
                juste = sum((c.valeur or Decimal(0) for c in avant[rang:]), Decimal(0))
            elif any(abs(case.valeur - lue) <= _CENTIME for lue in _lectures(avant)):
                continue
            else:
                lignes = [c for c in avant[(rang or 0):] if c.valeur is not None] if rang is not None and any(c.genre == "tva" for c in suite) else [
                    c for c in suite if c.valeur is not None] or avant
                juste = sum((_montant_net(c) for c in lignes), Decimal(0))
            if abs(case.valeur - juste) > _CENTIME:
                dits.append(f"« {case.libelle} » dit {_fr(case.valeur)}, ses lignes font {_fr(juste)}")
        elif case.genre == "tva" and case.taux is not None and taxes == 1:
            totaux = [c.valeur for c in avant if c.genre == "total" and c.valeur is not None]
            lignes_seules = sum((c.valeur or Decimal(0) for c in avant if c.genre == "ligne"), Decimal(0))
            if all(abs(abs(case.valeur) - abs(base * case.taux)) > _CENTIME for base in [*totaux, lignes_seules]):
                dits.append(f"« {case.libelle} » dit {_fr(case.valeur)}, {_fr(case.taux * 100)} % de {_fr(totaux[-1] if totaux else lignes_seules)} font {_fr((totaux[-1] if totaux else lignes_seules) * case.taux)}")
    return dits


def _produits(rangs: list[list[str]]) -> list[str]:
    """Quantité × prix unitaire = montant, ligne par ligne, quand le tableau a une seule colonne de chaque."""
    entete = rangs[0]
    if any(re.search(r"remise|chute|coef|majoration|cotisation", e, re.IGNORECASE) for e in entete):
        return []
    q, m = ([j for j, e in enumerate(entete) if motif.match(e)] for motif in (_QUANTITE, _MONTANT))
    p = [j for j, e in enumerate(entete) if _PRIX.match(e) and j not in m]
    if len(m) > 1:
        m = [j for j in m if not re.search(r"ttc|tva", entete[j], re.IGNORECASE)]
    if not len(q) == len(p) == len(m) == 1 or ("ttc" in entete[m[0]].casefold()) != ("ttc" in entete[p[0]].casefold()):
        return []
    justes, faux = 0, []
    for rang in rangs[1:]:
        lus = [_nombre(rang[j]) for j in (q[0], p[0], m[0])]
        if None in lus:
            continue
        quantite, prix, montant = (lu[0] for lu in lus if lu)
        attendu = quantite * prix
        if abs(attendu - montant) <= _CENTIME:
            justes += 1
        else:
            faux.append((abs(attendu - montant) <= abs(attendu) / 10, f"{rang[q[0]]} × {rang[p[0]]} font {_fr(attendu)}, « {rang[0]} » dit {_fr(montant)}"))
    return [dit for proche, dit in faux if proche or justes]


def additions_fausses(contenu: str) -> list[str]:
    """Une phrase par calcul qui ne tombe pas juste."""
    return erreurs_des_tableaux([*_tableaux(contenu), *_listes(contenu)])


def erreurs_des_tableaux(tableaux: list[list[list[str]]], *, entete_facultative: bool = False) -> list[str]:
    """Relire les colonnes d'une proposition ou celles du fichier réellement composé."""
    dits: list[str] = []
    for rangs in tableaux:
        # Une grille Word peut commencer par un poste chiffré, voire par le HT du récapitulatif.
        if entete_facultative and rangs and any("€" in c and _nombre(c) for c in rangs[0]):
            rangs = [[""] * len(rangs[0]), *rangs]
        if len(rangs) < 3 or any(c.startswith("=") for r in rangs[1:] for c in r):
            continue  # les formules ont leur propre contrôle
        dits += _produits(rangs)
        montants = [j for j, e in enumerate(rangs[0]) if _MONTANT.match(e)]
        for j, entete in enumerate(rangs[0]):
            if _SANS_SOMME.search(entete) or (_PRIX.match(entete) and montants and j not in montants):
                continue
            if (cases := _colonne(rangs, j)) is not None:
                dits += _totaux(cases)
    return list(dict.fromkeys(dits))


TARIF_SANS_UNITE = "à vérifier, le tarif à l’heure a perdu son unité dans le document."


def reserve_sur_les_heures(demande: str, contenu: str) -> str:
    """Un total juste peut inclure une retenue inventée, ou perdre l'unité d'un tarif."""
    if (re.search(r"\b(?:heures?|durées?)\b|\d\s*h\b", demande, re.I)
            and re.search(r"\b(?:retrait|déduction|retenue|pause)s?\b", contenu, re.I)
            and re.search(r"=[^|\n]*-\s*[$\dA-Z]", contenu, re.I)
            and not re.search(r"\b(?:dédui\w*|décomp\w*|déduction\w*|retrai\w*|retir\w*|retenue\w*|pause\w*|enlèv\w*|soustra\w*|minutes?|min)\b", demande, re.I)):
        return "à vérifier, le tableau applique une déduction sur les heures que je ne retrouve pas dans la demande."
    if (re.search(r"\b(?:l['’]heure de|par heure|tarif horaire)\b|€/h\b", demande, re.I)
            and re.search(r"€|\beuros?\b", demande, re.I) and re.search(r"€|\beuros?\b", contenu, re.I)
            and not re.search(r"\b(?:heures?|horaire|h)\b", contenu, re.I)):
        return TARIF_SANS_UNITE
    return ""


def addition_a_revoir(contenu: str) -> str | None:
    """Pour le modèle, à la place de la carte."""
    from app.services.retouche.annonce import MARQUE_A_REVOIR

    dits = additions_fausses(contenu)
    if not dits:
        return None
    return (f"{MARQUE_A_REVOIR} : {' ; '.join(dits[:5])}. Aucune carte n'est posée. Refais ces calculs un par un, y compris ceux qui en découlent, puis rappelle "
            "generate_document avec tout le contenu. Si ces montants viennent de l'utilisateur, garde-les tels quels et dis-le-lui.")


def reserve_sur_les_additions(contenu: str) -> str:
    """Pour la personne, quand le modèle a gardé ses montants."""
    dits = additions_fausses(contenu)
    return f"à vérifier : {' ; '.join(dits[:3])}." if dits else ""
