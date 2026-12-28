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

from app.services.skills.apercu_classeur import colonne_de_mois
from app.services.skills.bilan_classeur import LecteurDuVide
from app.services.skills.formules_tableur import valeurs_des_formules
from app.services.style_document import Palette
from openpyxl.chart import BarChart, LineChart, PieChart, Reference
from openpyxl.chart.label import DataLabelList
from openpyxl.chart.series import DataPoint
from openpyxl.chart.shapes import GraphicalProperties
from openpyxl.drawing.line import LineProperties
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
            # « Total famille (ligne 8, colonnes B à D) » : la précision entre
            # parenthèses n'est pas un nom de colonne.
            sans_precision = re.sub(r"\((?=[^)]*(?:ligne|colonne|,))[^)]*\)", "", valeur)
            consigne.y = [v.strip().strip("«»\"'` ") for v in sans_precision.split(",") if v.strip()]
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


_MOTS_VIDES = {"de", "des", "du", "d", "la", "le", "les", "l", "en", "par", "et"}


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
    # « Courses » pour « Nombre de courses », « CA » pour « Chiffre d'affaires (€) » : une seule colonne le dit.
    mots = set(re.sub(r"\bca\b", "chiffre affaires", cible).split()) - _MOTS_VIDES
    proches = [c for c, e in entetes.items() if mots and mots <= set(_norme(e).split())]
    return proches[0] if len(proches) == 1 else None


def _noms_de_colonnes(entetes: dict[int, str], noms: list[str]) -> list[str]:
    """« Fruits et légumes » est une colonne ; « Cours et Volume » en nomme
    deux. Seuls les titres du tableau le disent (banc du 21/12 : la courbe
    des ventes ne se posait jamais)."""
    rendus: list[str] = []
    for nom in noms:
        if _trouver_colonne(entetes, nom) is not None and _norme(nom) in {_norme(e) for e in entetes.values()}:
            rendus.append(nom)
            continue
        morceaux = [m.strip() for m in re.split(r"\bet\b", nom) if m.strip()]
        if len(morceaux) > 1 and any(_trouver_colonne(entetes, m) is not None for m in morceaux):
            # « Fruits et légumes et Fromages » : les morceaux se recollent
            # tant qu'ils forment un titre de colonne.
            reste = morceaux
            while reste:
                for taille in range(len(reste), 0, -1):
                    essai = " et ".join(reste[:taille])
                    if taille == 1 or _norme(essai) in {_norme(e) for e in entetes.values()}:
                        rendus.append(essai)
                        reste = reste[taille:]
                        break
        else:
            rendus.append(nom)
    return rendus


def _tableau_couche(
    wb: Any, tableaux: list[tuple[str, int | None, list[int]]], consigne: ConsigneGraphique,
) -> tuple[Any, dict[int, str], int, list[int], list[int]] | None:
    """Les mois en colonnes, « Ventes » et « Résultat » en lignes : (feuille, titres, ligne des titres, colonnes, séries en ligne)."""
    voulues = [_norme(n) for n in consigne.y]
    for nom, entete, lignes in tableaux:
        if entete is None or nom not in wb.sheetnames or not lignes:
            continue
        ws = wb[nom]
        titres = {c.column: str(c.value).strip() for c in ws[entete] if c.value is not None and str(c.value).strip()}
        colonnes = [c for c in sorted(titres) if c > 1 and not re.match(r"^\s*(?:sous-)?total\b|^\s*moyenne\b", titres[c], re.IGNORECASE)]
        if len(colonnes) < 3 or colonnes != list(range(colonnes[0], colonnes[-1] + 1)):
            continue

        def chiffree(ligne: int, ws: Any = ws, colonnes: list[int] = colonnes) -> bool:
            pleines = sum(_nombre(v := ws.cell(row=ligne, column=c).value) or _formule(v) for c in colonnes)
            return pleines * 2 >= len(colonnes)
        noms = {ligne: _norme(str(ws.cell(row=ligne, column=1).value or "")) for ligne in lignes if chiffree(ligne)}
        series = [next((r for r, n in noms.items() if n and (n == v or n.startswith(v) or v.startswith(n))), None) for v in voulues]
        if voulues and all(series):
            return ws, titres, entete, colonnes, [r for r in dict.fromkeys(series) if r is not None]
        if not consigne.x and not voulues and len(noms) == len(lignes) == 1:
            return ws, titres, entete, colonnes, list(noms)
    return None


