"""Lire et corriger les valeurs d'un graphique PowerPoint existant."""

from __future__ import annotations

import logging
import re
from datetime import datetime, timedelta
from io import BytesIO
from typing import Any

from app.services.retouche.commun import (
    Bilan,
    NonRetouchable,
    Permis,
    cle,
    passage_deplace,
    ranger_colonnes,
)

logger = logging.getLogger(__name__)

_GENRES = (("PIE", "secteurs"), ("DOUGHNUT", "secteurs"), ("LINE", "courbe"), ("AREA", "courbe"), ("BAR", "barres"), ("COLUMN", "barres"))
_C = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
_CASE_RE = re.compile(r"^(?P<feuille>.+)!\$?(?P<col>[A-Z]{1,3})\$?(?P<lig>\d+)(?::\$?[A-Z]{1,3}\$?\d+)?$")


def _series(graphique: Any) -> list[Any]:
    """Les séries de tous les tracés : des barres et une courbe sur le même graphique se lisent ensemble."""
    return [s for p in graphique.plots for s in p.series]


def _format(serie: Any) -> str:
    code = serie._element.find(f"{_C}val//{_C}formatCode")
    return (code.text or "") if code is not None else ""


def _categories(graphique: Any) -> list[str]:
    """Les intitulés de l'axe ; une date y est gardée par le fichier comme un nombre de jours."""
    lues = [str(c.label if hasattr(c, "label") else c) for c in graphique.plots[0].categories]
    code = _series(graphique)[0]._element.find(f"{_C}cat/{_C}numRef//{_C}formatCode")
    if code is None or not re.search(r"[ymda]", re.sub(r'"[^"]*"|\[[^\]]*\]|General', "", code.text or ""), re.IGNORECASE):
        return lues
    forme = "%d/%m/%Y" if re.search(r"[dj]", code.text or "", re.IGNORECASE) else "%m/%Y"
    return [f"{datetime(1899, 12, 30) + timedelta(days=float(x)):{forme}}" if re.fullmatch(r"\d{4,6}(\.\d+)?", x) else x for x in lues]


def grille_du_graphique(graphique: Any) -> list[list[Any]]:
    """[["Catégorie", série...], [catégorie, valeur...]...] ; vide quand le graphique ne s'y prête pas (nuage de points)."""
    try:
        categories, series = _categories(graphique), _series(graphique)
        if not categories or not series:
            return []
        colonnes = [list(s.values) for s in series]
        noms = [s.name or f"Série {r}" for r, s in enumerate(series, 1)]
        return [["Catégorie", *noms], *([c, *(v[r] if r < len(v) else None for v in colonnes)] for r, c in enumerate(categories))]
    except (AttributeError, IndexError, KeyError, TypeError, ValueError) as exc:
        logger.info("Graphique non lu : %s", type(exc).__name__)
        return []


def ecrit(valeur: Any, format_: str = "") -> str:
    if valeur is None:
        return ""
    if not isinstance(valeur, int | float):
        return str(valeur)
    if "%" in format_:
        return f"{round(valeur * 100, 6):.10g}".replace(".", ",") + " %"
    return f"{valeur:.10g}".replace(".", ",")


def lire_un_graphique(graphique: Any) -> list[str]:
    """Son tableau de valeurs, puis la ligne « Graphique : barres ; X = … ; Y = … »."""
    grille = grille_du_graphique(graphique)
    if not grille:
        return []
    formats = ["", *map(_format, _series(graphique))]
    sorte = str(getattr(graphique, "chart_type", ""))
    genre = next((g for debut, g in _GENRES if debut in sorte), "barres")
    return [*("\t".join(ecrit(x, f if r else "").replace("\t", " ") for x, f in zip(ligne, formats, strict=True)) for r, ligne in enumerate(grille)),
            f"Graphique : {genre} ; X = {grille[0][0]} ; Y = {', '.join(grille[0][1:])}"]


