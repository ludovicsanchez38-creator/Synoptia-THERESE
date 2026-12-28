"""Écrire la retouche dans les pièces mêmes du classeur d'origine.

openpyxl sert à lire et à calculer, pas à enregistrer : il ne reprend ni les zones de
texte, ni les listes déroulantes tirées d'une autre feuille, ni les barres de données
d'Excel 2010, ni le texte à deux polices, ni les boutons. Ici, seules les cases qui
changent sont réécrites ; quand une ligne ou une colonne s'ajoute, chaque adresse du
fichier la suit. Tout le reste est recopié octet par octet.
"""

from __future__ import annotations

import posixpath
import re
from collections.abc import Callable, Iterator
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any
from zipfile import ZIP_DEFLATED, ZipFile

from app.services.retouche.formules import Decalage, adresses, nom_de_feuille
from lxml import etree
from openpyxl.cell.cell import MergedCell
from openpyxl.styles.numbers import BUILTIN_FORMATS_REVERSE
from openpyxl.utils import column_index_from_string, get_column_letter
from openpyxl.utils.datetime import to_excel
from openpyxl.worksheet.formula import ArrayFormula
from openpyxl.xml.functions import tostring

_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_M = f"{{{_NS}}}"
_R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
_REL = "{http://schemas.openxmlformats.org/package/2006/relationships}"
_XDR = "{http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing}"
_X = "{urn:schemas-microsoft-com:office:excel}"
_ESPACE = "{http://www.w3.org/XML/1998/namespace}space"
_CASE_RE = re.compile(r"^([A-Z]+)(\d+)$")
#: L'ordre qu'Excel impose aux morceaux d'une feuille.
_ORDRE = (
    "sheetPr", "dimension", "sheetViews", "sheetFormatPr", "cols", "sheetData", "sheetCalcPr", "sheetProtection", "protectedRanges",
    "scenarios", "autoFilter", "sortState", "dataConsolidate", "customSheetViews", "mergeCells", "phoneticPr", "conditionalFormatting",
    "dataValidations", "hyperlinks", "printOptions", "pageMargins", "pageSetup", "headerFooter")


def _nom_local(element: Any) -> str:
    return etree.QName(element).localname if isinstance(element.tag, str) else ""


def _place(case: Any) -> tuple[int, int]:
    trouve = _CASE_RE.match(case.get("r") or "")
    if trouve is None:
        raise ValueError("case sans adresse")
    return int(trouve[2]), column_index_from_string(trouve[1])


def _glisser(numero: int, decalage: Decalage) -> int:
    """Un numéro compté depuis zéro (ancre d'image, commentaire) après l'ajout ou le retrait."""
    rang: int = decalage.bouger(numero + 1) - 1
    return rang


