"""« Fais tenir ça sur une page » : le Word se resserre jusqu'à tenir (0.93).

Le modèle promettait « deux bons sur une page A4 », le fichier en prenait
deux : rien, entre la phrase et le document, ne portait la demande. La hauteur
se calcule d'après les largeurs des lettres ; les marges, les espacements puis
les tailles diminuent par paliers, jamais sous un texte lisible.
"""

from __future__ import annotations

import math
import re
from typing import Any

from docx.oxml.ns import qn
from docx.shared import Cm, Length, Pt
from docx.table import Table, _Cell
from docx.text.paragraph import Paragraph
from reportlab.pdfbase.pdfmetrics import stringWidth

_COMBIEN = r"(?:une|1|la même|qu['’]une)\s+(?:seule\s+)?(?:page|feuille)(?:\s+a4)?"
UNE_PAGE_RE = re.compile(
    rf"\b(?:sur|en|dans|faire|fait|fasse|pas plus d['’]|(?:dépasse|prenne|ne fasse) (?:pas|qu['’]))\s*{_COMBIEN}\b"
    r"(?!\s+(?:à part|séparée|web|internet|facebook|dédiée|spéciale|par\b|chacun))"
    r"|\b(?:document|word|pdf|fiche|courrier|lettre|synthèse|résumé|note|bon|affiche)\s+(?:\w+\s+){0,2}d['’]une\s+(?:seule\s+)?page\b"
    r"|\bune\s+(?:seule\s+page|page\s+(?:maximum|maxi|max|au plus))\b|\b(?:tien\w+|rentr\w+)\b[^.;\n]{0,30}\b(?:une|1)\s+(?:page|feuille)\b"
    r"|\b(?:deux|trois|quatre|2|3|4)\s+(?:\w+\s+){0,3}(?:par|sur (?:une|la même))\s+(?:page|feuille)\b",
    re.IGNORECASE)
_ANNULE_RE = re.compile(r"\b(?:sur|en)\s+(?:deux|trois|plusieurs|2|3)\s+pages\b|\bune\s+page\s+(?:par|à part)\b", re.IGNORECASE)

#: Marges (cm), part des espacements, part des tailles : du confort au plus serré.
_PALIERS = ((None, 1.0, 1.0), (1.5, 0.8, 1.0), (1.4, 0.6, 0.95), (1.3, 0.5, 0.9), (1.2, 0.4, 0.85), (1.1, 0.3, 0.8), (1.0, 0.25, 0.75))
#: Sous cette taille de texte, un document imprimé ne se lit plus.
_PLUS_PETIT = 8.0
TROP_LONG = "ce texte ne tient pas sur une page, même resserré : il en prend environ {pages}. Raccourcis-le, ou demande une version plus courte."


def une_page_demandee(messages: list[str]) -> bool:
    """Le message le plus récent qui parle de pages décide."""
    for message in messages:
        if _ANNULE_RE.search(message or ""):
            return False
        if UNE_PAGE_RE.search(message or ""):
            return True
    return False


def _points(valeur: Any) -> float | None:
    return None if valeur is None else float(valeur.pt)


def _du_style(style: Any, lire: Any) -> Any:
    while style is not None:
        if (valeur := lire(style)) is not None:
            return valeur
        style = style.base_style
    return None


def _espaces(paragraphe: Any) -> tuple[float, float, Any]:
    """Avant, après (points) et interligne (un rapport, ou une hauteur fixe), réglage direct puis style."""
    direct, style = paragraphe.paragraph_format, paragraphe.style
    avant = direct.space_before if direct.space_before is not None else _du_style(style, lambda s: s.paragraph_format.space_before)
    apres = direct.space_after if direct.space_after is not None else _du_style(style, lambda s: s.paragraph_format.space_after)
    entre = direct.line_spacing if direct.line_spacing is not None else _du_style(style, lambda s: s.paragraph_format.line_spacing)
    return _points(avant) or 0.0, _points(apres) or 0.0, entre or 1.0


