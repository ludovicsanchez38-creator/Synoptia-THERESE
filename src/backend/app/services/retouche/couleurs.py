"""« Mets tout en vert » sur le fichier de la personne : ses couleurs changent, rien d'autre (0.93).

La demande refaisait le document au gabarit de THÉRÈSE : police, logo, en-tête et
graphiques perdus. Ici, le fichier est repris octet pour octet ; seules les valeurs de
couleur écrites dans ses parties XML sont remplacées, thème compris. Chaque teinte passe à
la nouvelle en gardant sa clarté : un titre foncé reste foncé, un fond pâle reste pâle, et
tout ce qui se lisait se lit encore. Le noir, le blanc et les gris ne bougent pas.

Avant de rendre la copie, `verifier` relit les deux fichiers et compare tout ce qui n'est
pas une couleur. Le moindre écart, et la copie n'est pas rendue.
"""

from __future__ import annotations

import colorsys
import re
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from zipfile import BadZipFile, ZipFile

from app.services.retouche.commun import NonRetouchable
from app.services.style_document import (
    COULEURS,
    _ecart,
    _hexa,
    _rvb,
    contraste,
    est_sombre,
    luminance,
)

#: En dessous, une couleur se lit grise : elle reste comme elle est.
_GRIS = 0.12
#: En dessous, personne ne voit que la couleur a changé.
_IMPERCEPTIBLE = 0.02
#: Les trois styles « Satisfaisant », « Insatisfaisant », « Neutre » d'Excel disent un état.
_ETATS_D_EXCEL = frozenset({"FFC7CE", "9C0006", "C6EFCE", "006100", "FFEB9C", "9C6500", "9C5700"})

_HEX = r"([0-9A-Fa-f]{6})"
#: Les endroits où un format écrit une couleur : (avant, la couleur, après).
_DESSIN = (re.compile(rf'(<(?:\w+:)?srgbClr\b[^>]*?\b(?:\w+:)?val="){_HEX}(")'),
           re.compile(rf'(\b(?:fillcolor|strokecolor|color2)="#){_HEX}()'))
_WORD = (re.compile(rf'(<w:color\b[^>]*?\bw:val="){_HEX}(")'), re.compile(rf'(\bw:(?:fill|color)="){_HEX}(")'))
_EXCEL = (re.compile(rf'(<(?:color|fgColor|bgColor|rgbColor|tabColor)\b[^>]*?\brgb="[0-9A-Fa-f]{{2}}){_HEX}(")'),)
_INDEXEE_RE = re.compile(r'(<(?:fgColor|bgColor|color|tabColor)\b[^>]*?\b)indexed="(\d+)"')
_THEME_RE = re.compile(r"<a:clrScheme\b.*?</a:clrScheme>", re.DOTALL)
#: Les règles « si la case vaut… » portent un sens : leurs couleurs ne changent pas.
#: La palette numérotée, elle, n'est qu'un catalogue : les cases qui s'en servent sont réécrites une à une.
_REGLES_RE = re.compile(r"<indexedColors>.*?</indexedColors>|<dxfs\b.*?</dxfs>|<conditionalFormatting\b.*?</conditionalFormatting>|<(?:\w+:)?conditionalFormattings\b.*?</(?:\w+:)?conditionalFormattings>",
                        re.DOTALL)
_NOM_DU_THEME = {"accent1": 0, "accent2": 1, "accent3": 2, "accent4": 3, "accent5": 4, "accent6": 5}
#: Rang d'une couleur de thème dans Excel : 0 à 3 pour les clairs et les foncés, 4 à 9 pour les accents.
_RANG_EXCEL_RE = re.compile(r'<(?:color|fgColor|bgColor|tabColor)\b[^>]*?\btheme="([4-9])"')


#: « Les cases à fond jaune se modifient », « les montants en rouge sont à revoir » : la phrase doit rester vraie.
_DITE_DANS_LE_TEXTE_RE = re.compile(
    r"\b(?:fond|en|cases?|cellules?|lignes?|colonnes?|chiffres|montants|surlign[ée]e?s?)\s+(?:en\s+)?(jaune|bleu|rouge|vert|orange|violet|rose)(?:e?s?)\b", re.IGNORECASE)


