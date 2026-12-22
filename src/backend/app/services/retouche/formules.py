"""Décaler et traduire les adresses d'une formule Excel."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass

from openpyxl.utils import column_index_from_string, get_column_letter

#: Une adresse, avec sa feuille s'il y en a une. Les textes entre guillemets sont sautés.
_ADRESSE_RE = re.compile(
    r"(?P<texte>\"[^\"]*\")"
    r"|(?P<feuille>(?:'(?:[^']|'')+'|[A-Za-zÀ-ÿ_][\wÀ-ÿ.]*)!)?"
    r"(?<![\w.])(?P<c1>\$?)(?P<col>[A-Za-z]{1,3})(?P<l1>\$?)(?P<lig>\d{1,7})(?![\w(.])"
    r"(?::(?P<c2>\$?)(?P<colb>[A-Za-z]{1,3})(?P<l2>\$?)(?P<ligb>\d{1,7})(?![\w(]))?"
)

#: (feuille ou None, colonne, ligne, est une fin de plage) -> nouvelle place, ou None si l'adresse n'existe plus.
Deplacer = Callable[[str | None, int, int, bool], tuple[int, int] | None]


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

        def adresse(c: str, col: str, ligne_fixe: str, lig: str, fin: bool) -> str:
            place = deplacer(feuille, column_index_from_string(col.upper()), int(lig), fin)
            if place is None:
                raise AdresseInconnue(trouve[0])
            return f"{c}{get_column_letter(place[0])}{ligne_fixe}{place[1]}"

        rendu = (trouve["feuille"] or "") + adresse(trouve["c1"], trouve["col"], trouve["l1"], trouve["lig"], False)
        if trouve["colb"]:
            rendu += ":" + adresse(trouve["c2"], trouve["colb"], trouve["l2"], trouve["ligb"], True)
        return rendu

    return _ADRESSE_RE.sub(remplacer, formule)
