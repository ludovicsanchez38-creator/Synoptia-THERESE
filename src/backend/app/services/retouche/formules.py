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
#: La fin d'une plage vaut 1, et 2 quand la plage tient sur une seule ligne : « =SUM(B13:M13) ». Son début vaut -1 ou -2, une case seule 0.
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
    #: « $F$2:F6 » : la fin suit la ligne où la formule est tirée.
    fin_fixe: bool = False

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
            bool(m["colb"]), bool(m["l1"]), bool(m["l2"])))
    return lues


def transformer(formule: str, deplacer: Deplacer, *, ordonnee: bool = False) -> str:
    """`ordonnee` : une plage dont la fin est partie ne se retourne pas en « B2:A5 »."""
    def remplacer(trouve: re.Match[str]) -> str:
        if trouve["texte"]:
            return trouve[0]
        feuille = nom_de_feuille(trouve["feuille"])

        def adresse(col: str, lig: str, fin: int) -> tuple[int, int]:
            place = deplacer(feuille, column_index_from_string(col.upper()), int(lig), fin)
            if place is None:
                raise AdresseInconnue(trouve[0])
            return place

        colonnes, rangs = [column_index_from_string((trouve[x] or trouve["col"]).upper()) for x in ("col", "colb")], [int(trouve[x] or trouve["lig"]) for x in ("lig", "ligb")]
        sorte = 0 if not trouve["colb"] else 2 if rangs[0] == rangs[1] and colonnes[0] != colonnes[1] else 1
        c, ligne = adresse(trouve["col"], trouve["lig"], -sorte)
        rendu = f"{trouve['feuille'] or ''}{trouve['c1']}{get_column_letter(c)}{trouve['l1']}{ligne}"
        if trouve["colb"]:
            d, fin = adresse(trouve["colb"], trouve["ligb"], sorte)
            if ordonnee and colonnes[0] <= colonnes[1] and rangs[0] <= rangs[1]:
                d, fin = max(c, d), max(ligne, fin)
            rendu += f":{trouve['c2']}{get_column_letter(d)}{trouve['l2']}{fin}"
        return rendu

    return _ADRESSE_RE.sub(remplacer, formule)


#: « A:A », « $1:$3 » : des colonnes ou des lignes entières, que `_ADRESSE_RE` ne lit pas.
_ENTIERE_RE = re.compile(
    r"(?P<texte>\"[^\"]*\")|(?P<feuille>(?:'(?:[^']|'')+'|[A-Za-zÀ-ÿ_][\wÀ-ÿ.]*)!)?"
    r"(?<![\w.$:])(?:(?P<c1>\$?)(?P<ca>[A-Za-z]{1,3}):(?P<c2>\$?)(?P<cb>[A-Za-z]{1,3})|(?P<l1>\$?)(?P<la>\d{1,7}):(?P<l2>\$?)(?P<lb>\d{1,7}))(?![\w(.:])")


