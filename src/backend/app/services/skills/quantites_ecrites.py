"""« 42 kg », « 48 €/h », « 08:00 », « 3h30 » : une case écrite avec son unité se calcule (0.94).

Le modèle écrit la quantité comme on la dit. Pour le tableur, « 42 kg » est du texte : une somme en faisait zéro sans un
mot, un produit donnait #VALUE! et le classeur était refusé après l'accord. Une case qu'un calcul lit devient un nombre, et
son format garde l'unité à l'écran. Les autres textes ne bougent pas."""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

from app.services.skills.formules_tableur import lire_nombre
from openpyxl.formula import Tokenizer
from openpyxl.formula.tokenizer import Token
from openpyxl.styles import Alignment
from openpyxl.utils import range_boundaries

_ESPACES = "[ \u00a0\u202f]"
_QUANTITE = re.compile(
    rf"(?P<n>[+\-\u2212\u2013]?{_ESPACES}?\d(?:[\d \u00a0\u202f]*\d)?(?:[.,]\d+)?)(?P<e>{_ESPACES}?)"
    r"(?P<u>(?:€|EUR|euros?)?\s?/?\s?[^\W\d_][^\d|\"=]{0,18}[23]?)")
_HEURE = re.compile(rf"(?P<h>\d{{1,3}}){_ESPACES}?(?:(?P<deux>:)(?P<m>[0-5]\d)|[hH]{_ESPACES}?(?P<m2>[0-5]\d)?)")
#: L'heure devient une fraction de jour, comme quand on la tape dans le tableur.
_EN_JOURS = re.compile(r"(?<![\d.])(?:24|1440)(?![\d.])|\b(?:HOUR|MINUTE|TIME|MOD)\(", re.IGNORECASE)
FORMAT_HEURE, FORMAT_DUREE = "hh:mm", "[h]:mm"

#: Fonctions dont un argument seulement s'additionne ; les autres cherchent ou comparent du texte.
_SOMMES_A_CRITERE = {"SUMIF": 2, "AVERAGEIF": 2, "SUMIFS": 0, "AVERAGEIFS": 0, "MAXIFS": 0, "MINIFS": 0}
_CALCULS = {"SUM", "AVERAGE", "PRODUCT", "SUMPRODUCT", "MIN", "MAX", "ROUND", "ROUNDUP", "ROUNDDOWN", "ABS", "INT", "MOD", "SUBTOTAL", "MEDIAN"}
_BRANCHES = {"IF", "IFERROR", "AND", "OR", "NOT"}


def _est_formule(valeur: Any) -> bool:
    return isinstance(valeur, str) and valeur.startswith("=") and len(valeur) > 1


def lectures(formule: str, feuille: str) -> Iterator[tuple[str, int, int, int, int, bool]]:
    """(onglet, colonnes et lignes, plage) de chaque case que la formule calcule : ni critère, ni recherche, ni comparaison à du texte."""
    try:
        jetons = [j for j in Tokenizer(formule).items if j.type != Token.WSPACE]
    except Exception:  # noqa: BLE001 - une formule illisible se dira au contrôle
        return
    pile: list[list[Any]] = []
    for rang, jeton in enumerate(jetons):
        if jeton.type == Token.FUNC and jeton.subtype == Token.OPEN:
            pile.append([jeton.value[:-1].upper().removeprefix("_XLFN."), 0])
        elif jeton.type in (Token.FUNC, Token.PAREN) and jeton.subtype == Token.CLOSE:
            if pile:
                pile.pop()
        elif jeton.type == Token.PAREN:
            pile.append(["", 0])
        elif jeton.type == Token.SEP and pile:
            pile[-1][1] += 1
        elif jeton.type == Token.OPERAND and jeton.subtype == Token.RANGE:
            nom, argument = next(((n, a) for n, a in reversed(pile) if n), ("", 0))
            voisins = [j.value for j in (*jetons[max(0, rang - 1):rang], *jetons[rang + 1:rang + 2]) if j.type in (Token.OP_IN, Token.OP_PRE, Token.OP_POST)]
            if any(v in ("=", "<>", "&") for v in voisins):
                continue
            plage = ":" in jeton.value
            seule = not voisins and pile and pile[-1][0] == nom
            if nom in _SOMMES_A_CRITERE:
                if argument != _SOMMES_A_CRITERE[nom]:
                    continue
            elif nom and nom not in _CALCULS and (nom not in _BRANCHES or seule):
                continue
            elif not nom and not voisins:
                continue  # « =B2 » recopie la case, texte compris
            texte, onglet = jeton.value, feuille
            if "!" in texte:
                onglet, _, texte = texte.rpartition("!")
                onglet = onglet[1:-1].replace("''", "'") if onglet.startswith("'") else onglet
            try:
                bornes = range_boundaries(texte.replace("$", ""))
            except (ValueError, TypeError):
                continue
            if None not in bornes and (bornes[2] - bornes[0] + 1) * (bornes[3] - bornes[1] + 1) <= 3000:
                yield onglet, *bornes, plage


