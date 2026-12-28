"""« Mets les impayés en rouge » : une règle de couleur, pas un mot à colorer (0.93).

Le tableau est souvent encore vide, et « impayé » n'y est écrit nulle part. La
colonne « Payé ou non » le dit : la ligne prend la couleur dès qu'on y met Non.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any

from openpyxl.formatting.rule import FormulaRule
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

#: Radical d'un état -> ce que la case peut contenir quand il est vrai.
_ETATS = {"pay": "payé", "regl": "réglé", "encaiss": "encaissé", "livr": "livré", "rendu": "rendu", "retourn": "retourné",
          "sign": "signé", "valid": "validé", "confirm": "confirmé", "termin": "terminé", "envoy": "envoyé", "repondu": "répondu",
          "relanc": "relancé", "recu": "reçu", "factur": "facturé", "rembours": "remboursé"}
_NIE_RE = re.compile(r"\b(?:non|pas|sans|jamais|encore)\b|\bim(?=pay)|\bir(?=recouvr)")


def _plat(texte: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", texte.casefold()) if not unicodedata.combining(c))


def etat_vise(passage: str, entetes: list[str]) -> tuple[int, bool, str] | None:
    """(colonne, vrai si l'état est nié, l'état) quand le passage nomme l'état d'une colonne."""
    dit = _plat(passage)
    for radical, etat in _ETATS.items():
        if re.search(rf"\b(?:im)?{radical}", dit):
            for rang, entete in enumerate(entetes):
                if re.search(rf"\b(?:im)?{radical}", _plat(entete)):
                    return rang, bool(_NIE_RE.search(dit)), etat
    return None


def entetes_du_contenu(contenu: str) -> list[list[str]]:
    """Les lignes d'en-tête des tableaux Markdown d'un contenu."""
    lignes = contenu.split("\n")
    return [[x.strip() for x in lignes[r - 1].strip().strip("|").split("|")] for r, ligne in enumerate(lignes)
            if r and re.match(r"^\s*\|?\s*:?-{2,}", ligne) and "|" in lignes[r - 1]]


def colorer_l_etat(feuille: Any, entete: int, lignes: list[int], colonnes: range, mot: dict[str, Any], couleur: str) -> bool:
    """Pose la règle sur les lignes du tableau. Faux si aucune colonne ne porte cet état."""
    titres = [str(feuille.cell(entete, c).value or "") for c in colonnes]
    vise = etat_vise(mot["texte"], titres)
    if vise is None or not lignes or not mot.get("couleur"):
        return False
    rang, nie, etat = vise
    premiere, derniere = min(lignes), max(lignes)
    case = f"LOWER(TRIM(${get_column_letter(rang + colonnes.start)}{premiere}))"
    valeurs = ["non", f"im{etat}" if etat == "payé" else f"non {etat}", f"pas {etat}", "à payer"] if nie else ["oui", etat]
    regle = FormulaRule(formula=["OR(" + ",".join(f'{case}="{v}"' for v in valeurs) + ")"],
                        **({"fill": PatternFill("solid", bgColor=mot["couleur"])} if mot.get("case") else
                           {"font": Font(color=couleur, bold=True)}))
    colonne = get_column_letter(rang + colonnes.start)
    plage = f"{colonne}{premiere}:{colonne}{derniere}" if mot.get("case") else (
        f"{get_column_letter(colonnes.start)}{premiere}:{get_column_letter(colonnes[-1])}{derniere}")
    feuille.conditional_formatting.add(plage, regle)
    return True
