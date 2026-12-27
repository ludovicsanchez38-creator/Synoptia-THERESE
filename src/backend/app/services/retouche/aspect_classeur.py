"""Changer l'aspect de certaines cases sans réécrire le classeur.

Deux cellules peuvent partager leur format, deux formats leur police ou leur
fond. On ajoute les variantes à la fin de chaque liste et on ne déplace que
les références des cases voulues. Ni Excel ni openpyxl ne recalculent les
formules ici. Leurs résultats enregistrés restent disponibles.
"""

from __future__ import annotations

import posixpath
from collections.abc import Callable
from copy import deepcopy
from pathlib import Path
from typing import Any
from zipfile import ZipFile

from app.services.retouche.commun import NonRetouchable
from app.services.retouche.couleurs import Recoloration, empreinte, lire_xml, ouvrir
from app.services.style_document import est_sombre
from lxml import etree
from openpyxl.utils.cell import coordinate_to_tuple, range_boundaries

_X = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_STYLES = "xl/styles.xml"


def _plages(archive: ZipFile, nom: str, feuille: Any) -> list[str]:
    """Les tableaux déclarés et le filtre de la feuille situent précisément leurs en-têtes."""
    plages = [f.get("ref") for f in feuille.findall(f"{_X}autoFilter") if f.get("ref")]
    dossier, fichier = posixpath.split(nom)
    liens = f"{dossier}/_rels/{fichier}.rels"
    if liens in archive.namelist():
        for lien in lire_xml(archive.read(liens)):
            if not lien.get("Type", "").endswith("/table") or lien.get("TargetMode") == "External":
                continue
            cible = posixpath.normpath(posixpath.join(dossier, lien.get("Target", ""))).lstrip("/")
            table = lire_xml(archive.read(cible))
            if table.get("headerRowCount") != "0" and table.get("ref"):
                plages.append(table.get("ref"))
    return plages


def _entetes(archive: ZipFile, nom: str, feuille: Any) -> list[list[Any]]:
    """Sinon, première ligne de libellés suivie de données dans les mêmes colonnes.

    Une note seule, un titre fusionné ou une feuille vide ne suffisent pas.
    """
    plages = _plages(archive, nom, feuille)
    lignes: dict[int, dict[int, Any]] = {}
    for case in feuille.iter(f"{_X}c"):
        if len(case) and case.get("r"):
            ligne, colonne = coordinate_to_tuple(case.get("r"))
            lignes.setdefault(ligne, {})[colonne] = case
    if plages:
        groupes = []
        for plage in dict.fromkeys(plages):
            debut, tete, fin, _ = range_boundaries(plage)
            cases = [c for i, c in lignes.get(tete, {}).items() if debut <= i <= fin]
            if cases:
                groupes.append(cases)
        return groupes
    if feuille.find(f"{_X}tableParts") is not None:
        return []  # Les tableaux de cette feuille sont sans en-tête.
    for ligne, cases_par_colonne in lignes.items():
        titres = {i: c for i, c in cases_par_colonne.items() if c.get("t") in ("s", "inlineStr", "str") and c.find(f"{_X}f") is None}
        if len(titres) >= 2 and len(titres.keys() & lignes.get(ligne + 1, {}).keys()) >= 2:
            return [list(titres.values())]
    return []


def _ajouter(liste: Any, variante: Any) -> str:
    indice = len(liste)
    liste.append(variante)
    liste.set("count", str(len(liste)))
    return str(indice)


