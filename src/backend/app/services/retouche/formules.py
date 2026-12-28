"""Décaler et traduire les adresses d'une formule Excel."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass

from openpyxl.utils import (
    column_index_from_string,
    get_column_letter,
    range_boundaries,
)

#: Une adresse, avec sa feuille s'il y en a une. Les textes entre guillemets sont sautés.
_ADRESSE_RE = re.compile(
    r"(?P<texte>\"[^\"]*\")"
    r"|(?P<feuille>(?:'(?:[^']|'')+'|[A-Za-zÀ-ÿ_][\wÀ-ÿ.]*)!)?"
    r"(?<![\w.])(?P<c1>\$?)(?P<col>[A-Za-z]{1,3})(?P<l1>\$?)(?P<lig>\d{1,7})(?![\w(.])"
    r"(?::(?P<c2>\$?)(?P<colb>[A-Za-z]{1,3})(?P<l2>\$?)(?P<ligb>\d{1,7})(?![\w(]))?"
)

#: (feuille ou None, colonne, ligne, fin de plage) -> nouvelle place, ou None si l'adresse n'existe plus.
#: La fin d'une plage vaut 1, et 2 quand la plage tient sur une seule ligne : « =SUM(B13:M13) ».
Deplacer = Callable[[str | None, int, int, int], tuple[int, int] | None]


class AdresseInconnue(ValueError):
    pass


def nom_de_feuille(prefixe: str | None) -> str | None:
    if not prefixe:
        return None
    nom = prefixe[:-1]
    return nom[1:-1].replace("''", "'") if nom.startswith("'") else nom


@dataclass(frozen=True)
class Adresse:
    feuille: str | None
    colonne: int
    ligne: int
    colonne_fin: int
    ligne_fin: int
    plage: bool
    fixe: bool

    def contient(self, colonne: int, ligne: int) -> bool:
        return self.colonne <= colonne <= self.colonne_fin and self.ligne <= ligne <= self.ligne_fin


def adresses(formule: str) -> list[Adresse]:
    """Les cases et les plages que lit une formule."""
    lues = []
    for m in _ADRESSE_RE.finditer(formule):
        if m["texte"]:
            continue
        colonne, ligne = column_index_from_string(m["col"].upper()), int(m["lig"])
        lues.append(Adresse(
            nom_de_feuille(m["feuille"]), colonne, ligne,
            column_index_from_string(m["colb"].upper()) if m["colb"] else colonne, int(m["ligb"]) if m["ligb"] else ligne,
            bool(m["colb"]), bool(m["l1"])))
    return lues


def transformer(formule: str, deplacer: Deplacer) -> str:
    def remplacer(trouve: re.Match[str]) -> str:
        if trouve["texte"]:
            return trouve[0]
        feuille = nom_de_feuille(trouve["feuille"])

        def adresse(c: str, col: str, ligne_fixe: str, lig: str, fin: int) -> str:
            place = deplacer(feuille, column_index_from_string(col.upper()), int(lig), fin)
            if place is None:
                raise AdresseInconnue(trouve[0])
            return f"{c}{get_column_letter(place[0])}{ligne_fixe}{place[1]}"

        rendu = (trouve["feuille"] or "") + adresse(trouve["c1"], trouve["col"], trouve["l1"], trouve["lig"], 0)
        if trouve["colb"]:
            rendu += ":" + adresse(trouve["c2"], trouve["colb"], trouve["l2"], trouve["ligb"],
                                   2 if trouve["ligb"] == trouve["lig"] and trouve["colb"].upper() != trouve["col"].upper() else 1)
        return rendu

    return _ADRESSE_RE.sub(remplacer, formule)


#: « A:A », « $1:$3 » : des colonnes ou des lignes entières, que `_ADRESSE_RE` ne lit pas.
_ENTIERE_RE = re.compile(
    r"(?P<texte>\"[^\"]*\")|(?P<feuille>(?:'(?:[^']|'')+'|[A-Za-zÀ-ÿ_][\wÀ-ÿ.]*)!)?"
    r"(?<![\w.$:])(?:(?P<c1>\$?)(?P<ca>[A-Za-z]{1,3}):(?P<c2>\$?)(?P<cb>[A-Za-z]{1,3})|(?P<l1>\$?)(?P<la>\d{1,7}):(?P<l2>\$?)(?P<lb>\d{1,7}))(?![\w(.:])")


@dataclass(frozen=True)
class Decalage:
    """Une ligne ou une colonne insérée (ou retirée) dans une feuille, et la place que prend alors chaque adresse."""

    feuille: str
    ligne: bool
    place: int
    sens: int = 1
    #: Une catégorie ajoutée à droite entre dans les sommes des lignes de ce tableau.
    lignes_etendues: frozenset[int] = frozenset()
    #: Deux listes côte à côte : une ligne de plus dans l'une ne descend que ses colonnes.
    colonnes: tuple[int, int] | None = None

    def touche(self, colonne: int) -> bool:
        return self.colonnes is None or self.colonnes[0] <= colonne <= self.colonnes[1]

    def bouger(self, n: int, fin: bool = False) -> int:
        if self.sens > 0:
            # « =SUM(C4:C8) » prend aussi la ligne ajoutée juste sous C8.
            return n + 1 if n >= self.place or (fin and n == self.place - 1) else n
        return n - 1 if n > self.place or (fin and n == self.place) else n

    def formule(self, texte: str, propre: bool) -> str:
        """`propre` : la formule est écrite dans la feuille qui bouge ; une adresse sans nom de feuille la vise."""
        def visee(nom: str | None) -> bool:
            return propre if nom is None else nom.casefold() == self.feuille.casefold()

        def adresse(nom: str | None, colonne: int, rang: int, fin: int) -> tuple[int, int]:
            if not visee(nom):
                return colonne, rang
            # « =SUM(B13:M13) », le total d'une ligne, ne prend pas la ligne ajoutée dessous.
            if self.ligne:
                return colonne, self.bouger(rang, fin == 1 or (fin == 2 and self.sens < 0)) if self.touche(colonne) else rang
            etendre = fin == 2 and rang in self.lignes_etendues
            return self.bouger(colonne, etendre or (bool(fin) and self.sens < 0)), rang

        def entiere(trouve: re.Match[str]) -> str:
            genre = trouve["la"] is not None
            if trouve["texte"] or genre != self.ligne or self.colonnes is not None or not visee(nom_de_feuille(trouve["feuille"])):
                return trouve[0]
            if genre:
                return f"{trouve['feuille'] or ''}{trouve['l1']}{self.bouger(int(trouve['la']))}:{trouve['l2']}{self.bouger(int(trouve['lb']), self.sens < 0)}"
            a, b = (column_index_from_string(trouve[x].upper()) for x in ("ca", "cb"))
            return (f"{trouve['feuille'] or ''}{trouve['c1']}{get_column_letter(self.bouger(a))}"
                    f":{trouve['c2']}{get_column_letter(self.bouger(b, self.sens < 0))}")

        return _ENTIERE_RE.sub(entiere, transformer(texte, adresse))

    def bornes(self, c1: int, l1: int, c2: int, l2: int, etendre: bool = False) -> tuple[int, int, int, int]:
        if self.ligne and not (self.touche(c1) and self.touche(c2)):
            # La zone d'impression couvre les deux listes : elle s'agrandit, elle ne descend pas.
            return c1, l1, c2, l2 + (self.sens > 0 and etendre and c1 <= (self.colonnes or (0, 0))[0] <= c2 and l1 < self.place <= l2 + 1)
        if self.ligne:
            return c1, self.bouger(l1), c2, self.bouger(l2, etendre)
        return self.bouger(c1), l1, self.bouger(c2, etendre), l2

    def zone(self, texte: str, etendre: bool = True) -> str:
        """« B4:B9 C4 », après le déplacement. Une seule case suit sans s'étendre."""
        morceaux = []
        for plage in str(texte).split():
            c1, l1, c2, l2 = range_boundaries(plage.replace("$", ""))
            a, b, c, d = self.bornes(c1, l1, c2, l2, etendre and (self.sens < 0 or (l1 != l2 if self.ligne else c1 != c2)))
            morceaux.append(f"{get_column_letter(a)}{b}" + ("" if (a, b) == (c, d) else f":{get_column_letter(c)}{d}"))
        return " ".join(morceaux)
