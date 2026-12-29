"""« Fais tenir ça sur une page » : le Word se resserre jusqu'à tenir (0.93).

Le modèle promettait « deux bons sur une page A4 », le fichier en prenait
deux : rien, entre la phrase et le document, ne portait la demande. La hauteur
se calcule d'après les largeurs des lettres ; les marges, les espacements puis
les tailles diminuent par paliers, jamais sous un texte lisible.
"""

from __future__ import annotations

import copy
import math
import re
from pathlib import Path
from typing import Any

from app.services.demande_comprise import AFFICHE
from docx.enum.section import WD_ORIENT
from docx.enum.style import WD_STYLE_TYPE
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


def _reglage(proprietes: Any) -> tuple[Any, Any, Any]:
    """Avant, après et interligne écrits dans ce `w:pPr`."""
    espace = proprietes.find(qn("w:spacing")) if proprietes is not None else None
    if espace is None:
        return None, None, None
    avant, apres, ligne = (int(v) if (v := espace.get(qn(a)) or "").isdigit() else None for a in ("w:before", "w:after", "w:line"))
    fixe = espace.get(qn("w:lineRule")) in ("exact", "atLeast")
    return (None if avant is None else Pt(avant / 20), None if apres is None else Pt(apres / 20),
            None if ligne is None else Pt(ligne / 20) if fixe else ligne / 240)


def _par_defaut(paragraphe: Any, connus: dict[str, tuple[Any, Any, Any]]) -> tuple[Any, Any, Any]:
    """`_lire_le_defaut`, une seule fois par style de tableau."""
    tableau = next(paragraphe._p.iterancestors(qn("w:tbl")), None)
    nom = tableau.find(f"{qn('w:tblPr')}/{qn('w:tblStyle')}") if tableau is not None else None
    code = str(nom.get(qn("w:val"))) if nom is not None else ""
    if code not in connus:
        connus[code] = _lire_le_defaut(paragraphe, nom)
    return connus[code]


def _lire_le_defaut(paragraphe: Any, nom: Any) -> tuple[Any, Any, Any]:
    """Ce que le document prévoit quand ni le paragraphe ni son style ne le disent : Word met 8 points après chaque paragraphe, sauf dans un tableau."""
    styles = paragraphe.part.styles.element
    general = styles.find(f"{qn('w:docDefaults')}/{qn('w:pPrDefault')}/{qn('w:pPr')}")
    du_tableau = None
    vus: set[str] = set()
    while nom is not None and du_tableau is None and (code := nom.get(qn("w:val"))) not in vus:
        vus.add(code)
        style = next((x for x in styles.iterchildren(qn("w:style")) if x.get(qn("w:styleId")) == code), None)
        siennes = style.find(qn("w:pPr")) if style is not None else None
        du_tableau = siennes if siennes is not None and siennes.find(qn("w:spacing")) is not None else None
        nom = style.find(qn("w:basedOn")) if style is not None else None
    a, b = _reglage(du_tableau), _reglage(general)
    return a[0] if a[0] is not None else b[0], a[1] if a[1] is not None else b[1], a[2] if a[2] is not None else b[2]


def _espaces(paragraphe: Any, connus: dict[str, tuple[Any, Any, Any]]) -> tuple[float, float, Any]:
    """Avant, après (points) et interligne (un rapport, ou une hauteur fixe) : réglage direct, puis style, puis document."""
    direct, style = paragraphe.paragraph_format, paragraphe.style
    avant = direct.space_before if direct.space_before is not None else _du_style(style, lambda s: s.paragraph_format.space_before)
    apres = direct.space_after if direct.space_after is not None else _du_style(style, lambda s: s.paragraph_format.space_after)
    entre = direct.line_spacing if direct.line_spacing is not None else _du_style(style, lambda s: s.paragraph_format.line_spacing)
    if avant is None or apres is None or entre is None:
        defaut = _par_defaut(paragraphe, connus)
        avant, apres, entre = (defaut[0] if avant is None else avant, defaut[1] if apres is None else apres, defaut[2] if entre is None else entre)
    return _points(avant) or 0.0, _points(apres) or 0.0, entre or 1.0


def _taille(run: Any, paragraphe: Any) -> float:
    return _points(run.font.size) or _points(_du_style(paragraphe.style, lambda s: s.font.size)) or 11.0