@dataclass
class Recoloration:
    """Ce qui a changé, pour la carte et le reçu."""

    couples: list[tuple[str, str]] = field(default_factory=list)
    #: Des rouges, oranges et verts qui marquent un état, laissés tels quels.
    etats_gardes: bool = False
    regles_gardees: bool = False
    #: Les couleurs dont le texte parle : « les cases à fond jaune se modifient ».
    nommees_gardees: list[str] = field(default_factory=list)
    images: bool = False
    #: Un document sans couleur : le nombre de titres colorés.
    titres: int = 0
    #: Ce qui était demandé et que le moteur ne sait pas faire : « sauf les titres ».
    avis: list[str] = field(default_factory=list)


# --- Lire et transformer une couleur ---------------------------------------------------------


def _tsl(couleur: str) -> tuple[float, float, float]:
    """Teinte en degrés, saturation, clarté."""
    teinte, clarte, saturation = colorsys.rgb_to_hls(*_rvb(couleur))
    return teinte * 360, saturation, clarte


def _vive(couleur: str) -> bool:
    # Près du noir ou du blanc, la saturation n'a plus de sens : c'est l'écart des composantes qui se voit.
    return _force(couleur) >= 0.035 and _tsl(couleur)[1] >= _GRIS


def _ecart_de_teinte(a: float, b: float) -> float:
    return (a - b + 180) % 360 - 180


def _meme_nom(couleur: str, nommee: str) -> bool:
    """« Le bleu » couvre du turquoise à l'indigo ; du rouge à l'orange, il y a bien moins de chemin."""
    teinte = _tsl(nommee)[0]
    return abs(_ecart_de_teinte(_tsl(couleur)[0], teinte)) <= (18 if teinte < 70 or teinte > 330 else 35)


def _porte_le_nom(couleur: str, nom: str) -> bool:
    """« Les cases jaunes » : la couleur que l'œil appelle ainsi. Un brun a la teinte d'un jaune, personne ne le dit jaune."""
    if nom == "jaune":
        return 38 <= _tsl(couleur)[0] <= 70 and luminance(couleur) >= 0.35 and _force(couleur) >= 0.12
    if nom == "orange":
        return 14 <= _tsl(couleur)[0] <= 42 and luminance(couleur) >= 0.2 and _force(couleur) >= 0.25
    return _meme_nom(couleur, COULEURS[nom])


def _force(couleur: str) -> float:
    """L'écart des composantes : 0 pour un gris, 1 pour un rouge pur. Un bleu très pâle en a peu."""
    composantes = _rvb(couleur)
    return float(max(composantes) - min(composantes))


def _meme_clarte(teinte: float, saturation: float, force: float, vise: float) -> str:
    """La couleur de cette teinte dont la luminance est `vise` : les contrastes du document sont gardés.
    Ni plus saturée que `saturation`, ni plus vive que `force`."""

    def a_la_clarte(clarte: float) -> str:
        retenue = min(saturation, force / max(1e-6, 1 - abs(2 * clarte - 1)))
        return str(_hexa(*colorsys.hls_to_rgb(teinte / 360, clarte, retenue)))

    bas, haut = 0.0, 1.0
    for _ in range(24):
        milieu = (bas + haut) / 2
        if luminance(a_la_clarte(milieu)) < vise:
            bas = milieu
        else:
            haut = milieu
    return a_la_clarte((bas + haut) / 2)


def _accent(emploi: Counter[str], dominante: str) -> str | None:
    """« En bleu marine et doré » sur un document tout en bruns : son filet clair et vif prend la seconde couleur."""
    if any(abs(_ecart_de_teinte(_tsl(c)[0], _tsl(dominante)[0])) > 40 for c in emploi):
        return None
    francs = [c for c in emploi if c != dominante and _force(c) >= 0.35 and contraste(c, dominante) >= 1.8]
    return max(francs, key=_force) if francs else None


def _lisible_avec_le_blanc(couleur: str) -> str:
    """« Un vert plus clair », jusqu'où un titre en blanc posé dessus, ou lui-même sur du blanc, se lit encore."""
    teinte, saturation, clarte = _tsl(couleur)
    while contraste(couleur, "FFFFFF") < 3.0 and clarte > 0.05:
        clarte -= 0.01
        couleur = _hexa(*colorsys.hls_to_rgb(teinte / 360, clarte, saturation))
    return couleur


