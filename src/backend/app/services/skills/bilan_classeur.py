"""Bilan d'un classeur produit : graphiques, onglets, formules sur du vide.

THÉRÈSE 0.92, défauts du 14/12 (points 7 et 3). Une demande « un Excel avec
des graphiques » a rendu un classeur sans aucun graphique, construit par le
repli des tableaux, dont 64 lignes de dates n'avaient que 2 cours : les
formules de variation et de moyenne mobile, gardées par `IF(B3="","",…)`,
ne lisaient que des cellules vides et le contrôle les laissait passer.
Le reçu disait seulement « Document XLSX créé ».

Ce module lit le classeur tel qu'il sera livré (en mémoire pour l'aperçu de
la carte, sur le disque après la création) et rend ce qu'il contient
vraiment ; `phrases_de_ce_qui_manque` compare avec ce qui était attendu.
Une formule « sur du vide » est une formule dont toutes les cellules lues
sont vides, ou sont elles-mêmes des formules sur du vide. Une formule sans
référence (`=TODAY()`) ou qui lit un onglet absent n'est jamais comptée :
dans le doute, rien n'est signalé.
"""

from __future__ import annotations

import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.services.skills.formules_tableur import references_de

# Au-delà, une formule n'est pas suivie (plages énormes, chaînes longues).
_CELLULES_PAR_FORMULE = 5000
_PROFONDEUR = 40

_NOMS_DES_GRAPHIQUES = {
    "lineChart": "courbe",
    "line3DChart": "courbe",
    "barChart": "barres",
    "bar3DChart": "barres",
    "pieChart": "secteurs",
    "pie3DChart": "secteurs",
    "doughnutChart": "anneau",
    "areaChart": "aires",
    "area3DChart": "aires",
    "scatterChart": "nuage de points",
    "radarChart": "radar",
    "bubbleChart": "bulles",
    "stockChart": "boursier",
}


@dataclass
class Attendu:
    """Ce que la demande ou le code du modèle annonçait."""

    graphiques: int = 0  # nombre prévu par le code ; 1 = « au moins un » demandé
    onglets: list[str] = field(default_factory=list)
    formules: bool = False


@dataclass
class Bilan:
    onglets: list[str]
    graphiques: list[str]
    formules: int
    sur_du_vide: list[str]
    colonnes_creuses: list[str]


def _vide(valeur: Any) -> bool:
    return valeur is None or (isinstance(valeur, str) and not valeur.strip())


def _formule(valeur: Any) -> bool:
    return isinstance(valeur, str) and valeur.startswith("=") and len(valeur) > 1


class LecteurDuVide:
    """Dit si une cellule porte une donnée, en suivant les formules."""

    def __init__(self, classeur: Any) -> None:
        self.classeur = classeur
        self.noms = set(classeur.sheetnames)
        self._memo: dict[tuple[str, int, int], bool | None] = {}

    def cellule_vide(self, feuille: str, ligne: int, colonne: int, profondeur: int = 0) -> bool | None:
        """True : aucune donnée. False : une donnée. None : on ne sait pas."""
        cle = (feuille, ligne, colonne)
        if cle in self._memo:
            return self._memo[cle]
        valeur = self.classeur[feuille].cell(row=ligne, column=colonne).value
        if _vide(valeur):
            return True
        if not _formule(valeur):
            return False
        if profondeur > _PROFONDEUR:
            return None
        self._memo[cle] = None  # cycle : inconnu
        resultat = self.formule_sur_du_vide(feuille, valeur, profondeur + 1)
        self._memo[cle] = resultat
        return resultat

    def formule_sur_du_vide(self, feuille: str, formule: str, profondeur: int = 0) -> bool | None:
        plages = references_de(formule, feuille)
        if not plages:
            return False
        vues = 0
        for nom, c1, l1, c2, l2 in plages:
            if nom not in self.noms:
                return None
            vues += (c2 - c1 + 1) * (l2 - l1 + 1)
            if vues > _CELLULES_PAR_FORMULE:
                return None
            for ligne in range(l1, l2 + 1):
                for colonne in range(c1, c2 + 1):
                    vide = self.cellule_vide(nom, ligne, colonne, profondeur)
                    if vide is not True:
                        return vide
        return True