def taille_du_titre(document: Any) -> str | None:
    """Corps du titre imprimé, sans lui attribuer la taille par défaut du texte courant."""
    for p in document.paragraphs:
        if not p.text.strip() or p.style is None or p.style.style_id not in ("Title", "Heading1", "Heading2", "Heading3"):
            continue
        tailles = {
            _points(r.font.size) or _points(_du_style(r.style, lambda s: s.font.size)) or _points(_du_style(p.style, lambda s: s.font.size))
            for r in p.runs if r.text.strip()
        }
        mesure = tailles.pop() if len(tailles) == 1 else None
        return f"{mesure:g}".replace(".", ",") + " pt" if mesure else None
    return None


def bilan_du_titre(chemin: Path, avant: str) -> str:
    """La mise en page a pu réduire le titre pour tenir sur une seule feuille."""
    from docx import Document

    try:
        apres = taille_du_titre(Document(str(chemin)))
    except Exception:  # noqa: BLE001 - une relecture impossible ne prive pas la personne de son fichier
        apres = None
    if not apres:
        return f"Le titre mesurait {avant}. Je n’ai pas pu vérifier sa taille dans la copie."
    if avant == apres:
        return f"Le titre de l’affiche reste à {avant}."
    return f"Le titre de l’affiche passe de {avant} à {apres}."


def _hauteur_du_paragraphe(paragraphe: Any, largeur: float, connus: dict[str, tuple[Any, Any, Any]]) -> tuple[float, float, float]:
    """(texte, espace avant, espace après), en points, pour cette largeur."""
    avant, apres, entre = _espaces(paragraphe, connus)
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
    images = [int(e.get("cy") or 0) / Length._EMUS_PER_PT for x in paragraphe._p.iter(qn("wp:inline")) for e in x.iterchildren(qn("wp:extent"))]
    return (lignes + 1) * haute + max(images, default=0.0), avant, apres


def _hauteur_du_tableau(tableau: Any, largeur: float, connus: dict[str, tuple[Any, Any, Any]]) -> float:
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
            pieces = [_hauteur_du_paragraphe(p, place - 11, connus) for p in _Cell(case, tableau).paragraphs]
            haute = max(haute, sum(sum(x) for x in pieces))
        haute = max(haute, _points(ligne.height) or 0.0)
        total += haute + 1.0
    return total


def _metriques_connues(document: Any) -> bool:
    return all(document.styles[i].font.name == "Arial" for i in ("Normal", "Title") if i in document.styles)


def pages_estimees(document: Any) -> float:
    section = document.sections[0]
    largeur = (section.page_width - section.left_margin - section.right_margin) / Length._EMUS_PER_PT
    utile = (section.page_height - section.top_margin - section.bottom_margin) / Length._EMUS_PER_PT
    if document.core_properties.category == AFFICHE:
        # Garder une réserve pour le remplacement de la police, sans
        # retrancher une seconde marge dans la hauteur disponible.
        if _metriques_connues(document):
            largeur *= 0.89
        else:
            largeur *= 0.81
            utile *= 0.91
    total, dernier = 0.0, 0.0
    connus: dict[str, tuple[Any, Any, Any]] = {}
    for enfant in document.element.body.iterchildren():
        if enfant.tag == qn("w:p"):
            texte, avant, apres = _hauteur_du_paragraphe(Paragraph(enfant, document._body), largeur, connus)
            total += max(avant, dernier) - dernier + texte + apres
            dernier = apres
        elif enfant.tag == qn("w:tbl"):
            total += _hauteur_du_tableau(Table(enfant, document._body), largeur, connus)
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


def mettre_en_paysage(document: Any) -> bool:
    """« En paysage plutôt » : la feuille se couche. Faux si elle l'était déjà."""
    droites = [s for s in document.sections if (s.page_width or 0) < (s.page_height or 0)]
    for section in droites:
        section.orientation = WD_ORIENT.LANDSCAPE
        section.page_width, section.page_height = section.page_height, section.page_width
    if droites:
        _elargir_les_tableaux(document, etire=True)
    return bool(droites)


