"""Changer des mots dans un paragraphe Word ou PowerPoint sans toucher à son aspect."""

from __future__ import annotations

import re
from collections.abc import Iterator, Sequence
from typing import Any

from app.services.retouche.commun import PUCE_RE, NonRetouchable, mots_changes, sans_marques

XML_ESPACE = "{http://www.w3.org/XML/1998/namespace}space"


_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_REPLI = "{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback"


def zones_de_texte(paragraphe: Any) -> list[Any]:
    """Les zones de texte ancrées dans un paragraphe Word. Word les écrit deux fois, la
    seconde pour ses anciennes versions : elle ne se lit pas."""
    if paragraphe.find(f".//{_W}txbxContent") is None:
        return []
    return [zone for zone in paragraphe.iter(f"{_W}txbxContent")
            if next((a for a in zone.iterancestors() if a is paragraphe or a.tag in (_REPLI, f"{_W}txbxContent")), None) is paragraphe]


def _sous(element: Any, balise: str) -> Iterator[Any]:
    """Les enfants de ce nom, y compris ceux qu'un contrôle de contenu enveloppe (modèles de facture de Word)."""
    for enfant in element.iterchildren():
        if enfant.tag == f"{_W}{balise}":
            yield enfant
        elif enfant.tag in (f"{_W}sdt", f"{_W}sdtContent"):
            yield from _sous(enfant, balise)


def rangs_du_tableau(tableau: Any) -> list[Any]:
    return list(_sous(tableau, "tr"))


def cases_du_rang(rang: Any) -> list[Any]:
    return list(_sous(rang, "tc"))


def paragraphes_de(case: Any) -> list[Any]:
    return list(_sous(case, "p"))


def _entre_les_tabulations(noeuds: Sequence[tuple[Any, str]]) -> list[list[tuple[Any, str]]]:
    troncons: list[list[tuple[Any, str]]] = [[]]
    for noeud, texte in noeuds:
        if noeud is None and texte == "\t":
            troncons.append([])
        else:
            troncons[-1].append((noeud, texte))
    return troncons


def poser_le_texte(noeuds: Sequence[tuple[Any, str]], nouveau: str) -> bool:
    """`noeuds` : les morceaux du paragraphe, dans l'ordre. Un nœud de texte
    (`w:t`, `a:t`) se réécrit ; une tabulation ou un retour (nœud None) reste.

    Seuls les mots qui changent sont remplacés, chacun dans le morceau où il
    était : la police, la couleur et le gras voisins ne bougent pas."""
    ancien = "".join(texte for _, texte in noeuds)
    puce = PUCE_RE.match(ancien)
    nouveau = sans_marques(nouveau)
    if puce:
        nouveau = puce[0] + PUCE_RE.sub("", nouveau)
    changes = mots_changes(ancien, nouveau)
    if not changes:
        return False
    if len(troncons := _entre_les_tabulations(noeuds)) > 1 and len(voulus := nouveau.split("\t")) == len(troncons):
        # « Risotto ⇥ 26 € » devenu « Gnocchis à la sauge ⇥ 18 € » : chacun de son côté de la tabulation.
        return any([poser_le_texte(t, x) for t, x in zip(troncons, voulus, strict=True) if any(n is not None for n, _ in t)])
    if not any(noeud is not None for noeud, _ in noeuds):
        raise NonRetouchable("paragraphe sans texte modifiable")
    textes = [texte for _, texte in noeuds]
    debuts, position = [], 0
    for texte in textes:
        debuts.append(position)
        position += len(texte)
    for debut, fin, neuf in reversed(changes):
        restant = neuf
        touches = [r for r, (noeud, _) in enumerate(noeuds) if noeud is not None
                   and debuts[r] <= fin and debuts[r] + len(noeuds[r][1]) >= debut]
        # Le morceau qui contient le premier mot remplacé reçoit le nouveau ; un
        # ajout pur suit le morceau qui finit là, sinon ouvre le suivant.
        porteurs = [r for r in touches if debuts[r] < fin and debuts[r] + len(noeuds[r][1]) > debut] or touches[:1]
        if not porteurs:
            raise NonRetouchable("mots introuvables dans le paragraphe")
        for r in reversed(porteurs):
            a, b = max(0, debut - debuts[r]), min(len(textes[r]), max(0, fin - debuts[r]))
            pose = re.sub(r"[\t\n]+", " ", restant) if r == porteurs[0] else ""
            textes[r] = textes[r][:a] + pose + textes[r][b:]
    for (noeud, avant), apres in zip(noeuds, textes, strict=True):
        if noeud is not None and avant != apres:
            noeud.text = apres
            if noeud.tag.endswith("}t") and "wordprocessingml" in noeud.tag and apres != apres.strip():
                noeud.set(XML_ESPACE, "preserve")
    return True
