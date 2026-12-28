"""Dessin des diapositives du gabarit (0.93) : thème et mises en page.

`pptx_composition` dit ce qu'est une diapositive, ce module la dessine avec la
palette du document (`style_document`). C'est ce que reçoivent Windows et
Linux, et tout modèle qui n'écrit pas de code.

Deux règles tenues partout : le texte est mesuré avant d'être écrit (la police
réelle peut être remplacée par une plus large sur le poste), et la première
forme d'une diapositive est toujours la zone de son titre.
"""

from __future__ import annotations

import math
import re
from typing import Any

from app.services.skills.marques_document import montants_insecables
from app.services.style_document import Palette, contraste, lisible_sur, melange
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION, XL_LEGEND_POSITION
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE, PP_PLACEHOLDER
from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt

from .pptx_composition import Composition, insecables, largeur_du_tableau, nombre_lu, sans_marques

GAUCHE, LARGEUR = 0.75, 11.833
BAS_UTILE = 6.8  # sous cette ligne, seul le numéro de page
_ALIGNEMENTS = {"g": PP_ALIGN.LEFT, "c": PP_ALIGN.CENTER, "d": PP_ALIGN.RIGHT}
_ANCRES = {"h": MSO_ANCHOR.TOP, "m": MSO_ANCHOR.MIDDLE, "b": MSO_ANCHOR.BOTTOM}

_MISE_EN_FORME_RE = re.compile(
    r"\*\*(?P<gras>[^*\n]+)\*\*|__(?P<gras_s>[^_\n]+)__"
    # Ni précédée ni suivie d'un signe : « 3*4 m, soit 2*6 m² » s'écrivait « 34 m, soit 26 m² » (0.94).
    r"|(?<![\w*])\*(?P<italique>[^\s*](?:[^*\n]*?[^\s*])?)\*(?![\w*])"
    r"|(?<!\w)_(?P<italique_s>\S(?:[^_\n]*?\S)?)_(?!\w)"
    r"|~~(?P<barre>\S(?:[^~\n]*?\S)?)~~"
    r"|`(?P<code>[^`\n]+)`|\[(?P<lien>[^\]\n]+)\]\((?P<url>https?://[^\s)]+)\)"
    # Cinquième vague (Karim, Mistral ; Camille, Kimi, 08/12) : une adresse
    # écrite en clair restait du texte (0 lien dans le fichier). Elle devient
    # un lien vers elle-même ; la ponctuation qui la suit n'en fait pas partie.
    r"|(?P<url_nue>https?://[^\s<>()\[\]«»\"]*[^\s<>()\[\]«»\".,;:!?'])"
)


def couleur(hexa: str) -> RGBColor:
    teinte: RGBColor = RGBColor.from_string(hexa.lstrip("#").upper())
    return teinte


def ecrire_texte_formate(paragraphe: Any, texte: str, adresses_nues: bool = False, lien: str = "22D3EE") -> None:
    """Convertit les marques usuelles en styles et liens PowerPoint.

    `adresses_nues` : une adresse « https://… » écrite en clair devient un
    lien (corps des diapositives). Pas sur la couverture : centrée, une
    longue adresse en lien sort de sa zone au rendu LibreOffice (vu le 08/12).
    """
    paragraphe.clear()
    texte = montants_insecables(texte)
    debut = 0
    for occurrence in _MISE_EN_FORME_RE.finditer(texte):
        if occurrence.group("url_nue") is not None and not adresses_nues:
            continue
        if occurrence.start() > debut:
            paragraphe.add_run().text = texte[debut:occurrence.start()]
        run = paragraphe.add_run()
        groupes = occurrence.groupdict()
        run.text = next(groupes[cle] for cle in (
            "gras", "gras_s", "italique", "italique_s", "barre", "code", "lien", "url_nue"
        ) if groupes[cle] is not None)
        if groupes["barre"] is not None:
            run._r.get_or_add_rPr().set("strike", "sngStrike")  # « ~~45 €~~ 35 € » : l'ancien prix, barré
        if groupes["gras"] is not None or groupes["gras_s"] is not None:
            run.font.bold = True
        if groupes["italique"] is not None or groupes["italique_s"] is not None:
            run.font.italic = True
        if groupes["url"] is not None or groupes["url_nue"] is not None:
            run.hyperlink.address = groupes["url"] or groupes["url_nue"]
            # Relance 0.91 : le bleu des liens par défaut est illisible sur un
            # fond sombre ; l'accent de la palette.
            run.font.color.rgb = couleur(lien)
        debut = occurrence.end()
    if debut < len(texte):
        paragraphe.add_run().text = texte[debut:]


def lignes_estimees(texte: str, taille: float, chasse: float, largeur_pt: float) -> int:
    par_ligne = max(1, int(largeur_pt / (taille * chasse)))
    return sum(max(1, math.ceil(len(morceau) / par_ligne)) for morceau in texte.split("\n"))