def tenir_sur_une_page(document: Any, *, echelle: float = 1.0, signatures: list[Any] | None = None) -> str | None:
    """Resserre le document. Rend l'avis à montrer si rien n'y fait. `echelle` : ce que le calcul ne voit pas (une image, un en-tête haut)."""
    sauts = [n for n in document.element.body.iter(qn("w:br")) if n.get(qn("w:type")) == "page"]
    for saut in sauts:
        saut.getparent().remove(saut)
    mesures = _mesures(document)
    # Un Word enregistré ailleurs n'a pas toujours de style « Normal ».
    corps = _points(_du_style(document.styles.default(WD_STYLE_TYPE.PARAGRAPH), lambda s: s.font.size)) or 11.0
    for marge, espace, taille in _PALIERS:
        if corps * taille < _PLUS_PETIT:
            break
        if marge is not None:
            for section in document.sections:
                # Le fichier de la personne a parfois déjà des marges plus petites : elles restent.
                section.top_margin, section.bottom_margin = (min(m or Cm(marge), Cm(marge)) for m in (section.top_margin, section.bottom_margin))
                section.left_margin, section.right_margin = (min(m or Cm(marge + 0.4), Cm(marge + 0.4)) for m in (section.left_margin, section.right_margin))
                section.header_distance = section.footer_distance = Cm(0.6)
        for noeud, attribut, valeur in mesures:
            part = taille if noeud.tag in (qn("w:sz"), qn("w:szCs")) else espace
            noeud.set(attribut, str(max(1 if part == taille else 0, round(valeur * part))))
        # Le blanc pour signer doit encore être disponible une fois la page resserrée.
        for paragraphe in signatures or ():
            disposition = paragraphe.paragraph_format
            disposition.space_after = max(disposition.space_after, Cm(2))
        if marge is not None:
            _elargir_les_tableaux(document)
        if (pages := pages_estimees(document) * echelle) <= 0.95:
            return None
    return TROP_LONG.format(pages=max(2, math.ceil(pages)))


def _largeur_du_mot_le_plus_long(texte: str, taille: float, metriques_connues: bool) -> float:
    reserve = 1.02 if metriques_connues else 1.10
    return max((float(stringWidth(mot, "Helvetica-Bold", taille)) * reserve for mot in re.split(r"[ \n\t]+", texte)), default=0.0)


def mot_trop_large(document: Any, texte: str, taille: float) -> bool:
    """Vérifier le gain souhaité avec les marges et la police de la copie."""
    section = document.sections[0]
    largeur: float = (section.page_width - section.left_margin - section.right_margin) / Length._EMUS_PER_PT
    return _largeur_du_mot_le_plus_long(texte, taille, _metriques_connues(document)) > largeur


def _garder_les_mots_entiers(document: Any, largeur: float) -> list[tuple[Any, Any]]:
    """Une adresse e-mail plus large que la feuille baisse seule, pas toute l'affiche. Rend ce qui a changé, pour pouvoir revenir."""
    changes = []
    connues = _metriques_connues(document)
    for paragraphe in document.paragraphs:
        for run in paragraphe.runs:
            taille = _taille(run, paragraphe)
            long = _largeur_du_mot_le_plus_long(run.text, taille, connues)
            if long > largeur:
                changes.append((run, run.font.size))
                run.font.size = Pt(max(_PLUS_PETIT, math.floor(taille * largeur / long)))
    return changes


def _repartir_affiche(document: Any) -> None:
    """Distribuer l’espace restant entre les blocs, sans renvoyer de mot à la ligne."""
    paragraphes = [p for p in document.paragraphs if p.text.strip()]
    if len(paragraphes) < 2 or document.tables or not _metriques_connues(document):
        return
    section = document.sections[0]
    hauteur = (section.page_height - section.top_margin - section.bottom_margin) / Length._EMUS_PER_PT
    libre = (0.93 - pages_estimees(document)) * hauteur
    if libre > 0:
        connus: dict[str, tuple[Any, Any, Any]] = {}
        for premier, suivant in zip(paragraphes, paragraphes[1:], strict=False):
            espace = max(_espaces(premier, connus)[1], _espaces(suivant, connus)[0])
            premier.paragraph_format.space_after = Pt(espace + libre / (len(paragraphes) - 1))


def remplir_la_page(document: Any) -> None:
    """Une affiche prend toute sa feuille : « trop petit » revenait devant une page à moitié vide, et « plus gros » n'y changeait rien (passe 9)."""
    for section in document.sections:
        section.left_margin = section.right_margin = Cm(1.6)
        section.top_margin = section.bottom_margin = Cm(1.6)
    largeur = (document.sections[0].page_width - document.sections[0].left_margin * 2) / Length._EMUS_PER_PT
    mesures = _mesures(document)
    # Le plus grand premier jet qui laisse encore un quart à gagner à « plus gros ». À défaut, il s'arrête aux trois quarts de la feuille et
    # `_repartir_affiche` aère les blocs : la version suivante reprend ces intervalles.
    plein, sur = (0.93, 0.73) if _metriques_connues(document) else (0.82, 0.82)
    # « FERMÉ », seul sur sa feuille, s'arrêtait à la moitié de la largeur (0.94).
    for centieme in (*range(600, 300, -20), *range(300, 95, -5)):
        for noeud, attribut, valeur in mesures:
            noeud.set(attribut, str(round(valeur * centieme / 100)))
        baisses = _garder_les_mots_entiers(document, largeur)
        pages = pages_estimees(document)
        if pages <= sur or centieme == 100 or (pages <= plein and _laisse_un_quart(document)):
            _repartir_affiche(document)
            return
        for run, taille in baisses:
            run.font.size = taille