def _taille(run: Any, paragraphe: Any) -> float:
    return _points(run.font.size) or _points(_du_style(paragraphe.style, lambda s: s.font.size)) or 11.0


def _hauteur_du_paragraphe(paragraphe: Any, largeur: float) -> tuple[float, float, float]:
    """(texte, espace avant, espace après), en points, pour cette largeur."""
    avant, apres, entre = _espaces(paragraphe)
    retrait = paragraphe.paragraph_format.left_indent
    if retrait is None:
        retrait = _du_style(paragraphe.style, lambda s: s.paragraph_format.left_indent)
    utile = max(20.0, largeur - (_points(retrait) or 0.0))
    lignes, plus_grande = 0, 0.0
    ligne = 0.0
    for run in paragraphe.runs:
        taille = _taille(run, paragraphe)
        plus_grande = max(plus_grande, taille)
        police = "Helvetica-Bold" if run.font.bold or _du_style(paragraphe.style, lambda s: s.font.bold) else "Helvetica"
        for rang, morceau in enumerate(run.text.split("\n")):
            if rang:
                lignes, ligne = lignes + 1, 0.0
            for mot in re.findall(r"\S+\s*|\s+", morceau):
                # Calibri est plus étroite qu'Helvetica d'environ un dixième.
                long = stringWidth(mot, police, taille) * 0.91
                if ligne and ligne + long > utile:
                    lignes, ligne = lignes + 1, 0.0
                ligne += long
                while ligne > utile:
                    lignes, ligne = lignes + 1, ligne - utile
    plus_grande = plus_grande or _points(_du_style(paragraphe.style, lambda s: s.font.size)) or 11.0
    haute = entre.pt if isinstance(entre, Length) else plus_grande * 1.22 * entre
    return (lignes + 1) * haute, avant, apres


def _hauteur_du_tableau(tableau: Any, largeur: float) -> float:
    total = 0.0
    grille = [int(c.get(qn("w:w")) or 0) / 20 for c in tableau._tbl.tblGrid.iterchildren(qn("w:gridCol"))]
    if not grille or sum(grille) < 40:
        grille = [largeur / max(1, len(tableau.columns))] * max(1, len(tableau.columns))
    for ligne in tableau.rows:
        rang, haute = 0, 0.0
        for case in ligne._tr.iterchildren(qn("w:tc")):
            etendue = case.grid_span
            place = sum(grille[rang:rang + etendue]) or grille[-1]
            rang += etendue
            pieces = [_hauteur_du_paragraphe(p, place - 11) for p in _Cell(case, tableau).paragraphs]
            haute = max(haute, sum(sum(x) for x in pieces))
        total += haute + 1.0
    return total


def pages_estimees(document: Any) -> float:
    section = document.sections[0]
    largeur = (section.page_width - section.left_margin - section.right_margin) / Length._EMUS_PER_PT
    utile = (section.page_height - section.top_margin - section.bottom_margin) / Length._EMUS_PER_PT
    total, dernier = 0.0, 0.0
    for enfant in document.element.body.iterchildren():
        if enfant.tag == qn("w:p"):
            texte, avant, apres = _hauteur_du_paragraphe(Paragraph(enfant, document._body), largeur)
            total += max(avant, dernier) - dernier + texte + apres
            dernier = apres
        elif enfant.tag == qn("w:tbl"):
            total += _hauteur_du_tableau(Table(enfant, document._body), largeur)
            dernier = 0.0
    return float(total / utile)


def _mesures(document: Any) -> list[tuple[Any, str, int]]:
    """Chaque taille et chaque espacement écrit : (nœud, attribut, valeur d'origine)."""
    trouvees = []
    for racine in (document.element.body, document.styles.element):
        for balise, attributs in (("w:sz", ("w:val",)), ("w:szCs", ("w:val",)), ("w:spacing", ("w:before", "w:after"))):
            for noeud in racine.iter(qn(balise)):
                for attribut in attributs:
                    valeur = noeud.get(qn(attribut)) or ""
                    if valeur.isdigit():
                        trouvees.append((noeud, qn(attribut), int(valeur)))
    return trouvees