@dataclass
class _Lue:
    en_jours: bool = False
    multipliee: bool = False


def nombre_avec_son_unite(texte: str) -> tuple[float, str] | None:
    """« 85 m² » -> (85, « m² »), « 48 €/h » -> (48, « €/h »). None : autre chose, une heure comprise."""
    lue = _QUANTITE.fullmatch(texte.strip())
    nombre = lire_nombre(lue["n"]) if lue and not _heure(texte) else None
    return (float(nombre.valeur), lue["u"].strip()) if lue and nombre else None


def _heure(texte: str) -> tuple[float, bool] | None:
    lue = _HEURE.fullmatch(texte.strip())
    if lue is None:
        return None
    return int(lue["h"]) + int(lue["m"] or lue["m2"] or 0) / 60, bool(lue["deux"])


def _format(texte: str, unite: str) -> str:
    decimales = len(re.split(r"[.,]", texte)[1]) if re.search(r"[.,]", texte) else 0
    return "#,##0" + ("." + "0" * min(decimales, 3) if decimales else "") + f'"{unite}"'


def _unite(valeur: Any) -> str | None:
    """L'unité d'une quantité écrite, l'heure comprise ; None pour un autre texte."""
    if not isinstance(valeur, str) or _est_formule(valeur):
        return None
    if _heure(valeur):
        return "heure"
    lue = _QUANTITE.fullmatch(valeur.strip())
    unite = lue["u"].strip().casefold().rstrip("s.") if lue and lire_nombre(lue["n"]) else None
    return "heure" if unite in ("h", "heure") else unite  # « 3,5 h » et « 4 h » s'additionnent