def _corps_des_lignes(document: Any) -> list[float]:
    return [max(_taille(r, p) for r in p.runs if r.text.strip()) for p in document.paragraphs if p.text.strip()]


def _laisse_un_quart(document: Any) -> bool:
    """« Plus gros » doit se voir de la rue : essayé sur une copie du corps, qui est rendue telle quelle."""
    corps = document.element.body
    siens, avant = list(corps), _corps_des_lignes(document)
    corps[:] = [copy.deepcopy(x) for x in siens]
    try:
        agrandir_affiche(document, {"agrandir_affiche": True})
        return all(b >= 1.25 * a for a, b in zip(avant, _corps_des_lignes(document), strict=True))
    finally:
        corps[:] = siens


def agrandir_affiche(document: Any, style: dict[str, Any]) -> None:
    """Partir de l’affiche déjà ajustée. Un mot mis en avant ne rétrécit pas ses voisins."""
    from app.services.style_document import portions_colorees

    tailles = []
    for p in document.paragraphs:
        passages = [(i, j) for i, j, m in portions_colorees(p.text, style) if m.get("grand")]
        position = 0
        for run in p.runs:
            if run.text.strip():
                vise = any(i <= position < j for i, j in passages)
                tailles.append((run, _taille(run, p), run.font.size, vise))
            position += len(run.text)
    section = document.sections[0]
    gauche, droite = section.left_margin, section.right_margin
    section.left_margin = section.right_margin = Cm(1.2)
    largeur = (section.page_width - section.left_margin - section.right_margin) / Length._EMUS_PER_PT
    tout = style.get("agrandir_affiche")
    espaces = []
    for p in document.paragraphs:
        mise = p.paragraph_format
        espaces.append((mise, mise.space_before, mise.space_after, mise.line_spacing))
        mise.space_before, mise.space_after = Pt(0), Pt(2)
        mise.line_spacing = 1.0
    # Un quart de plus sur toute la feuille. Réserver les écarts plus forts
    # à la ligne désignée, en maintenant la hiérarchie des autres lignes.
    paliers = [(25, 25), (20, 25), (15, 20), (10, 15), (5, 8), (0, 4)]
    if any(vise for _, _, _, vise in tailles):
        paliers = [(25, 50), (25, 35), *paliers]
    for gain, accent in paliers:
        for run, taille, origine, vise in tailles:
            ajout = accent if vise else gain if tout else 0
            run.font.size = Pt(math.ceil(taille * (100 + ajout) / 50) / 2) if ajout else origine
        _garder_les_mots_entiers(document, largeur)
        if _metriques_connues(document):
            for p in document.paragraphs:
                hauteur = max((_taille(run, p) for run in p.runs if run.text.strip()), default=0.0)
                if hauteur:
                    p.paragraph_format.line_spacing = Pt(hauteur * 1.12)
        if pages_estimees(document) <= 0.95:
            _repartir_affiche(document)
            return
    section.left_margin, section.right_margin = gauche, droite
    for mise, avant, apres, interligne in espaces:
        mise.space_before, mise.space_after, mise.line_spacing = avant, apres, interligne
    for run, _, origine, _ in tailles:
        run.font.size = origine


def _elargir_les_tableaux(document: Any, *, etire: bool = False) -> None:
    """Un tableau occupe la largeur gagnée sur les marges, ou en couchant la feuille (`etire`), colonnes en proportion."""
    section = document.sections[0]
    utile = (section.page_width - section.left_margin - section.right_margin) / 635
    for tableau in document.tables:
        colonnes = list(tableau._tbl.tblGrid.iterchildren(qn("w:gridCol")))
        actuelle = sum(int(c.get(qn("w:w")) or 0) for c in colonnes)
        if not actuelle or not (0.4 if etire else 0.7) * utile < actuelle < utile:
            continue
        for noeud in [*colonnes, *tableau._tbl.iter(qn("w:tcW"))]:
            if (valeur := noeud.get(qn("w:w")) or "").isdigit():
                noeud.set(qn("w:w"), str(round(int(valeur) * utile / actuelle)))

