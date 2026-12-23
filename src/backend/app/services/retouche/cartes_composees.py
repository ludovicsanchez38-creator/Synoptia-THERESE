"""Des cartes faites de plusieurs cadres : un fond, un nom, une description, un prix (0.93, Plateau, passes 7 et 8).

« Ajoute un forfait Climatisation à 89 € » dans « Nos trois forfaits » : chaque cadre était lu seul, comme une rangée de trois petites
cartes. Le nouveau titre se glissait dans la rangée des noms, 89 € dans celle des prix, et chaque prix passait sous le forfait voisin.
Ici, les cadres d'une même carte se déplacent, s'ajoutent et s'enlèvent ensemble.

Passe 8, sur des dessins plus proches des vrais : ce qui est posé sur un fond lui appartient, quelle que soit sa taille (une description plus
longue, une carte vedette plus grande, un badge, un filet) ; six cartes sur deux lignes se lisent comme six cartes ; un rond reste rond, une
photo se recadre au lieu de s'écraser.
"""

from __future__ import annotations

import copy
import re
from collections import Counter
from dataclasses import dataclass, field
from itertools import combinations
from statistics import median
from typing import Any

from app.services.retouche.cartes import _cadre, _mesures
from pptx.oxml.ns import qn

_CADRES = ("p:sp", "p:grpSp", "p:pic", "p:cxnSp")
_MONTANT_RE = re.compile(r"\d[\d\s\u00a0\u202f.,]*\s*(?:€|%|euros?\b)|^\s*\d[\d\s.,]*$", re.IGNORECASE)
Mesure = tuple[int, int, int, int]


def _texte(forme: Any) -> str:
    return "".join(t.text or "" for t in forme.iter(qn("a:t"))).strip()


