"""Des cartes côte à côte, une frise d'étapes : « ajoute une quatrième formule » en ajoute une.

Le texte de la nouvelle carte s'empilait dans la voisine. Quand une diapositive répète une même
forme à intervalles réguliers, la copie en gagne une, et la rangée se resserre s'il le faut.
"""

from __future__ import annotations

import copy
import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from app.services.retouche.commun import Bloc, cle, ressemblance, sans_marques
from pptx.oxml.ns import qn

_SEPARATEURS_RE = re.compile(r"\s*[:;,]\s+|\s+[—–-]\s+|\s*\n\s*")


@dataclass
class Rangee:
    """Des formes jumelles, dans l'ordre où elles se lisent, et les lignes de chacune."""

    formes: list[Any]
    textes: list[list[str]]

    @property
    def hauteur(self) -> int:
        return len(self.textes[0])


def _cadre(forme: Any) -> Any:
    proprietes = forme.find(qn("p:grpSpPr")) if forme.tag == qn("p:grpSp") else forme.find(qn("p:spPr"))
    return proprietes.find(qn("a:xfrm")) if proprietes is not None else None


def _mesures(forme: Any) -> tuple[int, int, int, int] | None:
    cadre = _cadre(forme)
    if cadre is None or cadre.find(qn("a:off")) is None or cadre.find(qn("a:ext")) is None:
        return None
    place, taille = cadre.find(qn("a:off")), cadre.find(qn("a:ext"))
    return int(place.get("x")), int(place.get("y")), int(taille.get("cx")), int(taille.get("cy"))


def rangees(arbre: Any, lire: Callable[[Any], list[str]]) -> list[Rangee]:
    """Au moins trois formes de même taille, alignées, qui portent autant de lignes."""
    lues = [(f, m, t) for f in arbre.iterchildren(qn("p:sp"), qn("p:grpSp"))
            if f.find(f".//{qn('p:nvPr')}/{qn('p:ph')}") is None and (m := _mesures(f)) is not None and (t := lire(f))]
    trouvees: list[Rangee] = []
    prises: set[int] = set()
    for f, (x, y, large, haut), t in lues:
        if id(f) in prises:
            continue
        for axe in (1, 0):
            jumelles = [(g, m, u) for g, m, u in lues if g.tag == f.tag and len(u) == len(t) and id(g) not in prises
                        and abs(m[2] - large) <= 0.03 * large and abs(m[3] - haut) <= 0.03 * haut and abs(m[axe] - (x, y)[axe]) <= 0.02 * max(large, haut)]
            if len(jumelles) >= 3:
                jumelles.sort(key=lambda z: z[1][1 - axe])
                trouvees.append(Rangee([g for g, _, _ in jumelles], [u for _, _, u in jumelles]))
                prises |= {id(g) for g, _, _ in jumelles}
                break
    return trouvees


def deplier(nouvelles: list[Bloc], rangee: Rangee) -> list[Bloc]:
    """« Famille : 19 € par semaine, 6 kg et une salade » : les trois lignes de sa carte, sur une seule."""
    if rangee.hauteur < 2:
        return nouvelles
    jointes = [cle(" ".join(x)) for x in rangee.textes]
    connues = {cle(y) for x in rangee.textes for y in x}

    def parts(bloc: Bloc) -> list[str]:
        lu = [x for x in _SEPARATEURS_RE.split(sans_marques(bloc.texte)) if x.strip()]
        return lu if bloc.genre != "rang" and cle(bloc.texte) not in connues and len(lu) == rangee.hauteur else []

    decoupes = [parts(b) for b in nouvelles]
    surs = [r for r, x in enumerate(decoupes) if x and max(ressemblance(cle(" ".join(x)), j) for j in jointes) >= 0.75]
    if len(surs) < 2:
        return nouvelles
    # Une carte neuve est écrite comme ses voisines, juste à côté d'elles.
    en_jeu = {r for r, x in enumerate(decoupes) if x and min(surs) - 1 <= r <= max(surs) + 1}
    return [y for r, b in enumerate(nouvelles) for y in ([Bloc("texte", x) for x in decoupes[r]] if r in en_jeu else [b])]


