"""Un taux écrit en centièmes devient une vraie fraction (THÉRÈSE 0.90.2).

Décision de Ludo du 08/12/2026 : sous un en-tête « (%) », le modèle écrit
souvent 5 pour 5 % et divise par 100 dans ses calculs (`=B4*C4/100`).
Affiché « 5 % » avec un format qui n'est qu'un signe écrit, la cellule
contient 5 : si la personne retape « 6 % », le tableur enregistre 0,06 et
le calcul devient cent fois trop petit. La cellule reçoit donc 0,05 au
format pourcentage, et chaque formule qui la lit perd son `/100`.

Rien n'est deviné : la conversion n'a lieu que si chaque formule qui lit
un de ces taux a une forme comprise (le taux multiplie une chaîne de
produits qui contient un « /100 »). Sinon `fractions_des_taux` rend None
et le classeur garde l'ancien affichage, juste à l'ouverture.
"""

from __future__ import annotations

import re
from typing import Any

from app.services.skills.formules_tableur import format_pourcentage
from openpyxl.formula.tokenizer import Token, Tokenizer
from openpyxl.utils.cell import range_boundaries

Cle = tuple[str, int, int]

_AGREGAT = re.compile(
    r"^=\s*(SUM|AVERAGE|MIN|MAX|MEDIAN)\(\s*(\$?[A-Z]{1,3}\$?\d+:\$?[A-Z]{1,3}\$?\d+)\s*\)\s*$",
    re.IGNORECASE,
)
_ARRONDI = re.compile(r"^=\s*ROUND\((.+),\s*(\d+)\s*\)\s*$", re.IGNORECASE)


def _est_formule(valeur: Any) -> bool:
    return isinstance(valeur, str) and valeur.startswith("=") and len(valeur) > 1


def _est_nombre(valeur: Any) -> bool:
    return isinstance(valeur, (int, float)) and not isinstance(valeur, bool)


def _jetons(formule: str) -> list[Any] | None:
    try:
        return [t for t in Tokenizer(formule).items if t.type != Token.WSPACE]
    except Exception:  # noqa: BLE001 - une formule incomprise n'est jamais convertie
        return None


def _rendu(jetons: list[Any], retires: set[int]) -> str:
    return "=" + "".join(t.value for i, t in enumerate(jetons) if i not in retires)


def _ouvrant(jeton: Any) -> bool:
    return jeton.type in (Token.FUNC, Token.PAREN) and jeton.subtype == Token.OPEN


def _fermant(jeton: Any) -> bool:
    return jeton.type in (Token.FUNC, Token.PAREN) and jeton.subtype == Token.CLOSE


def _zone(texte: str, feuille: str) -> tuple[str, int | None, int | None, int | None, int | None] | None:
    if "!" in texte:
        feuille, _, texte = texte.rpartition("!")
        if feuille.startswith("'") and feuille.endswith("'"):
            feuille = feuille[1:-1].replace("''", "'")
    try:
        c1, l1, c2, l2 = range_boundaries(texte.replace("$", ""))
    except (ValueError, TypeError):
        return None
    return feuille, c1, l1, c2, l2


def _cibles_lues(texte: str, feuille: str, cibles: set[Cle]) -> tuple[bool, bool]:
    """(lit au moins un taux, référence à une seule cellule)."""
    zone = _zone(texte, feuille)
    if zone is None:
        return False, False
    nom, c1, l1, c2, l2 = zone
    lit = any(
        nom == f
        and (c1 is None or c1 <= c) and (c2 is None or c <= c2)
        and (l1 is None or l1 <= r) and (l2 is None or r <= l2)
        for f, r, c in cibles
    )
    return lit, None not in (c1, l1) and (c1, l1) == (c2, l2)


def _debut_de_chaine(jetons: list[Any], i: int) -> int:
    """Premier jeton de la chaîne de produits (« * » et « / ») qui contient i."""
    profondeur = 0
    k = i - 1
    while k >= 0:
        t = jetons[k]
        if _fermant(t):
            profondeur += 1
        elif _ouvrant(t):
            if profondeur == 0:
                return k + 1
            profondeur -= 1
        elif profondeur == 0 and (
            t.type == Token.SEP or (t.type == Token.OP_IN and t.value not in ("*", "/", "^"))
        ):
            return k + 1
        k -= 1
    return 0


def _facteurs(jetons: list[Any], debut: int) -> list[tuple[int | None, int, int]] | None:
    """Facteurs de la chaîne : (indice de l'opérateur devant, début, fin).
    None si la chaîne porte une puissance ou un « % » : non comprise."""
    facteurs: list[tuple[int | None, int, int]] = []
    k = debut
    operateur: int | None = None
    while k < len(jetons):
        depart = k
        while k < len(jetons) and jetons[k].type == Token.OP_PRE:
            k += 1
        if k >= len(jetons):
            return None
        t = jetons[k]
        if _ouvrant(t):
            profondeur = 0
            fin = k
            while fin < len(jetons):
                if _ouvrant(jetons[fin]):
                    profondeur += 1
                elif _fermant(jetons[fin]):
                    profondeur -= 1
                    if profondeur == 0:
                        break
                fin += 1
            if fin >= len(jetons):
                return None
        elif t.type == Token.OPERAND:
            fin = k
        else:
            return None
        facteurs.append((operateur, depart, fin))
        k = fin + 1
        if k < len(jetons) and jetons[k].type == Token.OP_IN and jetons[k].value in ("*", "/"):
            operateur = k
            k += 1
            continue
        if k < len(jetons) and (
            (jetons[k].type == Token.OP_IN and jetons[k].value == "^") or jetons[k].type == Token.OP_POST
        ):
            return None
        break
    return facteurs


