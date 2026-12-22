"""Recalculer la copie d'un classeur, pour savoir ce que ses formules diront."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any
from zipfile import BadZipFile, ZipFile

from app.services.skills.formules_tableur import (
    _booleen,
    _comme_nombre,
    _ErreurExcel,
    _Evaluateur,
    _nombre,
    _NonEvaluable,
    _scalaire,
)


class EnErreur(Exception):
    """La formule donne une erreur dans le classeur (« #N/A », « circulaire »)."""


class Calcul(_Evaluateur):  # type: ignore[misc]
    """L'évaluateur des classeurs produits, plus ce que contiennent ceux des entreprises :
    RECHERCHEV, RECHERCHEH et les noms définis."""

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
        return super()._fonction(nom, arguments, feuille)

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
