"""Graphiques du classeur construit à partir des tableaux (THÉRÈSE 0.92).

Défauts du 14/12, point 7 : « un Excel avec des graphiques » partait par les
tableaux Markdown, la voie que l'outil `generate_document` demande pour un
classeur. Cette voie ne savait poser aucun graphique : le fichier n'en avait
aucun, et personne ne le disait.

Deux sources, dans cet ordre :
1. une ligne de consigne écrite par le modèle sous ses tableaux, retirée du
   contenu avant la lecture des tableaux :
   `Graphique : courbe ; X = Date ; Y = Cours, Moyenne mobile ; titre = …`
   (type : courbe, barres ou secteurs ; X et Y sont des titres de colonnes,
   un début de titre suffit) ;
2. la demande de l'utilisateur (« avec des graphiques », « une courbe ») :
   sans consigne, un graphique est posé sur le tableau le plus long, X sur
   sa première colonne, Y sur ses colonnes de nombres.

Un graphique ne se pose que sur des cellules remplies : une série dont moins
de la moitié des lignes portent une donnée (formules sur du vide comprises)
est écartée, et la raison est rendue pour le message de l'utilisateur.
"""

from __future__ import annotations

import datetime
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any

from app.services.skills.bilan_classeur import LecteurDuVide
from openpyxl.chart import BarChart, LineChart, PieChart, Reference
from openpyxl.utils import get_column_letter

_SERIES_MAX = 4

_LIGNE_DE_CONSIGNE = re.compile(
    r"^[ \t]*(?:[-*][ \t]+)?(?:\*\*|__)?graphique(?:[ \t]*\d+)?(?:\*\*|__)?[ \t]*:(?:\*\*|__)?[ \t]*(?P<reste>[^\n|]+?)[ \t]*$",
    re.IGNORECASE | re.MULTILINE,
)

_GENRES = (
    ("secteurs", r"\b(?:secteurs?|camembert|pie|anneau)\b"),
    ("barres", r"\b(?:barres?|histogrammes?|colonnes?|bar|bâtons?)\b"),
    ("courbe", r"\b(?:courbes?|lignes?|line|évolution)\b"),
)

# « un Excel avec des graphiques », « trace une courbe », « un histogramme ».
_DEMANDE = re.compile(
    r"(?<!charte )(?<!identité )(?<!interface )(?<!maquette )(?<!création )(?<!design )"
    r"\b(?:graphiques?|graphes?|courbes?|diagrammes?|histogrammes?|camemberts?|charts?)\b"
    r"(?! d['’]apprentissage)",
    re.IGNORECASE,
)


@dataclass
class ConsigneGraphique:
    genre: str | None = None
    x: str | None = None
    y: list[str] = field(default_factory=list)
    titre: str | None = None
    texte: str = ""


def graphiques_demandes(demande: str) -> bool:
    """La demande de l'utilisateur parle d'un graphique pour son classeur."""
    return bool(demande) and bool(_DEMANDE.search(demande))


def _norme(texte: str) -> str:
    sans = unicodedata.normalize("NFKD", texte)
    sans = "".join(c for c in sans if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^\w%]+", " ", sans.casefold()).split())


def _lire_consigne(reste: str) -> ConsigneGraphique:
    consigne = ConsigneGraphique(texte=reste)
    libres: list[str] = []
    for partie in (p.strip() for p in reste.split(";")):
        if not partie:
            continue
        cle, signe, valeur = partie.partition("=")
        if not signe:
            cle, signe, valeur = partie.partition(":")
        cle_n = _norme(cle) if signe else ""
        valeur = valeur.strip().strip("«»\"'` ")
        if cle_n in ("x", "abscisse", "abscisses", "axe x", "categories", "categorie"):
            consigne.x = valeur
        elif cle_n in ("y", "series", "serie", "valeurs", "ordonnee", "ordonnees", "axe y", "donnees"):
            consigne.y = [
                v.strip().strip("«»\"'` ") for v in re.split(r",|\bet\b", valeur) if v.strip()
            ]
        elif cle_n == "titre":
            consigne.titre = valeur
        elif cle_n in ("type", "genre"):
            libres.append(valeur)
        else:
            libres.append(partie)
    texte_libre = " ".join(libres)
    for genre, motif in _GENRES:
        if re.search(motif, texte_libre, re.IGNORECASE):
            consigne.genre = genre
            break
    consigne.texte = texte_libre or reste
    return consigne


def extraire_consignes(contenu: str) -> tuple[str, list[ConsigneGraphique]]:
    """Retire les lignes « Graphique : … » du contenu et les rend lues."""
    consignes = [_lire_consigne(m.group("reste")) for m in _LIGNE_DE_CONSIGNE.finditer(contenu or "")]
    if not consignes:
        return contenu, []
    return _LIGNE_DE_CONSIGNE.sub("", contenu), consignes