def _lignes_de_mots(texte: str, taille: float, chasse: float, largeur_pt: float) -> int:
    """Lignes d'un texte coupé entre ses mots, comme PowerPoint."""
    par_ligne = max(1, int(largeur_pt / (taille * chasse)))
    lignes, courante = 1, 0
    for mot in texte.split():
        if courante and courante + 1 + len(mot) > par_ligne:
            lignes, courante = lignes + 1, len(mot)
        else:
            courante += len(mot) + (1 if courante else 0)
        lignes += max(0, (courante - 1) // par_ligne)
    return lignes


def taille_qui_tient(
    texte: str, largeur: float, hauteur: float, tailles: tuple[int, ...], chasse: float = 0.55, interligne: float = 1.25,
) -> int:
    """La plus grande taille dont le texte tient dans la zone (en pouces),
    sans couper un mot en deux."""
    plus_long = max((len(mot) for mot in texte.split()), default=1)
    for taille in tailles:
        if plus_long * taille * chasse > largeur * 72:
            continue
        lignes = sum(_lignes_de_mots(m, taille, chasse, largeur * 72) for m in texte.split("\n"))
        if lignes * taille * interligne <= hauteur * 72:
            return taille
    return tailles[-1]


class Toile:
    """Une diapositive en cours de dessin, avec sa palette."""

    def __init__(self, slide: Any, palette: Palette) -> None:
        self.slide, self.p = slide, palette

    def fond(self, teinte: str | None = None) -> None:
        remplissage = self.slide.background.fill
        remplissage.solid()
        remplissage.fore_color.rgb = couleur(teinte or self.p.fond)

    def bloc(self, x: float, y: float, large: float, haut: float, teinte: str, *, rond: bool = False) -> Any:
        forme = self.slide.shapes.add_shape(
            MSO_SHAPE.OVAL if rond else MSO_SHAPE.RECTANGLE, Inches(x), Inches(y), Inches(large), Inches(haut))
        forme.fill.solid()
        forme.fill.fore_color.rgb = couleur(teinte)
        forme.line.fill.background()
        forme.shadow.inherit = False
        # Le style de forme du thème pose une ombre que LibreOffice et les
        # anciens PowerPoint redessinent : les aplats restent des aplats.
        style = forme._element.find(qn("p:style"))
        if style is not None:
            forme._element.remove(style)
        return forme

    def texte(
        self, x: float, y: float, large: float, haut: float, texte: str, taille: float, *, gras: bool = False,
        teinte: str | None = None, titre: bool = False, aligne: str = "g", ancre: str = "h", interligne: float | None = None,
        liens: bool = False,
    ) -> Any:
        zone = self.slide.shapes.add_textbox(Inches(x), Inches(y), Inches(large), Inches(haut))
        cadre = zone.text_frame
        cadre.word_wrap = True
        cadre.auto_size = MSO_AUTO_SIZE.NONE
        cadre.margin_left = cadre.margin_right = cadre.margin_top = cadre.margin_bottom = 0
        cadre.vertical_anchor = _ANCRES[ancre]
        for rang, ligne in enumerate(texte.split("\n")):
            paragraphe = cadre.add_paragraph() if rang else cadre.paragraphs[0]
            ecrire_texte_formate(paragraphe, ligne, adresses_nues=liens, lien=self.p.accent_texte)
            paragraphe.font.name = self.p.police_titre if titre else self.p.police_corps
            paragraphe.font.size = Pt(taille)
            paragraphe.font.bold = gras or None
            paragraphe.font.color.rgb = couleur(teinte or self.p.texte)
            paragraphe.alignment = _ALIGNEMENTS[aligne]
            if interligne:
                paragraphe.line_spacing = interligne
        return zone

    def trait(self, x: float, y: float, large: float, epais: float = 0.05) -> None:
        """Un trait d'accent. Une ligne, pas un rectangle : rien à remplir."""
        ligne = self.slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x), Inches(y), Inches(x + large), Inches(y))
        ligne.line.color.rgb = couleur(self.p.accent)
        ligne.line.width = Inches(epais)


# --- Décor des modèles de diapositive ----------------------------------------------------


_ESPACES = 'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"'


def _ajouter_au_modele(modele: Any, corps: str) -> None:
    from lxml import etree

    modele.shapes._spTree.append(etree.fromstring(f"<p:sp {_ESPACES}>{corps}</p:sp>"))


