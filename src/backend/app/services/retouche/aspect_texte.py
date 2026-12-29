"""Changer le fond ou la taille des caractères du fichier joint.

Seules les parties nécessaires de l'archive sont réécrites. Pour une page
sombre, on adapte aussi l'encre posée dessus, en tenant compte des fonds
indépendants des tableaux et des formes.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from math import ceil
from pathlib import Path
from typing import Any
from zipfile import ZipFile

from app.services.retouche.aspect_classeur import aspect_des_cases
from app.services.retouche.commun import NonRetouchable
from app.services.retouche.couleurs import Recoloration, empreinte, lire_xml, local, ouvrir
from app.services.style_document import contraste, est_sombre, lisible_sur
from lxml import etree
from reportlab.pdfbase.pdfmetrics import stringWidth

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
_P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
_CHOIX = "{http://schemas.openxmlformats.org/markup-compatibility/2006}AlternateContent"
_SANS_PLACE = "il n'y a pas de place pour agrandir le texte sans dépasser les cadres"


def _encre(fond: str, couleur: str) -> str:
    if re.fullmatch("[0-9A-Fa-f]{6}", couleur):
        if contraste(couleur, fond) >= 4.5:
            return couleur
        return str(lisible_sur(couleur, fond))
    return "FFFFFF" if est_sombre(fond) else "111111"


def _propriete(parent: Any, nom: str, *, debut: bool = False) -> Any:
    trouve = parent.find(nom)
    if trouve is None:
        trouve = etree.Element(nom)
        parent.insert(0 if debut else len(parent), trouve)
    return trouve


def _fond_word(run: Any, fond: str) -> str:
    for noeud in (run, *run.iterancestors()):
        if local(noeud.tag) in ("r", "p", "tc"):
            ombre = noeud.find(f"{noeud.tag}Pr/{_W}shd")
            if ombre is not None and re.fullmatch("[0-9A-Fa-f]{6}", teinte := ombre.get(f"{_W}fill", "")):
                return str(teinte)
    return fond


def _tailles_word(styles: Any) -> dict[str, int]:
    """Demi-points de chaque style, en remontant jusqu'au style de base."""
    def valeur(bloc: Any) -> int:
        taille = bloc.find(f"{_W}rPr/{_W}sz") if bloc is not None else None
        return int(taille.get(f"{_W}val", "0")) if taille is not None else 0

    defaut = valeur(styles.find(f"{_W}docDefaults/{_W}rPrDefault")) or 22
    resultat = {"": defaut}
    par_nom = {s.get(f"{_W}styleId"): s for s in styles.findall(f"{_W}style")}
    for nom, style in par_nom.items():
        vus = set()
        while style is not None and style not in vus:
            vus.add(style)
            if taille := valeur(style):
                resultat[nom] = taille
                break
            base = style.find(f"{_W}basedOn")
            style = par_nom.get(base.get(f"{_W}val")) if base is not None else None
    resultat[""] = resultat.get("Normal", defaut)
    return resultat


def _faute_de_place(cadres: int) -> list[str]:
    return [f"Faute de place, {cadres} cadre garde sa taille." if cadres == 1 else f"Faute de place, {cadres} cadres gardent leur taille."] if cadres else []


def _tient_agrandi(zone: Any, tailles: dict[str, int]) -> bool:
    """Un encadré de Word ne grandit pas avec son texte : le téléphone d'un cabinet sortait coupé. Compté large, faute de connaître la police."""
    forme = zone.getparent().getparent()
    cotes = forme.find(f"{{*}}spPr/{_A}xfrm/{_A}ext")
    if cotes is None or forme.find(f"{{*}}bodyPr/{_A}spAutoFit") is not None:
        return True
    utile, besoin = max(1.0, int(cotes.get("cx", "0")) / 12700 - 14.4), 7.2
    for p in zone.iter(f"{_W}p"):
        style = p.find(f"{_W}pPr/{_W}pStyle")
        normale = tailles.get(style.get(f"{_W}val", ""), tailles[""]) if style is not None else tailles[""]
        corps = max((int(x.get(f"{_W}val", normale)) for x in p.iter(f"{_W}sz")), default=normale) * 1.25 / 2
        long = float(stringWidth("".join(x.text or "" for x in p.iter(f"{_W}t")), "Helvetica-Bold", corps)) * 1.1
        besoin += max(1, ceil(long / utile)) * corps * 1.6 + 6
    return besoin <= int(cotes.get("cy", "0")) / 12700


