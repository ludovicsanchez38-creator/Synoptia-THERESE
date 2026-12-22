"""Recalculer la copie d'un classeur, pour savoir ce que ses formules diront."""

from __future__ import annotations

import re
from datetime import date, time, timedelta
from pathlib import Path
from typing import Any
from zipfile import BadZipFile, ZipFile

from app.services.retouche.affichage import en_jours
from app.services.skills.formules_tableur import (
    _booleen,
    _comme_nombre,
    _ErreurExcel,
    _Evaluateur,
    _nombre,
    _NonEvaluable,
    _scalaire,
    _texte_de,
)
from openpyxl.utils import get_column_letter, range_boundaries


class EnErreur(Exception):
    """La formule donne une erreur dans le classeur (« #N/A », « circulaire »)."""


#: « tblStock[Quantité] », « [@[Prix HT]] », « tblStock[[#This Row],[Quantité]] ».
_STRUCTUREE_RE = re.compile(r"\"[^\"]*\"|(?P<table>[A-Za-zÀ-ÿ_][\wÀ-ÿ.]*)?\[(?P<corps>(?:[^\[\]]|\[[^\[\]]*\])*)\]")
_SOUS_TOTAUX = {1: "AVERAGE", 2: "COUNT", 3: "COUNTA", 4: "MAX", 5: "MIN", 9: "SUM"}