def _graphiques_de(classeur: Any) -> list[str]:
    descriptions: list[str] = []
    for feuille in classeur.worksheets:
        for graphique in getattr(feuille, "_charts", []):
            genre = _NOMS_DES_GRAPHIQUES.get(getattr(graphique, "tagname", ""), "graphique")
            descriptions.append(f"{genre} (onglet « {feuille.title} »)")
    return descriptions


def _graphiques_du_fichier(chemin: Path) -> list[str]:
    """openpyxl ne relit pas toujours un graphique : l'archive fait foi."""
    descriptions: list[str] = []
    try:
        with zipfile.ZipFile(chemin) as archive:
            for nom in sorted(archive.namelist()):
                if not re.fullmatch(r"xl/charts/chart\d+\.xml", nom):
                    continue
                xml = archive.read(nom).decode("utf-8", "replace")
                genre = next(
                    (texte for balise, texte in _NOMS_DES_GRAPHIQUES.items()
                     if re.search(rf"<(?:\w+:)?{balise}\b", xml)),
                    "graphique",
                )
                descriptions.append(genre)
    except (zipfile.BadZipFile, OSError):
        return []
    return descriptions


def _entete_de_colonne(feuille: Any, colonne: int, ligne: int) -> tuple[int, str] | None:
    for numero in range(ligne - 1, 0, -1):
        valeur = feuille.cell(row=numero, column=colonne).value
        if isinstance(valeur, str) and valeur.strip() and not _formule(valeur):
            return numero, valeur.strip()
    return None


def _colonnes_creuses(classeur: Any, lecteur: LecteurDuVide, lues: set[tuple[str, int, int]]) -> list[str]:
    """Les colonnes de données que lisent les formules sur du vide."""
    par_colonne: dict[tuple[str, int], int] = {}
    for feuille, ligne, colonne in lues:
        cle = (feuille, colonne)
        par_colonne[cle] = min(ligne, par_colonne.get(cle, ligne))
    phrases: list[str] = []
    plusieurs = len(classeur.sheetnames) > 1
    for (nom, colonne), premiere in sorted(par_colonne.items()):
        feuille = classeur[nom]
        entete = _entete_de_colonne(feuille, colonne, premiere)
        if entete is None:
            continue
        ligne_entete, libelle = entete
        # Les lignes du tableau : tant que la première colonne ou celle-ci porte quelque chose.
        derniere = ligne_entete
        for ligne in range(ligne_entete + 1, feuille.max_row + 1):
            if _vide(feuille.cell(row=ligne, column=1).value) and _vide(feuille.cell(row=ligne, column=colonne).value):
                break
            derniere = ligne
        total = derniere - ligne_entete
        if total < 2:
            continue
        remplies = sum(
            1 for ligne in range(ligne_entete + 1, derniere + 1)
            if lecteur.cellule_vide(nom, ligne, colonne) is False
        )
        if remplies >= total:
            continue
        ou = f" de l'onglet « {nom} »" if plusieurs else ""
        phrases.append(
            f"colonne « {libelle} »{ou} : {remplies} valeur{'s' if remplies > 1 else ''} sur {total} lignes"
        )
    return phrases


def bilan_du_classeur(classeur: Any, chemin: Path | None = None) -> Bilan:
    """Ce que contient le classeur ; `chemin` pour compter les graphiques du fichier."""
    lecteur = LecteurDuVide(classeur)
    formules = 0
    sur_du_vide: list[str] = []
    lues: set[tuple[str, int, int]] = set()
    plusieurs = len(classeur.sheetnames) > 1
    for feuille in classeur.worksheets:
        for rangee in feuille.iter_rows():
            for cellule in rangee:
                if not _formule(cellule.value):
                    continue
                formules += 1
                if lecteur.formule_sur_du_vide(feuille.title, cellule.value) is True:
                    sur_du_vide.append(f"{feuille.title}!{cellule.coordinate}" if plusieurs else cellule.coordinate)
                    for nom, c1, l1, c2, l2 in references_de(cellule.value, feuille.title):
                        if (c2 - c1 + 1) * (l2 - l1 + 1) > _CELLULES_PAR_FORMULE:
                            continue
                        for ligne in range(l1, l2 + 1):
                            for colonne in range(c1, c2 + 1):
                                valeur = classeur[nom].cell(row=ligne, column=colonne).value
                                if _vide(valeur):
                                    lues.add((nom, ligne, colonne))
    graphiques = _graphiques_du_fichier(chemin) if chemin is not None else _graphiques_de(classeur)
    return Bilan(
        onglets=list(classeur.sheetnames),
        graphiques=graphiques,
        formules=formules,
        sur_du_vide=sur_du_vide,
        colonnes_creuses=_colonnes_creuses(classeur, lecteur, lues),
    )


