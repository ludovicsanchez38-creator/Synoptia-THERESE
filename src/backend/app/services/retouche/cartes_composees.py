"""Des cartes faites de plusieurs cadres : un fond, un nom, une description, un prix (0.93, Plateau, passe 7).

« Ajoute un forfait Climatisation à 89 € » dans « Nos trois forfaits » : chaque cadre était lu seul, comme une rangée de trois petites
cartes. Le nouveau titre se glissait dans la rangée des noms, 89 € dans celle des prix, et chaque prix passait sous le forfait voisin.
Ici, les cadres d'une même carte se déplacent, s'ajoutent et s'enlèvent ensemble.
"""

from __future__ import annotations

import copy
import re
from dataclasses import dataclass
from itertools import combinations
from typing import Any

from app.services.retouche.cartes import _cadre, _mesures, _suivre_les_traits
from pptx.oxml.ns import qn

_CADRES = ("p:sp", "p:grpSp", "p:pic")
_MONTANT_RE = re.compile(r"\d[\d\s\u00a0\u202f.,]*\s*(?:€|%|euros?\b)|^\s*\d[\d\s.,]*$", re.IGNORECASE)


@dataclass
class Grille:
    """Une rangée par cadre, une colonne par carte. `axe` : 0 côte à côte, 1 l'une sous l'autre."""

    rangees: list[list[Any]]
    axe: int

    @property
    def nombre(self) -> int:
        return len(self.rangees[0])

    def par_rangee(self, arbre: Any) -> bool:
        """Tous les noms, puis tous les prix : la diapositive s'est dessinée, et se lit, rangée par rangée."""
        ordre = list(arbre)
        ecrites = sorted((f for r in self.rangees for f in r if "".join(t.text or "" for t in f.iter(qn("a:t"))).strip()), key=ordre.index)
        return len({self.carte_de(f) for f in ecrites[:self.nombre]}) == self.nombre

    def carte(self, rang: int) -> list[Any]:
        return [r[rang] for r in self.rangees]

    def carte_de(self, element: Any) -> int | None:
        """La carte qui porte cette ligne de texte."""
        if element is None:
            return None
        siens = {id(element), *(id(x) for x in element.iterancestors())}
        return next((c for c in range(self.nombre) if any(id(f) in siens for f in self.carte(c))), None)


def grille(arbre: Any) -> Grille | None:
    """La plus grande grille de la diapositive : au moins trois cartes, chacune d'au moins deux cadres, au même pas."""
    formes = [(f, m) for f in arbre.iterchildren(*(qn(x) for x in _CADRES))
              if f.find(f".//{qn('p:nvPr')}/{qn('p:ph')}") is None and (m := _mesures(f)) is not None]
    candidates: list[tuple[int, float, list[Any]]] = []
    for axe in (0, 1):
        prises: set[int] = set()
        for f, m in formes:
            if id(f) in prises:
                continue
            jumelles = sorted(((g, n) for g, n in formes if g.tag == f.tag and abs(n[2] - m[2]) <= 0.03 * m[2] + 1 and abs(n[3] - m[3]) <= 0.03 * m[3] + 1
                               and abs(n[1 - axe] - m[1 - axe]) <= 0.02 * max(m[2], m[3])), key=lambda x: x[1][axe])
            if len(jumelles) < 3:
                continue
            debuts = [n[axe] for _, n in jumelles]
            pas = (debuts[-1] - debuts[0]) / (len(debuts) - 1)
            if pas <= 0 or any(abs(d - debuts[0] - r * pas) > 0.05 * pas for r, d in enumerate(debuts)):
                continue
            prises |= {id(g) for g, _ in jumelles}
            candidates.append((axe, pas, [g for g, _ in jumelles]))
    trouvees: list[Grille] = []
    for axe, pas, rangee in candidates:
        ensemble = [r for a, p, r in candidates if a == axe and len(r) == len(rangee) and abs(p - pas) <= 0.03 * pas]
        if len(ensemble) >= 2:
            trouvees.append(Grille(ensemble, axe))
    return max(trouvees, key=lambda g: (len(g.rangees), g.nombre), default=None)