def _nombre(valeur: Any) -> bool:
    return isinstance(valeur, (int, float)) and not isinstance(valeur, bool)


def _formule(valeur: Any) -> bool:
    return isinstance(valeur, str) and valeur.startswith("=") and len(valeur) > 1


def _ligne_de_synthese(ws: Any, ligne: int) -> bool:
    libelle = ws.cell(row=ligne, column=1).value
    return isinstance(libelle, str) and bool(re.match(
        r"^\s*(?:sous[- ]?)?total\b|^\s*(?:moyenne|minimum|maximum|min|max|synth[eè]se|bilan)\b\s*(?::|$)",
        libelle, re.IGNORECASE,
    ))


def _trouver_colonne(entetes: dict[int, str], nom: str) -> int | None:
    cible = _norme(nom)
    if not cible:
        return None
    for colonne, entete in entetes.items():
        if _norme(entete) == cible:
            return colonne
    for colonne, entete in entetes.items():
        if _norme(entete).startswith(cible) or cible.startswith(_norme(entete)):
            return colonne
    return None


@dataclass
class _Tableau:
    feuille: Any
    entete: int
    lignes: list[int]
    entetes: dict[int, str]


def _tableaux(wb: Any, tableaux: list[tuple[str, int | None, list[int]]]) -> list[_Tableau]:
    rendus: list[_Tableau] = []
    for nom, entete, lignes in tableaux:
        if entete is None or nom not in wb.sheetnames:
            continue
        ws = wb[nom]
        suite: list[int] = []
        for ligne in sorted(lignes):
            if suite and ligne != suite[-1] + 1:
                break
            if _ligne_de_synthese(ws, ligne):
                break
            suite.append(ligne)
        if len(suite) < 2:
            continue
        entetes = {
            c.column: str(c.value).strip() for c in ws[entete]
            if c.value is not None and str(c.value).strip()
        }
        if entetes:
            rendus.append(_Tableau(ws, entete, suite, entetes))
    return rendus


def _choisir(
    tableaux: list[_Tableau], consigne: ConsigneGraphique, deja: set[tuple[str, int, tuple[str, ...]]] | None = None
) -> _Tableau | None:
    noms = [n for n in [consigne.x, *consigne.y] if n]
    if noms:
        candidats = [
            t for t in tableaux if all(_trouver_colonne(t.entetes, n) is not None for n in noms)
        ]
        # 0.92 (vague de personas du 16/12, D-13) : deux graphiques sur les
        # mêmes colonnes ne retracent pas le même tableau quand un autre
        # tableau (le trimestre après toute la période) les porte aussi.
        cle = tuple(_norme(n) for n in noms)
        libres = [t for t in candidats if (t.feuille.title, t.entete, cle) not in (deja or set())]
        return (libres or candidats)[0] if candidats else None
    # Sans nom : les titres de colonnes cités dans le texte libre, sinon le plus long.
    texte = _norme(consigne.texte)
    for tableau in tableaux:
        if texte and any(len(_norme(e)) > 2 and _norme(e) in texte for e in tableau.entetes.values()):
            return tableau
    candidats = [t for t in tableaux if len(t.entetes) >= 2]
    return max(candidats, key=lambda t: len(t.lignes), default=None)


# Ce qu'un modèle écrit à la place d'une valeur absente.
_TENANTS_LIEU = {"—", "–", "-", "−", "…", "...", "n/a", "n/d", "na", "nd", "s.o.", "/"}


def _valeur_tracable(tableau: _Tableau, lecteur: LecteurDuVide, ligne: int, colonne: int) -> bool:
    """Un nombre, ou une formule qui lit au moins une donnée."""
    valeur = tableau.feuille.cell(row=ligne, column=colonne).value
    if _nombre(valeur):
        return True
    if _formule(valeur):
        return lecteur.cellule_vide(tableau.feuille.title, ligne, colonne) is False
    return False


def _colonne_de_nombres(tableau: _Tableau, colonne: int) -> bool:
    valeurs = [tableau.feuille.cell(row=ligne, column=colonne).value for ligne in tableau.lignes]
    return sum(1 for v in valeurs if _nombre(v) or _formule(v)) >= 2


def _colonne_de_dates(tableau: _Tableau, colonne: int) -> bool:
    valeurs = [tableau.feuille.cell(row=ligne, column=colonne).value for ligne in tableau.lignes]
    dates = sum(1 for v in valeurs if isinstance(v, (datetime.date, datetime.datetime)))
    return dates * 2 >= len(valeurs)


def _en_pourcentage(tableau: _Tableau, colonne: int) -> bool:
    return "%" in (tableau.feuille.cell(row=tableau.lignes[0], column=colonne).number_format or "")


