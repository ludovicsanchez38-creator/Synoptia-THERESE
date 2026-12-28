"""Comparer le tableau montré dans le fil aux cellules du classeur préparé.

Une reformulation ou un retrait peut être voulu. La carte montre la différence
avant l'accord, sans injecter de texte de la conversation dans les cellules.
"""

from __future__ import annotations

import re
from collections import Counter
from datetime import date
from typing import Any

from app.services.skills.markdown_table import cellules_markdown
from app.services.skills.marques_document import liens_en_clair


def _cle(valeur: Any) -> str:
    if isinstance(valeur, date):
        return valeur.strftime("le %Y %m %d")
    if isinstance(valeur, int | float):
        return f"{valeur:.10g}"
    return " ".join(re.findall(r"\w+", str(valeur).casefold()))


def _cles_du_fil(texte: str) -> list[str]:
    """« 5 janvier 2027 » et « 1 200 € » deviennent une date et un nombre dans la case. Lus comme du texte,
    la carte annonçait absentes des lignes toutes présentes (0.94)."""
    from app.services.skills.xlsx_generator import _valeur_de_cellule

    return [_cle(_valeur_de_cellule(texte)[0]), _cle(texte)]


def _tableau_unique(texte: str) -> list[list[str]]:
    tableau: list[list[str]] = []
    lignes = texte.splitlines()
    for i, ligne in enumerate(lignes):
        if i == 0 or "|" not in ligne or not re.fullmatch(r"[\s|:-]+", ligne):
            continue
        separateurs = cellules_markdown(ligne)
        titres = cellules_markdown(lignes[i - 1])
        if (len(titres) < 2 or len(titres) != len(separateurs)
                or not all(re.fullmatch(r":?-+:?", s) for s in separateurs)):
            continue
        if tableau:
            return []
        tableau = [titres]
        for j in range(i + 1, len(lignes)):
            if "|" not in lignes[j]:
                break
            tableau.append(cellules_markdown(lignes[j]))
    return tableau


def ecarts_avec_le_fil(classeur: Any, texte: str) -> list[str]:
    """Rapprocher par en-têtes puis par libellé, même après un tri."""
    tableau = _tableau_unique(texte)
    if len(tableau) < 2:
        return []
    titres = [_cle(c) for c in tableau[0]]
    if not titres[0] or len(titres) != len(set(titres)):
        return []
    # Conserver les doublons. Ne pas attribuer une ligne à un onglet
    # quand deux grilles se ressemblent.
    grilles: list[list[str]] = []
    for feuille in classeur.worksheets:
        lignes = feuille.iter_rows(values_only=True)
        for ligne in lignes:
            entetes = [_cle(str(v)) if v is not None else "" for v in ligne]
            if entetes.count(titres[0]) != 1 or len(set(titres) & set(entetes)) < 2:
                continue
            colonne = entetes.index(titres[0])
            libelles = []
            for suite in lignes:
                if all(v is None for v in suite):
                    break
                libelles.append(_cle(suite[colonne]))
            grilles.append(libelles)
    if len(grilles) != 1:
        return []
    presents = Counter(grilles[0])
    absents = []
    for ligne_montree in tableau[1:]:
        nom = ligne_montree[0]
        cles = _cles_du_fil(nom)
        if trouvee := next((cle for cle in cles if presents[cle]), None):
            presents[trouvee] -= 1
        elif any(cles):
            absents.append(liens_en_clair(re.sub(r"\*\*|__|`", "", nom))[:100])
    avant, apres = len(tableau) - 1, len(grilles[0])
    if not absents or (apres >= avant and len(absents) == avant):
        return []
    exemples = " · ".join(absents[:3]) + ("…" if len(absents) > 3 else "")
    return [
        f"À vérifier avant de confirmer. Le tableau de la conversation comptait {avant} "
        f"ligne{'s' if avant != 1 else ''}. Le classeur en contient {apres}. "
        f"Libellé{'s' if len(absents) > 1 else ''} absent{'s' if len(absents) > 1 else ''} "
        f"ou modifié{'s' if len(absents) > 1 else ''} dans le fichier : {exemples}"
    ]