class Calcul(_Evaluateur):  # type: ignore[misc]
    """L'évaluateur des classeurs produits, plus ce que contiennent ceux des entreprises :
    RECHERCHEV, RECHERCHEH, RECHERCHEX, sous-totaux, noms définis, tableaux nommés, heures."""

    #: La ligne de la formule en cours : « [@Quantité] » y lit sa case.
    ligne = 0

    def cellule(self, feuille: Any, ligne: int, colonne: int) -> Any:
        avant, self.ligne = self.ligne, ligne
        try:
            valeur = super().cellule(feuille, ligne, colonne)
        finally:
            self.ligne = avant
        return en_jours(valeur) if isinstance(valeur, time | timedelta) else valeur

    def formule(self, formule: str, feuille: Any) -> Any:
        if "[" in formule:
            formule = _STRUCTUREE_RE.sub(lambda m: self._plage_nommee(m, feuille), formule)
        return super().formule(formule, feuille)

    def _plage_nommee(self, trouve: re.Match[str], feuille: Any) -> str:
        """L'adresse de cases que désigne le nom d'un tableau et de ses colonnes."""
        if trouve[0].startswith('"'):
            return trouve[0]
        tableaux = [(f, t) for f in self.classeur.worksheets for t in f.tables.values()]
        for f, tableau in tableaux:
            c1, l1, c2, l2 = range_boundaries(tableau.ref)
            if (tableau.name != trouve["table"]) if trouve["table"] else not (f is feuille and l1 <= self.ligne <= l2):
                continue
            corps = trouve["corps"]
            zones = {x.casefold() for x in re.findall(r"#[\w ]+", corps)} | ({"#this row"} if corps.startswith("@") else set())
            noms = [x for x in re.findall(r"\[([^\[\]]*)\]", corps) if not x.startswith("#")] or [
                x for x in [corps.removeprefix("@").strip()] if x and not x.startswith("#")]
            titres = [x.name.casefold() for x in tableau.tableColumns]
            try:
                rangs = [titres.index(re.sub(r"'(.)", r"\1", x).casefold()) for x in noms]
            except ValueError:
                raise _ErreurExcel("#REF!") from None
            debut, fin = l1 + (tableau.headerRowCount if tableau.headerRowCount is not None else 1), l2 - (tableau.totalsRowCount or 0)
            if "#this row" in zones:
                debut = fin = self.ligne
            elif "#all" in zones:
                debut, fin = l1, l2
            elif "#headers" in zones:
                debut = fin = l1
            elif "#totals" in zones:
                debut = fin = l2
            a, b = (c1 + min(rangs), c1 + max(rangs)) if rangs else (c1, c2)
            plage = f"${get_column_letter(a)}${debut}" + ("" if (a, debut) == (b, fin) else f":${get_column_letter(b)}${fin}")
            return f"'{f.title.replace(chr(39), chr(39) * 2)}'!{plage}"
        raise _NonEvaluable("tableau inconnu")

    def valeur(self, feuille: Any, ligne: int, colonne: int) -> Any:
        """La valeur de la case ; None si elle est vide ou si le moteur ne sait pas la calculer."""
        try:
            return self.cellule(feuille, ligne, colonne)
        except _ErreurExcel as erreur:
            raise EnErreur(erreur.code) from erreur
        except (_NonEvaluable, RecursionError):
            return None

    def essayer(self, feuille: Any, formule: str) -> Any:
        """Ce que donnerait cette formule sur la feuille, sans l'écrire ni recalculer le reste."""
        try:
            return _scalaire(self.formule(formule, feuille))
        except _ErreurExcel as erreur:
            raise EnErreur(erreur.code) from erreur
        except (_NonEvaluable, RecursionError):
            return None

    def bornes(self, texte: str, feuille: Any) -> tuple[Any, int, int, int, int, bool]:
        nom = self.classeur.defined_names.get(texte) or feuille.defined_names.get(texte)
        lues: tuple[Any, int, int, int, int, bool] = super().bornes((nom.value or "").lstrip("=") if nom is not None else texte, feuille)
        return lues

    def _fonction(self, nom: str, arguments: list[Any], feuille: Any) -> Any:
        if nom in ("VLOOKUP", "HLOOKUP") and len(arguments) in (3, 4):
            return self._recherche(nom == "HLOOKUP", arguments, feuille)
        nom = nom.removeprefix("_XLFN.").removeprefix("_XLWS.")
        if nom in ("TODAY", "NOW"):
            return float((date.today() - date(1899, 12, 30)).days)
        if nom == "SUBTOTAL" and len(arguments) >= 2:
            return self._sous_total(arguments, feuille)
        if nom == "XLOOKUP" and 3 <= len(arguments) <= 4:
            return self._recherche_x(arguments, feuille)
        if nom == "IFS" and len(arguments) >= 2:
            for test, valeur in zip(arguments[::2], arguments[1::2], strict=False):
                if _booleen(self.evaluer(test, feuille)):
                    return self.evaluer(valeur, feuille)
            raise _ErreurExcel("#N/A")
        if nom in ("LEFT", "RIGHT") and arguments:
            texte = _texte_de(_scalaire(self.evaluer(arguments[0], feuille)))
            nombre = int(_nombre(self.evaluer(arguments[1], feuille))) if len(arguments) > 1 else 1
            return texte[:nombre] if nom == "LEFT" else texte[max(0, len(texte) - nombre):]
        if nom in ("YEAR", "MONTH", "DAY", "WEEKDAY") and arguments:
            jour = date(1899, 12, 30) + timedelta(days=int(_nombre(self.evaluer(arguments[0], feuille))))
            if nom != "WEEKDAY":
                return float({"YEAR": jour.year, "MONTH": jour.month, "DAY": jour.day}[nom])
            genre = int(_nombre(self.evaluer(arguments[1], feuille))) if len(arguments) > 1 else 1
            if genre not in (1, 2, 3):
                raise _NonEvaluable("WEEKDAY")
            return float({1: jour.isoweekday() % 7 + 1, 2: jour.isoweekday(), 3: jour.weekday()}[genre])
        return super()._fonction(nom, arguments, feuille)

    def _sous_total(self, arguments: list[Any], feuille: Any) -> Any:
        """SOUS.TOTAL ne compte ni les autres sous-totaux ni, quand un filtre en cache, les lignes masquées."""
        code = int(_nombre(self.evaluer(arguments[0], feuille)))
        nom = _SOUS_TOTAUX.get(code % 100)
        if nom is None:
            raise _NonEvaluable("SUBTOTAL")
        gardees: list[Any] = []
        for argument in arguments[1:]:
            if argument[0] != "ref":
                raise _NonEvaluable("SUBTOTAL sur un calcul")
            cible, col_min, lig_min, col_max, lig_max, _ = self.bornes(argument[1], feuille)
            for ligne in range(lig_min, lig_max + 1):
                if cible.row_dimensions[ligne].hidden:
                    continue
                for colonne in range(col_min, col_max + 1):
                    if "SUBTOTAL(" not in str(cible.cell(ligne, colonne).value).upper():
                        gardees.append(("val", self.cellule(cible, ligne, colonne)))
        return super()._fonction(nom, [x for x in gardees if nom == "COUNTA" or isinstance(x[1], int | float)], feuille)

    def _recherche_x(self, arguments: list[Any], feuille: Any) -> Any:
        cherche = _scalaire(self.evaluer(arguments[0], feuille))
        ou, quoi = self._plat_tolerant(arguments[1], feuille), self._plat_tolerant(arguments[2], feuille)
        voulu = _comme_nombre(cherche)
        for lu, rendu in zip(ou, quoi, strict=False):
            if (_comme_nombre(lu) == voulu) if voulu is not None else isinstance(lu, str) and lu.casefold() == str(cherche).casefold():
                if isinstance(rendu, _ErreurExcel):
                    raise rendu
                return rendu
        if len(arguments) > 3:
            return self.evaluer(arguments[3], feuille)
        raise _ErreurExcel("#N/A")

    def _recherche(self, horizontale: bool, arguments: list[Any], feuille: Any) -> Any:
        cherche = _scalaire(self.evaluer(arguments[0], feuille))
        table = self._cellules_tolerantes(arguments[1], feuille)
        if horizontale:
            table = [list(x) for x in zip(*table, strict=True)]
        rang = int(_nombre(self.evaluer(arguments[2], feuille)))
        approche = _booleen(self.evaluer(arguments[3], feuille)) if len(arguments) > 3 else True
        voulu = _comme_nombre(cherche)
        trouvee = None
        for ligne in table:
            cle_ = ligne[0]
            nombre = _comme_nombre(cle_)
            if approche:
                if voulu is None:
                    raise _NonEvaluable("recherche approchée sur un texte")
                if nombre is not None and nombre <= voulu:
                    trouvee = ligne
            elif (nombre == voulu if voulu is not None else isinstance(cle_, str) and cle_.casefold() == str(cherche).casefold()):
                trouvee = ligne
                break
        if trouvee is None:
            raise _ErreurExcel("#N/A")
        if not 1 <= rang <= len(trouvee):
            raise _ErreurExcel("#REF!")
        if isinstance(trouvee[rang - 1], _ErreurExcel):
            raise trouvee[rang - 1]
        return trouvee[rang - 1]