def _remplacante(cibles: Sequence[str], dominante: str, accent: str | None = None, *, nuance: bool = False) -> Callable[[str], str]:
    """La fonction qui donne à chaque couleur vive sa remplaçante. `nuance` : « un vert plus clair » demande justement une autre clarté."""
    principale = _lisible_avec_le_blanc(cibles[0]) if nuance and contraste(dominante, "FFFFFF") >= 3.0 else cibles[0]
    vives = [c for c in cibles if _vive(c)]
    seconde = next((c for c in cibles[1:] if _vive(c)), None)
    teinte_dominante = _tsl(dominante)[0]
    # La couleur demandée elle-même, là où la dominante servait. Plus foncée, elle se lit toujours ; plus claire, sa clarté
    # doit rester proche : un bleu nuit devenu vert moyen ne laisserait plus lire le texte clair posé dessus.
    plus_foncee = luminance(principale) <= luminance(dominante)
    exacte = nuance or est_sombre(dominante) == est_sombre(principale) and (
        contraste(dominante, principale) <= 1.3 or (plus_foncee and est_sombre(dominante)))

    def donner(couleur: str) -> str:
        if couleur == dominante and exacte:
            return principale
        teinte, saturation, _ = _tsl(couleur)
        ecart = _ecart_de_teinte(teinte, teinte_dominante)
        cible = seconde if seconde and (abs(ecart) > 40 or couleur == accent) else principale
        if not vives:
            return _meme_clarte(0, 0, 0, luminance(couleur))
        teinte_cible, saturation_cible, _ = _tsl(cible)
        # Deux séries d'un graphique restent deux teintes voisines, pas une seule.
        glisse = 0.0 if cible is seconde else max(-26.0, min(26.0, ecart * 0.15))
        clarte = luminance(couleur)
        # Un surligneur jaune vif resterait à peine teinté : les couleurs claires gardent leur force.
        retenue = saturation if clarte > 0.6 else min(saturation, max(0.25, 1.25 * saturation_cible))
        return _meme_clarte((teinte_cible + glisse) % 360, retenue, _force(couleur), clarte)

    return donner


def _famille_d_etat(couleur: str) -> str | None:
    """« rouge », « orange » ou « vert » d'un feu tricolore."""
    teinte, saturation, _ = _tsl(couleur)
    if saturation < 0.4:
        return None
    return "rouge" if teinte >= 345 or teinte < 16 else "orange" if teinte < 56 else "vert" if 75 <= teinte < 165 else None


#: Un fond pris dans la palette du ruban : « Or, Accent 4, plus clair 60 % ».
_FOND_DU_THEME_RE = re.compile(r'<fgColor\b(?=[^>]*?\btheme="([4-9])")(?:(?=[^>]*?\btint="(-?[\d.Ee-]+)"))?[^>]*?/>')


def _nuance_du_theme(trouve: re.Match[str], accents: Sequence[str]) -> str:
    """La couleur que montre Excel pour cet accent et cette nuance."""
    rang, nuance = int(trouve[1]) - 4, float(trouve[2] or 0)
    if rang >= len(accents):
        return ""
    teinte, clarte, saturation = colorsys.rgb_to_hls(*_rvb(accents[rang]))
    clarte = clarte * (1 + nuance) if nuance < 0 else clarte + (1 - clarte) * nuance
    return str(_hexa(*colorsys.hls_to_rgb(teinte, clarte, saturation)))


def _couleurs_des_etats(parties: dict[str, str], accents: Sequence[str]) -> set[str]:
    """Classeur : les fonds pâles d'une colonne « État », vert ici, orange ou rouge là, et nulle part ailleurs dans la feuille.
    « Rupture » en vert parce que tout le classeur devait l'être tromperait plus qu'un fond resté orange."""
    styles = parties.get("xl/styles.xml", "")
    fonds = [m[1][-6:].upper() if (m := re.search(r'<fgColor\b[^>]*?\brgb="([0-9A-Fa-f]{8})"', f))
             else _nuance_du_theme(t, accents) if (t := _FOND_DU_THEME_RE.search(f)) else ""
             for f in re.findall(r"<fill\b[^>]*/>|<fill\b.*?</fill>", styles, re.DOTALL)]
    formats = re.search(r"<cellXfs\b.*?</cellXfs>", styles, re.DOTALL)
    du_style = [fonds[int(m)] if int(m) < len(fonds) else "" for m in re.findall(r'<xf\b[^>]*?\bfillId="(\d+)"', formats[0])] if formats else []
    etats: set[str] = set()
    for nom, texte in parties.items():
        if not nom.startswith("xl/worksheets/sheet"):
            continue
        colonnes: dict[str, set[str]] = {}
        for colonne, rang in re.findall(r'<c r="([A-Z]+)\d+"[^>]*?\bs="(\d+)"', texte):
            if (style := int(rang)) < len(du_style) and du_style[style]:
                colonnes.setdefault(colonne, set()).add(du_style[style])
        portees = Counter(c for vues in colonnes.values() for c in vues)
        for vues in colonnes.values():
            propres = {c for c in vues if portees[c] == 1 and _vive(c) and _famille_d_etat(c)}
            if len({_famille_d_etat(c) for c in propres}) > 1:
                etats |= propres
    return etats