@dataclass
class _Tableau:
    feuille: Any
    entete: int
    lignes: list[int]
    entetes: dict[int, str]
    #: Ligne « Total » qui suit les données, s'il y en a une.
    total: int | None = None


def _tableaux(wb: Any, tableaux: list[tuple[str, int | None, list[int]]]) -> list[_Tableau]:
    rendus: list[_Tableau] = []
    for nom, entete, lignes in tableaux:
        if entete is None or nom not in wb.sheetnames:
            continue
        ws = wb[nom]
        suite: list[int] = []
        total: int | None = None
        for ligne in sorted(lignes):
            if suite and ligne != suite[-1] + 1:
                break
            if _ligne_de_synthese(ws, ligne):
                if re.match(r"^\s*total\b", str(ws.cell(row=ligne, column=1).value), re.IGNORECASE):
                    total = ligne
                break
            suite.append(ligne)
        if len(suite) < 2:
            continue
        entetes = {
            c.column: str(c.value).strip() for c in ws[entete]
            if c.value is not None and str(c.value).strip()
        }
        if entetes:
            rendus.append(_Tableau(ws, entete, suite, entetes, total))
    return rendus


def _choisir(
    tableaux: list[_Tableau], consigne: ConsigneGraphique, deja: set[tuple[str, int, tuple[str, ...]]] | None = None
) -> _Tableau | None:
    noms = [n for n in [consigne.x, *consigne.y] if n]
    if noms:
        candidats = [
            t for t in tableaux
            if all(_trouver_colonne(t.entetes, n) is not None for n in [
                *([consigne.x] if consigne.x else []), *_noms_de_colonnes(t.entetes, consigne.y)])
        ]
        # 0.92 (vague de personas du 16/12, D-13) : deux graphiques sur les
        # mêmes colonnes ne retracent pas le même tableau quand un autre
        # tableau (le trimestre après toute la période) les porte aussi.
        cle = tuple(_norme(n) for n in noms)
        libres = [t for t in candidats if (t.feuille.title, t.entete, cle) not in (deja or set())]
        # 0.93 (Plateau, passe 7) : « Heures totales » commence comme « Heures ». Les heures par mécanicien se traçaient ligne à ligne,
        # sur le relevé : le tableau qui porte ces titres mot pour mot passe d'abord.
        libres = libres or candidats
        return max(libres, key=lambda t: sum(n in {_norme(e) for e in t.entetes.values()} for n in cle), default=None)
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


def _parts_impossibles(tableau: _Tableau, colonne: int) -> str | None:
    """Un camembert partage un total : ni « Nuits, Taux, Montant » dans une
    même colonne, ni quinze parts illisibles."""
    formats = [str(tableau.feuille.cell(row=ligne, column=colonne).number_format or "") for ligne in tableau.lignes]
    unites = {"%" if "%" in f else "€" if "€" in f else "" for f in formats}
    if len(unites) > 1:
        return "la colonne mélange des unités"
    return f"{len(tableau.lignes)} parts, ce serait illisible" if len(tableau.lignes) > 10 else None


def _en_pourcentage(tableau: _Tableau, colonne: int) -> bool:
    return "%" in (tableau.feuille.cell(row=tableau.lignes[0], column=colonne).number_format or "")


def _repartition_du_total(tableaux: list[_Tableau]) -> tuple[_Tableau, list[int]] | None:
    """« Un camembert par famille » quand les familles sont les colonnes : les
    parts se lisent sur la ligne « Total », sans la colonne du total général."""
    for tableau in tableaux:
        if tableau.total is None:
            continue
        colonnes = [
            c for c, e in sorted(tableau.entetes.items())
            if c != min(tableau.entetes) and not re.match(r"^\s*(?:sous-)?total\b", e, re.IGNORECASE)
            and (_nombre(v := tableau.feuille.cell(row=tableau.total, column=c).value) or _formule(v))
            and _colonne_de_nombres(tableau, c)
        ]
        if 2 <= len(colonnes) <= 10 and colonnes == list(range(colonnes[0], colonnes[-1] + 1)):
            return tableau, colonnes
    return None