def deplier_les_paires(anciennes: list[tuple[str, Any]], nouvelles: list[Bloc]) -> list[Bloc]:
    """« La machine : prêtée, entretenue chaque trimestre. » : deux cadres voisins, « La machine » et « Prêtée, entretenue… »,
    recopiés sur une ligne par un modèle à qui l'on demandait autre chose. Chacun retrouve le sien, majuscule comprise.
    `anciennes` : chaque texte et le cadre qui le porte ; deux lignes d'un même cadre sont l'affaire de `deplier`."""
    connues = {cle(x) for x, _ in anciennes}
    suivantes = {cle(a).casefold(): (a, b) for (a, ca), (b, cb) in zip(anciennes, anciennes[1:], strict=False) if ca is not cb and len(cle(a)) <= 60}
    rendues: list[Bloc] = []
    for bloc in nouvelles:
        gauche, separe, droite = sans_marques(bloc.texte).partition(" : ")
        paire = suivantes.get(cle(gauche).casefold()) if separe and droite.strip() and bloc.genre != "rang" and cle(bloc.texte) not in connues else None
        if paire is None or ressemblance(cle(paire[1]).casefold(), cle(droite).casefold()) < 0.6:
            rendues.append(bloc)
            continue
        droite = droite.strip()
        if cle(droite).casefold() == cle(paire[1]).casefold():
            droite = paire[1]
        elif paire[1][:1].isupper():
            droite = droite[:1].upper() + droite[1:]
        rendues += [Bloc("texte", paire[0]), Bloc("texte", droite)]
    return rendues


def ajouter(arbre: Any, rangee: Rangee, apres: int, largeur_de_la_diapositive: int, hauteur_de_la_diapositive: int) -> Any:
    """Une forme de plus après la carte `apres` (-1 : avant la première) ; toute la rangée se replace."""
    modele = rangee.formes[max(apres, 0)]
    neuve = copy.deepcopy(modele)
    (modele.addprevious if apres < 0 else modele.addnext)(neuve)
    identifiants = [int(x.get("id")) for x in arbre.iter(qn("p:cNvPr")) if (x.get("id") or "").isdigit()]
    for rang, element in enumerate(neuve.iter(qn("p:cNvPr")), 1):
        element.set("id", str(max(identifiants) + rang))
    avant = [_mesures(f) for f in rangee.formes]
    axe = 0 if len({m[0] for m in avant if m}) > 1 else 1
    debuts = [m[axe] for m in avant if m]
    taille = avant[0][2 + axe] if avant[0] else 0
    pas = (debuts[-1] - debuts[0]) / (len(debuts) - 1)
    bord = (largeur_de_la_diapositive, hauteur_de_la_diapositive)[axe]
    formes = [*rangee.formes[:apres + 1], neuve, *rangee.formes[apres + 1:]]
    nombre = len(formes)
    echelle = 1.0
    if debuts[0] + pas * (nombre - 1) + taille > bord * 0.97:  # Plus la place : chacune se resserre d'autant.
        echelle = (debuts[-1] + taille - debuts[0]) / (pas * (nombre - 1) + taille)
    places = [debuts[0] + r * pas * echelle for r in range(nombre)]
    _suivre_les_traits(arbre, debuts, places, taille, echelle, axe)
    for forme, place in zip(formes, places, strict=True):
        cadre = _cadre(forme)
        cadre.find(qn("a:off")).set("xy"[axe], str(round(place)))
        # En colonne, seules les distances se resserrent : le texte garde sa hauteur.
        if axe == 0 and echelle < 1 and forme.tag == qn("p:grpSp"):
            # Une simple contraction du groupe transforme les pastilles en
            # ovales et coupe les mots. Replacer aussi ses cadres intérieurs.
            from app.services.retouche.cartes_composees import resserrer_groupe

            resserrer_groupe(forme, echelle)
        elif axe == 0:
            cadre.find(qn("a:ext")).set("cx", str(round(taille * echelle)))
    return neuve


def _suivre_les_traits(arbre: Any, debuts: list[int], places: list[float], taille: int, echelle: float, axe: int) -> None:
    """Les traits d'une frise, d'une étape à la suivante : ils se replacent, et il en vient un de plus."""
    traits = [(f, m) for f in arbre.iterchildren(qn("p:cxnSp")) if (m := _mesures(f)) is not None and any(
        a <= m[axe] <= b + taille and m[axe] + m[2 + axe] <= b + taille for a, b in zip(debuts, debuts[1:], strict=False))]
    if len(traits) != len(debuts) - 1:
        return
    traits.sort(key=lambda x: x[1][axe])
    decalage, reste = traits[0][1][axe] - debuts[0], debuts[1] - traits[0][1][axe] - traits[0][1][2 + axe]
    dernier = copy.deepcopy(traits[-1][0])
    traits[-1][0].addnext(dernier)
    for r, trait in enumerate([*(f for f, _ in traits), dernier]):
        cadre = _cadre(trait)
        debut = places[r] + decalage * echelle
        cadre.find(qn("a:off")).set("xy"[axe], str(round(debut)))
        cadre.find(qn("a:ext")).set(("cx", "cy")[axe], str(max(0, round(places[r + 1] - reste * echelle - debut))))