# --- Les parties du fichier --------------------------------------------------------------------


def _motifs(fmt: str, nom: str) -> tuple[re.Pattern[str], ...]:
    if not nom.endswith((".xml", ".vml")) or nom.startswith(("docProps/", "customXml/", "[Content")) or "/_rels/" in nom:
        return ()
    if fmt == "docx" and nom.startswith("word/"):
        return (*_WORD, *_DESSIN)
    if fmt == "xlsx" and nom.startswith("xl/"):
        if nom.endswith(".vml"):
            return ()  # Le jaune pâle des commentaires est celui d'Excel, pas celui du classeur.
        return _DESSIN if nom.startswith(("xl/drawings/", "xl/charts/", "xl/theme/", "xl/diagrams/")) else _EXCEL
    if fmt == "pptx" and nom.startswith("ppt/"):
        return _DESSIN
    return ()


def _blocs_de_tableau(fmt: str, texte: str) -> list[tuple[int, int]]:
    """« Mets les tableaux en vert » : le début et la fin de chaque tableau, ceux qu'il contient compris."""
    ouvre, ferme = ("<w:tbl>", "</w:tbl>") if fmt == "docx" else ("<a:tbl>", "</a:tbl>")
    rendus, profondeur, debut = [], 0, 0
    for m in re.finditer(f"{ouvre}|{ferme}", texte):
        if m[0] == ouvre:
            debut, profondeur = (m.start() if profondeur == 0 else debut), profondeur + 1
        elif profondeur:
            profondeur -= 1
            if not profondeur:
                rendus.append((debut, m.end()))
    return rendus


def _hors_regles(texte: str) -> str:
    return _REGLES_RE.sub("", texte)


#: Une forme dessinée porte le style par défaut du logiciel, bleu, sous le fond choisi par la personne : ce bleu ne se voit pas.
_FORME_RE = re.compile(r"<(?P<p>p|xdr|wps):(?P<e>sp|wsp|cxnSp)\b.*?</(?P=p):(?P=e)>", re.DOTALL)
_STYLE_DE_FORME_RE = re.compile(r"<(?:p|xdr|wps):style>.*?</(?:p|xdr|wps):style>", re.DOTALL)
_FOND_CHOISI_RE = re.compile(r"<(?:p|xdr|wps):spPr\b(?:(?!</(?:p|xdr|wps):spPr>|<a:ln\b).)*<a:(?:solidFill|noFill|gradFill|blipFill|pattFill)\b", re.DOTALL)


def _ce_qui_se_voit(texte: str) -> str:
    return _FORME_RE.sub(lambda m: _STYLE_DE_FORME_RE.sub("", m[0]) if _FOND_CHOISI_RE.search(m[0]) else m[0], _hors_regles(texte))


def _palette_indexee(styles: str) -> dict[int, str]:
    """Les couleurs numérotées des anciens classeurs : la palette du fichier, sinon celle d'Excel."""
    from openpyxl.styles.colors import COLOR_INDEX

    siennes = re.search(r"<indexedColors>(.*?)</indexedColors>", styles, re.DOTALL)
    valeurs = re.findall(r'\brgb="([0-9A-Fa-f]{6,8})"', siennes[1]) if siennes else [str(v) for v in COLOR_INDEX[:64]]
    return {rang: valeur[-6:].upper() for rang, valeur in enumerate(valeurs)}


def _styles_employes(parties: dict[str, str]) -> str:
    """Word : le code des styles que le texte emploie, et de ceux dont ils héritent. Les autres ne se voient pas."""
    styles = parties.get("word/styles.xml", "")
    blocs = {m[1]: m[0] for m in re.finditer(r'<w:style\b[^>]*?w:styleId="([^"]+)".*?</w:style>', styles, re.DOTALL)}
    a_voir = {m for nom, texte in parties.items() if nom != "word/styles.xml" and "/glossary/" not in nom
              for m in re.findall(r'<w:(?:pStyle|rStyle|tblStyle)\b[^>]*?w:val="([^"]+)"', texte)}
    a_voir |= {i for i, bloc in blocs.items() if 'w:default="1"' in bloc[:200]}
    vus: set[str] = set()
    while a_voir:
        courant = a_voir.pop()
        if courant in blocs and courant not in vus:
            vus.add(courant)
            a_voir |= set(re.findall(r'<w:(?:basedOn|link)\b[^>]*?w:val="([^"]+)"', blocs[courant]))
    return "".join(blocs[i] for i in sorted(vus))


