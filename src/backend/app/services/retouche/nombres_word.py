"""Changer les nombres dans les morceaux de texte existants, sans reconstruire de ligne."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator
from decimal import Decimal
from itertools import zip_longest
from typing import Any

from app.services.retouche.commun import Bilan, sans_marques
from app.services.retouche.texte_xml import cases_du_rang, rangs_du_tableau
from docx.opc.constants import RELATIONSHIP_TYPE
from docx.oxml.ns import qn

# Une tabulation ou deux espaces séparent des cases. Une seule espace peut grouper les milliers.
_MOT = re.compile(r"(?P<nombre>(?:\d{1,3}(?:[ \u00a0\u202f]\d{3})+(?!\d)|\d+)(?:[,.]\d+)?)|[^\W\d_]+|[€$£%+−]|-(?=\d)")
_Lire = Callable[[Any], list[tuple[Any, str]]]


def _paragraphes(corps: Any, par_ligne: bool) -> Iterator[Any]:
    for bloc in corps.iterchildren():
        if par_ligne and bloc.tag == qn("w:tbl"):
            # Deux adresses côte à côte se recopient par ligne ou par colonne.
            for rang in rangs_du_tableau(bloc):
                if rang.find(".//" + qn("w:tbl")) is not None:
                    yield from rang.iter(qn("w:p"))
                    continue
                colonnes = [list(case.iter(qn("w:p"))) for case in cases_du_rang(rang)]
                for ligne in zip_longest(*colonnes):
                    yield from (p for p in ligne if p is not None)
        else:
            yield from bloc.iter(qn("w:p"))


def _valeur(texte: str) -> Decimal:
    return Decimal("".join(texte.split()).replace(",", "."))


def _remplacer(noeuds: list[tuple[Any, str]], debut: int, fin: int, valeur: str) -> None:
    """Répartir le nombre sur les mêmes caractères, même si le gras s'arrête au milieu."""
    position = 0
    for noeud, ancien in noeuds:
        i, j = max(0, debut - position), min(len(ancien), fin - position)
        position += len(ancien)
        if i >= j:
            continue
        taille = len(valeur) if position >= fin else j - i
        noeud.text = noeud.text[:i] + valeur[:taille] + noeud.text[j:]
        valeur = valeur[taille:]


def nombres_seuls(document: Any, contenu: str, lire: _Lire) -> Bilan | None:
    """Exiger la même suite de mots et de nombres avant de toucher au premier caractère."""
    corps = document.element.body
    if corps.find(".//" + qn("w:fldChar")) is not None or corps.find(".//" + qn("w:txbxContent")) is not None:
        return None
    proposes = [m[0] for m in _MOT.finditer(sans_marques(contenu))]
    # L'extraction ajoute parfois l'en-tête et le pied. Seuls les bandeaux
    # effectivement présents, inchangés et complets peuvent être mis à part.
    for relation in document.part.rels.values():
        if relation.is_external or relation.reltype not in (RELATIONSHIP_TYPE.HEADER, RELATIONSHIP_TYPE.FOOTER):
            continue
        mots = [m[0] for p in relation.target_part.element.iter(qn("w:p"))
                for m in _MOT.finditer("".join(t for _, t in lire(p)))]
        if mots and proposes[-len(mots):] == mots:
            del proposes[-len(mots):]
        elif mots and proposes[:len(mots)] == mots:
            del proposes[:len(mots)]
    paragraphes = list(corps.iter(qn("w:p")))
    textes = {p: "".join(t for _, t in lire(p)) for p in paragraphes}
    for par_ligne in (False, True):
        ordre = list(_paragraphes(corps, par_ligne))
        if len(ordre) != len(paragraphes):
            continue
        lus = [(p, m) for p in ordre for m in _MOT.finditer(textes[p])]
        if len(lus) != len(proposes):
            return None
        changements: dict[Any, list[tuple[int, int, str]]] = {}
        for (p, ancien), neuf in zip(lus, proposes, strict=True):
            if ancien[0] == neuf:
                continue
            if not ancien["nombre"] or not neuf[0].isdigit():
                break
            if _valeur(ancien[0]) != _valeur(neuf):
                changements.setdefault(p, []).append((*ancien.span(), neuf))
        else:
            if not changements:
                return None
            bilan = Bilan(nombres_seuls=True)
            for p, gestes in changements.items():
                noeuds = lire(p)
                for debut, fin, valeur in reversed(gestes):
                    _remplacer(noeuds, debut, fin, valeur)
                bilan.modifies.append((textes[p], "".join(t for _, t in lire(p))))
            return bilan
    return None