def tenir_sur_une_page(document: Any) -> str | None:
    """Resserre le document. Rend l'avis à montrer si rien n'y fait."""
    sauts = [n for n in document.element.body.iter(qn("w:br")) if n.get(qn("w:type")) == "page"]
    for saut in sauts:
        saut.getparent().remove(saut)
    mesures = _mesures(document)
    corps = _points(_du_style(document.styles["Normal"], lambda s: s.font.size)) or 11.0
    for marge, espace, taille in _PALIERS:
        if corps * taille < _PLUS_PETIT:
            break
        if marge is not None:
            for section in document.sections:
                section.top_margin = section.bottom_margin = Cm(marge)
                section.left_margin = section.right_margin = Cm(marge + 0.4)
                section.header_distance = section.footer_distance = Cm(0.6)
        for noeud, attribut, valeur in mesures:
            part = taille if noeud.tag in (qn("w:sz"), qn("w:szCs")) else espace
            noeud.set(attribut, str(max(1 if part == taille else 0, round(valeur * part))))
        if marge is not None:
            _elargir_les_tableaux(document)
        if (pages := pages_estimees(document)) <= 0.95:
            return None
    return TROP_LONG.format(pages=max(2, math.ceil(pages)))


def _garder_les_mots_entiers(document: Any, largeur: float) -> list[tuple[Any, Any]]:
    """Une adresse e-mail plus large que la feuille baisse seule, pas toute l'affiche. Rend ce qui a changé, pour pouvoir revenir."""
    changes = []
    for paragraphe in document.paragraphs:
        for run in paragraphe.runs:
            taille = _taille(run, paragraphe)
            long = max((stringWidth(mot, "Helvetica-Bold", taille) * 0.95 for mot in re.split(r"[ \n\t]+", run.text)), default=0.0)
            if long > largeur:
                changes.append((run, run.font.size))
                run.font.size = Pt(max(_PLUS_PETIT, math.floor(taille * largeur / long)))
    return changes


def remplir_la_page(document: Any) -> None:
    """Une affiche prend toute sa feuille : « trop petit » revenait devant une page à moitié vide, et « plus gros » n'y changeait rien (passe 9)."""
    for section in document.sections:
        section.left_margin = section.right_margin = Cm(1.6)
        section.top_margin = section.bottom_margin = Cm(1.6)
    largeur = (document.sections[0].page_width - document.sections[0].left_margin * 2) / Length._EMUS_PER_PT
    mesures = _mesures(document)
    for centieme in range(300, 95, -5):
        for noeud, attribut, valeur in mesures:
            noeud.set(attribut, str(round(valeur * centieme / 100)))
        baisses = _garder_les_mots_entiers(document, largeur)
        if pages_estimees(document) <= 0.82 or centieme == 100:
            return
        for run, taille in baisses:
            run.font.size = taille


def _elargir_les_tableaux(document: Any) -> None:
    """Un tableau occupe la largeur gagnée sur les marges, colonnes en proportion."""
    section = document.sections[0]
    utile = (section.page_width - section.left_margin - section.right_margin) / 635
    for tableau in document.tables:
        colonnes = list(tableau._tbl.tblGrid.iterchildren(qn("w:gridCol")))
        actuelle = sum(int(c.get(qn("w:w")) or 0) for c in colonnes)
        if not actuelle or not 0.7 * utile < actuelle < utile:
            continue
        for noeud in [*colonnes, *tableau._tbl.iter(qn("w:tcW"))]:
            if (valeur := noeud.get(qn("w:w")) or "").isdigit():
                noeud.set(qn("w:w"), str(round(int(valeur) * utile / actuelle)))