def preparer_les_modeles(prs: Any, palette: Palette) -> None:
    """Le bandeau de couverture et le numéro de page vivent dans les modèles
    (« Diapositive de titre », « Titre seul »), pas sur chaque diapositive :
    déplacer ou ajouter une diapositive garde des numéros justes."""
    large, haut = int(prs.slide_width), int(prs.slide_height)
    couverture, contenu = prs.slide_layouts[0], prs.slide_layouts[5]
    for modele in (couverture, contenu):
        for forme in list(modele.placeholders):
            if forme.placeholder_format.type in (PP_PLACEHOLDER.DATE, PP_PLACEHOLDER.FOOTER, PP_PLACEHOLDER.SLIDE_NUMBER):
                forme._element.getparent().remove(forme._element)
    bande = int(Inches(0.3))
    _ajouter_au_modele(couverture, (
        '<p:nvSpPr><p:cNvPr id="90" name="Bandeau"/><p:cNvSpPr/><p:nvPr userDrawn="1"/></p:nvSpPr>'
        f'<p:spPr><a:xfrm><a:off x="0" y="{haut - bande}"/><a:ext cx="{large}" cy="{bande}"/></a:xfrm>'
        f'<a:prstGeom prst="rect"><a:avLst/></a:prstGeom><a:solidFill><a:srgbClr val="{palette.accent}"/></a:solidFill>'
        '<a:ln><a:noFill/></a:ln></p:spPr>'
        '<p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:endParaRPr lang="fr-FR"/></a:p></p:txBody>'
    ))
    _ajouter_au_modele(contenu, (
        '<p:nvSpPr><p:cNvPr id="91" name="Numéro de page"/><p:cNvSpPr txBox="1"/><p:nvPr userDrawn="1"/></p:nvSpPr>'
        f'<p:spPr><a:xfrm><a:off x="{int(Inches(11.6))}" y="{int(Inches(6.95))}"/><a:ext cx="{int(Inches(0.983))}" cy="{int(Inches(0.32))}"/></a:xfrm>'
        '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom><a:noFill/></p:spPr>'
        '<p:txBody><a:bodyPr lIns="0" rIns="0" tIns="0" bIns="0"/><a:lstStyle/><a:p><a:pPr algn="r"/>'
        f'<a:fld id="{{B6F15528-21DE-4FAA-801E-634DDDAF4B2B}}" type="slidenum"><a:rPr lang="fr-FR" sz="1100">'
        f'<a:solidFill><a:srgbClr val="{palette.doux}"/></a:solidFill></a:rPr><a:t>‹N°›</a:t></a:fld></a:p></p:txBody>'
    ))


# --- Corps d'une diapositive ----------------------------------------------------------


def poser_puce(paragraphe: Any, taille: float, teinte: str) -> None:
    """Une vraie puce, avec son retrait : le texte s'aligne sous lui-même."""
    proprietes = paragraphe._p.get_or_add_pPr()
    retrait = int(taille * 0.95 * 12700)
    proprietes.set("marL", str(retrait))
    proprietes.set("indent", str(-retrait))
    for nom in ("a:buClr", "a:buFont", "a:buChar", "a:buNone"):
        for ancien in proprietes.findall(qn(nom)):
            proprietes.remove(ancien)
    from lxml import etree

    puce = etree.SubElement(proprietes, qn("a:buClr"))
    etree.SubElement(puce, qn("a:srgbClr")).set("val", teinte.upper())
    etree.SubElement(proprietes, qn("a:buFont")).set("typeface", "Arial")
    etree.SubElement(proprietes, qn("a:buChar")).set("char", "•")


def _notes(toile: Toile, notes: list[str], haut: float, *, gauche: float = GAUCHE, largeur: float = LARGEUR,
           bas: float = BAS_UTILE, tailles: tuple[int, ...] = (20, 18, 16, 14, 12)) -> None:
    """Les points qui accompagnent une composition, à la taille qui tient."""
    if not notes:
        return
    hauteur = max(0.4, bas - haut)
    textes = [sans_marques(n) for n in notes]
    for taille in tailles:
        lignes = sum(_lignes_de_mots(t, taille, 0.55, (largeur - 0.3) * 72) for t in textes)
        if (lignes * taille * 1.25 + (len(notes) - 1) * taille * 0.6) <= hauteur * 72:
            break
    zone = toile.texte(gauche, haut, largeur, hauteur, "\n".join(notes), taille, liens=True)
    for rang, paragraphe in enumerate(zone.text_frame.paragraphs):
        paragraphe.space_before = Pt(0 if rang == 0 else taille * 0.6)
        if len(notes) > 1:
            poser_puce(paragraphe, taille, toile.p.accent)


_NOMBRE_PUIS_MOTS_RE = re.compile(r"^((?:[+\-−–~≈]\s?)?\d[\d\s\u00a0\u202f]*(?:[.,]\d+)?)\s+([^\W\d_].{3,})$")