def _valeur(texte: str, format_: str) -> float | None:
    """« 48 % » dans une série de pourcentages vaut 0,48, écrit avec ou sans son signe."""
    from app.services.retouche.classeur import lire_un_nombre

    lue: float | None = lire_un_nombre(texte)
    if lue is None or "%" not in format_:
        return lue
    return round(lue / 100, 10) if "%" in texte or abs(lue) > 1.5 else lue


def corriger_un_graphique(graphique: Any, lignes: list[list[str]], permis: Permis, bilan: Bilan) -> None:
    """Reporte dans le graphique les valeurs du tableau proposé ; son aspect ne bouge pas."""
    grille = grille_du_graphique(graphique)
    if not grille or not lignes or len(lignes[0]) != len(grille[0]):
        return
    lignes = ranger_colonnes(grille[0], lignes)
    formats = [_format(s) for s in _series(graphique)]
    noms = [n if permis.traduction or permis.renomme(str(a), n) else a for a, n in zip(grille[0], lignes[0], strict=True)]
    connues = {cle(ligne[0]).casefold(): ligne for ligne in grille[1:]}
    en_rang = permis.traduction and len(lignes) == len(grille)
    if en_rang and passage_deplace([x[0] for x in grille], [x[0] for x in lignes]):
        raise NonRetouchable("catégories déplacées dans la traduction")
    neuve: list[list[Any]] = []
    vues: set[str] = set()
    for rang, propose in enumerate(lignes[1:], 1):
        ancienne = grille[rang] if en_rang else connues.get(cle(propose[0]).casefold())
        valeurs = [_valeur(x, f) for x, f in zip(propose[1:], formats, strict=False)]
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
            bilan.modifies.append((f"{nom} : {ecrit(avant, formats[serie - 1]) or 'vide'}", texte))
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
    if [x[0] for x in neuve] == [x[0] for x in grille[1:]] and noms == grille[0] and _corriger_sur_place(graphique, grille, neuve):
        return
    _refaire_les_donnees(graphique, noms, neuve, formats)


def _corriger_sur_place(graphique: Any, grille: list[list[Any]], neuve: list[list[Any]]) -> bool:
    """Seules des valeurs changent : le format des nombres, les dates de l'axe et les étiquettes restent."""
    from openpyxl import load_workbook

    a_ecrire: list[tuple[str, int, float]] = []
    for s, serie in enumerate(_series(graphique), 1):
        points = {p.get("idx"): p.find(f"{_C}v") for p in serie._element.iterfind(f"{_C}val//{_C}pt")}
        reference = serie._element.findtext(f"{_C}val/{_C}numRef/{_C}f") or ""
        for r, (avant, apres) in enumerate(zip(grille[1:], neuve, strict=True)):
            if avant[s] == apres[s]:
                continue
            if (point := points.get(str(r))) is None:
                return False  # Une case vide de l'original : elle n'a pas de place où s'écrire.
            a_ecrire.append((reference, r, apres[s]))
            point.text = f"{apres[s]:.15g}"
    try:
        piece = graphique.part.chart_workbook.xlsx_part
        classeur = load_workbook(BytesIO(piece.blob))
        for reference, r, valeur in a_ecrire:
            place = _CASE_RE.match(reference)
            if place is None:
                raise ValueError("référence de série inattendue")
            feuille = classeur[place["feuille"].strip("'").replace("''", "'")]
            feuille[f"{place['col']}{int(place['lig']) + r}"].value = valeur
        sortie = BytesIO()
        classeur.save(sortie)
        piece._blob = sortie.getvalue()
    except (AttributeError, KeyError, OSError, ValueError) as exc:
        logger.info("Données du graphique non mises à jour : %s", type(exc).__name__)
    return True


def _refaire_les_donnees(graphique: Any, noms: list[Any], neuve: list[list[Any]], formats: list[str]) -> None:
    from pptx.chart.data import CategoryChartData

    donnees = CategoryChartData()  # type: ignore[no-untyped-call]
    donnees.categories = [x[0] for x in neuve]
    for serie, nom in enumerate(noms[1:], 1):
        donnees.add_series(str(nom), [x[serie] if serie < len(x) else None for x in neuve], formats[serie - 1] or None)  # type: ignore[no-untyped-call]
    graphique.replace_data(donnees)
