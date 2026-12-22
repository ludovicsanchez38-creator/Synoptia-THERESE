"""0.93 (Plateau, passe 6) : cinq factures à 10,96 € de TVA et une à 16,43 €, total affiché 71,21 € au lieu de 71,23.

`=E4*0.055` garde ses 10,956 € sous un affichage à 10,96 : le total ne fait plus la somme de ce qu'on lit, ni celle des
factures. La TVA d'une ligne s'arrondit au centime, comme sur la pièce ; le taux et la formule restent visibles."""

import re
from typing import Any

from app.services.skills.formules_tableur import _ErreurExcel, _Evaluateur, _NonEvaluable

_REF = r"\$?[A-Z]{1,3}\$?\d+"
_PRODUIT_RE = re.compile(rf"^=\s*(?P<p>{_REF}\s*\*\s*(?:0?[.,]\d+|\d+(?:\.\d+)?\s*%|{_REF}(?:\s*/\s*100)?))\s*$", re.IGNORECASE)
_TVA_RE = re.compile(r"\btva\b", re.IGNORECASE)
_TAUX_RE = re.compile(r"\btaux\b", re.IGNORECASE)


def _entete(feuille: Any, ligne: int, colonne: int) -> str:
    """Le premier texte au-dessus de cette case."""
    for rang in range(ligne - 1, 0, -1):
        valeur = feuille.cell(rang, colonne).value
        if isinstance(valeur, str) and valeur.strip() and not valeur.startswith("="):
            return valeur
    return ""


def tva_au_centime(classeur: Any) -> int:
    """Arrondit chaque montant de TVA calculé ligne à ligne ; rend le nombre de cases changées."""
    calcul, changees = _Evaluateur(classeur), 0
    for feuille in classeur.worksheets:
        for rangee in feuille.iter_rows():
            for case in rangee:
                produit = _PRODUIT_RE.match(case.value) if isinstance(case.value, str) else None
                if produit is None or not _TVA_RE.search(titre := _entete(feuille, case.row, case.column)) or _TAUX_RE.search(titre):
                    continue
                try:
                    valeur = calcul.cellule(feuille, case.row, case.column)
                except (_ErreurExcel, _NonEvaluable):
                    continue
                # Déjà juste au centime : la formule la plus simple reste.
                if isinstance(valeur, (int, float)) and abs(valeur - round(valeur, 2)) > 1e-7:
                    case.value = f"=ROUND({produit['p']},2)"
                    changees += 1
    return changees