def _nombre_seul(valeur: str, libelle: str) -> tuple[str, str]:
    """(« 140 clients/jour », « Du mardi au vendredi ») -> (« 140 »,
    « clients/jour, du mardi au vendredi »). « 7 ans » reste entier."""
    trouve = _NOMBRE_PUIS_MOTS_RE.match(valeur.strip())
    if not trouve:
        return valeur, libelle
    premier = libelle.split(" ")[0].lower() if libelle else ""
    if premier in ("du", "de", "des", "le", "la", "les", "un", "une", "contre", "soit", "par", "pour", "en", "au", "sur", "dès", "dont"):
        libelle = libelle[0].lower() + libelle[1:]
    return trouve[1].strip(), f"{trouve[2]}, {libelle}" if libelle else trouve[2]


def _chiffres(toile: Toile, c: Composition, haut: float) -> None:
    p, n = toile.p, len(c.elements)
    if n == 1:
        valeur, libelle = c.elements[0]
        large = 6.2 if c.notes else LARGEUR
        taille = taille_qui_tient(valeur, large, 1.7, (96, 88, 80, 72, 60, 48, 40, 32), 0.62)
        toile.texte(GAUCHE, haut + 0.5, large, 1.75, valeur, taille, gras=True, teinte=p.accent_texte, titre=True, ancre="b")
        toile.texte(GAUCHE, haut + 2.4, large, 1.1, libelle[:1].upper() + libelle[1:],
                    taille_qui_tient(libelle, large, 1.1, (24, 22, 20, 18, 16, 14)))
        if c.notes:
            toile.bloc(7.45, haut + 0.55, 0.05, 2.9, p.accent)
            _notes(toile, c.notes, haut + 0.7, gauche=7.8, largeur=4.78, tailles=(22, 20, 18, 16, 14, 12))
        return
    # Quatre chiffres en deux rangs de deux : ils restent grands.
    rangs = [c.elements] if n <= 3 else [c.elements[:2], c.elements[2:]] if n == 4 else [c.elements[:3], c.elements[3:]]
    place = BAS_UTILE - haut - (0.35 + 0.42 * len(c.notes) if c.notes else 0)
    hauteur = min(2.7 if len(rangs) == 1 else 2.05, (place - 0.3 * (len(rangs) - 1)) / len(rangs))
    # Une seule taille de chiffre pour toutes les cartes de la diapositive.
    ecart = 0.35
    plus_etroite = (LARGEUR - ecart * (max(len(r) for r in rangs) - 1)) / max(len(r) for r in rangs) - 0.6
    # Un chiffre ne se coupe pas en deux lignes : « 826 €/mois ».
    def commune(elements: list[tuple[str, str]]) -> int:
        return min(next((t for t in (54, 48, 44, 40, 36, 32, 28, 24, 20) if len(v) * t * 0.6 <= plus_etroite * 72), 18)
                   for v, _ in elements)

    elements = c.elements
    taille = commune(elements)
    if taille < 40:
        # « 140 clients/jour » ne rapetisse pas « 9 € » : le nombre en grand,
        # ce qu'il compte dans le libellé.
        elements = [_nombre_seul(v, lb) for v, lb in elements]
        taille = commune(elements)
        rangs = [elements[sum(len(r) for r in rangs[:i]):][:len(rang)] for i, rang in enumerate(rangs)]
    taille_libelle = min(taille_qui_tient(lb, plus_etroite, hauteur * 0.42, (20, 18, 16, 14, 12)) for _, lb in elements)
    if not c.notes:
        # Le bloc descend un peu quand rien ne le suit.
        haut += (BAS_UTILE - haut - hauteur * len(rangs) - 0.3 * (len(rangs) - 1)) * 0.3
    y = haut
    for rang in rangs:
        largeur = (LARGEUR - ecart * (len(rang) - 1)) / len(rang)
        for i, (valeur, libelle) in enumerate(rang):
            x = GAUCHE + i * (largeur + ecart)
            toile.bloc(x, y, largeur, hauteur, p.surface)
            toile.bloc(x, y, 0.07, hauteur, p.accent)
            fond_carte = p.surface
            toile.texte(x + 0.35, y + hauteur * 0.08, largeur - 0.55, hauteur * 0.44, valeur, taille, gras=True,
                        teinte=lisible_sur(p.accent, fond_carte), titre=True, ancre="b")
            toile.texte(x + 0.35, y + hauteur * 0.55, largeur - 0.55, hauteur * 0.42,
                        libelle[:1].upper() + libelle[1:], taille_libelle)
        y += hauteur + 0.3
    _notes(toile, c.notes, y + 0.1)