class _Formats:
    def __init__(self, styles: Any):
        self.formats = styles.find(f"{_X}cellXfs")
        self.polices = styles.find(f"{_X}fonts")
        self.fonds = styles.find(f"{_X}fills")
        self.variantes: dict[int, str] = {}

    def colorer(self, case: Any, fond: str, *, grand: bool = False, garder_fonds: bool = False) -> bool:
        ancien = int(case.get("s", "0"))
        if ancien not in self.variantes:
            format_ = deepcopy(self.formats[ancien])
            police = deepcopy(self.polices[int(format_.get("fontId", "0"))])
            motif = self.fonds[int(format_.get("fillId", "0"))].find(f"{_X}patternFill")
            if garder_fonds and motif is not None and motif.get("patternType", "none") != "none":
                fond = ""  # Les états, surlignages et bandeaux du classeur gardent leur sens.
            if not fond and not grand:
                return False
            if fond:
                encre = "FFFFFF" if est_sombre(fond) else "111111"
                couleur = police.find(f"{_X}color")
                if not grand and motif is not None and motif.get("patternType") == "solid":
                    teinte = motif.find(f"{_X}fgColor")
                    if teinte is not None and teinte.get("rgb", "")[-6:] == fond and couleur is not None and couleur.get("rgb", "")[-6:] == encre:
                        return False
                if couleur is None:
                    couleur = etree.SubElement(police, f"{_X}color")
                couleur.attrib.clear()
                couleur.set("rgb", f"FF{encre}")
                rempli = etree.Element(f"{_X}fill")
                motif = etree.SubElement(rempli, f"{_X}patternFill", patternType="solid")
                etree.SubElement(motif, f"{_X}fgColor", rgb=f"FF{fond}")
                format_.set("fillId", _ajouter(self.fonds, rempli))
                format_.set("applyFill", "1")
            if grand:
                taille = police.find(f"{_X}sz")
                if taille is None:
                    taille = etree.SubElement(police, f"{_X}sz")
                taille.set("val", str(min(409, round(float(taille.get("val", "11")) * 1.25, 1))))
            format_.set("fontId", _ajouter(self.polices, police))
            format_.set("applyFont", "1")
            self.variantes[ancien] = _ajouter(self.formats, format_)
        case.set("s", self.variantes[ancien])
        return True


def _sans_styles(feuille: Any, grand: bool) -> list[tuple[Any, ...]]:
    for case in feuille.iter(f"{_X}c"):
        case.attrib.pop("s", None)
    if grand:
        for ligne in feuille.iter(f"{_X}row"):
            ligne.attrib.pop("ht", None)
    resultat: list[tuple[Any, ...]] = empreinte(feuille)
    return resultat


def _modifier(source: Path, sortie: Path, appliquer: Callable[[_Formats, Any], bool], *,
              entetes: bool = False, sauf_entetes: bool = False, demandes: bool = True, grand: bool = False) -> Recoloration:
    """L'original reste intact, y compris les styles qu'utilisent les autres lignes."""
    with ouvrir(source) as archive:
        styles = lire_xml(archive.read(_STYLES))
        formats = _Formats(styles)
        rendu = Recoloration(images=any("/media/" in n for n in archive.namelist()))
        modifications: dict[str, bytes] = {}
        trouve = False
        change = False
        for nom in archive.namelist():
            if not nom.startswith("xl/worksheets/") or not nom.endswith(".xml"):
                continue
            feuille = lire_xml(archive.read(nom))
            groupes = _entetes(archive, nom, feuille) if entetes or sauf_entetes else []
            trouve = trouve or bool(groupes)
            if not entetes:
                laisses = {c for g in groupes for c in g}
                groupes = [[c for c in feuille.iter(f"{_X}c") if len(c) and c not in laisses]]
            modifies = sum(1 for groupe in groupes if sum(appliquer(formats, c) for c in groupe))
            if modifies:
                change = True
                if entetes:
                    rendu.titres += modifies
                if grand:
                    # Les colonnes élargies feraient parfois imprimer le prix
                    # sur la page suivante, séparé du libellé de la prestation.
                    for ligne in feuille.iter(f"{_X}row"):
                        if hauteur := ligne.get("ht"):
                            ligne.set("ht", str(min(409, float(hauteur) * 1.25)))
                modifications[nom] = etree.tostring(feuille, encoding="utf-8")
                if _sans_styles(lire_xml(modifications[nom]), grand) != _sans_styles(lire_xml(archive.read(nom)), grand):
                    raise NonRetouchable("sa copie aurait changé autre chose que le style des cases", 1.0)
        if sauf_entetes and not trouve:
            raise NonRetouchable("je ne reconnais pas les en-têtes à garder à part", 1.0)
        if not change and not entetes:
            raise NonRetouchable("je ne trouve pas de case à modifier dans le reste du classeur", 1.0)
        if not change:
            if trouve:
                raise NonRetouchable("ses en-têtes sont déjà dans cette couleur", 1.0)
            motif = "" if demandes else "il est tout en noir, blanc et gris et "
            raise NonRetouchable(motif + "je n'y reconnais pas d'en-tête. Indique la ligne à colorer", 1.0)
        modifications[_STYLES] = etree.tostring(styles, encoding="utf-8")
        with ZipFile(sortie, "w") as copie:
            for info in archive.infolist():
                donnees = modifications.get(info.filename)
                copie.writestr(info, donnees if donnees is not None else archive.read(info))
    return rendu