def poser_graphiques(
    wb: Any,
    tableaux: list[tuple[str, int | None, list[int]]],
    consignes: list[ConsigneGraphique],
    *,
    demandes: bool = False,
) -> list[str]:
    """Pose les graphiques ; rend, en mots simples, ceux qui n'ont pas pu l'être."""
    if not consignes and demandes:
        consignes = [ConsigneGraphique()]
    if not consignes:
        return []
    lus = _tableaux(wb, tableaux)
    lecteur = LecteurDuVide(wb)
    constats: list[str] = []
    poses_par_feuille: dict[str, int] = {}
    deja: set[tuple[str, int, tuple[str, ...]]] = set()
    for consigne in consignes:
        tableau = _choisir(lus, consigne, deja)
        if tableau is not None and (noms_traces := [n for n in [consigne.x, *consigne.y] if n]):
            deja.add((tableau.feuille.title, tableau.entete, tuple(_norme(n) for n in noms_traces)))
        if tableau is None:
            noms = ", ".join(f"« {n} »" for n in [consigne.x, *consigne.y] if n)
            constats.append(
                f"graphique non créé : aucune colonne {noms} dans les tableaux" if noms
                else "graphique non créé : aucun tableau d'au moins deux lignes de données"
            )
            continue
        entetes = tableau.entetes
        x = _trouver_colonne(entetes, consigne.x) if consigne.x else min(entetes)
        if consigne.y:
            ys = [c for c in (_trouver_colonne(entetes, n) for n in consigne.y) if c is not None and c != x]
        else:
            texte = _norme(consigne.texte)
            cites = [
                c for c, e in entetes.items()
                if c != x and texte and len(_norme(e)) > 2 and _norme(e) in texte and _colonne_de_nombres(tableau, c)
            ]
            ys = cites or [c for c in entetes if c != x and _colonne_de_nombres(tableau, c)]
            if not cites and any(not _en_pourcentage(tableau, c) for c in ys):
                ys = [c for c in ys if not _en_pourcentage(tableau, c)]
        ys = ys[:_SERIES_MAX]
        gardees: list[int] = []
        total = len(tableau.lignes)
        for colonne in ys:
            remplies = sum(
                1 for ligne in tableau.lignes
                if _valeur_tracable(tableau, lecteur, ligne, colonne)
            )
            if remplies >= 2 and remplies * 2 >= total:
                gardees.append(colonne)
            else:
                constats.append(
                    f"pas de graphique pour « {entetes[colonne]} » : "
                    f"{remplies} valeur{'s' if remplies > 1 else ''} sur {total} lignes"
                )
        if not gardees:
            if not ys:
                constats.append("graphique non créé : aucune colonne de nombres à représenter")
            continue
        genre = consigne.genre or ("courbe" if x is not None and _colonne_de_dates(tableau, x) else "barres")
        graphique: Any
        if genre == "secteurs":
            graphique = PieChart()
            gardees = gardees[:1]
        elif genre == "barres":
            graphique = BarChart()
            graphique.type = "col"
        else:
            graphique = LineChart()
        debut, fin = tableau.lignes[0], tableau.lignes[-1]
        ws = tableau.feuille
        for colonne in gardees:
            # Essai réel du 16/12 (Qwen) : « — » sur les quatre premières lignes
            # d'une moyenne mobile était tracé comme 0 ; une cellule vide fait
            # un trou dans la courbe, pas une chute.
            for ligne in tableau.lignes:
                cellule = ws.cell(row=ligne, column=colonne)
                if isinstance(cellule.value, str) and cellule.value.strip().casefold() in _TENANTS_LIEU:
                    cellule.value = None
        for colonne in gardees:
            graphique.add_data(
                Reference(ws, min_col=colonne, min_row=tableau.entete, max_row=fin),
                titles_from_data=True,
            )
        if isinstance(graphique, LineChart):
            # Des cours ou des mesures : des segments, pas une courbe lissée.
            for serie in graphique.series:
                serie.smooth = False
        if x is not None:
            graphique.set_categories(Reference(ws, min_col=x, min_row=debut, max_row=fin))
        graphique.title = consigne.titre or ", ".join(entetes[c] for c in gardees)
        if not isinstance(graphique, PieChart):
            graphique.x_axis.title = entetes.get(x, "") if x is not None else None
            # openpyxl 3.1 masque les axes par défaut dans Excel récent.
            graphique.x_axis.delete = False
            graphique.y_axis.delete = False
            if x is not None and _colonne_de_dates(tableau, x):
                graphique.x_axis.number_format = "dd/mm/yyyy"
        graphique.width, graphique.height = 18, 9
        rang = poses_par_feuille.get(ws.title, 0)
        poses_par_feuille[ws.title] = rang + 1
        colonne_libre = get_column_letter(max(entetes) + 2)
        ws.add_chart(graphique, f"{colonne_libre}{tableau.entete + rang * 20}")
    return constats