def _tableau(toile: Toile, c: Composition, haut: float) -> None:
    p = toile.p
    lignes, colonnes = len(c.tableau), len(c.tableau[0])
    place = BAS_UTILE - haut - (0.3 + 0.42 * len(c.notes) if c.notes else 0)
    taille = 18 if lignes <= 7 else 16 if lignes <= 9 else 14 if lignes <= 12 else 12
    poids = [max(4, min(34, max(len(ligne[j]) for ligne in c.tableau))) for j in range(colonnes)]
    # 0.94 : « Dimanc/he », « Bernadett/e » : un tableau large se resserre avant de couper un mot.
    marge = 0.12 if largeur_du_tableau(c.tableau, 12, 0.12) <= LARGEUR else 0.05
    while taille > 9 and largeur_du_tableau(c.tableau, taille, marge) > LARGEUR:
        taille -= 1
    largeur_totale = min(LARGEUR, max(7.0, largeur_du_tableau(c.tableau, taille, marge), sum(poids) * taille * 0.62 / 72 + 0.35 * colonnes))
    largeurs = [largeur_totale * x / sum(poids) for x in poids]
    minimums = [n * taille * 0.62 / 72 + 2 * marge for n in insecables(c.tableau)]
    if any(large < mini for large, mini in zip(largeurs, minimums, strict=True)):
        reste = max(0.0, largeur_totale - sum(minimums))
        largeurs = [largeur_totale / (sum(minimums) + reste) * (mini + reste * x / sum(poids)) for mini, x in zip(minimums, poids, strict=True)]
    while taille > 11:
        haut_ligne = taille * 2.05 / 72
        rangs = sum(max(_lignes_de_mots(v, taille, 0.55, (largeurs[j] - 0.25) * 72) for j, v in enumerate(ligne))
                    for ligne in c.tableau)
        if haut_ligne * lignes + (rangs - lignes) * taille * 1.2 / 72 <= place:
            break
        taille -= 1
    haut_ligne = min(0.62, max(taille * 2.05 / 72, min(place / lignes, 0.55)))
    forme = toile.slide.shapes.add_table(
        lignes, colonnes, Inches(GAUCHE), Inches(haut), Inches(largeur_totale), Inches(haut_ligne * lignes))
    table = forme.table
    proprietes = table._tbl.tblPr
    for attribut in ("bandRow", "firstRow"):
        proprietes.set(attribut, "0")
    style = proprietes.find(qn("a:tableStyleId"))
    if style is not None:
        style.text = "{2D5ABB26-0587-4C30-8999-92F81FD0307C}"  # aucun style, aucune grille
    for j, large in enumerate(largeurs):
        table.columns[j].width = Inches(large)
    numerique = [all(nombre_lu(ligne[j]) is not None and re.match(r"^[\s+\-−~≈]*\d", ligne[j]) for ligne in c.tableau[1:] if ligne[j].strip())
                 and any(ligne[j].strip() for ligne in c.tableau[1:]) for j in range(colonnes)]
    encre_entete = "FFFFFF" if contraste("FFFFFF", p.accent) >= contraste("111111", p.accent) else "111111"
    fond_entete = p.accent if contraste(encre_entete, p.accent) >= 4.5 else p.accent_texte
    if contraste(encre_entete, fond_entete) < 4.5:
        encre_entete = "FFFFFF" if contraste("FFFFFF", fond_entete) >= 4.5 else "111111"
    for i, ligne in enumerate(c.tableau):
        table.rows[i].height = Inches(haut_ligne)
        total = i > 0 and bool(re.match(r"^\s*(?:sous-)?total", ligne[0], re.IGNORECASE))
        for j, valeur in enumerate(ligne):
            cellule = table.cell(i, j)
            cellule.vertical_anchor = MSO_ANCHOR.MIDDLE
            cellule.margin_left = cellule.margin_right = Inches(marge)
            cellule.margin_top = cellule.margin_bottom = Inches(0.03)
            cellule.fill.solid()
            cellule.fill.fore_color.rgb = couleur(
                fond_entete if i == 0 else melange(p.surface, p.accent, 0.12) if total else p.surface if i % 2 == 0 else p.fond)
            paragraphe = cellule.text_frame.paragraphs[0]
            cellule.text_frame.word_wrap = True
            paragraphe.add_run().text = valeur
            paragraphe.font.size = Pt(taille)
            paragraphe.font.name = p.police_corps
            paragraphe.font.bold = i == 0 or total
            paragraphe.font.color.rgb = couleur(encre_entete if i == 0 else p.texte)
            paragraphe.alignment = PP_ALIGN.RIGHT if numerique[j] else PP_ALIGN.LEFT
    _notes(toile, c.notes, haut + haut_ligne * lignes + 0.3)


_GENRES_DE_GRAPHIQUE = {
    "barres": XL_CHART_TYPE.COLUMN_CLUSTERED, "barres horizontales": XL_CHART_TYPE.BAR_CLUSTERED,
    "courbe": XL_CHART_TYPE.LINE_MARKERS, "secteurs": XL_CHART_TYPE.DOUGHNUT,
}