def calculer_les_quantites(wb: Any) -> int:
    """Rend calculables les cases qu'une formule lit. Deux unités dans une même somme (« 500 g », « 1,2 kg ») restent du texte :
    le contrôle du classeur le dira."""
    lues: dict[tuple[str, int, int], _Lue] = defaultdict(_Lue)
    melangees: set[tuple[str, int, int]] = set()
    formules = [(ws, c) for ws in wb.worksheets for rang in ws.iter_rows() for c in rang if c.data_type == "f" and _est_formule(c.value)]
    for ws, cellule in formules:
        en_jours = bool(_EN_JOURS.search(re.sub(r'"[^"]*"', "", cellule.value)))
        for onglet, c1, l1, c2, l2, plage in lectures(cellule.value, ws.title):
            if onglet not in wb.sheetnames:
                continue
            cles = [(onglet, ligne, colonne) for ligne in range(l1, l2 + 1) for colonne in range(c1, c2 + 1)]
            unites = {u for f, ligne, colonne in cles if (u := _unite(wb[f].cell(row=ligne, column=colonne).value))}
            if plage and len(unites) > 1:
                melangees.update(cles)
            for cle in cles:
                lues[cle].en_jours |= en_jours
                lues[cle].multipliee |= bool(re.search(r"[*/]", cellule.value))
    changees = 0
    for (onglet, ligne, colonne), lecture in lues.items():
        case = wb[onglet].cell(row=ligne, column=colonne)
        if (onglet, ligne, colonne) in melangees or _unite(case.value) is None:
            continue
        if lue := _heure(case.value):
            heures, deux_points = lue
            if deux_points or lecture.en_jours:
                case.value, case.number_format = heures / 24, FORMAT_HEURE if heures < 24 else FORMAT_DUREE
            else:
                heures = round(heures, 4)
                case.value = int(heures) if heures.is_integer() else heures
                case.number_format = _format(f"{heures:g}" if round(heures, 2) == heures else f"{heures:.2f}", " h")
        else:
            quantite = _QUANTITE.fullmatch(case.value.strip())
            nombre = lire_nombre(quantite["n"]) if quantite else None
            if quantite is None or nombre is None:
                continue
            case.value, case.number_format = nombre.valeur, _format(quantite["n"], quantite["e"] + quantite["u"].rstrip())
        case.alignment = Alignment(horizontal="right", vertical="center")
        changees += 1
    if changees:
        _formats_des_totaux(wb, formules)
    return changees


def _formats_des_totaux(wb: Any, formules: list[tuple[Any, Any]]) -> None:
    """La somme de « 42 kg » et « 18,5 kg » se lit « 60,5 kg », l'écart de deux heures « 8:00 »."""
    for _passe in range(3):
        for ws, cellule in formules:
            if cellule.number_format != "General" or re.search(r"[*/]", cellule.value):
                continue
            vus = [
                wb[onglet].cell(row=ligne, column=colonne)
                for onglet, c1, l1, c2, l2, _ in lectures(cellule.value, ws.title) if onglet in wb.sheetnames
                for ligne in range(l1, l2 + 1) for colonne in range(c1, c2 + 1)]
            formats = {c.number_format for c in vus if isinstance(c.value, (int, float)) or _est_formule(c.value)}
            if formats and formats <= {FORMAT_HEURE, FORMAT_DUREE}:
                cellule.number_format = FORMAT_DUREE
            elif len({f.partition('"')[2] for f in formats}) == 1 and all(re.fullmatch(r'#,##0(?:\.0+)?"[^"€]+"', f) for f in formats):
                cellule.number_format = max(formats, key=len)


def ce_qui_ne_se_calcule_pas(classeur: Any, feuille: Any, formule: str) -> str | None:
    """Une somme qui passe sur « 3 à 4 » ou « 500 g » et « 1,2 kg » vaut moins que ce qu'on lit : le tableur ignore le texte."""
    for onglet, c1, l1, c2, l2, plage in lectures(formule, feuille.title):
        if not plage or onglet not in classeur.sheetnames:
            continue
        for ligne in range(l1, l2 + 1):
            for colonne in range(c1, c2 + 1):
                case = classeur[onglet].cell(row=ligne, column=colonne)
                if isinstance(case.value, str) and not _est_formule(case.value) and re.match(r"\s*[~≈<>+\-\u2212\u2013]?\s*\d", case.value):
                    return (f"additionne « {case.value.strip()} » ({case.coordinate}), du texte que le tableur compte pour zéro. "
                            "Écris le nombre seul, et l'unité dans l'en-tête de la colonne")
    for onglet, c1, l1, _c2, _l2, _plage in lectures(formule, feuille.title):
        if onglet in classeur.sheetnames and classeur[onglet].cell(row=l1, column=c1).number_format == FORMAT_HEURE and re.search(r"[*/]", formule) and not (
                _EN_JOURS.search(formule)):
            return "multiplie une heure, que le tableur garde en fraction de jour. Écris (fin-début)*24 pour obtenir des heures"
    return None