@dataclass
class Grille:
    """Les cartes dans l'ordre où elles se lisent, sur `colonnes` colonnes, et ce qui relie deux voisines."""

    cartes: list[list[Any]]
    colonnes: int
    origine: tuple[float, float]
    pas: tuple[float, float]
    taille: tuple[float, float]
    liens: list[Any] = field(default_factory=list)

    @property
    def nombre(self) -> int:
        return len(self.cartes)

    @property
    def formes(self) -> list[Any]:
        return [f for c in self.cartes for f in c]

    @property
    def d_une_file(self) -> bool:
        """Côte à côte ou l'une sous l'autre, pas en damier."""
        return self.colonnes in (1, self.nombre)

    def case(self, rang: int, colonnes: int) -> tuple[float, float]:
        return self.pas[0] * (rang % colonnes), self.pas[1] * (rang // colonnes)

    def par_rangee(self, arbre: Any) -> bool:
        """Tous les noms, puis tous les prix : la diapositive s'est dessinée, et se lit, rangée par rangée."""
        ordre = list(arbre)
        ecrites = sorted((f for f in self.formes if _texte(f)), key=ordre.index)
        return len({self.carte_de(f) for f in ecrites[:self.nombre]}) == self.nombre

    def carte_de(self, element: Any) -> int | None:
        """La carte qui porte cette ligne de texte."""
        if element is None:
            return None
        siens = {id(element), *(id(x) for x in element.iterancestors())}
        return next((c for c, cadres in enumerate(self.cartes) if any(id(f) in siens for f in cadres)), None)

    def modele(self, voisine: int, lignes: int, portees: dict[int, int]) -> int:
        """La carte à recopier : une carte ordinaire (ni vedette, ni badge), d'autant de lignes si possible, la plus proche."""
        compte = Counter(len(c) for c in self.cartes).most_common(1)[0][0]
        fonds = [max((m for f in c if (m := _mesures(f))), key=lambda m: m[2] * m[3]) for c in self.cartes]
        large, haut = median(m[2] for m in fonds), median(m[3] for m in fonds)
        ordinaires = [c for c in range(self.nombre) if len(self.cartes[c]) == compte
                      and abs(fonds[c][2] - large) <= 0.03 * large and abs(fonds[c][3] - haut) <= 0.03 * haut] or [voisine]
        return min(ordinaires, key=lambda c: (portees.get(c, 0) < lignes, portees.get(c, 0) != lignes, abs(c - voisine)))


# --- Trouver les cartes -------------------------------------------------------------------------------


def _reguliers(valeurs: list[float], ecart: float) -> list[float] | None:
    """Les positions distinctes, au même pas ; None si elles n'en ont pas."""
    places: list[list[float]] = []
    for v in sorted(valeurs):
        if places and v - places[-1][-1] <= ecart:
            places[-1].append(v)
        else:
            places.append([v])
    centres = [sum(p) / len(p) for p in places]
    if len(centres) > 2:
        pas = (centres[-1] - centres[0]) / (len(centres) - 1)
        if any(abs(c - centres[0] - r * pas) > 0.06 * pas for r, c in enumerate(centres)):
            return None
    return centres


def _damier(fonds: list[tuple[Any, Mesure]]) -> tuple[list[tuple[Any, Mesure]], list[float], list[float]] | None:
    """Les fonds dans l'ordre de lecture, leurs colonnes et leurs lignes : chaque ligne pleine, sauf la dernière."""
    large, haut = median(m[2] for _, m in fonds), median(m[3] for _, m in fonds)
    xs = _reguliers([m[0] + m[2] / 2 for _, m in fonds], 0.15 * large)
    ys = _reguliers([m[1] + m[3] / 2 for _, m in fonds], 0.15 * haut)
    if xs is None or ys is None or (len(xs) > 1 and xs[1] - xs[0] < 0.95 * large) or (len(ys) > 1 and ys[1] - ys[0] < 0.95 * haut):
        return None
    cases = {(min(range(len(ys)), key=lambda r: abs(ys[r] - m[1] - m[3] / 2)), min(range(len(xs)), key=lambda c: abs(xs[c] - m[0] - m[2] / 2))): (f, m)
             for f, m in fonds}
    if len(cases) != len(fonds) or sorted(cases) != [(k // len(xs), k % len(xs)) for k in range(len(fonds))]:
        return None
    return [cases[c] for c in sorted(cases)], xs, ys


def _sur_des_fonds(formes: list[tuple[Any, Mesure]]) -> Grille | None:
    """Trois fonds semblables ou plus, chacun avec quelque chose dessus."""
    vus: set[int] = set()
    for f, m in sorted(formes, key=lambda x: -x[1][2] * x[1][3]):
        if id(f) in vus or f.tag == qn("p:cxnSp") or not m[2] or not m[3]:
            continue
        # Une carte vedette dépasse un peu ses voisines.
        fonds = [(g, n) for g, n in formes if g.tag == f.tag and 0.85 * m[2] <= n[2] <= m[2] and 0.75 * m[3] <= n[3] <= m[3]]
        vus |= {id(g) for g, _ in fonds}
        if len(fonds) < 3 or (rangees := _damier(fonds)) is None:
            continue
        ordre, xs, ys = rangees
        large, haut = median(n[2] for _, n in ordre), median(n[3] for _, n in ordre)
        cartes = [[g] for g, _ in ordre]
        des_fonds = {id(g) for g, _ in ordre}
        for g, n in formes:
            if id(g) in des_fonds or n[2] > 1.1 * large or n[3] > 1.1 * haut:
                continue
            centre = (n[0] + n[2] / 2, n[1] + n[3] / 2)
            # Un badge à cheval sur le bord haut appartient encore à sa carte.
            sienne = next((k for k, (_, p) in enumerate(ordre) if p[0] <= centre[0] <= p[0] + p[2] and p[1] - 0.08 * p[3] <= centre[1] <= p[1] + 1.08 * p[3]), None)
            if sienne is not None:
                cartes[sienne].append(g)
        dessus, dessous = _bandes_accolees(formes, cartes, [n for _, n in ordre])
        if all(len(c) >= 2 for c in cartes) and all(any(_texte(g) for g in c) for c in cartes):
            return Grille(cartes, len(xs), (xs[0] - large / 2, ys[0] - haut / 2 - dessus),
                          (xs[1] - xs[0] if len(xs) > 1 else 0, ys[1] - ys[0] if len(ys) > 1 else 0), (large, haut + dessus + dessous))
    return None


def _bandes_accolees(formes: list[tuple[Any, Mesure]], cartes: list[list[Any]], fonds: list[Mesure]) -> tuple[float, float]:
    """« Découverte », en blanc dans un bandeau posé sur le fond clair de sa carte, sans être dedans : une bande par carte, toutes pareilles, au même
    endroit. Laissées à part, trois têtes restaient au-dessus de quatre cartes, et « Duo » tombait dans la description de sa voisine (passe 10)."""
    prises = {id(g) for c in cartes for g in c}
    reste = [(g, n) for g, n in formes if id(g) not in prises and g.tag != qn("p:cxnSp")]
    dessus = dessous = 0.0
    for g, n in reste:
        if id(g) in prises:
            continue
        dx, dy = n[0] - fonds[0][0], n[1] - fonds[0][1]
        ecart = -(dy + n[3]) if dy < 0 else dy - fonds[0][3]
        if not (abs(ecart) <= 0.12 * fonds[0][3] and dx >= -0.05 * fonds[0][2] and dx + n[2] <= 1.05 * fonds[0][2] and n[2] >= 0.3 * fonds[0][2]):
            continue
        bande = [next((h for h, m in reste if h.tag == g.tag and all(abs(a - b) <= 0.02 * fonds[0][2] for a, b in zip(
            (m[0] - f[0], m[1] - f[1], m[2], m[3]), (dx, dy, n[2], n[3]), strict=True))), None) for f in fonds]
        if any(h is None for h in bande) or len({id(h) for h in bande}) < len(fonds):
            continue
        for carte, h in zip(cartes, bande, strict=True):
            carte.append(h)
            prises.add(id(h))
        dessus, dessous = max(dessus, float(-dy)), max(dessous, float(dy + n[3] - fonds[0][3]))
    return dessus, dessous


def _sans_fond(formes: list[tuple[Any, Mesure]]) -> Grille | None:
    """Des rangées de cadres au même pas : les noms, les textes, les prix. La plus fournie."""
    candidates: list[tuple[int, float, list[tuple[Any, Mesure]]]] = []
    for axe in (0, 1):
        prises: set[int] = set()
        for f, m in formes:
            if id(f) in prises:
                continue
            ecrit = axe == 0 and bool(_texte(f))  # Côte à côte, deux textes de longueurs différentes n'ont pas la même hauteur.
            jumelles = sorted(((g, n) for g, n in formes if g.tag == f.tag and abs(n[2] - m[2]) <= 0.03 * m[2] + 1
                               and (abs(n[3] - m[3]) <= 0.03 * m[3] + 1 or (ecrit and _texte(g)))
                               and abs(n[1 - axe] - m[1 - axe]) <= 0.02 * max(m[2], min(m[3], n[3]))), key=lambda x: x[1][axe])
            if len(jumelles) < 3:
                continue
            debuts = [n[axe] for _, n in jumelles]
            pas = (debuts[-1] - debuts[0]) / (len(debuts) - 1)
            if pas <= 0 or any(abs(d - debuts[0] - r * pas) > 0.05 * pas for r, d in enumerate(debuts)):
                continue
            prises |= {id(g) for g, _ in jumelles}
            candidates.append((axe, pas, jumelles))
    trouvees: list[tuple[int, float, list[list[tuple[Any, Mesure]]]]] = []
    for axe, pas, rangee in candidates:
        ensemble = [r for a, p, r in candidates if a == axe and len(r) == len(rangee) and abs(p - pas) <= 0.03 * pas]
        if len(ensemble) >= 2:
            en_travers = 1 - axe
            rangs = sorted((r[0][1][en_travers], k) for k, r in enumerate(ensemble))
            trouvees.append((axe, pas, [ensemble[k] for _, k in rangs]))
    if not trouvees:
        return None
    axe, pas, rangees = max(trouvees, key=lambda t: (len(t[2]), len(t[2][0])))
    lignes, saut = _lignes_repetees(rangees) if axe == 0 else (1, 0.0)
    par_carte = len(rangees) // lignes
    cartes = [[r[k][0] for r in rangees[b * par_carte:(b + 1) * par_carte]] for b in range(lignes) for k in range(len(rangees[0]))]
    premiere = [m for r in rangees[:par_carte] for m in [r[0][1]]]
    origine = (min(m[0] for m in premiere), min(m[1] for m in premiere))
    taille = (max(m[0] + m[2] for m in premiere) - origine[0], max(m[1] + m[3] for m in premiere) - origine[1])
    return Grille(cartes, len(rangees[0]) if axe == 0 else 1, origine, (pas, saut) if axe == 0 else (0.0, pas), taille)


def _lignes_repetees(rangees: list[list[tuple[Any, Mesure]]]) -> tuple[int, float]:
    """Nom, texte, nom, texte : deux lignes de cartes, pas des cartes à quatre cadres. (nombre de lignes, distance)"""
    genres = [(r[0][0].tag, round(r[0][1][2] / 36000), next((p.get("sz") for p in r[0][0].iter(qn("a:rPr"))), None)) for r in rangees]
    for lignes in range(2, len(rangees) // 2 + 1):
        n = len(rangees) // lignes
        if len(rangees) % lignes == 0 and len(set(genres[:n])) > 1 and genres == genres[:n] * lignes:
            return lignes, (rangees[(lignes - 1) * n][0][1][1] - rangees[0][0][1][1]) / (lignes - 1)
    return 1, 0.0


def _liens(formes: list[tuple[Any, Mesure]], grille: Grille) -> list[Any]:
    """Une flèche ou un trait entre deux cartes voisines, partout le même."""
    if not grille.d_une_file:
        return []
    axe = 0 if grille.colonnes > 1 else 1
    prises = {id(f) for f in grille.formes}
    bords = [min(m[axe] for f in c if (m := _mesures(f))) for c in grille.cartes]
    fins = [max(m[axe] + m[2 + axe] for f in c if (m := _mesures(f))) for c in grille.cartes]
    bas = (grille.origine[1 - axe], grille.origine[1 - axe] + grille.taille[1 - axe])
    trouves = []
    for k in range(grille.nombre - 1):
        entre = [f for f, m in formes if id(f) not in prises and (bords[k] + fins[k]) / 2 < m[axe] + m[2 + axe] / 2 < (bords[k + 1] + fins[k + 1]) / 2
                 and bas[0] <= m[1 - axe] + m[3 - axe] / 2 <= bas[1] and m[2 + axe] <= grille.pas[axe]]
        if len(entre) != 1:
            return []
        trouves.append(entre[0])
    return trouves


def grille(arbre: Any) -> Grille | None:
    """Les cartes de la diapositive : au moins trois, chacune d'au moins deux cadres, au même pas."""
    formes = [(f, m) for f in arbre.iterchildren(*(qn(x) for x in _CADRES))
              if f.find(f".//{qn('p:nvPr')}/{qn('p:ph')}") is None and (m := _mesures(f)) is not None]
    trouvee = _sur_des_fonds(formes) or _sans_fond([x for x in formes if x[0].tag != qn("p:cxnSp")])
    if trouvee is not None:
        trouvee.liens = _liens(formes, trouvee)
    return trouvee


# --- Les replacer -------------------------------------------------------------------------------------


def _recadrer(photo: Any, part: float) -> None:
    """Une photo plus étroite montre un peu moins de ses côtés, sans s'écraser."""
    fond = photo.find(qn("p:blipFill"))
    if fond is None:
        return
    coupe = fond.find(qn("a:srcRect"))
    if coupe is None:
        coupe = fond.makeelement(qn("a:srcRect"), {})
        image = fond.find(qn("a:blip"))
        fond.insert(0, coupe) if image is None else image.addnext(coupe)
    gauche, droite = int(coupe.get("l") or 0), int(coupe.get("r") or 0)
    ote = round((100000 - gauche - droite) * (1 - part) / 2)
    coupe.set("l", str(gauche + ote))
    coupe.set("r", str(droite + ote))


def _resserrer(forme: Any, x: float, y: float, ex: float, ey: float, large: float) -> None:
    """Le cadre à sa nouvelle place, réduit de `ex` et `ey` : un rond reste rond, un texte garde sa hauteur."""
    cadre, mesure = _cadre(forme), _mesures(forme)
    if cadre is None or mesure is None:
        return
    large_neuve, h = mesure[2] * ex, mesure[3] * ey
    if ex != 1.0 or ey != 1.0:
        petit_carre = mesure[2] <= 0.5 * large and abs(mesure[2] - mesure[3]) <= 0.06 * max(mesure[2], mesure[3])
        if forme.tag == qn("p:pic") and ex < 1.0 and ey == 1.0 and mesure[2] >= 0.7 * large:
            _recadrer(forme, ex)
        elif forme.tag == qn("p:pic") or petit_carre:
            part = min(ex, ey)
            x, y = x + (large_neuve - mesure[2] * part) / 2, y + (h - mesure[3] * part) / 2
            large_neuve, h = mesure[2] * part, mesure[3] * part
        elif forme.tag == qn("p:grpSp"):
            place, etendue = cadre.find(qn("a:chOff")), cadre.find(qn("a:chExt"))
            if place is not None and etendue is not None:
                ox, oy = int(place.get("x")), int(place.get("y"))
                for enfant in forme.iterchildren(*(qn(c) for c in _CADRES)):
                    if (m := _mesures(enfant)) is not None:
                        _resserrer(enfant, ox + (m[0] - ox) * ex, oy + (m[1] - oy) * ey, ex, ey, large)
                etendue.set("cx", str(round(int(etendue.get("cx")) * ex)))
                etendue.set("cy", str(round(int(etendue.get("cy")) * ey)))
        elif _texte(forme):
            h = mesure[3]
    cadre.find(qn("a:off")).set("x", str(round(x)))
    cadre.find(qn("a:off")).set("y", str(round(y)))
    cadre.find(qn("a:ext")).set("cx", str(round(large_neuve)))
    cadre.find(qn("a:ext")).set("cy", str(round(h)))


def _replacer(grille: Grille, cadres: list[tuple[Any, int, int]], colonnes: int, echelle: tuple[float, float], recul: tuple[float, float] = (0.0, 0.0)) -> None:
    """`cadres` : (cadre, sa case d'avant, sa case d'après)."""
    ox, oy = grille.origine
    for forme, avant, apres in cadres:
        mesure = _mesures(forme)
        if mesure is None:
            continue
        ancienne, neuve = grille.case(avant, grille.colonnes), grille.case(apres, colonnes)
        _resserrer(forme, ox + recul[0] + (neuve[0] + mesure[0] - ox - ancienne[0]) * echelle[0],
                   oy + recul[1] + (neuve[1] + mesure[1] - oy - ancienne[1]) * echelle[1], *echelle, grille.taille[0])
    ox, oy = ox + recul[0], oy + recul[1]
    grille.origine, grille.colonnes = (ox, oy), colonnes
    grille.pas = (grille.pas[0] * echelle[0], grille.pas[1] * echelle[1])
    grille.taille = (grille.taille[0] * echelle[0], grille.taille[1] * echelle[1])


def _copie(arbre: Any, modele: Any) -> Any:
    dernier = max((int(x.get("id")) for x in arbre.iter(qn("p:cNvPr")) if (x.get("id") or "").isdigit()), default=1)
    neuf = copy.deepcopy(modele)
    for rang, element in enumerate(neuf.iter(qn("p:cNvPr")), 1):
        element.set("id", str(dernier + rang))
    return neuf


def ajouter_une_carte(arbre: Any, grille: Grille, apres: int, taille: tuple[int, int], modele: int | None = None) -> list[Any]:
    """Une carte de plus après la carte `apres` (-1 : avant la première), à l'image de `modele`. Rend ses cadres."""
    rang_modele = max(apres, 0) if modele is None else modele
    voisine, source, nombre = grille.cartes[max(apres, 0)], grille.cartes[rang_modele], grille.nombre
    lignes = -(-nombre // grille.colonnes)
    colonnes = grille.colonnes if grille.colonnes == 1 or nombre < grille.colonnes * lignes else grille.colonnes + 1
    neuves_lignes = -(-(nombre + 1) // colonnes)
    echelle = [1.0, 1.0]
    for axe, (avant, maintenant) in enumerate(((grille.colonnes, colonnes), (lignes, neuves_lignes))):
        besoin = grille.pas[axe] * (maintenant - 1) + grille.taille[axe]
        if maintenant > avant and grille.origine[axe] + besoin > taille[axe] * 0.97:
            echelle[axe] = (grille.pas[axe] * (avant - 1) + grille.taille[axe]) / besoin
    ordre, en_rangees = list(arbre), grille.par_rangee(arbre)
    # Les cadres neufs passent tous au-dessus de la carte voisine : son fond ne recouvre pas leur texte.
    ancre = max(voisine, key=ordre.index)
    neufs: list[Any] = []

    def place(forme: Any, rang: int) -> tuple[float, float]:
        m, case = _mesures(forme) or (0, 0, 0, 0), grille.case(rang, grille.colonnes)
        return m[0] - case[0], m[1] - case[1]

    for cadre in sorted(source, key=ordre.index):
        neuf = _copie(arbre, cadre)
        if en_rangees:
            # À sa place dans la rangée, là où le modèle l'a lue.
            ici = place(cadre, rang_modele)
            jumeau = min(voisine, key=lambda f: (f.tag != cadre.tag, bool(_texte(f)) != bool(_texte(cadre)), sum(abs(a - b) for a, b in zip(place(f, max(apres, 0)), ici, strict=True))))
            (jumeau.addprevious if apres < 0 else jumeau.addnext)(neuf)
        else:
            ancre.addnext(neuf)
            ancre = neuf
        neufs.append(neuf)
    cadres = [(f, k, k + (k > apres)) for k, c in enumerate(grille.cartes) for f in c] + [(f, rang_modele, apres + 1) for f in neufs]
    if grille.liens:
        dernier = _copie(arbre, grille.liens[-1])
        grille.liens[-1].addnext(dernier)
        cadres += [(f, k, k) for k, f in enumerate(grille.liens)] + [(dernier, nombre - 2, nombre - 1)]
        grille.liens.append(dernier)
    _replacer(grille, cadres, colonnes, (echelle[0], echelle[1]))
    grille.cartes.insert(apres + 1, neufs)
    return neufs


def retirer_une_carte(grille: Grille, rang: int) -> None:
    """Tous ses cadres s'en vont ; les autres se recentrent dans la place d'origine, ou se resserrent dans le damier."""
    file = grille.d_une_file
    for forme in grille.cartes[rang]:
        forme.getparent().remove(forme)
    if grille.liens:
        lien = grille.liens.pop()
        lien.getparent().remove(lien)
    cadres = [(f, k, k - (k > rang)) for k, c in enumerate(grille.cartes) if k != rang for f in c] + [(f, k, k) for k, f in enumerate(grille.liens)]
    colonnes = grille.nombre - 1 if file and grille.colonnes > 1 else grille.colonnes
    recul = (grille.pas[0] / 2, grille.pas[1] / 2) if file else (0.0, 0.0)
    recul = (recul[0] if grille.colonnes > 1 else 0.0, recul[1] if grille.colonnes == 1 else 0.0)
    _replacer(grille, cadres, colonnes, (1.0, 1.0), recul)
    grille.cartes.pop(rang)


def _genre(texte: str) -> bool:
    return _MONTANT_RE.search(texte) is not None


_PRIX_RE = re.compile(r"\d\s*(?:€|euros?\b)", re.IGNORECASE)


def _prix_a_sa_place(lignes: list[str], modele: list[str]) -> list[str]:
    """« Quatre vins, 15 € par personne, dès 10 personnes », dans des cartes qui finissent par leur prix : le bandeau du prix restait vide (passe 10)."""
    prix = [r for r, x in enumerate(lignes) if _PRIX_RE.search(x)]
    places = [r for r, x in enumerate(modele) if _PRIX_RE.search(x)]
    if len(prix) != 1 or len(places) != 1 or places[0] not in (0, len(modele) - 1):
        return lignes
    autres = [x for r, x in enumerate(lignes) if r != prix[0]]
    return [*autres, lignes[prix[0]]] if places[0] else [lignes[prix[0]], *autres]


def repartir(lignes: list[str], modele: list[str]) -> list[str] | None:
    """« Climatisation », « 89 € » dans une carte à nom, description et prix : le nom, rien, puis le prix. None : trop de lignes."""
    if len(lignes) > len(modele) or not lignes or len(modele) > 10:
        return None
    lignes = _prix_a_sa_place(lignes, modele)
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


_NUMERO_RE = re.compile(r"^\W*\d{1,2}\W*$")


def glisser_les_numeros(lues: list[tuple[str, int | None]], couples: dict[int, int], nouvelles: list[str]) -> dict[int, int]:
    """« 3, Prestige… 35 €, 4, Grand soir » entre la carte 2 et la carte 3 : le « 3 » d'avant se reconnaissait dans celui de Prestige, dont le reste
    tombait au milieu de Grand soir, dans la pastille du numéro (passe 9). Le « 3 » d'avant est le « 4 » d'après : la carte neuve commence à son numéro."""
    rendus = dict(couples)
    for i in sorted(couples):
        suivante = i + 1
        if suivante not in rendus or lues[i][1] is None or lues[i][1] != lues[suivante][1] or (i and lues[i - 1][1] == lues[i][1]):
            continue
        j, fin = rendus[i], rendus[suivante]
        if fin - j >= 3 and _NUMERO_RE.match(lues[i][0]) and _NUMERO_RE.match(nouvelles[j]) and _NUMERO_RE.match(nouvelles[fin - 1]):
            rendus[i] = fin - 1
    return rendus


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


def _roles(grille: Grille) -> list[list[Any]]:
    """Les noms ensemble, les prix ensemble : ce qui se trouve au même endroit de chaque carte."""
    roles: dict[tuple[str, int, int], list[Any]] = {}
    for k, carte in enumerate(grille.cartes):
        case = grille.case(k, grille.colonnes)
        for forme in carte:
            if (m := _mesures(forme)) is not None and _texte(forme):
                dx, dy = (m[0] - grille.origine[0] - case[0]) / max(grille.taille[0], 1), (m[1] - grille.origine[1] - case[1]) / max(grille.taille[1], 1)
                roles.setdefault((forme.tag, round(dx * 12), round(dy * 12)), []).append(forme)
    return list(roles.values())


def cadres_a_part(grille: Grille, rang: int) -> list[Any]:
    """Ce que cette carte est seule à porter : « Le plus choisi », en badge."""
    return [r[0] for r in _roles(grille) if len(r) == 1 and any(r[0] is f for f in grille.cartes[rang])]


def _corps(forme: Any) -> float:
    return max((int(p.get("sz")) / 100 for p in forme.iter(qn("a:rPr")) if (p.get("sz") or "").isdigit()), default=0.0)


def _hauteur_du_texte(forme: Any, large: float, corps: float) -> float:
    """En points : les lignes que demande ce texte dans un cadre de `large` points."""
    par_ligne = max(1.0, large / (corps * 0.5))
    lignes = sum(max(1, -(-len("".join(t.text or "" for t in p.iter(qn("a:t")))) // par_ligne)) for p in forme.iter(qn("a:p")))
    return float(lignes * corps * 1.2)


def garder_les_mots_entiers(grille: Grille) -> None:
    """Dans une carte resserrée, « Climatisation » se coupait en « Climatisatio-n », et une description descendait sur le prix.
    Toute la rangée baisse d'autant, pas une carte seule."""
    marges = 183000  # Les deux marges intérieures d'un cadre.
    for role in _roles(grille):
        besoin = 1.0
        for forme in role:
            mesure, corps = _mesures(forme), _corps(forme)
            if not mesure or not corps or forme.tag == qn("p:grpSp"):
                continue
            place = (mesure[2] - marges) / 12700
            for run in forme.iter(qn("a:r")):
                proprietes = run.find(qn("a:rPr"))
                sien = int(proprietes.get("sz")) / 100 if proprietes is not None and (proprietes.get("sz") or "").isdigit() else 0.0
                mot = max((len(x) for x in (run.findtext(qn("a:t")) or "").split()), default=0)
                if sien and mot:
                    besoin = min(besoin, place / (mot * sien * 0.56))
            rang = grille.carte_de(forme)
            dessous = [m[1] for f in (grille.cartes[rang] if rang is not None else []) if f is not forme and _texte(f) and (m := _mesures(f))
                       and m[1] >= mesure[1] + min(mesure[3], corps * 12700) and m[0] < mesure[0] + mesure[2] and mesure[0] < m[0] + m[2]]
            if dessous:
                libre = (min(dessous) - mesure[1] - marges / 2) / 12700
                part = 1.0
                while part > 0.7 and _hauteur_du_texte(forme, place, corps * part) > libre:
                    part -= 0.05
                besoin = min(besoin, part)
        if besoin < 1.0:
            for proprietes in (x for f in role for x in f.iter(qn("a:rPr"), qn("a:endParaRPr")) if (x.get("sz") or "").isdigit()):
                proprietes.set("sz", str(max(900, int(int(proprietes.get("sz")) * besoin / 100) * 100)))