def _emploi(fmt: str, parties: dict[str, str], themes: dict[str, list[str]], indexees: dict[int, str]) -> tuple[Counter[str], Counter[str]]:
    """Les couleurs vives que le document montre : écrites en clair, puis prises au thème."""
    directes: Counter[str] = Counter()
    du_theme: Counter[str] = Counter()
    accents = next(iter(themes.values()), [])
    for nom, texte in parties.items():
        if nom in themes or "/glossary/" in nom or nom == "word/stylesWithEffects.xml":
            continue
        vu = _styles_employes(parties) if nom == "word/styles.xml" else _ce_qui_se_voit(texte)
        # Dans un Word, ce qui est écrit sur le texte passe devant ce que son style prévoyait.
        poids = 4 if fmt == "docx" and nom != "word/styles.xml" else 1
        for motif in _motifs(fmt, nom):
            directes.update([m[2].upper() for m in motif.finditer(vu)] * poids)
        if fmt == "xlsx":
            directes.update(indexees[int(m[2])] for m in _INDEXEE_RE.finditer(vu) if int(m[2]) in indexees)
        rangs = [int(m) - 4 for m in _RANG_EXCEL_RE.findall(vu)] if fmt == "xlsx" else []
        rangs += [_NOM_DU_THEME[m] for m in re.findall(r'(?:\bw:theme(?:Color|Fill)|<(?:\w+:)?schemeClr\b[^>]*?\bval)="(accent[1-6])"', vu)]
        # Séries et tableaux sans couleur écrite prennent le premier accent ; une série déjà colorée ne le montre pas.
        serie_nue = any("srgbClr" not in s for s in re.findall(r"<c:ser>.*?</c:ser>", vu, re.DOTALL))
        if "/tables/table" in nom or (serie_nue and re.search(r"/charts/chart\d*\.xml$", nom)):
            rangs.append(0)
        du_theme.update(accents[r] for r in rangs if r < len(accents))
    return (Counter({c: n for c, n in directes.items() if _vive(c)}), Counter({c: n for c, n in du_theme.items() if _vive(c)}))


def _bandeaux_word(texte: str) -> set[str]:
    """Fonds de cellule portant du texte blanc, quelle que soit la fréquence des filets."""
    fonds = set()
    for case in re.finditer(r"<w:tc\b.*?</w:tc>", texte, re.DOTALL):
        if not re.search(r'<w:color\b[^>]*\bw:val="FFFFFF"', case[0], re.IGNORECASE):
            continue
        if fond := re.search(r'<w:shd\b[^>]*\bw:fill="([0-9A-Fa-f]{6})"', case[0]):
            fonds.add(fond[1].upper())
    return fonds