def bilan_du_fichier(chemin: Path) -> Bilan:
    from openpyxl import load_workbook

    classeur = load_workbook(str(chemin))
    try:
        return bilan_du_classeur(classeur, chemin)
    finally:
        classeur.close()


def _plage_lisible(adresses: list[str]) -> str:
    if len(adresses) <= 3:
        return ", ".join(adresses)
    return f"{adresses[0]} à {adresses[-1]}"


def phrase_du_vide(bilan: Bilan) -> str | None:
    """« 62 formules sur 125 ne lisent que des cellules vides (…) »."""
    n = len(bilan.sur_du_vide)
    if not n:
        return None
    formules = "formule" if n == 1 else "formules"
    lisent = "ne lit" if n == 1 else "ne lisent"
    creuses = bilan.colonnes_creuses
    if len(creuses) > 2:
        # Un tableau à remplir en compte une par jour : la première suffit à comprendre.
        creuses = [creuses[0], f"et {len(creuses) - 1} autres colonnes à remplir"]
    detail = "; ".join(creuses) if creuses else _plage_lisible(bilan.sur_du_vide)
    return (
        f"{n} {formules} sur {bilan.formules} {lisent} que des cellules vides ({detail}) : "
        "ces calculs restent vides tant que les données manquantes ne sont pas saisies"
    )


def phrases_de_ce_qui_manque(bilan: Bilan, attendu: Attendu) -> list[str]:
    """Ce que le fichier n'a pas et qui était attendu, en mots de l'utilisateur."""
    phrases: list[str] = []
    if attendu.graphiques and not bilan.graphiques:
        if attendu.graphiques > 1:
            phrases.append(f"aucun des {attendu.graphiques} graphiques prévus")
        else:
            phrases.append("aucun graphique, alors que la demande en voulait")
    elif attendu.graphiques > len(bilan.graphiques) > 0:
        phrases.append(f"{len(bilan.graphiques)} graphique(s) sur les {attendu.graphiques} prévus")
    presents = {_cle(nom) for nom in bilan.onglets}
    absents = [nom for nom in attendu.onglets if _cle(nom) not in presents]
    if absents:
        noms = ", ".join(f"« {nom} »" for nom in absents)
        phrases.append(f"onglet{'s' if len(absents) > 1 else ''} prévu{'s' if len(absents) > 1 else ''} absent{'s' if len(absents) > 1 else ''} : {noms}")
    if attendu.formules and not bilan.formules:
        phrases.append("aucune formule : les calculs sont des valeurs figées")
    return phrases


def _cle(nom: str) -> str:
    return " ".join(nom.casefold().split())


def attendu_du_code(code: str | None) -> Attendu:
    """Ce que le code Python du modèle allait produire, lu sans l'exécuter."""
    if not code:
        return Attendu()
    graphiques = len(re.findall(
        r"\b(?:Line|Bar|Pie|Area|Scatter|Doughnut|Radar|Bubble|Stock)(?:3D)?Chart\s*\(", code
    ))
    onglets: list[str] = []
    for nom in re.findall(r"\.create_sheet\(\s*(?:title\s*=\s*)?[\"']([^\"'\n]{1,31})[\"']", code):
        if nom not in onglets:
            onglets.append(nom)
    # Le titre de l'onglet actif, pas celui d'un graphique (`graphique.title`).
    for actif in dict.fromkeys(re.findall(r"\b(\w+)\s*=\s*\w+\.active\b", code)):
        premier = re.search(rf"\b{re.escape(actif)}\.title\s*=\s*[\"']([^\"'\n]{{1,31}})[\"']", code)
        if premier and premier.group(1) not in onglets:
            onglets.insert(0, premier.group(1))
            break
    formules = bool(re.search(r"[\"']=[A-Z]{2,}[A-Z0-9.]*\(|[\"']=\$?[A-Z]{1,3}\$?\d", code))
    return Attendu(graphiques=graphiques, onglets=onglets, formules=formules)