def _places(grille: Grille, nombre: int, bord: int) -> tuple[list[int], float, float, float]:
    """Le début de chaque rangée, celui de la grille, son pas et de combien elle se resserre pour `nombre` cartes."""
    mesures = [[_mesures(f) for f in r] for r in grille.rangees]
    debuts = [r[0][grille.axe] for r in mesures if r[0]]
    premier = min(debuts)
    large = max(m[grille.axe] + m[2 + grille.axe] for r in mesures if (m := r[0])) - premier
    pas = sum(r[-1][grille.axe] - r[0][grille.axe] for r in mesures if r[0] and r[-1]) / len(mesures) / (grille.nombre - 1)
    fin = premier + pas * (grille.nombre - 1) + large
    besoin = pas * (nombre - 1) + large
    return debuts, float(premier), pas, (fin - premier) / besoin if premier + besoin > bord * 0.97 else 1.0


def _placer(grille: Grille, debuts: list[int], premier: float, pas: float, echelle: float) -> None:
    for rangee, debut in zip(grille.rangees, debuts, strict=True):
        for rang, forme in enumerate(rangee):
            cadre, mesure = _cadre(forme), _mesures(forme)
            if mesure is None:
                continue
            cadre.find(qn("a:off")).set("xy"[grille.axe], str(round(premier + (rang * pas + debut - premier) * echelle)))
            # L'une sous l'autre, un cadre de texte garde sa hauteur ; côte à côte, tout se resserre.
            if grille.axe == 0 or forme.find(f".//{qn('a:t')}") is None:
                cadre.find(qn("a:ext")).set(("cx", "cy")[grille.axe], str(round(mesure[2 + grille.axe] * echelle)))


def ajouter_une_carte(arbre: Any, grille: Grille, apres: int, taille: tuple[int, int]) -> list[Any]:
    """Une carte de plus après la carte `apres` (-1 : avant la première). Rend ses cadres, dans l'ordre des rangées."""
    debuts, premier, pas, echelle = _places(grille, grille.nombre + 1, taille[grille.axe])
    fond = max(grille.rangees, key=lambda r: (_mesures(r[0]) or (0, 0, 0, 0))[2 + grille.axe])
    anciens = [m[grille.axe] for f in fond if (m := _mesures(f))]
    large = (_mesures(fond[0]) or (0, 0, 0, 0))[2 + grille.axe]
    _suivre_les_traits(arbre, anciens, [premier + (r * pas + anciens[0] - premier) * echelle for r in range(grille.nombre + 1)], large, echelle, grille.axe)
    dernier = max((int(x.get("id")) for x in arbre.iter(qn("p:cNvPr")) if (x.get("id") or "").isdigit()), default=1)
    neufs = []
    # Les cadres neufs passent tous au-dessus de la carte voisine : son fond ne recouvre pas leur texte.
    voisine = grille.carte(max(apres, 0))
    ancre = max(voisine, key=list(arbre).index)
    en_rangees = grille.par_rangee(arbre)
    for modele in sorted(voisine, key=list(arbre).index):
        neuf = copy.deepcopy(modele)
        for element in neuf.iter(qn("p:cNvPr")):
            dernier += 1
            element.set("id", str(dernier))
        if en_rangees:
            (modele.addprevious if apres < 0 else modele.addnext)(neuf)  # À sa place dans la rangée, là où le modèle l'a lue.
        else:
            ancre.addnext(neuf)
            ancre = neuf
        neufs.append((voisine.index(modele), neuf))
    rendus = [f for _, f in sorted(neufs, key=lambda x: x[0])]
    for rangee, neuf in zip(grille.rangees, rendus, strict=True):
        rangee.insert(apres + 1, neuf)
    _placer(grille, debuts, premier, pas, echelle)
    return rendus


def retirer_une_carte(grille: Grille, rang: int) -> None:
    """Tous ses cadres s'en vont, les autres cartes se recentrent dans la place d'origine."""
    debuts, premier, pas, _ = _places(grille, grille.nombre, 10**12)
    for rangee in grille.rangees:
        forme = rangee.pop(rang)
        forme.getparent().remove(forme)
    _placer(grille, [d + round(pas / 2) for d in debuts], premier + pas / 2, pas, 1.0)


def _genre(texte: str) -> bool:
    return _MONTANT_RE.search(texte) is not None