class Ecriture:
    def __init__(self, source: Path) -> None:
        with ZipFile(source) as archive:
            self.ordre = archive.namelist()
            self.pieces = {nom: archive.read(nom) for nom in self.ordre}
        self.arbres: dict[str, Any] = {}
        #: L'écriture de chaque pièce lue : celle qui n'a pas bougé est recopiée octet par octet.
        self.lues: dict[str, bytes] = {}
        self.feuilles = {
            s.get("name"): self._cible("xl/workbook.xml", s.get(f"{_R}id")) for s in self._arbre("xl/workbook.xml").iter(f"{_M}sheet")}
        self.styles: dict[tuple[int, ...], str] = {}

    # -- pièces

    def _arbre(self, nom: str) -> Any:
        if nom not in self.arbres:
            self.arbres[nom] = etree.fromstring(self.pieces[nom])
            self.lues[nom] = etree.tostring(self.arbres[nom])
        return self.arbres[nom]

    @staticmethod
    def _relations(nom: str) -> str:
        return posixpath.join(posixpath.dirname(nom), "_rels", posixpath.basename(nom) + ".rels")

    def _liees(self, nom: str) -> Iterator[tuple[str, str, str]]:
        """(identifiant, sorte, pièce) de chaque pièce liée à celle-ci."""
        relations = self._relations(nom)
        if relations not in self.pieces:
            return
        for lien in self._arbre(relations).iter(f"{_REL}Relationship"):
            if lien.get("TargetMode") != "External":
                cible = lien.get("Target") or ""
                chemin = cible.lstrip("/") if cible.startswith("/") else posixpath.normpath(posixpath.join(posixpath.dirname(nom), cible))
                yield lien.get("Id") or "", (lien.get("Type") or "").rpartition("/")[2], chemin

    def _cible(self, nom: str, identifiant: str | None) -> str:
        return next(chemin for i, _, chemin in self._liees(nom) if i == identifiant)

    # -- une ligne ou une colonne de plus, ou de moins

    def decaler(self, decalage: Decalage) -> None:
        for nom, piece in self.feuilles.items():
            if piece not in self.pieces or b"<worksheet" not in self.pieces[piece][:4000]:
                continue
            racine = self._arbre(piece)
            if nom == decalage.feuille:
                self._decaler_la_grille(racine, decalage)
                self._decaler_les_voisines(piece, decalage)
            self._decaler_les_regles(racine, decalage, nom == decalage.feuille)
        for nom in self.pieces:
            if re.match(r"xl/(?:charts/chart|chartsheets/)", nom) and nom.endswith(".xml"):
                for formule in self._arbre(nom).iter("{http://schemas.openxmlformats.org/drawingml/2006/chart}f"):
                    formule.text = decalage.formule(formule.text or "", False)
            elif re.match(r"xl/pivotCache/pivotCacheDefinition", nom):
                for origine in self._arbre(nom).iter(f"{_M}worksheetSource"):
                    if (origine.get("sheet") or "").casefold() == decalage.feuille.casefold() and origine.get("ref"):
                        origine.set("ref", decalage.zone(origine.get("ref")))
        for defini in self._arbre("xl/workbook.xml").iter(f"{_M}definedName"):
            if defini.get("name") in ("_xlnm.Print_Area", "_xlnm._FilterDatabase"):
                defini.text = self._zone_nommee(defini.text or "", decalage)
            else:
                defini.text = decalage.formule(defini.text or "", False)

    @staticmethod
    def _zone_nommee(texte: str, decalage: Decalage) -> str:
        """La zone d'impression et le filtre prennent la colonne ou la ligne ajoutée à leur bord."""
        morceaux = []
        for morceau in re.split(r",(?=(?:[^']*'[^']*')*[^']*$)", texte):
            feuille, _, plage = morceau.rpartition("!")
            if (nom_de_feuille(f"{feuille}!") or "").casefold() != decalage.feuille.casefold() or not re.fullmatch(r"[$A-Z0-9:]+", plage) or (
                    re.fullmatch(r"\$?[A-Z]+:\$?[A-Z]+|\$?\d+:\$?\d+", plage)):
                morceaux.append(decalage.formule(morceau, False))
                continue
            morceaux.append(f"{feuille}!" + re.sub(r"([A-Z]+)(\d+)", r"$\1$\2", decalage.zone(plage)))
        return ",".join(morceaux)

    def _decaler_une_bande(self, donnees: Any, d: Decalage) -> None:
        """Les cases d'une liste descendent ou remontent d'un rang ; celles de la liste d'à côté restent où elles sont."""
        rangees = {int(r.get("r")): r for r in donnees}
        bougees = sorted(((ligne, colonne, case) for ligne, r in rangees.items() for case in r for colonne in [_place(case)[1]]
                          if ligne >= d.place and d.touche(colonne)), key=lambda x: x[:2])
        for _, _, case in bougees:
            case.getparent().remove(case)
        for ligne, colonne, case in bougees:
            if d.sens < 0 and ligne == d.place:
                continue
            neuve = self._case_neuve(donnees, rangees, d.bouger(ligne), colonne)
            case.set("r", neuve.get("r"))
            neuve.getparent().replace(neuve, case)

    def _decaler_la_grille(self, racine: Any, d: Decalage) -> None:
        donnees = racine.find(f"{_M}sheetData")
        if d.colonnes is not None:
            self._decaler_une_bande(donnees, d)
            return
        for rangee in list(donnees):
            rangee.attrib.pop("spans", None)
            if d.ligne:
                numero = int(rangee.get("r"))
                if d.sens < 0 and numero == d.place:
                    donnees.remove(rangee)
                    continue
                rangee.set("r", str(d.bouger(numero)))
            for case in list(rangee):
                ligne, colonne = _place(case)
                if not d.ligne and d.sens < 0 and colonne == d.place:
                    rangee.remove(case)
                    continue
                ligne, colonne = (d.bouger(ligne), colonne) if d.ligne else (ligne, d.bouger(colonne))
                case.set("r", f"{get_column_letter(colonne)}{ligne}")
                formule = case.find(f"{_M}f")
                if formule is not None and formule.get("t") in ("array", "dataTable"):
                    formule.text = d.formule(f"={formule.text or ''}", True)[1:]
                    if formule.get("ref"):
                        formule.set("ref", d.zone(formule.get("ref")))
        colonnes = racine.find(f"{_M}cols")
        for colonne in list(colonnes) if colonnes is not None and not d.ligne else []:
            debut, fin = int(colonne.get("min")), int(colonne.get("max"))
            if d.sens < 0 and debut == fin == d.place:
                colonnes.remove(colonne)
                continue
            colonne.set("min", str(d.bouger(debut)))
            colonne.set("max", str(d.bouger(fin) if d.sens > 0 else fin - (fin >= d.place)))
        if colonnes is not None and not len(colonnes):
            racine.remove(colonnes)
        for genre, balise in ((True, "rowBreaks"), (False, "colBreaks")):
            for saut in racine.iterfind(f"{_M}{balise}/{_M}brk") if genre == d.ligne else []:
                saut.set("id", str(d.bouger(int(saut.get("id")))))

    def _decaler_les_regles(self, racine: Any, d: Decalage, propre: bool) -> None:
        """Mises en forme conditionnelles, listes, liens, filtres, volets et extensions d'Excel 2010."""
        for element in racine.iterdescendants():
            if element.tag in (f"{_M}c", f"{_M}row", f"{_M}f", f"{_M}v"):
                continue
            nom = _nom_local(element)
            if nom in ("formula", "formula1", "formula2", "f") and element.text and not len(element):
                element.text = d.formule(element.text, propre)
            elif propre:
                if nom == "sqref" and element.text:
                    element.text = d.zone(element.text)
                for attribut in ("sqref", "topLeftCell", "activeCell"):
                    if element.get(attribut):
                        element.set(attribut, d.zone(element.get(attribut)))
                if nom in ("hyperlink", "autoFilter", "sortState", "sortCondition", "mergeCell") and element.get("ref"):
                    element.set("ref", d.zone(element.get("ref")))
                if d.colonnes is None and element.tag == (f"{_XDR}row" if d.ligne else f"{_XDR}col"):
                    element.text = str(_glisser(int(element.text or 0), d))

    def _decaler_les_voisines(self, piece: str, d: Decalage) -> None:
        for _, sorte, voisine in self._liees(piece):
            if voisine not in self.pieces:
                continue
            if sorte == "table":
                for element in self._arbre(voisine).iter():
                    if element.get("ref"):
                        element.set("ref", d.zone(element.get("ref")))
            elif sorte in ("comments", "threadedComment"):
                for note in self._arbre(voisine).iter():
                    if note.get("ref") and _nom_local(note) in ("comment", "threadedComment"):
                        note.set("ref", d.zone(note.get("ref")))
            elif sorte == "drawing" and d.colonnes is None:
                for ancre in self._arbre(voisine).iter(f"{_XDR}row" if d.ligne else f"{_XDR}col"):
                    ancre.text = str(_glisser(int(ancre.text or 0), d))
            elif sorte == "pivotTable":
                for lieu in self._arbre(voisine).iter(f"{_M}location"):
                    lieu.set("ref", d.zone(lieu.get("ref")))
            elif sorte == "ctrlProp":
                racine = self._arbre(voisine)
                for attribut in ("fmlaLink", "fmlaRange"):
                    if racine.get(attribut):
                        racine.set(attribut, d.formule(racine.get(attribut), True))
            elif sorte == "vmlDrawing":
                self._decaler_les_bulles(voisine, d)

    def _decaler_les_bulles(self, nom: str, d: Decalage) -> None:
        """Les bulles des commentaires : une case, et huit nombres pour leur cadre."""
        rang = 2 if d.ligne else 0
        for element in self._arbre(nom).iter(f"{_X}{'Row' if d.ligne else 'Column'}", f"{_X}Anchor"):
            if _nom_local(element) != "Anchor":
                element.text = str(_glisser(int(element.text or 0), d))
                continue
            nombres = [x.strip() for x in (element.text or "").split(",")]
            if len(nombres) == 8:
                for r in (rang, rang + 4):
                    nombres[r] = str(_glisser(int(nombres[r]), d))
                element.text = ", ".join(nombres)

    # -- cases

    def feuille(self, modele: Any, origine: dict[int, tuple[Any, ...]], *, tout: bool, resultats: Callable[[Any], Any]) -> None:
        """Reporte dans la pièce les cases que la retouche a changées."""
        racine = self._arbre(self.feuilles[modele.title])
        donnees = racine.find(f"{_M}sheetData")
        rangees = {int(r.get("r")): r for r in donnees}
        ecrites = {_place(c): c for r in donnees for c in r}
        cases = [c for r in modele._cells.values() for c in (r,) if not isinstance(c, MergedCell)]
        for case in cases:
            if (connue := origine.get(id(case))) is not None and (element := ecrites.get((case.row, case.column))) is not None:
                self.styles.setdefault(connue[1], element.get("s") or "0")
        changees = [c for c in cases if self._differe(c, origine)]
        if changees and any(f.get("t") == "shared" for f in donnees.iter(f"{_M}f")):
            tout = True  # Une formule partagée perdrait la case qui la porte.
        for case in sorted(cases, key=lambda c: (c.row, c.column)):
            matrice = isinstance(case.value, ArrayFormula)
            formule = matrice or (isinstance(case.value, str) and case.value.startswith("="))
            change = self._differe(case, origine)
            if not change and not formule:
                continue
            element = ecrites.get((case.row, case.column))
            if element is None:
                element = self._case_neuve(donnees, rangees, case.row, case.column)
                ecrites[(case.row, case.column)] = element
            if change and (style := self._style(case)) != (element.get("s") or "0"):
                element.set("s", style)
            if change or tout:
                if change and not (id(case) in origine and origine[id(case)][0] == case.value):
                    self._valeur(element, case)
                elif formule and not matrice:
                    self._formule(element, case.value)
            if formule:
                self._resultat(element, resultats(case))
        if (dimension := racine.find(f"{_M}dimension")) is not None:
            dimension.set("ref", modele.calculate_dimension())

    @staticmethod
    def _differe(case: Any, origine: dict[int, tuple[Any, ...]]) -> bool:
        connue = origine.get(id(case))
        if connue is None:
            return case.value is not None or bool(case.has_style)
        return bool(connue[0] != case.value or connue[1] != tuple(case._style or ()))

    @staticmethod
    def _case_neuve(donnees: Any, rangees: dict[int, Any], ligne: int, colonne: int) -> Any:
        rangee = rangees.get(ligne)
        if rangee is None:
            rangee = etree.Element(f"{_M}row", r=str(ligne))
            suivante = min((r for r in rangees if r > ligne), default=None)
            if suivante is None:
                donnees.append(rangee)
            else:
                rangees[suivante].addprevious(rangee)
            rangees[ligne] = rangee
        rangee.attrib.pop("spans", None)
        case = etree.Element(f"{_M}c", r=f"{get_column_letter(colonne)}{ligne}")
        voisine = next((c for c in rangee if _place(c)[1] > colonne), None)
        if voisine is None:
            rangee.append(case)
        else:
            voisine.addprevious(case)
        return case

    @staticmethod
    def _vider(element: Any) -> None:
        for enfant in list(element):
            element.remove(enfant)
        for attribut in ("t", "cm", "vm"):
            element.attrib.pop(attribut, None)

    @staticmethod
    def _formule(element: Any, texte: str) -> None:
        """Le texte de la formule ; la valeur déjà calculée reste, une formule partagée reprend le sien."""
        formule = element.find(f"{_M}f")
        if formule is None:
            formule = etree.Element(f"{_M}f")
            element.insert(0, formule)
        formule.text = texte[1:]
        for attribut in list(formule.attrib):
            del formule.attrib[attribut]

    def _valeur(self, element: Any, case: Any) -> None:
        valeur = case.value
        self._vider(element)
        if isinstance(valeur, str) and valeur.startswith("="):
            self._formule(element, valeur)
            return
        if valeur is None:
            return
        if isinstance(valeur, str):
            element.set("t", "inlineStr")
            texte = etree.SubElement(etree.SubElement(element, f"{_M}is"), f"{_M}t")
            texte.text = valeur
            if valeur != valeur.strip() or "\n" in valeur:
                texte.set(_ESPACE, "preserve")
            return
        self._resultat(element, valeur, case.parent.parent.epoch)

    @staticmethod
    def _resultat(element: Any, valeur: Any, epoque: Any = None) -> None:
        """La valeur montrée par une case. None : le moteur ne sait pas la calculer, le tableur le fera
        à l'ouverture ; Ellipsis : elle n'a pas pu changer."""
        if valeur is Ellipsis:
            return
        ancienne = element.find(f"{_M}v")
        if ancienne is not None:
            element.remove(ancienne)
        element.attrib.pop("t", None)
        if valeur is None:
            return
        noeud = etree.SubElement(element, f"{_M}v")
        if isinstance(valeur, bool):
            element.set("t", "b")
            noeud.text = str(int(valeur))
        elif isinstance(valeur, int | float):
            noeud.text = f"{valeur:.17g}" if isinstance(valeur, float) and not valeur.is_integer() else str(int(valeur))
        elif isinstance(valeur, date | datetime | time | timedelta):
            noeud.text = f"{to_excel(valeur, epoque) if epoque is not None else to_excel(valeur):.15g}"
        else:
            element.set("t", "e" if re.fullmatch(r"#[A-Z/0!?]+", str(valeur)) else "str")
            noeud.text = str(valeur)

    # -- styles

    def _style(self, case: Any) -> str:
        """Le numéro du style de la case dans le fichier ; ajouté s'il n'y est pas encore."""
        code = tuple(case._style or ())
        if code not in self.styles:
            self.styles[code] = self._style_neuf(case)
        return self.styles[code]

    def _style_neuf(self, case: Any) -> str:
        racine = self._arbre("xl/styles.xml")
        format_ = case.number_format or "General"
        numero = BUILTIN_FORMATS_REVERSE.get(format_)
        if numero is None:
            formats = racine.find(f"{_M}numFmts")
            if formats is None:
                formats = etree.Element(f"{_M}numFmts", count="0")
                racine.insert(0, formats)
            numero = next((int(x.get("numFmtId")) for x in formats if x.get("formatCode") == format_), None)
            if numero is None:
                numero = max([163, *(int(x.get("numFmtId")) for x in formats)]) + 1
                etree.SubElement(formats, f"{_M}numFmt", numFmtId=str(numero), formatCode=format_)
                formats.set("count", str(len(formats)))
        polices, fonds, cadres = (self._ajouter(racine, liste, objet, balise) for liste, objet, balise in (
            ("fonts", case.font, "font"), ("fills", case.fill, "fill"), ("borders", case.border, "border")))
        styles = racine.find(f"{_M}cellXfs")
        style = etree.SubElement(
            styles, f"{_M}xf", numFmtId=str(numero), fontId=polices, fillId=fonds, borderId=cadres, xfId="0",
            applyNumberFormat="1", applyFont="1", applyFill="1", applyBorder="1", applyAlignment="1", applyProtection="1")
        for objet, balise in ((case.alignment, "alignment"), (case.protection, "protection")):
            style.append(self._en_xml(objet, balise))
        styles.set("count", str(len(styles)))
        return str(len(styles) - 1)

    @staticmethod
    def _en_xml(objet: Any, balise: str) -> Any:
        ecrit = tostring(objet.to_tree(balise)).decode()
        return etree.fromstring(f'<x xmlns="{_NS}">{ecrit}</x>'.encode())[0]

    def _ajouter(self, racine: Any, liste: str, objet: Any, balise: str) -> str:
        parent = racine.find(f"{_M}{liste}")
        neuf = self._en_xml(objet, balise)
        parent.append(neuf)
        parent.set("count", str(len(parent)))
        return str(len(parent) - 1)

    def regle(self, modele: Any, plage: str, regle: Any) -> None:
        """Une mise en forme conditionnelle ajoutée (« les impayés en rouge »)."""
        styles = self._arbre("xl/styles.xml")
        listes = styles.find(f"{_M}dxfs")
        if listes is None:
            listes = etree.Element(f"{_M}dxfs")
            styles.find(f"{_M}cellXfs").getparent().insert(
                next((r for r, x in enumerate(styles) if _nom_local(x) in ("tableStyles", "colors", "extLst")), len(styles)), listes)
        ecrite = self._en_xml(regle, "cfRule")
        if regle.dxf is not None:
            listes.append(self._en_xml(regle.dxf, "dxf"))
            listes.set("count", str(len(listes)))
            ecrite.set("dxfId", str(len(listes) - 1))
        bloc = etree.Element(f"{_M}conditionalFormatting", sqref=plage)
        bloc.append(ecrite)
        self._inserer(self._arbre(self.feuilles[modele.title]), bloc)

    @staticmethod
    def _inserer(racine: Any, element: Any) -> None:
        """À la place que le format impose dans la feuille."""
        rang = _ORDRE.index(_nom_local(element))
        precedent = [x for x in racine if _nom_local(x) in _ORDRE[:rang + 1]]
        if precedent:
            precedent[-1].addnext(element)
        else:
            racine.insert(0, element)

    # -- fusions, tailles, feuille de plus

    def fusions(self, modele: Any) -> None:
        racine = self._arbre(self.feuilles[modele.title])
        ancienne = racine.find(f"{_M}mergeCells")
        voulues = [str(x) for x in modele.merged_cells.ranges]
        if {x.get("ref") for x in ancienne if ancienne is not None} == set(voulues) if ancienne is not None else not voulues:
            return
        if ancienne is not None:
            racine.remove(ancienne)
        if voulues:
            liste = etree.Element(f"{_M}mergeCells", count=str(len(voulues)))
            for plage in voulues:
                etree.SubElement(liste, f"{_M}mergeCell", ref=plage)
            self._inserer(racine, liste)

    def tableaux(self, modele: Any) -> None:
        """Les colonnes déclarées par un tableau nommé suivent ses titres."""
        nommes = {t.name: t for t in modele.tables.values()}
        for _, sorte, piece in self._liees(self.feuilles[modele.title]):
            if sorte != "table" or piece not in self.pieces:
                continue
            racine = self._arbre(piece)
            tableau = nommes.get(racine.get("name") or racine.get("displayName"))
            colonnes = racine.find(f"{_M}tableColumns")
            if tableau is None or [c.name for c in tableau.tableColumns] == [c.get("name") for c in colonnes]:
                continue
            connues = {c.get("id"): c for c in colonnes}
            voulues = []
            for colonne in tableau.tableColumns:
                element = connues.get(str(colonne.id))
                if element is None:
                    element = etree.Element(f"{_M}tableColumn", id=str(colonne.id))
                element.set("name", colonne.name)
                voulues.append(element)
            colonnes[:] = voulues
            colonnes.set("count", str(len(voulues)))

    def largeur(self, titre: str, colonne: int, largeur: float) -> None:
        racine = self._arbre(self.feuilles[titre])
        liste = racine.find(f"{_M}cols")
        if liste is None:
            liste = etree.Element(f"{_M}cols")
            self._inserer(racine, liste)
        for ancienne in list(liste):
            debut, fin = int(ancienne.get("min")), int(ancienne.get("max"))
            if not debut <= colonne <= fin:
                continue
            for a, b in ((debut, colonne - 1), (colonne + 1, fin)):  # Une plage de colonnes se coupe autour de celle-ci.
                if a <= b:
                    morceau = etree.fromstring(etree.tostring(ancienne))
                    morceau.set("min", str(a))
                    morceau.set("max", str(b))
                    ancienne.addprevious(morceau)
            liste.remove(ancienne)
        neuve = etree.Element(f"{_M}col", min=str(colonne), max=str(colonne), width=f"{largeur:.4g}", customWidth="1")
        suivante = next((x for x in liste if int(x.get("min")) > colonne), None)
        if suivante is None:
            liste.append(neuve)
        else:
            suivante.addprevious(neuve)

    def hauteur(self, titre: str, ligne: int, hauteur: float) -> None:
        for rangee in self._arbre(self.feuilles[titre]).iterfind(f"{_M}sheetData/{_M}row"):
            if rangee.get("r") == str(ligne):
                rangee.set("ht", f"{hauteur:.5g}")
                rangee.set("customHeight", "1")

    def feuille_neuve(self, modele: Any) -> None:
        classeur = self._arbre("xl/workbook.xml")
        numero = 1 + max((int(m[1]) for n in self.pieces if (m := re.fullmatch(r"xl/worksheets/sheet(\d+)\.xml", n))), default=0)
        piece, relations = f"xl/worksheets/sheet{numero}.xml", self._arbre("xl/_rels/workbook.xml.rels")
        identifiant = f"rIdRetouche{numero}"
        etree.SubElement(relations, f"{_REL}Relationship", Id=identifiant, Target=f"worksheets/sheet{numero}.xml",
                         Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet")
        feuilles = classeur.find(f"{_M}sheets")
        declaree = etree.SubElement(feuilles, f"{_M}sheet", name=modele.title, sheetId=str(1 + max(int(x.get("sheetId")) for x in feuilles)))
        declaree.set(f"{_R}id", identifiant)
        types = self._arbre("[Content_Types].xml")
        etree.SubElement(types, "{http://schemas.openxmlformats.org/package/2006/content-types}Override", PartName=f"/{piece}",
                         ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml")
        self.pieces[piece] = (
            f'<worksheet xmlns="{_NS}"><dimension ref="A1"/><sheetFormatPr defaultRowHeight="15"/><sheetData/>'
            '<pageMargins left="0.7" right="0.7" top="0.75" bottom="0.75" header="0.3" footer="0.3"/></worksheet>').encode()
        self.ordre.append(piece)
        self.feuilles[modele.title] = piece

    # -- enregistrer

    def _oublier_l_ordre_de_calcul(self) -> None:
        """La liste des formules dans leur ordre de calcul : périmée, Excel la reconstruit."""
        for identifiant, sorte, piece in list(self._liees("xl/workbook.xml")):
            if sorte != "calcChain":
                continue
            relations, types = self._arbre("xl/_rels/workbook.xml.rels"), self._arbre("[Content_Types].xml")
            for lien in [x for x in relations if x.get("Id") == identifiant]:
                relations.remove(lien)
            for declare in [x for x in types if x.get("PartName") == f"/{piece}"]:
                types.remove(declare)
            self.pieces.pop(piece, None)

    def enregistrer(self, sortie: Path) -> None:
        self._oublier_l_ordre_de_calcul()
        classeur = self._arbre("xl/workbook.xml")
        calcul = classeur.find(f"{_M}calcPr")
        if calcul is None:
            calcul = etree.Element(f"{_M}calcPr")
            suivants = ("oleSize", "customWorkbookViews", "pivotCaches", "smartTagPr", "smartTagTypes", "webPublishing",
                        "fileRecoveryPr", "webPublishObjects", "extLst")
            classeur.insert(next((r for r, x in enumerate(classeur) if _nom_local(x) in suivants), len(classeur)), calcul)
        calcul.set("fullCalcOnLoad", "1")
        with ZipFile(sortie, "w", ZIP_DEFLATED) as archive:
            for nom in self.ordre:
                if nom in self.pieces:
                    archive.writestr(nom, etree.tostring(self.arbres[nom], xml_declaration=True, encoding="UTF-8", standalone=True)
                                     if nom in self.arbres and etree.tostring(self.arbres[nom]) != self.lues[nom] else self.pieces[nom])


def dependances(
    formules: dict[tuple[str, int, int], str], touchees: set[tuple[str, int, int]], noms: list[str],
) -> set[tuple[str, int, int]]:
    """Les formules qui lisent, de près ou de loin, une case touchée ; celles dont on ne sait pas tout lire en sont."""
    if len(formules) * len(touchees) > 1_000_000:
        return set(formules)
    definis = re.compile(r"\[|\b(?:" + "|".join([*map(re.escape, noms), "TODAY", "NOW", "INDIRECT", "OFFSET"]) + r")\b", re.IGNORECASE)
    lues = {place: [(a.feuille.casefold() if a.feuille else place[0].casefold(), a) for a in adresses(f)] for place, f in formules.items()}
    atteintes: set[tuple[str, int, int]] = set()
    neuves = {(f.casefold(), ligne, c) for f, ligne, c in touchees}
    while neuves:
        suivantes = set()
        for place, cibles in lues.items():
            if place in atteintes:
                continue
            obscure = not cibles or definis.search(formules[place]) is not None
            if obscure or any(f == g and a.contient(c, ligne) for f, a in cibles for g, ligne, c in neuves):
                atteintes.add(place)
                suivantes.add((place[0].casefold(), place[1], place[2]))
        neuves = suivantes
    return atteintes
