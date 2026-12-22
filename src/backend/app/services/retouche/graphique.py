"""Lire et corriger les valeurs d'un graphique PowerPoint existant."""

from __future__ import annotations

import logging
from typing import Any

from app.services.retouche.commun import Bilan, Permis, cle

logger = logging.getLogger(__name__)

_GENRES = (("PIE", "secteurs"), ("DOUGHNUT", "secteurs"), ("LINE", "courbe"), ("AREA", "courbe"), ("BAR", "barres"), ("COLUMN", "barres"))


def grille_du_graphique(graphique: Any) -> list[list[Any]]:
    """[["Catégorie", série...], [catégorie, valeur...]...] ; vide quand le graphique ne s'y prête pas (nuage de points)."""
    try:
        trace = graphique.plots[0]
        categories = [str(c.label if hasattr(c, "label") else c) for c in trace.categories]
        series = [s for p in graphique.plots for s in p.series]
        if not categories or not series or len(list(graphique.plots)) != 1:
            return []
        colonnes = [list(s.values) for s in series]
        noms = [s.name or f"Série {r}" for r, s in enumerate(series, 1)]
        return [["Catégorie", *noms], *([c, *(v[r] if r < len(v) else None for v in colonnes)] for r, c in enumerate(categories))]
    except (AttributeError, IndexError, KeyError, TypeError, ValueError) as exc:
        logger.info("Graphique non lu : %s", type(exc).__name__)
        return []


def ecrit(valeur: Any) -> str:
    if valeur is None:
        return ""
    return f"{valeur:.10g}".replace(".", ",") if isinstance(valeur, int | float) else str(valeur)


def lire_un_graphique(graphique: Any) -> list[str]:
    """Son tableau de valeurs, puis la ligne « Graphique : barres ; X = … ; Y = … »."""
    grille = grille_du_graphique(graphique)
    if not grille:
        return []
    sorte = str(getattr(graphique, "chart_type", ""))
    genre = next((g for debut, g in _GENRES if debut in sorte), "barres")
    return [*("\t".join(ecrit(x).replace("\t", " ") for x in ligne) for ligne in grille),
            f"Graphique : {genre} ; X = {grille[0][0]} ; Y = {', '.join(grille[0][1:])}"]


def corriger_un_graphique(graphique: Any, lignes: list[list[str]], permis: Permis, bilan: Bilan) -> None:
    """Reporte dans le graphique les valeurs du tableau proposé ; son aspect ne bouge pas."""
    from app.services.retouche.classeur import lire_un_nombre
    from pptx.chart.data import CategoryChartData

    grille = grille_du_graphique(graphique)
    if not grille or not lignes or len(lignes[0]) != len(grille[0]):
        return
    noms = [n if permis.traduction or permis.renomme(str(a), n) else a for a, n in zip(grille[0], lignes[0], strict=True)]
    connues = {cle(ligne[0]).casefold(): ligne for ligne in grille[1:]}
    en_rang = permis.traduction and len(lignes) == len(grille)
    neuve: list[list[Any]] = []
    vues: set[str] = set()
    for rang, propose in enumerate(lignes[1:], 1):
        ancienne = grille[rang] if en_rang else connues.get(cle(propose[0]).casefold())
        valeurs = [lire_un_nombre(x) for x in propose[1:]]
        if ancienne is None:
            neuve.append([propose[0], *valeurs])
            bilan.ajoutes.append(f"graphique, « {propose[0]} »")
            continue
        vues.add(cle(ancienne[0]).casefold())
        ligne = [propose[0] if en_rang else ancienne[0]]
        for serie, (avant, texte, valeur) in enumerate(zip(ancienne[1:], propose[1:], valeurs, strict=False), 1):
            if valeur is None or (avant is not None and abs(valeur - avant) < 1e-9):
                ligne.append(avant)
                continue
            ligne.append(valeur)
            nom = f"{ancienne[0]}, {grille[0][serie]}" if len(grille[0]) > 2 else str(ancienne[0])
            bilan.modifies.append((f"{nom} : {ecrit(avant) or 'vide'}", texte))
        neuve.append(ligne)
        if en_rang and cle(ancienne[0]) != cle(propose[0]):
            bilan.modifies.append((str(ancienne[0]), propose[0]))
    for rang, ancienne in enumerate(grille[1:]):
        if en_rang or cle(ancienne[0]).casefold() in vues:
            continue
        if permis.retrait:
            bilan.retires.append(f"graphique, « {ancienne[0]} »")
        else:
            neuve.insert(rang, list(ancienne))
            bilan.gardes.append(f"graphique, « {ancienne[0]} »")
    if neuve == [list(x) for x in grille[1:]] and noms == grille[0]:
        return
    donnees = CategoryChartData()  # type: ignore[no-untyped-call]
    donnees.categories = [x[0] for x in neuve]
    for serie, nom in enumerate(noms[1:], 1):
        donnees.add_series(str(nom), [x[serie] if serie < len(x) else None for x in neuve])  # type: ignore[no-untyped-call]
    graphique.replace_data(donnees)