#: Une formule enregistrée sans son résultat : le classeur n'a jamais été ouvert dans un tableur.
_SANS_VALEUR_RE = re.compile(rb"</f>(?:<v\s*/>|<v></v>)?</c>")
_FORMULES_MAX = 20_000
#: Au-delà, le classeur se lit au fil de l'eau, sans recalcul : il tiendrait mal en mémoire.
_POIDS_MAX = 5 * 1024 * 1024


def valeurs_manquantes(chemin: Path) -> dict[tuple[str, int, int], Any]:
    """Les résultats que le fichier ne contient pas : (feuille, ligne, colonne) -> valeur.
    Un classeur fait par THÉRÈSE, jamais ouvert dans Excel, se lirait sinon avec des cases vides."""
    try:
        if chemin.stat().st_size > _POIDS_MAX:
            return {}
        with ZipFile(chemin) as archive:
            if not any(_SANS_VALEUR_RE.search(archive.read(n)) for n in archive.namelist() if n.startswith("xl/worksheets/sheet")):
                return {}
    except (OSError, BadZipFile):
        return {}
    from openpyxl import load_workbook

    formules, valeurs = load_workbook(chemin), load_workbook(chemin, data_only=True)
    calcul, rendues = Calcul(formules), {}
    for feuille in formules.worksheets:
        for rangee in feuille.iter_rows():
            for case in rangee:
                if not (isinstance(case.value, str) and case.value.startswith("=")) or valeurs[feuille.title].cell(case.row, case.column).value is not None:
                    continue
                try:
                    valeur = calcul.valeur(feuille, case.row, case.column)
                except EnErreur as erreur:
                    valeur = str(erreur) if str(erreur).startswith("#") else None
                if isinstance(valeur, float):
                    valeur = int(valeur) if valeur.is_integer() else round(valeur, 6)
                if valeur is not None:
                    rendues[(feuille.title, case.row, case.column)] = valeur
                if len(rendues) >= _FORMULES_MAX:
                    return rendues
    return rendues


def masques(feuille: Any, xml: bytes) -> list[tuple[int, int]]:
    """Les colonnes masquées d'une feuille, lues au début de son fichier."""
    trouvees = []
    for balise in re.findall(rb"<col [^>]*>", xml):
        lus = dict(re.findall(rb'(\w+)="([^"]*)"', balise))
        if lus.get(b"hidden") in (b"1", b"true"):
            trouvees.append((int(lus[b"min"]), min(int(lus[b"max"]), feuille.max_column or 1)))
    return [(a, b) for a, b in trouvees if a <= b]
