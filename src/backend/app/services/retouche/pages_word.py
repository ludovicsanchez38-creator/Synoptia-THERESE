"""« Enlève la page du calendrier » : le calendrier parti, sa page restait, vide et couchée."""

from __future__ import annotations

import copy
from typing import Any

from docx.oxml.ns import qn

_VISIBLES = tuple(qn(x) for x in ("w:drawing", "w:pict", "w:object", "w:sym"))


def _dit_quelque_chose(element: Any) -> bool:
    return any((t.text or "").strip() for t in element.iter(qn("w:t"))) or next(element.iter(*_VISIBLES), None) is not None


def _sections(corps: Any) -> list[tuple[Any, list[Any]]]:
    """Chaque fin de section, et ce qu'elle contient."""
    lues, courants = [], []  # type: list[tuple[Any, list[Any]]], list[Any]
    for element in corps.iterchildren():
        if element.tag == qn("w:sectPr"):
            lues.append((element, courants))
            break
        courants.append(element)
        fin = element.find(f"{qn('w:pPr')}/{qn('w:sectPr')}") if element.tag == qn("w:p") else None
        if fin is not None:
            lues.append((fin, courants))
            courants = []
    return lues


def _sauts(corps: Any) -> list[tuple[Any, bool]]:
    """Chaque saut de page, et si la page qu'il ferme dit quelque chose ; la dernière page finit sans saut."""
    lus: list[tuple[Any, bool]] = []
    pleine = False
    for element in corps.iterchildren(qn("w:p"), qn("w:tbl"), qn("w:sdt")):
        for piece in element.iter(qn("w:br"), qn("w:t"), *_VISIBLES):
            if piece.tag == qn("w:br"):
                if piece.get(qn("w:type")) == "page":
                    lus.append((piece, pleine))
                    pleine = False
            elif piece.tag != qn("w:t") or (piece.text or "").strip():
                pleine = True
    return [*lus, (None, pleine)]


def pages_pleines(corps: Any) -> tuple[list[tuple[Any, bool]], list[tuple[Any, bool]]]:
    """À relever avant de retirer : une page blanche voulue par la personne le reste."""
    return [(fin, any(map(_dit_quelque_chose, contenu))) for fin, contenu in _sections(corps)], _sauts(corps)


def refermer_les_pages(corps: Any, avant: tuple[list[tuple[Any, bool]], list[tuple[Any, bool]]]) -> None:
    """Une page ou une section vidée par le retrait s'en va avec lui."""
    sections, sauts = avant
    videes = {id(x) for x, plein in sauts if plein}
    apres = _sauts(corps)
    for rang, (saut, plein) in enumerate(apres):
        if plein or id(saut) not in videes:
            continue
        inutile = saut if saut is not None else apres[rang - 1][0] if rang else None
        if inutile is None:
            continue
        paragraphe = next(inutile.iterancestors(qn("w:p")))
        inutile.getparent().remove(inutile)
        if not _dit_quelque_chose(paragraphe) and paragraphe.getparent() is corps and paragraphe.find(f".//{qn('w:sectPr')}") is None and (
                next(paragraphe.iter(qn("w:br")), None) is None):
            corps.remove(paragraphe)
    videes = {id(x) for x, plein in sections if plein}
    lues = _sections(corps)
    for rang, (fin, contenu) in enumerate(lues):
        if id(fin) not in videes or any(map(_dit_quelque_chose, contenu)):
            continue
        if fin.getparent() is not corps:
            if rang + 1 < len(lues):
                _leguer_les_bandeaux(fin, lues[rang + 1][0])
            for element in contenu:
                corps.remove(element)
        elif rang:  # La dernière section : celle d'avant ferme le document à sa place.
            precedente = lues[rang - 1][0]
            _leguer_les_bandeaux(fin, precedente)
            corps.replace(fin, copy.deepcopy(precedente))
            precedente.getparent().remove(precedente)
            for element in contenu:
                corps.remove(element)


def _leguer_les_bandeaux(partante: Any, restante: Any) -> None:
    """Un en-tête posé sur la section qui part vaut pour les suivantes, qui ne le redisent pas."""
    def cle(reference: Any) -> tuple[str, str]:
        return reference.tag, reference.get(qn("w:type")) or "default"

    balises = (qn("w:headerReference"), qn("w:footerReference"))
    connues = {cle(x) for x in restante.iterchildren(*balises)}
    for reference in reversed([x for x in partante.iterchildren(*balises) if cle(x) not in connues]):
        restante.insert(0, copy.deepcopy(reference))