def _colorer(graphique: Any, teintes: list[str], parts: int | None = None) -> None:
    """Les couleurs du document au lieu du bleu et du rouge d'usine."""
    if parts is not None:
        serie = graphique.series[0]
        for rang in range(parts):
            point = DataPoint(idx=rang)
            point.graphicalProperties.solidFill = teintes[rang % len(teintes)]
            serie.dPt.append(point)
        graphique.dataLabels = DataLabelList()
        graphique.dataLabels.showPercent = True
        graphique.dataLabels.position = "outEnd"
        for autre in ("showVal", "showSerName", "showCatName", "showLeaderLines", "showLegendKey"):
            setattr(graphique.dataLabels, autre, False)
        return
    for serie, teinte in zip(graphique.series, teintes, strict=False):
        if isinstance(graphique, LineChart):
            serie.graphicalProperties.line.solidFill = teinte
            serie.graphicalProperties.line.width = 28575
        else:
            serie.graphicalProperties.solidFill = teinte
            serie.graphicalProperties.line.solidFill = teinte


def poser_graphiques(
    wb: Any,
    tableaux: list[tuple[str, int | None, list[int]]],
    consignes: list[ConsigneGraphique],
    *,
    demandes: bool = False,
    palette: Palette | None = None,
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
        if tableau is None and (repli := _repartition_du_total(lus) if consigne.genre == "secteurs" else None):
            tableau_total, colonnes_du_total = repli
            camembert = PieChart()
            ws_total, rang_total = tableau_total.feuille, tableau_total.total
            premiere, derniere = colonnes_du_total[0], colonnes_du_total[-1]
            camembert.add_data(
                Reference(ws_total, min_col=premiere, max_col=derniere, min_row=rang_total, max_row=rang_total),
                from_rows=True, titles_from_data=False)
            camembert.set_categories(Reference(ws_total, min_col=premiere, max_col=derniere, min_row=tableau_total.entete))
            camembert.title = consigne.titre or "Répartition"
            _poser(camembert, ws_total, tableau_total.entetes, tableau_total.entete, poses_par_feuille, palette,
                   parts=len(colonnes_du_total))
            continue
        if tableau is None and consigne.genre != "secteurs" and (couche := _tableau_couche(wb, tableaux, consigne)):
            ws_couche, titres, rang_des_titres, colonnes_couchees, series = couche
            trace: Any = LineChart() if consigne.genre == "courbe" else BarChart()
            for ligne in series[:_SERIES_MAX]:
                trace.add_data(Reference(ws_couche, min_col=1, max_col=colonnes_couchees[-1], min_row=ligne), from_rows=True, titles_from_data=True)
            for serie in trace.series if consigne.genre == "courbe" else ():
                serie.smooth = False
            trace.set_categories(Reference(ws_couche, min_col=colonnes_couchees[0], max_col=colonnes_couchees[-1], min_row=rang_des_titres))
            trace.title = consigne.titre or ", ".join(str(ws_couche.cell(row=r, column=1).value) for r in series[:_SERIES_MAX])
            trace.x_axis.delete = trace.y_axis.delete = False
            _poser(trace, ws_couche, titres, rang_des_titres, poses_par_feuille, palette)
            continue
        if tableau is None and [n for n in [consigne.x, *consigne.y] if n]:
            # Les titres ne correspondent pas, et un seul tableau n'a qu'une colonne de nombres : c'est elle.
            seuls = [t for t in lus if sum(_colonne_de_nombres(t, c) for c in t.entetes if c != min(t.entetes)) == 1]
            if len(seuls) == len(lus) == 1:
                tableau, consigne = seuls[0], ConsigneGraphique(genre=consigne.genre, titre=consigne.titre)
        if tableau is not None and (noms_traces := [n for n in [consigne.x, *consigne.y] if n]):
            deja.add((tableau.feuille.title, tableau.entete, tuple(_norme(n) for n in noms_traces)))
        if tableau is None:
            absents = [n for n in [consigne.x, *consigne.y] if n and all(_trouver_colonne(t.entetes, n) is None for t in lus)]
            noms = ", ".join(f"« {n} »" for n in absents or [consigne.x or "", *consigne.y] if n)
            constats.append(
                f"graphique non créé : aucune colonne {noms} dans les tableaux" if noms
                else "graphique non créé : aucun tableau d'au moins deux lignes de données"
            )
            continue
        entetes = tableau.entetes
        x = _trouver_colonne(entetes, consigne.x) if consigne.x else min(entetes)
        if consigne.y:
            ys = [c for c in (_trouver_colonne(entetes, n) for n in _noms_de_colonnes(entetes, consigne.y))
                  if c is not None and c != x]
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
        if consigne.genre == "secteurs" and (motif := _parts_impossibles(tableau, gardees[0])):
            constats.append(f"pas de camembert pour « {entetes[gardees[0]]} » : {motif}")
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
                mois = colonne_de_mois(entetes[x], [ws.cell(row=ligne, column=x).value for ligne in tableau.lignes])
                graphique.x_axis.number_format = "mmm yyyy" if mois else "dd/mm/yyyy"
            if isinstance(graphique, BarChart) and _rien_sous_zero(tableau, gardees):
                # 3 080 € à côté de 3 335 € : l'axe partait de 2 950 € et le mois semblait s'effondrer.
                graphique.y_axis.scaling.min = 0
        if palette is not None and not consigne.titre:
            # La légende nomme déjà les séries ; l'unité est sur l'axe.
            graphique.title = (str(ws["A1"].value or ws.title) if len(gardees) > 1
                               else re.sub(r"\s*\((?:€|%)\)\s*$", "", entetes[gardees[0]]))
        _poser(graphique, ws, entetes, tableau.entete, poses_par_feuille, palette,
               parts=len(tableau.lignes) if isinstance(graphique, PieChart) else None)
    return constats


def _rien_sous_zero(tableau: Any, colonnes: list[int]) -> bool:
    """Toutes les barres connues et positives ; un résultat inconnu ou négatif laisse l'axe au tableur."""
    ws = tableau.feuille
    calcules = valeurs_des_formules(ws.parent)
    for ligne in tableau.lignes:
        for colonne in colonnes:
            valeur = ws.cell(row=ligne, column=colonne).value
            if isinstance(valeur, str) and valeur.startswith("="):
                valeur = calcules.get((ws.title, ligne, colonne))
                if valeur is None:
                    return False
            if isinstance(valeur, (int, float)) and valeur < 0:
                return False
    return True


def _poser(
    graphique: Any, ws: Any, entetes: dict[int, str], premiere_ligne: int, poses_par_feuille: dict[str, int],
    palette: Palette | None, *, parts: int | None = None,
) -> None:
    """À droite des données, l'un sous l'autre, aux couleurs du document."""
    graphique.width, graphique.height = 18, 9
    if palette is not None:
        _colorer(graphique, palette.suite(max(parts or 0, len(graphique.series))), parts)
        if not isinstance(graphique, PieChart):
            graphique.legend = None if len(graphique.series) == 1 else graphique.legend
            if graphique.legend is not None:
                graphique.legend.position = "b"
            graphique.y_axis.majorGridlines.spPr = GraphicalProperties(ln=LineProperties(solidFill="E3E6EA"))
            premiere = graphique.series[0].val.numRef.f if graphique.series else ""
            reference = re.search(r"\$([A-Z]+)\$(\d+)", str(premiere))
            if reference:
                # Les montants d'un axe n'ont pas besoin de leurs centimes.
                graphique.y_axis.number_format = re.sub(
                    r"0\.0+(?!%)", "0", ws[f"{reference.group(1)}{reference.group(2)}"].number_format)
            if isinstance(graphique, BarChart):
                graphique.gapWidth = 60
    rang = poses_par_feuille.get(ws.title, 0)
    poses_par_feuille[ws.title] = rang + 1
    colonne_libre = get_column_letter(max(max(entetes), ws.max_column) + 2)
    if not rang and sum(d.width or 0 for d in ws.column_dimensions.values()) > 95:
        # À droite d'un tableau déjà large, il sortait minuscule à l'impression.
        colonne_libre, premiere_ligne = "A", ws.max_row + 2
    if rang:
        colonne_libre = get_column_letter(ws._charts[0].anchor._from.col + 1) if hasattr(
            ws._charts[0].anchor, "_from") else re.sub(r"\d+", "", str(ws._charts[0].anchor))
    ws.add_chart(graphique, f"{colonne_libre}{premiere_ligne if not rang else _ligne_du_premier(ws) + rang * 20}")


def _ligne_du_premier(ws: Any) -> int:
    ancre = ws._charts[0].anchor
    if hasattr(ancre, "_from"):
        return int(ancre._from.row) + 1
    return int(re.sub(r"\D+", "", str(ancre)) or 3)