def repartir(lignes: list[str], modele: list[str]) -> list[str] | None:
    """« Climatisation », « 89 € » dans une carte à nom, description et prix : le nom, rien, puis le prix. None : trop de lignes."""
    if len(lignes) > len(modele) or not lignes or len(modele) > 10:
        return None
    if len(lignes) == len(modele):
        return lignes
    choix = max(combinations(range(len(modele)), len(lignes)),
                key=lambda places: (sum(_genre(modele[p]) == _genre(x) for p, x in zip(places, lignes, strict=True)), places[0] == 0, -places[-1]))
    rendues = [""] * len(modele)
    for place, texte in zip(choix, lignes, strict=True):
        rendues[place] = texte
    return rendues


def decouper(lignes: list[str], modele: list[str]) -> list[list[str]]:
    """Deux cartes neuves d'un coup : l'une après l'autre, chacune finit comme son modèle."""
    if len(lignes) <= len(modele):
        return [lignes]
    if _genre(modele[-1]):
        cartes: list[list[str]] = [[]]
        for texte in lignes:
            cartes[-1].append(texte)
            if _genre(texte):
                cartes.append([])
        return [c for c in cartes if c]
    return [lignes[r:r + len(modele)] for r in range(0, len(lignes), len(modele))]


def cartes_neuves(lues: list[tuple[str, int | None]], couples: dict[int, int], nouvelles: list[str], nombre: int, par_rangee: bool) -> list[tuple[int, list[str]]]:
    """(carte précédente, ses lignes) pour chaque suite de lignes que le texte ajoute entre deux cartes.

    `par_rangee` : la carte neuve arrive morceau par morceau, un par rangée. `lues` : chaque ligne de la diapositive et la carte qui la porte ; `couples` : ligne lue -> ligne du texte proposé."""
    inverses = {j: i for i, j in couples.items()}
    trouvees: list[tuple[int, list[str]]] = []
    en_rangees: dict[int, list[str]] = {}
    j = 0
    while j < len(nouvelles):
        if j in inverses:
            j += 1
            continue
        fin = next((k for k in range(j, len(nouvelles)) if k in inverses), len(nouvelles))
        avant = inverses[j - 1] if j else -1
        apres = inverses[fin] if fin < len(nouvelles) else len(lues)
        changees = apres - avant - 1  # Autant de lignes d'origine sans jumelle : elles ont changé, elles ne s'ajoutent pas.
        neuves = nouvelles[j + max(0, changees):fin]
        precedente = next((lues[r][1] for r in range(min(apres, len(lues)) - 1, -1, -1) if r > avant - 1 and lues[r][1] is not None), None)
        suivante = lues[apres][1] if apres < len(lues) else None
        j = fin + 1
        if not neuves:
            continue
        if par_rangee and precedente == nombre - 1 and len(neuves) == 1:
            en_rangees.setdefault(nombre - 1, []).extend(neuves)
        elif precedente is not None and precedente != suivante:
            trouvees.append((precedente, neuves))
        elif precedente is None and suivante == 0:
            trouvees.append((-1, neuves))
    return [*trouvees, *en_rangees.items()]




def garder_les_mots_entiers(grille: Grille) -> None:
    """Dans une carte resserrée, « Climatisation » se coupait en « Climatisatio-n » : toute la rangée baisse d'autant, pas une carte seule."""
    for rangee in grille.rangees:
        besoin = 1.0
        for forme in rangee:
            mesure = _mesures(forme)
            for run in forme.iter(qn("a:r")):
                proprietes, texte = run.find(qn("a:rPr")), run.findtext(qn("a:t")) or ""
                corps = int(proprietes.get("sz")) / 100 if proprietes is not None and (proprietes.get("sz") or "").isdigit() else 0.0
                mot = max((len(x) for x in texte.split()), default=0)
                if mesure and corps and mot:
                    place = (mesure[2] - 183000) / 12700  # Les deux marges intérieures d'un cadre, puis des points.
                    besoin = min(besoin, place / (mot * corps * 0.56))
        if besoin < 1.0:
            for proprietes in (x for f in rangee for x in f.iter(qn("a:rPr"), qn("a:endParaRPr")) if (x.get("sz") or "").isdigit()):
                proprietes.set("sz", str(max(900, int(int(proprietes.get("sz")) * besoin / 100) * 100)))
