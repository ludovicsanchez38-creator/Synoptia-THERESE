"""Conserver la couleur des parties nommées, même quand elles partagent leur thème."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any
from zipfile import ZipFile

from app.services.retouche.aspect_classeur import garder_entetes
from app.services.retouche.commun import NonRetouchable
from app.services.retouche.couleurs import empreinte, lire_xml, local, ouvrir, verifier
from app.services.style_document import _plat
from lxml import etree

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
_ZONES = {
    "titres": r"(?:sous[- ])?titres?|intitules?",
    "entetes": r"en[- ]?tetes?",
    "pied": r"pieds?(?: de (?:page|diapo(?:sitive)?))?",
    "tableaux": r"tableaux?",
}


def _zones(dites: str) -> set[str]:
    zones = set()
    for morceau in re.split(r"\s+et\s+", _plat(dites)):
        nom = re.sub(r"^(?:(?:les?|la|au|aux|mes|mon|nos|notre|un|du|des|a|tous) |l')+", "", morceau)
        zone = next((cle for cle, motif in _ZONES.items() if re.fullmatch(motif, nom)), None)
        if not zone:
            raise NonRetouchable(f"je ne sais pas garder « {dites} » à part", 1.0)
        zones.add(zone)
    return zones


def _titre_word(p: Any) -> bool:
    style = p.find(f"{_W}pPr/{_W}pStyle")
    if style is not None and _plat(style.get(f"{_W}val", "")).startswith(("heading", "title", "titre", "subtitle", "sous-titre")):
        return True
    runs = [r for r in p.findall(f"{_W}r") if r.find(f"{_W}t") is not None]
    texte = "".join(t.text or "" for t in p.iter(f"{_W}t")).strip()
    return bool(texte and runs and len(texte) <= 120 and not texte.endswith((".", ";", ",")) and all(
        (gras := r.find(f"{_W}rPr/{_W}b")) is not None and gras.get(f"{_W}val") not in ("0", "false", "off") for r in runs))


def _zone(element: Any) -> str:
    if local(element.tag) == "tbl":
        return "tableaux"
    if element.tag == f"{_W}p" and _titre_word(element):
        return "titres"
    if element.tag == f"{_P}sp":
        repere = element.find(f".//{_P}ph")
        if repere is not None:
            genre = repere.get("type")
            if genre in ("title", "ctrTitle", "subTitle"):
                return "titres"
            if genre in ("ftr", "sldNum", "dt"):
                return "pied"
            if genre == "hdr":
                return "entetes"
    return ""


def respecter(fmt: str, source: Path, teinte: Path, sortie: Path, dites: str) -> set[tuple[str, str]]:
    """Les styles et thèmes partagés restent ceux de l'original. Les couleurs
    explicites des autres passages viennent de la copie vérifiée par recolorer.
    """
    zones = _zones(dites)
    couples: set[tuple[str, str]] = set()
    if fmt == "xlsx" and zones <= {"titres", "entetes"}:
        couples = garder_entetes(source, teinte, sortie)
        return couples
    trouvees: set[str] = set()
    modifications: dict[str, bytes] = {}
    with ouvrir(source) as avant, ZipFile(teinte) as apres:
        for nom in avant.namelist():
            if not re.fullmatch(r"word/(?:document|header\d*|footer\d*)\.xml|ppt/slides/slide\d+\.xml", nom):
                continue
            bloc = "pied" if nom.startswith("word/footer") else "entetes" if nom.startswith("word/header") else ""
            if bloc in zones:
                trouvees.add(bloc)
                continue
            origine, copie = lire_xml(avant.read(nom)), lire_xml(apres.read(nom))
            # Les arbres ont exactement les mêmes nœuds, le premier contrôle
            # des couleurs le garantit. On ne remplace que des attributs.
            proteges: set[Any] = set()
            for a, b in zip(origine.iter(), copie.iter(), strict=True):
                if (zone := _zone(a)) in zones:
                    trouvees.add(zone)
                    proteges.add(a)
                if a in proteges or a.getparent() in proteges:
                    proteges.add(a)
                    b.attrib.clear()
                    b.attrib.update(a.attrib)
                elif a.attrib != b.attrib:
                    for cle, valeur in a.attrib.items():
                        if cle in b.attrib and valeur != b.get(cle):
                            couples.add((valeur.upper(), b.get(cle).upper()))
            if empreinte(origine) != empreinte(copie):
                modifications[nom] = etree.tostring(copie, encoding="utf-8")
        if zones - trouvees:
            raise NonRetouchable(f"je n'y reconnais pas « {dites} » à garder à part", 1.0)
        if not modifications:
            raise NonRetouchable("je ne trouve pas de couleur à changer en dehors de la partie à garder", 1.0)
        with ZipFile(sortie, "w") as archive:
            for info in avant.infolist():
                archive.writestr(info, modifications.get(info.filename) or avant.read(info))
    verifier(source, sortie)
    return couples
