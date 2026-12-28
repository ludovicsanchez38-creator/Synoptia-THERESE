"""Replacer des paires intitulé et valeur dans les cases du formulaire Word."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from app.services.retouche.commun import Bloc, cle, sans_marques

if TYPE_CHECKING:
    from app.services.retouche.word import _Unite


@dataclass
class Formulaire(Bloc):
    """Les coordonnées viennent des cases de la grille, fusions comprises."""

    source: _Unite | None = None
    gardes: list[str] = field(default_factory=list)


def _nom(texte: str) -> str:
    return cle(texte).rstrip(" :").casefold()


def _champs(source: _Unite) -> tuple[dict[str, tuple[int, int]], set[str]]:
    """Une rubrique verticale peut précéder les paires et se poursuivre sur les rangs suivants."""
    champs: dict[str, tuple[int, int]] = {}
    rubriques: set[str] = set()
    doubles: set[str] = set()
    for r, rang in enumerate(source.rangs):
        places = [i for i, p in enumerate(rang.places) if p is not None]
        if len(places) % 2:
            rubriques.add(_nom(rang.textes[places.pop(0)]))
        for a, b in zip(places[::2], places[1::2], strict=True):
            nom = _nom(rang.textes[a])
            if nom in champs or not nom:
                doubles.add(nom)
            champs[nom] = (r, b)
    return {k: v for k, v in champs.items() if k not in doubles}, rubriques


def _paires(bloc: Bloc, champs: dict[str, tuple[int, int]]) -> list[tuple[str, str]]:
    """Une ligne à deux paires, ou deux emplacements de signature avec les noms dessous."""
    lignes = bloc.lignes
    if not lignes:
        return []
    noms = [_nom(t) for t in lignes[0]]
    if len(lignes) <= 2 and len(noms) == 2 and all(n in champs for n in noms):
        return list(zip(noms, lignes[1] if len(lignes) == 2 else ["", ""], strict=False))
    paires = []
    for ligne in lignes:
        for i in range(0, len(ligne), 2):
            nom = _nom(ligne[i])
            valeur = ligne[i + 1] if i + 1 < len(ligne) else ""
            if not nom and not valeur.strip():
                continue
            if nom not in champs:
                return []
            paires.append((nom, valeur))
    return paires


def _remplir(source: _Unite, blocs: list[Bloc]) -> list[Bloc]:
    if len(source.rangs) < 2 or not any(len(r.cases) >= 4 for r in source.rangs):
        return blocs
    champs, rubriques = _champs(source)
    if len(champs) < 4:
        return blocs
    valeurs: dict[str, str] = {}
    pris: set[int] = set()
    for i, bloc in enumerate(blocs):
        if i in pris or isinstance(bloc, Formulaire):
            continue
        paires = _paires(bloc, champs)
        if not bloc.lignes:
            texte = sans_marques(bloc.texte)
            label, separateur, valeur = texte.partition(":")
            nom = _nom(label)
            if _nom(texte) in rubriques:
                pris.add(i)
                continue
            if nom not in champs:
                continue
            if separateur:
                paires = [(nom, valeur.strip())]
            elif i + 1 < len(blocs) and blocs[i + 1].genre == "texte" and _nom(blocs[i + 1].texte) not in champs:
                paires = [(nom, blocs[i + 1].texte)]
                pris.add(i + 1)
        if paires:
            if any(k in valeurs for k, _ in paires) or len(dict(paires)) != len(paires):
                return blocs
            pris.add(i)
            valeurs.update(paires)
    # Plusieurs fragments du même formulaire, pas un tableau de données courant.
    if len(pris) < 2 or len(valeurs) < 4 or 2 * len(valeurs) < len(champs):
        return blocs
    debut, fin = min(pris), max(pris)
    if len(pris) != fin - debut + 1:
        return blocs
    grille = [list(ligne) for ligne in source.grille]
    gardes = []
    for nom, (r, c) in champs.items():
        if nom in valeurs:
            grille[r][c] = valeurs[nom]
        elif grille[r][c].strip():
            gardes.append(grille[r][c])
    return [*blocs[:debut], Formulaire("tableau", lignes=grille, source=source, gardes=gardes), *blocs[fin + 1:]]


def remplir_les_formulaires(anciens: list[_Unite], nouveaux: list[Bloc]) -> list[Bloc]:
    for source in anciens:
        if source.genre == "tableau":
            nouveaux = _remplir(source, nouveaux)
    return nouveaux