def colorer_entetes(source: Path, sortie: Path, fond: str, *, demandes: bool) -> Recoloration:
    return _modifier(source, sortie, lambda formats, c: formats.colorer(c, fond), entetes=True, demandes=demandes)


def garder_entetes(source: Path, teinte: Path, sortie: Path) -> set[tuple[str, str]]:
    """Ne reprendre de la copie recolorée que les variantes des styles du corps."""
    from app.services.retouche.couleurs import _accents_des_themes

    with ouvrir(teinte) as archive:
        styles = lire_xml(archive.read(_STYLES))
        themes = _accents_des_themes({n: archive.read(n).decode() for n in archive.namelist() if n.startswith("xl/theme/") and n.endswith(".xml")})
    accents: list[str] = next(iter(themes.values()), [])
    couples: set[tuple[str, str]] = set()

    def poser(formats: _Formats, case: Any) -> bool:
        ancien = int(case.get("s", "0"))
        if ancien not in formats.variantes:
            format_ = deepcopy(formats.formats[ancien])
            for nom, attribut in (("fonts", "fontId"), ("fills", "fillId"), ("borders", "borderId")):
                rang = int(format_.get(attribut, "0"))
                liste = formats.formats.getparent().find(f"{_X}{nom}")
                variante = deepcopy(styles.find(f"{_X}{nom}")[rang])
                # Un accent du thème appartient aussi aux en-têtes. Fixer la teinte
                # des autres cellules en conservant leur éventuelle nuance (tint).
                for couleur in variante.iter():
                    indice = int(couleur.get("theme", "0")) - 4
                    if 0 <= indice < len(accents):
                        couleur.attrib.pop("theme")
                        couleur.set("rgb", "FF" + accents[indice])
                if empreinte(variante) != empreinte(liste[rang]):
                    for a, b in zip(liste[rang].iter(), variante.iter(), strict=True):
                        if a.get("rgb") and b.get("rgb") and a.get("rgb") != b.get("rgb"):
                            couples.add((a.get("rgb")[-6:].upper(), b.get("rgb")[-6:].upper()))
                    format_.set(attribut, _ajouter(liste, variante))
            if empreinte(format_) == empreinte(formats.formats[ancien]):
                formats.variantes[ancien] = str(ancien)
            else:
                formats.variantes[ancien] = _ajouter(formats.formats, format_)
        if formats.variantes[ancien] == str(ancien):
            return False
        case.set("s", formats.variantes[ancien])
        return True

    _modifier(source, sortie, poser, sauf_entetes=True)
    return couples


def aspect_des_cases(source: Path, sortie: Path, fond: str, grand: bool) -> Recoloration:
    def appliquer(formats: _Formats, case: Any) -> bool:
        return formats.colorer(case, fond, grand=grand, garder_fonds=True)

    rendu = _modifier(source, sortie, appliquer, grand=grand)
    if fond:
        rendu.avis.append("Le fond s’applique aux cases remplies sans fond. Les couleurs existantes et les règles de couleur restent en place.")
    return rendu