def _cent(jetons: list[Any], debut: int, fin: int) -> bool:
    t = jetons[debut]
    if debut != fin or t.type != Token.OPERAND or t.subtype != Token.NUMBER:
        return False
    try:
        return float(t.value) == 100
    except ValueError:
        return False


def reecrire_lecteur(formule: str, feuille: str, cibles: set[Cle]) -> str | None:
    """La formule sans le « /100 » de chaque taux qu'elle lit.

    Inchangée si elle ne lit aucun taux ; None si elle en lit un sous une
    forme non comprise (plage, diviseur, comparaison, pas de « /100 »).
    """
    jetons = _jetons(formule)
    if jetons is None:
        return None
    retires: set[int] = set()
    lit = False
    for i, t in enumerate(jetons):
        if t.type != Token.OPERAND or t.subtype != Token.RANGE:
            continue
        touche, seule = _cibles_lues(t.value, feuille, cibles)
        if not touche:
            continue
        lit = True
        if not seule:
            return None
        facteurs = _facteurs(jetons, _debut_de_chaine(jetons, i))
        if facteurs is None:
            return None
        miens = [
            f for f in facteurs
            if f[2] == i and all(jetons[x].type == Token.OP_PRE for x in range(f[1], i))
        ]
        if len(miens) != 1:
            return None
        operateur = miens[0][0]
        if operateur is not None and jetons[operateur].value != "*":
            return None
        cents = [
            f for f in facteurs
            if f[0] is not None and jetons[f[0]].value == "/" and _cent(jetons, f[1], f[2])
        ]
        if not cents or cents[0][0] in retires:
            return None
        retires |= {cents[0][0], cents[0][1]}  # type: ignore[arg-type]
    if not lit:
        return formule
    return _rendu(jetons, retires)


def reecrire_taux_calcule(formule: str) -> str | None:
    """`=B4/$B$8*100` -> `=B4/$B$8` ; `=100*B4/B8` -> `=B4/B8` ;
    `=ROUND(B4/B8*100,1)` -> `=ROUND(B4/B8,3)`. None sinon."""
    arrondi = _ARRONDI.match(formule)
    if arrondi:
        interieur = reecrire_taux_calcule("=" + arrondi.group(1))
        if interieur is None:
            return None
        return f"=ROUND({interieur[1:]},{int(arrondi.group(2)) + 2})"
    jetons = _jetons(formule)
    if not jetons:
        return None
    facteurs = _facteurs(jetons, 0)
    if not facteurs or facteurs[-1][2] != len(jetons) - 1:
        return None
    cents = [f for f in facteurs if _cent(jetons, f[1], f[2])]
    if len(cents) != 1:
        return None
    operateur, debut, _fin = cents[0]
    if operateur is not None:
        if jetons[operateur].value != "*":
            return None
        return _rendu(jetons, {operateur, debut})
    if len(facteurs) < 2 or jetons[facteurs[1][0]].value != "*":  # type: ignore[index]
        return None
    return _rendu(jetons, {debut, facteurs[1][0]})  # type: ignore[arg-type]


def _agregat_des_taux(formule: str, feuille: Any, cibles: set[Cle]) -> bool:
    """`=SUM(C4:C7)` sur la ligne Total de la colonne : la somme de
    fractions est la fraction de la somme, rien à réécrire."""
    m = _AGREGAT.match(formule)
    if not m:
        return False
    c1, l1, c2, l2 = range_boundaries(m.group(2).replace("$", ""))
    for ligne in range(int(l1), int(l2) + 1):
        for colonne in range(int(c1), int(c2) + 1):
            if (feuille.title, ligne, colonne) in cibles:
                continue
            if feuille.cell(row=ligne, column=colonne).value not in (None, ""):
                return False
    return True


def fractions_des_taux(wb: Any, cibles: list[Cle]) -> dict[Cle, Any] | None:
    """Nouvelle valeur de chaque cellule à changer pour que les taux
    `cibles` passent en fraction, ou None si une lecture n'est pas comprise."""
    ensemble = set(cibles)
    nouvelles: dict[Cle, Any] = {}
    for cle in cibles:
        nom, ligne, colonne = cle
        feuille = wb[nom]
        valeur = feuille.cell(row=ligne, column=colonne).value
        if _est_nombre(valeur):
            nouvelles[cle] = round(valeur / 100, 12)
        elif _est_formule(valeur):
            if _agregat_des_taux(valeur, feuille, ensemble):
                continue
            if reecrire_lecteur(valeur, nom, ensemble) != valeur:
                return None
            reecrite = reecrire_taux_calcule(valeur)
            if reecrite is None:
                return None
            nouvelles[cle] = reecrite
        else:
            return None
    for feuille in wb.worksheets:
        for rangee in feuille.iter_rows():
            for cell in rangee:
                cle = (feuille.title, cell.row, cell.column)
                if cle in ensemble or not _est_formule(cell.value):
                    continue
                reecrite = reecrire_lecteur(cell.value, feuille.title, ensemble)
                if reecrite is None:
                    return None
                if reecrite != cell.value:
                    nouvelles[cle] = reecrite
    return nouvelles


def format_du_taux(valeur: Any, decimales_de_colonne: int) -> str:
    """« 5 % » pour 0,05 ; « 22,5 % » ; une formule prend les décimales
    de sa colonne."""
    decimales = decimales_de_colonne
    if _est_nombre(valeur):
        centiemes = round(valeur * 100, 6)
        decimales = 0 if centiemes == round(centiemes) else (1 if round(centiemes, 1) == centiemes else 2)
    rendu: str = format_pourcentage(decimales)
    return rendu
