"""Un tableau dont les formules oublient la ligne d'en-tête (0.93).

Banc du 21/12 : les autres onglets comptaient juste, mais dans la synthèse
annuelle « Charges fixes » additionnait l'occupation, le chiffre d'affaires et
le crédit au lieu du crédit, de l'énergie et de l'assurance. Le total faux
(75 033 € pour 32 720 €) contredisait la phrase du modèle, juste, elle.

Le signe est exigeant : au moins trois formules s'arrêtent deux lignes au-dessus
d'elles en sautant un nombre, et aucune ne lit la ligne du dessus ni la sienne.
Les références à ce tableau descendent alors d'une ligne, rien d'autre ne bouge.
"""

from __future__ import annotations

import logging
from collections import defaultdict
from collections.abc import Iterable
from typing import Any

from app.services.skills.formules_tableur import decaler_lignes, references_de
from openpyxl.formula import Tokenizer
from openpyxl.formula.tokenizer import Token

logger = logging.getLogger(__name__)
_FORMULES_CONCORDANTES = 3


def _descendre(formule: str) -> str:
    """Les références à la feuille elle-même, une ligne plus bas."""
    morceaux = []
    for jeton in Tokenizer(formule).items:
        texte = jeton.value
        if jeton.type == Token.OPERAND and jeton.subtype == Token.RANGE and "!" not in texte:
            texte = decaler_lignes("=" + texte, 1)[1:]
        morceaux.append(texte)
    return "=" + "".join(morceaux)


def rendre_l_entete_aux_formules(wb: Any, tableaux: Iterable[tuple[str, int, int]]) -> list[str]:
    """`tableaux` : (feuille, numéro du tableau, ligne de donnée) pour chaque
    ligne posée depuis le Markdown. Rend les onglets corrigés."""
    lignes: dict[tuple[str, int], list[int]] = defaultdict(list)
    for feuille, table, ligne in tableaux:
        lignes[(feuille, table)].append(ligne)
    corriges = []
    for (feuille, _), rangs in lignes.items():
        ws = wb[feuille]
        formules, sauts = [], 0
        for ligne in rangs:
            for cellule in ws[ligne]:
                if cellule.data_type != "f":
                    continue
                lues = [bas for nom, _, haut, _, bas in references_de(str(cellule.value), feuille)
                        if nom == feuille and haut >= min(rangs) - 1 and bas <= max(rangs)]
                if not lues:
                    continue
                formules.append(cellule)
                ecart = cellule.row - max(lues)
                if ecart <= 1:
                    break
                passee = ws.cell(row=cellule.row - 1, column=cellule.column)
                sauts += ecart == 2 and (passee.data_type == "f" or isinstance(passee.value, (int, float)))
            else:
                continue
            break
        else:
            if sauts >= _FORMULES_CONCORDANTES:
                for cellule in formules:
                    cellule.value = _descendre(str(cellule.value))
                corriges.append(feuille)
                logger.info("[xlsx-pro] formules de « %s » comptées sans l'en-tête : une ligne plus bas", feuille)
    return corriges
