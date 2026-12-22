"""Un classeur recopié en un seul tableau par le modèle (0.93, Plateau, passe 7).

Mistral Large écrit la ligne d'en-tête en premier, comme Markdown le veut, puis le titre de la feuille dessous, et enchaîne la seconde
feuille dans le même tableau. Le moteur n'y reconnaissait que la seconde feuille : la colonne « marge » et les prix à +3,5 % se perdaient,
et la copie sortait « sans aucun changement ». Le texte retrouve ici l'ordre du fichier, avant toute comparaison."""

from __future__ import annotations

import re
from typing import Any

from app.services.retouche.commun import cle, sans_marques

_RANG_RE = re.compile(r"^\s*\|.*\|\s*$")
_TIRETS_RE = re.compile(r"^\s*\|(?:\s*:?-{2,}:?\s*\|)+\s*$")


def _cases(ligne: str) -> list[str]:
    return [c.strip() for c in re.split(r"(?<!\\)\|", ligne.strip()[1:].removesuffix("|"))]


def _seule(cases: list[str]) -> str:
    """Le texte d'une ligne qui n'en a que dans sa première case."""
    return cle(sans_marques(cases[0])).casefold() if cases and cases[0] and not any(cases[1:]) else ""


def _titres_des_feuilles(classeur: Any) -> set[str]:
    """Ce qui est écrit au-dessus du premier tableau de chaque feuille."""
    titres: set[str] = set()
    for feuille in classeur.worksheets:
        for rangee in feuille.iter_rows(max_row=min(feuille.max_row, 12), max_col=min(feuille.max_column, 30)):
            pleines = [c.value for c in rangee if c.value not in (None, "")]
            if len(pleines) > 1:
                break
            titres |= {cle(str(v)).casefold() for v in pleines if isinstance(v, str)}
    return titres


def _bloc(rangs: list[list[str]]) -> list[str]:
    large = max(len(r) for r in rangs)
    ecrits = ["| " + " | ".join([*r, *[""] * (large - len(r))]) + " |" for r in rangs]
    return [ecrits[0], "|" + " --- |" * large, *ecrits[1:]]


def remettre_en_feuilles(contenu: str, classeur: Any) -> str:
    """Le texte proposé, une feuille par tableau et le titre de la feuille au-dessus de son en-tête. Inchangé s'il l'est déjà."""
    noms = {cle(f.title).casefold(): f.title for f in classeur.worksheets}
    titres = _titres_des_feuilles(classeur)
    lignes, sortie, i = contenu.split("\n"), [], 0
    while i < len(lignes):
        if not (_RANG_RE.match(lignes[i]) and i + 1 < len(lignes) and _TIRETS_RE.match(lignes[i + 1])):
            sortie.append(lignes[i])
            i += 1
            continue
        fin = next((k for k in range(i + 2, len(lignes)) if not _RANG_RE.match(lignes[k])), len(lignes))
        rangs = [_cases(lignes[i]), *(_cases(x) for x in lignes[i + 2:fin])]
        morceaux: list[tuple[str, list[list[str]]]] = [("", [])]
        for r, rang in enumerate(rangs):
            suite = next((x for x in rangs[r + 1:] if any(x)), [])
            if len(noms) > 1 and (nom := noms.get(_seule(rang))) and morceaux[-1][1] and sum(bool(c) for c in suite) >= 2:
                morceaux.append((nom, []))
            else:
                morceaux[-1][1].append(rang)
        change = len(morceaux) > 1
        ecrits: list[str] = []
        for nom, siens in morceaux:
            while siens and not any(siens[-1]):
                siens.pop()
            dessous = 1
            while dessous < len(siens) and (_seule(siens[dessous]) in titres or (dessous > 1 and not any(siens[dessous]))):
                dessous += 1
            if dessous > 1 and sum(bool(c) for c in siens[0]) >= 2:
                siens = [*siens[1:dessous], siens[0], *siens[dessous:]]
                change = True
            if siens:
                ecrits += [*(["", f"## {nom}", ""] if nom else []), *_bloc(siens)]
        sortie += ecrits if change else lignes[i:fin]
        i = fin
    return "\n".join(sortie)