def _word(archive: ZipFile, fond: str, grand: bool, changements: dict[str, bytes], rendu: Recoloration) -> None:
    tailles = _tailles_word(lire_xml(archive.read("word/styles.xml"))) if "word/styles.xml" in archive.namelist() else {"": 22}
    agrandis = bloques = 0
    for nom in archive.namelist():
        if not re.fullmatch(r"word/(?:document|header\d*|footer\d*|settings)\.xml", nom):
            continue
        racine = lire_xml(archive.read(nom))
        if fond and nom == "word/document.xml":
            page = _propriete(racine, f"{_W}background", debut=True)
            if len(page):
                raise NonRetouchable("son fond contient déjà un dessin ou une image à conserver", 1.0)
            page.attrib.clear()
            page.set(f"{_W}color", fond)
        if fond and nom == "word/settings.xml":
            _propriete(racine, f"{_W}displayBackgroundShape", debut=True).set(f"{_W}val", "1")
        serres = {next(zone.iterancestors(_CHOIX), zone) for zone in racine.iter(f"{_W}txbxContent") if grand and not _tient_agrandi(zone, tailles)}
        bloques += len(serres)
        hauteurs = set()
        for p in racine.iter(f"{_W}p"):
            style = p.find(f"{_W}pPr/{_W}pStyle")
            normale = tailles.get(style.get(f"{_W}val", ""), tailles[""]) if style is not None else tailles[""]
            grandit = grand and not any(a in serres for a in p.iterancestors())
            for run in p.iter(f"{_W}r"):
                if run.find(f"{_W}t") is None or next(run.iterancestors(f"{_W}p"), None) is not p:
                    continue
                props = _propriete(run, f"{_W}rPr", debut=True)
                if fond:
                    encre = _propriete(props, f"{_W}color")
                    teinte = _encre(_fond_word(run, fond), encre.get(f"{_W}val", ""))
                    encre.attrib.clear()
                    encre.set(f"{_W}val", teinte)
                if grandit:
                    caractere = props.find(f"{_W}rStyle")
                    heritee = tailles.get(caractere.get(f"{_W}val"), normale) if caractere is not None else normale
                    taille = _propriete(props, f"{_W}sz")
                    avant = int(taille.get(f"{_W}val", heritee))
                    apres = min(3276, round(avant * 1.25))
                    if apres > avant:
                        taille.set(f"{_W}val", str(apres))
                        agrandis += 1
                        # Un interligne ou une ligne de tableau à hauteur exacte couperait les lettres.
                        hauteurs |= {(x, f"{_W}line") for x in p.findall(f"{_W}pPr/{_W}spacing") if x.get(f"{_W}lineRule") == "exact"}
                        hauteurs |= {(x, f"{_W}val") for r in p.iterancestors(f"{_W}tr") for x in r.findall(f"{_W}trPr/{_W}trHeight") if x.get(f"{_W}hRule") == "exact"}
        for mesure, cle in hauteurs:
            mesure.set(cle, str(round(float(mesure.get(cle, "0")) * 1.25)))
        if empreinte(racine) != empreinte(lire_xml(archive.read(nom))):
            changements[nom] = etree.tostring(racine, encoding="utf-8")
    if grand and not agrandis:
        raise NonRetouchable(_SANS_PLACE if bloques else "je n'y trouve pas de texte à agrandir", 1.0)
    rendu.avis.extend(_faute_de_place(bloques))


def _tailles_forme(forme: Any, diapo: Any) -> int:
    """La taille de départ d'un titre n'est pas celle du corps du texte."""
    repere = forme._element.find(f".//{_P}ph")
    titre = repere is not None and repere.get("type") in ("title", "ctrTitle")
    genre = "titleStyle" if titre else "bodyStyle" if repere is not None else "otherStyle"
    maitre = diapo.slide_layout.slide_master.element
    props = maitre.find(f"{_P}txStyles/{_P}{genre}/{_A}lvl1pPr/{_A}defRPr")
    return int(props.get("sz", "1800")) if props is not None else (3200 if titre else 1800)