#: La dernière ligne et la dernière colonne d'une feuille : « B2:B1048576 » ne va pas plus loin.
_BORDS = {True: 1048576, False: 16384}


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
    #: La ligne ajoutée ouvre la liste : « =SUM(F2:F6) » qui commençait là commence à elle, sinon le total l'oublie.
    tete: bool = False
    #: La formule lit jusqu'à sa propre ligne, comme un cumul : elle ne prend pas la ligne ajoutée sous elle.
    stricte: bool = False

    def touche(self, colonne: int) -> bool:
        return self.colonnes is None or self.colonnes[0] <= colonne <= self.colonnes[1]

    def bouger(self, n: int, fin: bool = False) -> int:
        if n >= _BORDS[self.ligne]:
            return n
        if self.sens > 0:
            # « =SUM(C4:C8) » prend aussi la ligne ajoutée juste sous C8.
            return n + 1 if n >= self.place or (fin and not self.stricte and n == self.place - 1) else n
        return n - 1 if n > self.place or (fin and n == self.place) else n

    def formule(self, texte: str, propre: bool) -> str:
        """`propre` : la formule est écrite dans la feuille qui bouge ; une adresse sans nom de feuille la vise."""
        def visee(nom: str | None) -> bool:
            return propre if nom is None else nom.casefold() == self.feuille.casefold()

        def adresse(nom: str | None, colonne: int, rang: int, fin: int) -> tuple[int, int]:
            if not visee(nom):
                return colonne, rang
            if self.tete and (fin == -1 and rang == self.place if self.ligne else fin == -2 and colonne == self.place and rang in self.lignes_etendues):
                return colonne, rang
            # « =SUM(B13:M13) », le total d'une ligne, ne prend pas la ligne ajoutée dessous.
            if self.ligne:
                return colonne, self.bouger(rang, fin == 1 or (fin == 2 and self.sens < 0)) if self.touche(colonne) else rang
            etendre = fin == 2 and rang in self.lignes_etendues
            return self.bouger(colonne, etendre or (fin > 0 and self.sens < 0)), rang

        def entiere(trouve: re.Match[str]) -> str:
            genre = trouve["la"] is not None
            if trouve["texte"] or genre != self.ligne or self.colonnes is not None or not visee(nom_de_feuille(trouve["feuille"])) or self.perdue(trouve[0], propre):
                return trouve[0]
            if genre:
                return f"{trouve['feuille'] or ''}{trouve['l1']}{self.bouger(int(trouve['la']))}:{trouve['l2']}{self.bouger(int(trouve['lb']), self.sens < 0)}"
            a, b = (column_index_from_string(trouve[x].upper()) for x in ("ca", "cb"))
            return (f"{trouve['feuille'] or ''}{trouve['c1']}{get_column_letter(self.bouger(a))}"
                    f":{trouve['c2']}{get_column_letter(self.bouger(b, self.sens < 0))}")

        return _ENTIERE_RE.sub(entiere, transformer(texte, adresse, ordonnee=True))

    def regle(self, texte: str, propre: bool, zone: str) -> str:
        """La formule d'une alerte ou d'une liste de choix, lue depuis la première case de `zone`, sa plage. Quand la ligne ajoutée ouvre
        la plage, « $E2 » reste « $E2 » : c'est elle, maintenant, la première."""
        if self.tete and zone:
            _, debut, _, fin = range_boundaries(zone.split()[0].replace("$", ""))
            if propre and debut == self.place < fin:
                return _ADRESSE_RE.sub(lambda m: m[0] if m["texte"] or not m["l1"] else self.formule(m[0], propre), texte)
        return self.formule(texte, propre)

    def perdue(self, texte: str, propre: bool, *, ancree: bool = False) -> bool:
        """Une case, ou toute une plage, que lit ce texte est partie avec la ligne ou la colonne. `ancree` : dans une règle, une adresse
        sans « $ » se lit depuis la première case de la règle, et suit donc celle-ci."""
        if self.sens > 0:
            return False
        for trouve in _ADRESSE_RE.finditer(texte):
            nom = nom_de_feuille(trouve["feuille"])
            if trouve["texte"] or not (propre if nom is None else nom.casefold() == self.feuille.casefold()):
                continue
            c1, c2 = (column_index_from_string((trouve[x] or trouve["col"]).upper()) for x in ("col", "colb"))
            a, b, fixe = (int(trouve["lig"]), int(trouve["ligb"] or trouve["lig"]), trouve["l1"]) if self.ligne else (c1, c2, trouve["c1"])
            if a == b == self.place and (fixe or not ancree) and (not self.ligne or (self.touche(c1) and self.touche(c2))):
                return True
        for trouve in _ENTIERE_RE.finditer(texte) if self.colonnes is None else ():
            nom = nom_de_feuille(trouve["feuille"])
            if trouve["texte"] or (trouve["la"] is not None) != self.ligne or not (propre if nom is None else nom.casefold() == self.feuille.casefold()):
                continue
            a, b = (int(trouve[x]) for x in ("la", "lb")) if self.ligne else (column_index_from_string(trouve[x].upper()) for x in ("ca", "cb"))
            if a == b == self.place:
                return True
        return False

    def bornes(self, c1: int, l1: int, c2: int, l2: int, etendre: bool = False) -> tuple[int, int, int, int] | None:
        """La nouvelle place d'une plage. None : elle est partie en entier avec sa ligne ou sa colonne, elle n'est à aucune voisine."""
        if self.ligne and not (self.touche(c1) and self.touche(c2)):
            # La zone d'impression couvre les deux listes : elle s'agrandit, elle ne descend pas.
            return c1, l1, c2, l2 + (self.sens > 0 and etendre and c1 <= (self.colonnes or (0, 0))[0] <= c2 and l1 < self.place <= l2 + 1)
        a, b = (l1, l2) if self.ligne else (c1, c2)
        if self.sens < 0 and a == b == self.place:
            return None
        # Une fusion ne s'étend pas vers le haut : son titre, écrit dans sa première case, se cacherait dessous.
        a, b = a if self.tete and etendre and self.ligne and a == self.place != b else self.bouger(a), self.bouger(b, etendre or self.sens < 0)
        return (c1, a, c2, b) if self.ligne else (a, l1, b, l2)

    def zone(self, texte: str, etendre: bool = True) -> str:
        """« B4:B9 C4 », après le déplacement. Une seule case suit sans s'étendre ; ce qui est parti n'y est plus, et le texte est vide si tout l'est."""
        morceaux = []
        for plage in str(texte).split():
            c1, l1, c2, l2 = range_boundaries(plage.replace("$", ""))
            neuves = self.bornes(c1, l1, c2, l2, etendre and (l1 != l2 if self.ligne else c1 != c2))
            if neuves is not None:
                a, b, c, d = neuves
                morceaux.append(f"{get_column_letter(a)}{b}" + ("" if (a, b) == (c, d) else f":{get_column_letter(c)}{d}"))
        return " ".join(morceaux)

    def repere(self, texte: str) -> str:
        """Une case de la fenêtre (le coin visible, le curseur) : elle reste une case, même quand sa ligne est partie, et montre celle qui arrive."""
        colonne, ligne, _, _ = range_boundaries(texte.replace("$", ""))
        if self.ligne and self.touche(colonne):
            ligne += self.sens * (ligne > self.place)
        elif not self.ligne:
            colonne += self.sens * (colonne > self.place)
        return f"{get_column_letter(colonne)}{ligne}"