def _dominante(emploi: Counter[str]) -> str:
    """La couleur la plus employée de la famille de teintes la plus employée. À égalité, la première rencontrée."""
    familles: Counter[int] = Counter()
    for couleur, nombre in emploi.items():
        familles[int(_tsl(couleur)[0] // 30)] += nombre
    famille = familles.most_common(1)[0][0]
    return Counter({c: n for c, n in emploi.items() if int(_tsl(c)[0] // 30) == famille}).most_common(1)[0][0]


# --- Recolorer et vérifier ----------------------------------------------------------------------


def ouvrir(chemin: Path) -> ZipFile:
    try:
        archive = ZipFile(chemin)
    except (BadZipFile, OSError) as exc:
        raise NonRetouchable("il est protégé par un mot de passe, ou abîmé", 1.0) from exc
    if any(n.startswith("_xmlsignatures/") for n in archive.namelist()):
        archive.close()
        raise NonRetouchable("il porte une signature électronique, que le moindre changement annulerait", 1.0)
    return archive


def palette(fmt: str, chemin: Path) -> frozenset[str]:
    """Les couleurs vives que ce fichier montre : deux versions d'un même fichier se distinguent à elles."""
    try:
        with ouvrir(chemin) as archive:
            parties = {n: archive.read(n).decode("utf-8", "replace") for n in archive.namelist() if _motifs(fmt, n)}
    except NonRetouchable:
        return frozenset()
    themes = _accents_des_themes(parties)
    directes, du_theme = _emploi(fmt, parties, themes, _palette_indexee(parties.get("xl/styles.xml", "")) if fmt == "xlsx" else {})
    return frozenset(directes) | frozenset(du_theme)


def meme_teinte(a: str, b: str, *, admis: float = 0.1) -> bool:
    """Un vert sapin et un vert pomme ; ni un gris, ni un noir. `admis` : l'écart sur la roue des couleurs."""
    teintes = [colorsys.rgb_to_hls(*(int(x[i:i + 2], 16) / 255 for i in (0, 2, 4))) for x in (a, b)]
    ecart = abs(teintes[0][0] - teintes[1][0])
    return all(s > 0.12 for _, _, s in teintes) and min(ecart, 1 - ecart) <= admis


def couleur_principale(fmt: str, chemin: Path) -> str | None:
    """La couleur de la maison, celle que ce fichier montre le plus. None : il est en noir et blanc, ou ne se lit pas."""
    if chemin.suffix.lower() in (".csv", ".tsv"):
        return None
    try:
        with ouvrir(chemin) as archive:
            parties = {n: archive.read(n).decode("utf-8", "replace") for n in archive.namelist() if _motifs(fmt, n)}
    except (NonRetouchable, OSError, BadZipFile):
        return None
    directes, _ = _emploi(fmt, parties, _accents_des_themes(parties), _palette_indexee(parties.get("xl/styles.xml", "")) if fmt == "xlsx" else {})
    foncees = Counter({c: n for c, n in directes.items() if contraste("FFFFFF", c) >= 3.0})
    return _dominante(foncees or directes) if directes else None


def _accents_des_themes(parties: dict[str, str]) -> dict[str, list[str]]:
    return {n: [m.upper() for m in re.findall(r"<a:accent[1-6]>.*?(?:val|lastClr)=\"([0-9A-Fa-f]{6})\"", bloc[0], re.DOTALL)]
            for n, t in sorted(parties.items()) if "/theme/" in n and (bloc := _THEME_RE.search(t))}


def recolorer(fmt: str, source: Path, sortie: Path, cibles: Sequence[str], anciennes: Sequence[str] = (), gardees: Sequence[str] = (),
              *, tableaux: bool = False, nuance: bool = False) -> Recoloration | None:
    """Écrit la copie recolorée dans `sortie`. None : le fichier n'a aucune couleur vive à changer.
    `anciennes` : « remplace le bleu par du vert » ne touche qu'aux bleus. `gardees` : « sauf le rouge ».
    `tableaux` : dans un Word ou un PowerPoint, seulement les tableaux. `nuance` : la même couleur, plus claire ou plus foncée."""
    if anciennes and not any(_vive(c) for c in anciennes):
        raise NonRetouchable("je ne change que les couleurs vives d'un fichier, pas son noir, son blanc ni ses gris", 1.0)
    with ouvrir(source) as archive:
        entrees = [(info, archive.read(info)) for info in archive.infolist()]
    parties: dict[str, str] = {}
    for info, octets in entrees:
        if _motifs(fmt, info.filename):
            try:
                parties[info.filename] = octets.decode("utf-8")
            except UnicodeDecodeError as exc:
                raise NonRetouchable("son contenu est écrit dans un codage que je ne sais pas relire", 1.0) from exc
    themes = _accents_des_themes(parties)
    if tableaux:
        # Les couleurs prises au thème sont communes à tout le fichier : seules celles écrites dans les tableaux changent.
        blocs = {n: b for n, t in parties.items() if n not in themes and (b := _blocs_de_tableau(fmt, t))}
        entieres, parties = parties, {n: "".join(parties[n][d:f] for d, f in b) for n, b in blocs.items()}
    indexees = _palette_indexee(parties.get("xl/styles.xml", "")) if fmt == "xlsx" else {}
    directes, du_theme = _emploi(fmt, parties, themes, indexees)
    emploi = du_theme + directes

    def visee(couleur: str) -> bool:
        if any(_meme_nom(couleur, g) for g in gardees if _vive(g)):
            return False
        return not anciennes or any(_meme_nom(couleur, a) for a in anciennes if _vive(a))

    if emploi and not (emploi := Counter({c: n for c, n in emploi.items() if visee(c)})):
        raise NonRetouchable("je n'y trouve pas la couleur à remplacer", 1.0)
    if not emploi and tableaux:
        raise NonRetouchable("ses tableaux n'ont pas de couleur à eux. Dis quelle ligne ou quel mot doit changer de couleur", 1.0)
    if not emploi:
        return None
    dominante = _dominante(emploi)
    donner = _remplacante(cibles, dominante, _accent(directes or emploi, dominante), nuance=nuance)
    famille = _tsl(dominante)[0]
    bandeaux = _bandeaux_word(parties.get("word/document.xml", "")) if fmt == "docx" and len(cibles) == 1 else set()
    bandeau = _lisible_avec_le_blanc(cibles[0]) if bandeaux else ""

    def de_la_dominante(couleur: str) -> bool:
        return abs(_ecart_de_teinte(_tsl(couleur)[0], famille)) <= 20

    # Un rouge à côté d'une autre dominante alerte. Dans un classeur, l'orange et le vert qui l'accompagnent
    # disent un état eux aussi. Une couleur du thème habille le document : elle change partout, ou nulle part.
    du_decor = {c for accents in themes.values() for c in accents}

    accents = next(iter(themes.values()), [])
    des_etats = _couleurs_des_etats(parties, accents) if fmt == "xlsx" else set()

    def dit_un_etat(couleur: str) -> bool:
        famille_d_etat = _famille_d_etat(couleur)
        if couleur in _ETATS_D_EXCEL or couleur in des_etats:
            return True
        return bool(famille_d_etat and couleur not in du_decor and not de_la_dominante(couleur)
                    and (famille_d_etat == "rouge" or feux))

    textes = " ".join(re.sub(r"<[^>]+>", " ", t) for n, t in parties.items() if re.search(r"sharedStrings|/document\.xml|/slides/slide|/worksheets/", n))
    dites = {m[1].lower() for m in _DITE_DANS_LE_TEXTE_RE.finditer(textes)}

    def nommee(couleur: str) -> str | None:
        """Le nom que le texte donne à cette couleur, sauf pour la dominante, que la demande vise."""
        return next((d for d in sorted(dites) if _porte_le_nom(couleur, d) and not _porte_le_nom(dominante, d)), None)

    feux = fmt == "xlsx" and any(_famille_d_etat(c) == "rouge" and c not in du_decor and not de_la_dominante(c) for c in directes)
    rendu = Recoloration(images=any("/media/" in info.filename for info, _ in entrees))
    changes: dict[str, str] = {}

    def nouvelle(couleur: str, *, directe: bool = True) -> str:
        brut = couleur.upper()
        if not _vive(brut) or not visee(brut) or (directe and brut in fixes):
            return couleur
        if directe and not anciennes and (dite := nommee(brut)):
            rendu.nommees_gardees = sorted({*rendu.nommees_gardees, *([dite] if brut in directes else [])})
            return couleur
        if directe and not anciennes and dit_un_etat(brut):
            rendu.etats_gardes = rendu.etats_gardes or brut in directes
            return couleur
        changes[brut] = bandeau if brut in bandeaux else donner(brut)
        return changes[brut]

    def fond_garde(m: re.Match[str]) -> str:
        """Le thème change pour tout le fichier : un fond qui marque un état, ou que le texte nomme, se détache de lui."""
        couleur = _nuance_du_theme(m, accents)
        dite = nommee(couleur) if couleur else None
        if not dite and couleur not in des_etats:
            return m[0]
        rendu.nommees_gardees = sorted({*rendu.nommees_gardees, *([dite] if dite else [])})
        rendu.etats_gardes = rendu.etats_gardes or not dite
        fixes.add(couleur)
        return f'<fgColor rgb="FF{couleur}"/>'

    fixes: set[str] = set()

    def reecrire(nom: str, texte: str) -> str:
        directe = nom not in themes

        def une(m: re.Match[str]) -> str:
            # La valeur écrite à côté d'une couleur du thème n'en est que la copie : elle change avec lui.
            balise = m.string[m.string.rfind("<", 0, m.start() + 1):m.string.find(">", m.end())]
            return f"{m[1]}{nouvelle(m[2], directe=directe and ':theme' not in balise)}{m[3]}"

        def segment(code: str) -> str:
            for motif in _motifs(fmt, nom):
                code = motif.sub(une, code)
            if indexees and nom.startswith("xl/") and motif_excel:
                code = _INDEXEE_RE.sub(lambda m: f'{m[1]}rgb="FF{nouvelle(indexees[int(m[2])])}"'
                                       if _vive(indexees.get(int(m[2]), "000000")) else m[0], code)
            return code

        motif_excel = _motifs(fmt, nom) is _EXCEL
        if nom == "xl/styles.xml" and not anciennes:
            texte = _FOND_DU_THEME_RE.sub(fond_garde, texte)
        morceaux, fin = [], 0
        for regle in _REGLES_RE.finditer(texte) if motif_excel else ():
            rendu.regles_gardees = rendu.regles_gardees or bool(not regle[0].startswith("<indexed") and re.search(r"rgb=|theme=", regle[0]))
            morceaux += [segment(texte[fin:regle.start()]), regle[0]]
            fin = regle.end()
        return "".join([*morceaux, segment(texte[fin:])])

    if tableaux:
        nouveaux = {}
        for nom, spans in blocs.items():
            code, fin, bouts = entieres[nom], 0, []
            for d, f in spans:
                bouts += [code[fin:d], reecrire(nom, code[d:f])]
                fin = f
            nouveaux[nom] = "".join([*bouts, code[fin:]])
    else:
        nouveaux = {nom: reecrire(nom, texte) for nom, texte in parties.items()}
    visibles = [c for c in emploi if c in changes]
    if not visibles:
        raise NonRetouchable("ses seules couleurs marquent un état, ou son texte en parle : les changer le rendrait faux", 1.0)
    if all(_ecart(c, changes[c]) < _IMPERCEPTIBLE for c in visibles):
        raise NonRetouchable("il est déjà dans cette couleur", 1.0)
    with ZipFile(sortie, "w") as archive:
        for info, octets in entrees:
            nom = info.filename
            archive.writestr(info, nouveaux[nom].encode("utf-8") if nom in nouveaux else octets, compress_type=info.compress_type)
    verifier(source, sortie)
    rendu.couples = [(c, changes[c]) for c, _ in emploi.most_common() if changes.get(c, c) != c]
    return rendu


#: Attributs où une couleur s'écrit, par élément ; « * » : partout.
_ATTRIBUTS = {"color": {"val", "rgb", "indexed"}, "srgbClr": {"val"}, "fgColor": {"rgb", "indexed", "theme", "tint"}, "bgColor": {"rgb", "indexed"},
              "tabColor": {"rgb", "indexed"}, "rgbColor": {"rgb"}, "*": {"fill", "color", "fillcolor", "strokecolor", "color2"}}


def lire_xml(octets: bytes) -> Any:
    from lxml import etree

    return etree.fromstring(octets, etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=True))


def local(nom: Any) -> str:
    """Le nom sans son espace de noms ; vide pour un commentaire."""
    return nom.rpartition("}")[2] if isinstance(nom, str) else ""


def empreinte(racine: Any) -> list[tuple[Any, ...]]:
    """Tout ce que dit un arbre XML, dans l'ordre : éléments, attributs, textes."""
    return [(e.tag if isinstance(e.tag, str) else "", tuple(sorted(e.attrib.items())), e.text or "", e.tail or "", len(e)) for e in racine.iter()]


def _sans_couleur(octets: bytes) -> list[tuple[Any, ...]]:
    racine = lire_xml(octets)
    for element in racine.iter():
        propres = _ATTRIBUTS["*"] | _ATTRIBUTS.get(local(element.tag), set())
        for attribut, valeur in list(element.attrib.items()):
            if local(attribut) in propres and re.fullmatch(r"#?(?:[0-9A-Fa-f]{2})?[0-9A-Fa-f]{6}(?: \[\d+\])?|\d{1,2}", valeur):
                del element.attrib[attribut]
                element.set("couleur", "")
            elif local(attribut) == "tint" and "tint" in propres:
                del element.attrib[attribut]
    return empreinte(racine)


def verifier(source: Path, sortie: Path) -> None:
    """Tout ce qui n'est pas une couleur est resté le même, partie par partie. Sinon la copie n'est pas rendue."""
    with ZipFile(source) as avant, ZipFile(sortie) as apres:
        if avant.namelist() != apres.namelist():
            raise NonRetouchable("sa copie n'aurait pas eu les mêmes parties", 1.0)
        for nom in avant.namelist():
            a, b = avant.read(nom), apres.read(nom)
            if a != b and (not nom.endswith((".xml", ".vml")) or _sans_couleur(a) != _sans_couleur(b)):
                raise NonRetouchable("sa copie aurait changé autre chose que les couleurs", 1.0)