def _format_de_l_etiquette(etiquette: Any, format_nombre: str) -> None:
    """« 38 % » et non « 38 » : une étiquette propre à une part ne reprend pas
    le format de la série, python-pptx ne sait pas le poser."""
    from lxml import etree

    element = etiquette._get_or_add_dLbl()
    if element.find(qn("c:numFmt")) is None:
        nombre = etree.Element(qn("c:numFmt"))
        nombre.set("formatCode", format_nombre)
        nombre.set("sourceLinked", "0")
        avant = next((e for e in element if e.tag in (qn("c:spPr"), qn("c:txPr"), qn("c:dLblPos"), qn("c:showLegendKey"))), None)
        if avant is None:
            element.append(nombre)
        else:
            avant.addprevious(nombre)


def _petites_parts_sur_le_cote(trace: Any, valeurs: list[float]) -> None:
    """Le camembert tourne pour poser sa plus petite part à trois heures : les
    chiffres voisins s'y empilent au lieu de se recouvrir en haut du disque."""
    total = sum(valeurs)
    if not total:
        return
    rang = valeurs.index(min(valeurs))
    milieu = 360 * (sum(valeurs[:rang]) + valeurs[rang] / 2) / total
    angle = trace._element.find(qn("c:firstSliceAng"))
    if angle is None:
        angle = trace._element.makeelement(qn("c:firstSliceAng"), {})
        trace._element.append(angle)
    angle.set("val", str(round(90 - milieu) % 360))


def _graphique(toile: Toile, c: Composition, haut: float) -> None:
    p = toile.p
    donnees = CategoryChartData()
    donnees.categories = c.categories
    for nom, valeurs in c.series:
        donnees.add_series(nom, valeurs)
    a_cote = bool(c.notes)
    largeur = 7.6 if a_cote else LARGEUR if c.graphique != "secteurs" else 9.0
    # Au-delà de six parts, les chiffres se chevauchaient sur l'anneau : un camembert plein les pose autour.
    autour = c.graphique == "secteurs" and len(c.categories) > 6
    cadre = toile.slide.shapes.add_chart(
        XL_CHART_TYPE.PIE if autour else _GENRES_DE_GRAPHIQUE[c.graphique], Inches(GAUCHE), Inches(haut - 0.1), Inches(largeur), Inches(BAS_UTILE - haut + 0.1), donnees)
    graphe = cadre.chart
    graphe.has_title = False
    graphe.font.name = p.police_corps
    graphe.font.size = Pt(14)
    graphe.font.color.rgb = couleur(p.texte)
    trace = graphe.plots[0]
    secteurs = c.graphique == "secteurs"
    graphe.has_legend = secteurs or len(c.series) > 1
    if graphe.has_legend:
        graphe.legend.position = XL_LEGEND_POSITION.RIGHT if secteurs else XL_LEGEND_POSITION.BOTTOM
        graphe.legend.include_in_layout = False
        graphe.legend.font.size = Pt((20 if len(c.categories) <= 6 else 16) if secteurs else 16)
        graphe.legend.font.color.rgb = couleur(p.texte)
    if secteurs or len(c.series) * len(c.categories) <= 14:
        trace.has_data_labels = True
        etiquettes = trace.data_labels
        etiquettes.number_format = c.format_nombre
        etiquettes.number_format_is_linked = False
        etiquettes.font.size = Pt(16 if len(c.categories) <= 6 else 13)
        etiquettes.font.bold = True
        etiquettes.font.color.rgb = couleur(p.texte)
        etiquettes.show_value = True
        if not secteurs:
            etiquettes.position = XL_LABEL_POSITION.ABOVE if c.graphique == "courbe" else XL_LABEL_POSITION.OUTSIDE_END
    if autour:
        _petites_parts_sur_le_cote(trace, [abs(v or 0) for v in c.series[0][1]])
    if secteurs:
        teintes = p.suite(len(c.categories))
        for i, teinte in enumerate(teintes):
            point = trace.series[0].points[i]
            point.format.fill.solid()
            point.format.fill.fore_color.rgb = couleur(teinte)
            point.format.line.color.rgb = couleur(p.fond)
            # L'étiquette se lit sur sa part, pas sur le fond.
            etiquette = point.data_label
            etiquette.font.size = Pt(12 if autour else 16)
            etiquette.font.bold = True
            _format_de_l_etiquette(etiquette, c.format_nombre)
            if autour:
                etiquette.position = XL_LABEL_POSITION.OUTSIDE_END
                etiquette.font.color.rgb = couleur(p.texte)
            else:
                etiquette.font.color.rgb = couleur("FFFFFF" if contraste("FFFFFF", teinte) >= contraste("111111", teinte) else "111111")
    else:
        valeurs, categories = graphe.value_axis, graphe.category_axis
        valeurs.has_major_gridlines = not trace.has_data_labels
        valeurs.visible = not trace.has_data_labels
        valeurs.tick_labels.number_format = c.format_nombre
        valeurs.tick_labels.number_format_is_linked = False
        if valeurs.has_major_gridlines:
            valeurs.major_gridlines.format.line.color.rgb = couleur(p.filet)
        if c.graphique != "courbe" and all(v >= 0 for _, serie in c.series for v in serie):
            valeurs.minimum_scale = 0
        categories.format.line.color.rgb = couleur(p.filet)
        categories.tick_labels.font.size = Pt(16 if len(c.categories) <= 8 else 12)
        for serie, teinte in zip(trace.series, p.suite(len(c.series)), strict=True):
            if c.graphique == "courbe":
                serie.format.line.color.rgb = couleur(teinte)
                serie.format.line.width = Pt(3)
                serie.smooth = False
                serie.marker.format.fill.solid()
                serie.marker.format.fill.fore_color.rgb = couleur(teinte)
                serie.marker.format.line.color.rgb = couleur(teinte)
            else:
                serie.format.fill.solid()
                serie.format.fill.fore_color.rgb = couleur(teinte)
        if c.graphique != "courbe":
            trace.gap_width = 60 if len(c.series) == 1 else 90
    _notes(toile, c.notes, haut + 0.4, gauche=GAUCHE + largeur + 0.35, largeur=LARGEUR - largeur - 0.35)