def _powerpoint(source: Path, fond: str, grand: bool, changements: dict[str, bytes], rendu: Recoloration) -> None:
    from app.services.skills.pptx_mise_en_page import couleur as couleur_pptx
    from app.services.skills.pptx_mise_en_page import taille_qui_tient
    from pptx import Presentation
    from pptx.shapes.group import GroupShape
    from pptx.util import Pt

    def cadres(formes: Any) -> Iterator[Any]:
        for forme in formes:
            if isinstance(forme, GroupShape):
                yield from cadres(forme.shapes)
            elif forme.has_text_frame and forme.text.strip():
                yield forme

    presentation = Presentation(str(source))
    agrandis = bloques = 0
    for diapo in presentation.slides:
        if fond:
            decor = diapo.element.find(f"{_P}cSld/{_P}bg")
            if decor is not None and decor.find(f".//{_A}blipFill") is not None:
                raise NonRetouchable("une diapositive a déjà une image de fond à conserver", 1.0)
            diapo.background.fill.solid()
            diapo.background.fill.fore_color.rgb = couleur_pptx(fond)
        for forme in cadres(diapo.shapes):
            cadre = forme.text_frame
            propre = forme._element.find(f"{_P}spPr/{_A}solidFill")
            surface = fond
            if propre is not None:
                couleur = propre.find(f"{_A}srgbClr")
                surface = couleur.get("val", "") if couleur is not None else ""
            runs = [r for p in cadre.paragraphs for r in p.runs if r.text.strip()]
            if fond and surface:
                for r in runs:
                    crayon = r._r.find(f"{_A}rPr/{_A}solidFill/{_A}srgbClr")
                    ancienne = crayon.get("val", "") if crayon is not None else ""
                    r.font.color.rgb = couleur_pptx(_encre(surface, ancienne))
            if grand and runs:
                defaut = _tailles_forme(forme, diapo) / 100
                tailles = [r.font.size.pt if r.font.size else defaut for r in runs]
                maxi = max(tailles)
                largeur = (forme.width - cadre.margin_left - cadre.margin_right) / 914400
                hauteur = (forme.height - cadre.margin_top - cadre.margin_bottom) / 914400
                candidats = (*range(round(maxi * 1.25), int(maxi), -1), int(maxi))
                possible = taille_qui_tient(forme.text, largeur, hauteur, candidats)
                if possible > maxi:
                    for r, avant in zip(runs, tailles, strict=True):
                        r.font.size = Pt(round(avant * possible / maxi, 1))
                    agrandis += 1
                else:
                    bloques += 1
        changements[str(diapo.part.partname).lstrip("/")] = diapo.part.blob
    if grand and not agrandis:
        raise NonRetouchable(_SANS_PLACE, 1.0)
    rendu.avis.extend(_faute_de_place(bloques))


def _sans_aspect(octets: bytes, grand: bool = False) -> list[tuple[Any, ...]]:
    racine = lire_xml(octets)
    for mesure in racine.iter(f"{_W}trHeight", f"{_W}spacing") if grand else ():
        if "exact" in (mesure.get(f"{_W}hRule"), mesure.get(f"{_W}lineRule")):
            mesure.attrib.pop(f"{_W}val" if mesure.tag == f"{_W}trHeight" else f"{_W}line", None)
    for e in list(racine.iter()):
        parent = e.getparent()
        if e.tag in (f"{_W}background", f"{_W}displayBackgroundShape", f"{_P}bg") or (
            parent is not None and parent.tag == f"{_W}rPr" and e.tag in (f"{_W}color", f"{_W}sz")
        ) or (parent is not None and parent.tag == f"{_A}rPr" and local(e.tag) in ("solidFill", "noFill", "gradFill")):
            parent.remove(e)
    for e in list(racine.iter()):
        if e.tag in (f"{_A}rPr", f"{_W}rPr"):
            if e.tag == f"{_A}rPr":
                e.attrib.pop("sz", None)
            if not len(e) and not e.attrib:
                e.getparent().remove(e)
    resultat: list[tuple[Any, ...]] = empreinte(racine)
    return resultat


def changer_aspect(fmt: str, source: Path, sortie: Path, fond: str, grand: bool) -> Recoloration:
    if fmt == "xlsx":
        return aspect_des_cases(source, sortie, fond, grand)
    with ouvrir(source) as archive:
        rendu = Recoloration(images=any("/media/" in n for n in archive.namelist()))
        changements: dict[str, bytes] = {}
        if fmt == "docx":
            _word(archive, fond, grand, changements, rendu)
            if grand:
                rendu.avis.append("Le texte agrandi peut prendre plus de lignes ou de pages.")
        else:
            _powerpoint(source, fond, grand, changements, rendu)
        if not changements or all(empreinte(lire_xml(archive.read(n))) == empreinte(lire_xml(o)) for n, o in changements.items()):
            raise NonRetouchable("le fichier a déjà cet aspect", 1.0)
        if any(_sans_aspect(archive.read(n), grand) != _sans_aspect(o, grand) for n, o in changements.items()):
            raise NonRetouchable("la copie aurait changé autre chose que le fond ou la taille du texte", 1.0)
        with ZipFile(sortie, "w") as copie:
            for info in archive.infolist():
                copie.writestr(info, changements.get(info.filename) or archive.read(info))
    return rendu
