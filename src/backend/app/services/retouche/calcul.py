"""Recalculer la copie d'un classeur, pour savoir ce que ses formules diront."""

from __future__ import annotations

from typing import Any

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


class Calcul(_Evaluateur):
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

    def bornes(self, texte: str, feuille: Any) -> tuple[Any, int, int, int, int, bool]:
        nom = self.classeur.defined_names.get(texte) or feuille.defined_names.get(texte)
        return super().bornes((nom.value or "").lstrip("=") if nom is not None else texte, feuille)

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