def _etapes(toile: Toile, c: Composition, haut: float) -> None:
    """Repère à gauche, texte à droite, un filet entre deux lignes."""
    p, n = toile.p, len(c.elements)
    chiffres = all(re.fullmatch(r"\d{1,2}", repere) for repere, _ in c.elements)
    colonne = 0.75 if chiffres else min(3.4, max(1.6, max(len(r) for r, _ in c.elements) * 20 * 0.6 / 72 + 0.25))
    pas = min(1.15, (BAS_UTILE - haut) / n)
    haut += (BAS_UTILE - haut - pas * n) * 0.25
    corps = LARGEUR - colonne - 0.25
    taille = min(taille_qui_tient(sans_marques(t), corps, pas - 0.2, (24, 22, 20, 18, 16, 14, 12)) for _, t in c.elements)
    repere_pt = min(taille, *(taille_qui_tient(r, colonne - 0.1, pas - 0.2, (22, 20, 18, 16, 14, 12), 0.6) for r, _ in c.elements))
    for i, (repere, texte) in enumerate(c.elements):
        y = haut + i * pas
        if chiffres:
            cote = min(0.55, pas - 0.15)
            pastille = toile.bloc(GAUCHE, y + (pas - cote) / 2 - 0.05, cote, cote, p.accent, rond=True)
            encre = "FFFFFF" if contraste("FFFFFF", p.accent) >= 3 else "111111"
            cadre = pastille.text_frame
            cadre.margin_left = cadre.margin_right = cadre.margin_top = cadre.margin_bottom = 0
            cadre.vertical_anchor = MSO_ANCHOR.MIDDLE
            cadre.word_wrap = False
            paragraphe = cadre.paragraphs[0]
            paragraphe.add_run().text = repere
            paragraphe.alignment = PP_ALIGN.CENTER
            paragraphe.font.size, paragraphe.font.bold = Pt(16), True
            paragraphe.font.name = p.police_corps
            paragraphe.font.color.rgb = couleur(encre)
        else:
            toile.texte(GAUCHE, y, colonne, pas - 0.1, repere[:1].upper() + repere[1:], repere_pt, gras=True, teinte=p.accent_texte,
                        titre=True, ancre="m")
        toile.texte(GAUCHE + colonne + 0.25, y, corps, pas - 0.1, texte, taille, ancre="m", liens=True)
        if i < n - 1:
            toile.bloc(GAUCHE, y + pas - 0.055, LARGEUR, 0.012, p.filet)


