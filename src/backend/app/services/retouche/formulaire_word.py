"""Replacer des paires intitulé et valeur dans les cases du formulaire Word."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from docx.oxml.ns import qn

from .commun import Bloc, NonRetouchable, Permis, cle, sans_marques
from .texte_xml import paragraphes_de

if TYPE_CHECKING:
    from app.services.retouche.word import _Unite


@dataclass
class Formulaire(Bloc):
    """Les coordonnées viennent des cases de la grille, fusions comprises."""

    source: _Unite | None = None
    gardes: list[str] = field(default_factory=list)
    # Seul le paragraphe de valeur doit être récrit, même quand il est vide.
    valeurs: dict[tuple[int, int], str] = field(default_factory=dict)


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


def _valeur(texte: str) -> str:
    return "" if re.fullmatch(r"[.…_·\s]{2,}", texte) else sans_marques(texte).strip()


def _etiquettes(source: _Unite, blocs: list[Bloc], permis: Permis) -> list[Bloc]:
    """Un tableau à deux lignes par rang, des paires, ou une valeur par ligne."""
    champs = {}
    for r, rang in enumerate(source.rangs):
        for c, place in enumerate(rang.places):
            if place is None:
                continue
            paragraphes = paragraphes_de(rang.cases[place])
            nom = _nom(rang.textes[c].partition("\n")[0])
            if len(paragraphes) != 2 or not nom or nom in champs or paragraphes[0].find(".//" + qn("w:t")) is None:
                return blocs
            champs[nom] = (r, c)
    if len(champs) < 2:
        return blocs
    lus: dict[str, str] = {}
    pris = []
    for i, bloc in enumerate(blocs):
        if isinstance(bloc, Formulaire):
            continue
        if not bloc.lignes:
            etiquette, sep, valeur = sans_marques(bloc.texte).partition(":")
            paires = [(_nom(etiquette), valeur.strip())] if sep and _nom(etiquette) in champs else []
        elif len(bloc.lignes) == 2 and all(_nom(t) in champs for t in bloc.lignes[0]):
            titres, valeurs = bloc.lignes
            paires = list(zip(map(_nom, titres), valeurs, strict=True)) if len(titres) == len(valeurs) else []
        else:
            paires = _paires(bloc, champs)
        if not paires:
            continue
        if len(dict(paires)) != len(paires) or any(n in lus for n, _ in paires):
            raise NonRetouchable("deux valeurs pour une même case", 1.0)
        lus.update(paires)
        pris.append(i)
    if len(lus) < 2 or 2 * len(lus) < len(champs) or pris[-1] - pris[0] + 1 != len(pris):
        return blocs
    fiche = Formulaire("tableau", lignes=[list(ligne) for ligne in source.grille], source=source)
    for nom, (r, c) in champs.items():
        titre, _, avant = source.grille[r][c].partition("\n")
        valeur = _valeur(lus.get(nom, ""))
        if not valeur and avant and not (permis.autre or permis.vide or permis.retire(avant)):
            fiche.gardes.append(avant)
            continue
        fiche.valeurs[r, c] = valeur
        fiche.lignes[r][c] = f"{titre}\n{valeur}"
    return [*blocs[:pris[0]], fiche, *blocs[pris[-1] + 1:]]


def _cadre(source: _Unite, blocs: list[Bloc], permis: Permis) -> None:
    """Un champ seul dans son cadre, identifié par son titre dans le texte."""
    if len(source.rangs) != 1 or len(source.rangs[0].cases) != 1:
        return
    case = source.rangs[0].cases[0]
    alias = case.find(f".//{qn('w:sdtPr')}/{qn('w:alias')}")
    if alias is None or len(paragraphes_de(case)) != 1:
        return
    nom = _nom(alias.get(qn("w:val"), ""))
    titres = [i for i, b in enumerate(blocs) if nom and _nom(b.texte) == nom]
    if len(titres) != 1:
        return
    debut = titres[0] + 1
    if debut >= len(blocs) or blocs[debut].genre != "texte":
        return
    valeur = _valeur(blocs[debut].texte)
    fin = debut + 1
    if not valeur:
        if not (permis.autre or permis.vide or permis.retire(source.grille[0][0])):
            return
        while fin < len(blocs) and blocs[fin].genre == "texte" and not _valeur(blocs[fin].texte):
            fin += 1
    blocs[debut:fin] = [Formulaire("tableau", lignes=[[valeur]], source=source, valeurs={(0, 0): valeur})]


def remplir_les_formulaires(anciens: list[_Unite], nouveaux: list[Bloc], permis: Permis) -> list[Bloc]:
    for source in anciens:
        if source.genre == "tableau":
            _cadre(source, nouveaux, permis)
            replie = _etiquettes(source, nouveaux, permis)
            nouveaux = _remplir(source, nouveaux) if replie is nouveaux else replie
    return nouveaux
