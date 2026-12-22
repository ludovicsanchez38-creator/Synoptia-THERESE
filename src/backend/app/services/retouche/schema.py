"""Le texte d'un schéma SmartArt (organigramme, étapes) : lu par le modèle, retouché à sa place.

PowerPoint range ce texte hors de la diapositive, en deux exemplaires : les données du schéma,
et un dessin tout prêt. Le premier fait foi, le second suit.
"""

from __future__ import annotations

from typing import Any

from pptx.oxml import parse_xml
from pptx.oxml.ns import qn

_DGM = "{http://schemas.openxmlformats.org/drawingml/2006/diagram}"
_DSP = "{http://schemas.microsoft.com/office/drawing/2008/diagram}"
_R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"


def _texte(paragraphe: Any) -> str:
    return "".join(t.text or "" for t in paragraphe.iter(qn("a:t")))


def paragraphes(cadre: Any) -> list[Any]:
    """Les textes des cases du schéma ; les traits et la mise en place n'en ont pas."""
    return [p for case in cadre.iter(f"{_DGM}pt") if case.get("type", "node") in ("node", "asst")
            for corps in case.iterchildren(f"{_DGM}t") for p in corps.iterchildren(qn("a:p"))]


def _piece(cadre: Any, diapositive: Any) -> Any:
    liens = cadre.find(f".//{_DGM}relIds")
    lien = liens.get(f"{_R}dm") if liens is not None else None
    return diapositive.part.related_part(lien) if lien and lien in diapositive.part.rels else None


def lire(cadre: Any, diapositive: Any) -> list[str]:
    piece = _piece(cadre, diapositive)
    return [x for p in paragraphes(parse_xml(piece.blob)) if (x := " ".join(_texte(p).split()))] if piece is not None else []


def ouvrir(diapositives: list[Any]) -> list[tuple[Any, Any, Any, list[str]]]:
    """Le temps de la retouche, les données du schéma sont posées dans la diapositive : ses textes s'y lisent comme les autres."""
    ouverts = []
    for diapositive in diapositives:
        for cadre in diapositive.shapes._spTree.iter(qn("p:graphicFrame")):
            if (piece := _piece(cadre, diapositive)) is not None:
                racine = parse_xml(piece.blob)
                cadre.append(racine)
                ouverts.append((diapositive, piece, racine, [_texte(p) for p in paragraphes(racine)]))
    return ouverts


def fermer(ouverts: list[tuple[Any, Any, Any, list[str]]]) -> None:
    from lxml import etree

    for diapositive, piece, racine, avant in ouverts:
        apres = [_texte(p) for p in paragraphes(racine)]
        if (parent := racine.getparent()) is not None:
            parent.remove(racine)
        if apres == avant:
            continue
        suite = racine.find(f".//{_DSP}dataModelExt")
        lien = suite.get("relId") if suite is not None else None
        if lien and lien in diapositive.part.rels:
            if len(apres) == len(avant):
                _recopier_dans_le_dessin(diapositive.part.related_part(lien), dict(zip(avant, apres, strict=True)))
            else:  # Une case de plus ou de moins : PowerPoint refait son dessin.
                suite.getparent().getparent().remove(suite.getparent())
                diapositive.part.drop_rel(lien)
        piece._blob = etree.tostring(racine, xml_declaration=True, encoding="UTF-8", standalone=True)


def _recopier_dans_le_dessin(piece: Any, changes: dict[str, str]) -> None:
    from lxml import etree

    racine = parse_xml(piece.blob)
    for paragraphe in racine.iter(qn("a:p")):
        voulu = changes.get(avant := _texte(paragraphe), avant)
        if voulu != avant:
            premier, *autres = list(paragraphe.iter(qn("a:t")))
            premier.text = voulu
            for reste in autres:
                reste.text = ""
    piece._blob = etree.tostring(racine, xml_declaration=True, encoding="UTF-8", standalone=True)