def _cartes(toile: Toile, colonnes: list[tuple[str, list[str]]], haut: float) -> None:
    p, n, ecart = toile.p, len(colonnes), 0.35
    largeur = (LARGEUR - ecart * (n - 1)) / n
    utile = largeur - 0.65
    chef_pt = min(taille_qui_tient(chef, utile, 0.85, (24, 22, 20, 18, 16, 14), 0.6, 1.2) for chef, _ in colonnes)
    lignes_chef = max(_lignes_de_mots(chef, chef_pt, 0.6, utile * 72) for chef, _ in colonnes)
    h_chef = lignes_chef * chef_pt * 1.4 / 72 + 0.05
    place = BAS_UTILE - haut - 0.65 - h_chef - 0.15

    def hauteur_de(corps: list[str], taille: int) -> float:
        retrait = taille * 0.95 / 72 if len(corps) > 1 else 0
        lignes = sum(_lignes_de_mots(sans_marques(t), taille, 0.55, (utile - retrait) * 72) for t in corps)
        return (lignes * taille * 1.3 + (len(corps) - 1) * taille * 0.5) / 72 + 0.05

    # Le titre d'une carte ne s'écrit jamais plus petit que son texte ; « organisationnelles » tient sur sa ligne, sans se couper (passe 11).
    plus_long = max((len(mot) for _, corps in colonnes for t in corps for mot in sans_marques(t).split()), default=1)
    entier = utile * 72 / (0.53 * plus_long)
    taille = next((t for t in (20, 18, 16, 14, 13, 12)
                   if t <= max(chef_pt, 14) and t <= max(entier, 12) and all(hauteur_de(c, t) <= place for _, c in colonnes)), 12)
    h_corps = max(hauteur_de(corps, taille) for _, corps in colonnes)
    hauteur = min(BAS_UTILE - haut, max(2.3, 0.65 + h_chef + 0.15 + h_corps))
    haut += (BAS_UTILE - haut - hauteur) * 0.3
    for i, (chef, corps) in enumerate(colonnes):
        x = GAUCHE + i * (largeur + ecart)
        toile.bloc(x, haut, largeur, hauteur, p.surface)
        toile.bloc(x, haut, largeur, 0.06, p.accent)
        toile.texte(x + 0.325, haut + 0.32, utile, h_chef, chef[:1].upper() + chef[1:], chef_pt, gras=True,
                    teinte=p.titre if getattr(p, "titres_uniformes", False) else lisible_sur(p.accent, p.surface), titre=True)
        zone = toile.texte(x + 0.325, haut + 0.47 + h_chef, utile, max(0.3, hauteur - 0.6 - h_chef),
                           "\n".join(corps), taille)
        if len(corps) > 1:
            for rang, paragraphe in enumerate(zone.text_frame.paragraphs):
                paragraphe.space_before = Pt(taille * 0.5 if rang else 0)
                poser_puce(paragraphe, taille, p.accent)


def _phrase(toile: Toile, c: Composition, haut: float) -> None:
    texte = c.elements[0][0]
    hauteur = min(3.4 if not c.notes else 2.7, BAS_UTILE - haut - 0.4)
    taille = taille_qui_tient(sans_marques(texte), 10.6, hauteur, (40, 36, 32, 28, 26, 24, 22, 20, 18), 0.58, 1.3)
    toile.bloc(GAUCHE, haut + 0.45, 0.07, hauteur, toile.p.accent)
    toile.texte(GAUCHE + 0.45, haut + 0.45, 10.6, hauteur, texte, taille, titre=True, ancre="m")
    _notes(toile, c.notes, haut + 0.45 + hauteur + 0.3, gauche=GAUCHE + 0.45, largeur=10.6, tailles=(22, 20, 18, 16))


def _citation(toile: Toile, c: Composition, haut: float) -> None:
    texte, auteur = c.elements[0]
    p = toile.p
    hauteur = min(2.6, BAS_UTILE - haut - (0.45 * len(c.notes) + 0.4 if c.notes else 0))
    toile.bloc(GAUCHE, haut, LARGEUR, hauteur, p.surface)
    toile.bloc(GAUCHE, haut, 0.08, hauteur, p.accent)
    taille = taille_qui_tient(sans_marques(texte), LARGEUR - 1.1, hauteur - (0.75 if auteur else 0.3), (32, 28, 26, 24, 22, 20, 18, 16, 14), 0.58, 1.3)
    toile.texte(GAUCHE + 0.5, haut + 0.1, LARGEUR - 0.9, hauteur - (0.65 if auteur else 0.2), texte, taille, gras=True, titre=True, ancre="m")
    if auteur:
        toile.texte(GAUCHE + 0.5, haut + hauteur - 0.55, LARGEUR - 0.9, 0.4, auteur, 16, teinte=lisible_sur(p.doux, p.surface))
    _notes(toile, c.notes, haut + hauteur + 0.35)


def dessiner(toile: Toile, composition: Composition, haut: float) -> bool:
    """Dessine la composition sous le titre. Faux pour une liste : le
    générateur garde la sienne, qui sait se couper et porter des liens."""
    if composition.genre == "chiffres":
        _chiffres(toile, composition, haut)
    elif composition.genre == "tableau":
        _tableau(toile, composition, haut)
    elif composition.genre == "graphique":
        _graphique(toile, composition, haut)
    elif composition.genre in ("etapes", "reperes"):
        _etapes(toile, composition, haut)
    elif composition.genre == "cartes":
        _cartes(toile, [(chef, [texte]) for chef, texte in composition.elements], haut)
    elif composition.genre == "colonnes":
        _cartes(toile, composition.colonnes, haut)
    elif composition.genre == "phrase":
        _phrase(toile, composition, haut)
    elif composition.genre == "citation":
        _citation(toile, composition, haut)
    else:
        return False
    return True


__all__ = ["Toile", "couleur", "dessiner", "ecrire_texte_formate", "lignes_estimees", "poser_puce",
           "preparer_les_modeles", "taille_qui_tient"]
