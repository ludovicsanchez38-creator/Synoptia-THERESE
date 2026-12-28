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

from app.services.retouche.commun import NonRetouchable
from app.services.retouche.formules import Decalage, adresses, nom_de_feuille
from lxml import etree
from openpyxl.cell.cell import MergedCell
from openpyxl.styles.numbers import BUILTIN_FORMATS_REVERSE
from openpyxl.utils import column_index_from_string, get_column_letter, range_boundaries
from openpyxl.utils.datetime import to_excel
from openpyxl.worksheet.formula import ArrayFormula
from openpyxl.xml.functions import tostring

_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_M = f"{{{_NS}}}"
_R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
_REL = "{http://schemas.openxmlformats.org/package/2006/relationships}"
_XDR = "{http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing}"
_X = "{urn:schemas-microsoft-com:office:excel}"
_V = "{urn:schemas-microsoft-com:vml}"
_G = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
_GX = "{http://schemas.microsoft.com/office/drawing/2014/chartex}"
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


def _oter(element: Any) -> None:
    """Retire un élément, et la liste qu'il laisserait vide : Excel veut réparer un « dataValidations » sans rien dedans."""
    while (parent := element.getparent()) is not None:
        parent.remove(element)
        if parent.getparent() is None or any(
                (nom := _nom_local(x)) and nom not in ("sqref", "f") and not nom.startswith("color") for x in parent):
            if parent.get("count"):
                parent.set("count", str(len(parent)))
            return
        element = parent


def _piece_de(relations: str) -> str:
    """« xl/worksheets/_rels/sheet1.xml.rels » : les liens de « xl/worksheets/sheet1.xml »."""
    return posixpath.join(posixpath.dirname(posixpath.dirname(relations)), posixpath.basename(relations)[:-5])


def _epaisseur(racine: Any, d: Decalage) -> float:
    """La hauteur de la ligne (ou la largeur de la colonne) qui part, dans l'unité des dessins."""
    ordinaire = racine.find(f"{_M}sheetFormatPr")
    if d.ligne:
        rangee = next((x for x in racine.iterfind(f"{_M}sheetData/{_M}row") if x.get("r") == str(d.place)), None)
        points = (rangee.get("ht") if rangee is not None else None) or (ordinaire.get("defaultRowHeight") if ordinaire is not None else None) or 15
        return float(points) * 12700
    colonne = next((x for x in racine.iterfind(f"{_M}cols/{_M}col") if int(x.get("min")) <= d.place <= int(x.get("max"))), None)
    largeur = (colonne.get("width") if colonne is not None else None) or (ordinaire.get("defaultColWidth") if ordinaire is not None else None) or 8.43
    return (float(largeur) * 7 + 5) * 9525


def _suivre_la_vue(vue: Any, d: Decalage) -> None:
    """Ce qui se voit à l'ouverture : les mêmes lignes restent figées, la ligne ajoutée sous l'en-tête se montre, le curseur est sur une case."""
    rang, axe = (1, "ySplit") if d.ligne else (0, "xSplit")
    volet, coin = vue.find(f"{_M}pane"), vue.get("topLeftCell")
    debut = range_boundaries(coin)[rang] if coin else 1
    fige = volet is not None and (volet.get("state") or "").startswith("frozen") and int(float(volet.get(axe) or 0))
    if d.colonnes is None and coin:
        vue.set("topLeftCell", d.repere(coin))
    if d.colonnes is None and volet is not None and volet.get("topLeftCell"):
        place = list(range_boundaries(volet.get("topLeftCell"))[:2])
        if fige:
            reste = fige + (d.sens if debut <= d.place < debut + fige else 0)
            haut = (range_boundaries(d.repere(coin))[rang] if coin else 1) + reste
            suivi = range_boundaries(d.repere(volet.get("topLeftCell")))[rang]
            place[rang] = haut if place[rang] <= debut + fige else max(haut, suivi)
            volet.set(axe, str(reste))
            if not reste:
                _defiger(vue, volet, axe)
        else:
            place[rang] = range_boundaries(d.repere(volet.get("topLeftCell")))[rang]
        volet.set("topLeftCell", f"{get_column_letter(place[0])}{place[1]}")
    for selection in vue.iterfind(f"{_M}selection"):
        active, zones = selection.get("activeCell") or "A1", (selection.get("sqref") or "").split()
        curseur, suivies = d.repere(active), [d.zone(x, False) for x in zones]
        colonne, ligne = range_boundaries(curseur)[:2]
        if zones == [active] or not all(suivies) or not any(
                a <= colonne <= c and b <= ligne <= e for a, b, c, e in map(range_boundaries, suivies)):
            suivies = [curseur]
            selection.attrib.pop("activeCellId", None)
        if selection.get("activeCell") or selection.get("sqref"):
            selection.set("activeCell", curseur)
            selection.set("sqref", " ".join(suivies))


def _defiger(vue: Any, volet: Any, axe: str) -> None:
    """La seule ligne figée est partie : il ne reste rien à figer de ce côté."""
    del volet.attrib[axe]
    autre = "xSplit" if axe == "ySplit" else "ySplit"
    selections = vue.findall(f"{_M}selection")
    gardee = next((s for s in selections if s.get("pane") == volet.get("activePane")), selections[-1] if selections else None)
    for selection in selections:
        if selection is not gardee:
            vue.remove(selection)
    cote = ("topRight" if autre == "xSplit" else "bottomLeft") if float(volet.get(autre) or 0) else None
    if cote is None:
        vue.remove(volet)
    else:
        volet.set("activePane", cote)
    if gardee is not None:
        gardee.attrib.pop("pane", None)
        if cote:
            gardee.set("pane", cote)


def _suivre_les_filtres(filtre: Any, d: Decalage) -> None:
    """Un filtre posé sur la troisième colonne du tableau : il reste sur elle, ou part avec elle."""
    debut = range_boundaries(filtre.get("ref"))[0]
    neuf = range_boundaries(d.zone(filtre.get("ref")) or "A1")[0]
    for colonne in filtre.findall(f"{_M}filterColumn") if not d.ligne else []:
        rang = debut + int(colonne.get("colId") or 0)
        if d.sens < 0 and rang == d.place:
            filtre.remove(colonne)
        else:
            colonne.set("colId", str(d.bouger(rang) - neuf))


def _suivre_le_tableau(table: Any, d: Decalage) -> None:
    for element in list(table.iter()):
        if element.get("ref"):
            if _nom_local(element) == "autoFilter":
                _suivre_les_filtres(element, d)
            element.set("ref", d.zone(element.get("ref")))
            if not element.get("ref"):
                _oter(element)
    c1, l1, c2, l2 = range_boundaries(table.get("ref"))
    titres, totaux = int(table.get("headerRowCount") or 1), int(table.get("totalsRowCount") or 0)
    if l2 - l1 + 1 < titres + totaux + 1:  # Excel ne connaît pas de tableau sans aucune ligne : il garde une ligne vide.
        if totaux:
            raise NonRetouchable("un tableau Excel garde au moins une ligne au-dessus de son total", 1.0)
        for element in (table, *table.iterfind(f"{_M}autoFilter")):
            element.set("ref", f"{get_column_letter(c1)}{l1}:{get_column_letter(c2)}{l1 + titres}")


def _suivre_les_bulles(racine: Any, d: Decalage) -> None:
    """Les bulles des notes : une case, et huit nombres pour leur cadre. La bulle d'une case partie part aussi."""
    for forme in list(racine.iter(f"{_V}shape")):
        donnees = forme.find(f"{_X}ClientData")
        if donnees is None:
            continue
        ligne, colonne, cadre = (donnees.find(f"{_X}{x}") for x in ("Row", "Column", "Anchor"))
        nombres = [int(x) for x in (cadre.text or "").split(",")] if cadre is not None and (cadre.text or "").count(",") == 7 else []
        rang = 2 if d.ligne else 0
        if ligne is not None and colonne is not None:
            case = int(colonne.text or 0) + 1, int(ligne.text or 0) + 1
            neuves = d.bornes(*case, *case)
            if neuves is None:
                forme.getparent().remove(forme)
                continue
            colonne.text, ligne.text = str(neuves[0] - 1), str(neuves[1] - 1)
            ecart = neuves[1] - case[1] if d.ligne else neuves[0] - case[0]
            for r in (rang, rang + 4) if nombres and nombres[rang] + ecart >= 0 else ():
                nombres[r] += ecart
        elif d.colonnes is None and nombres:
            for r in (rang, rang + 4):
                nombres[r] = _glisser(nombres[r], d)
        if nombres:
            cadre.text = ", ".join(map(str, nombres))


def _suivre_la_serie(formule: Any, d: Decalage) -> None:
    """Un graphique lit ses cases : la série d'une colonne partie n'est plus tracée, le nom d'une ligne partie n'y reste pas en mémoire."""
    texte = formule.text or ""
    if d.perdue(texte, False):
        roles = [a for a in formule.iterancestors() if _nom_local(a) in ("tx", "cat", "val", "xVal", "yVal", "bubbleSize", "errBars", "ser")]
        role = _nom_local(roles[0]) if roles else ""
        if role in ("val", "yVal") and _nom_local(roles[-1]) == "ser":
            roles[-1].getparent().remove(roles[-1])
        elif role == "tx" and _nom_local(roles[-1]) == "ser":
            dit = next((v.text for v in roles[0].iter(f"{_G}v")), None)
            for enfant in list(roles[0]):
                roles[0].remove(enfant)
            etree.SubElement(roles[0], f"{_G}v").text = dit or "Série"
        elif role:
            roles[0].getparent().remove(roles[0])
        return
    formule.text = d.formule(texte, False)
    lues = [a for a in adresses(texte) if (a.feuille or "").casefold() == d.feuille.casefold()]
    if len(lues) != 1 or formule.text == texte:
        return
    debut, fin = (lues[0].ligne, lues[0].ligne_fin) if d.ligne else (lues[0].colonne, lues[0].colonne_fin)
    if not debut <= d.place <= fin or debut == fin:
        return
    rang = d.place - debut
    for memoire in formule.getparent():
        points = list(memoire.iter(f"{_G}pt"))
        for point in points:
            numero = int(point.get("idx") or 0)
            if d.sens < 0 and numero == rang:
                point.getparent().remove(point)
            elif numero >= rang:
                point.set("idx", str(numero + d.sens))
        for total in memoire.iter(f"{_G}ptCount"):
            total.set("val", str(int(total.get("val") or 0) + d.sens))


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
                epaisseur = _epaisseur(racine, decalage)
                self._decaler_la_grille(racine, decalage)
                self._decaler_les_voisines(piece, decalage, epaisseur)
            self._decaler_les_regles(piece, racine, decalage, nom == decalage.feuille)
        for nom in self.pieces:
            if re.match(r"xl/(?:charts/chart|chartsheets/)", nom) and nom.endswith(".xml"):
                for formule in list(self._arbre(nom).iter(f"{_G}f", f"{_GX}f")):
                    _suivre_la_serie(formule, decalage)
            elif re.match(r"xl/pivotCache/pivotCacheDefinition", nom):
                for origine in self._arbre(nom).iter(f"{_M}worksheetSource"):
                    if (origine.get("sheet") or "").casefold() == decalage.feuille.casefold() and origine.get("ref"):
                        origine.set("ref", decalage.zone(origine.get("ref")))
        for defini in list(self._arbre("xl/workbook.xml").iter(f"{_M}definedName")):
            if (defini.get("name") or "").startswith("_xlnm."):
                defini.text = self._zone_nommee(defini.text or "", decalage)
            else:
                defini.text = "" if decalage.perdue(defini.text or "", False) else decalage.formule(defini.text or "", False)
            if not defini.text:
                _oter(defini)  # Ce qu'il nommait est parti ; les formules qui le lisaient ont été vues avant.

    @staticmethod
    def _zone_nommee(texte: str, decalage: Decalage) -> str:
        """La zone d'impression et le filtre prennent la colonne ou la ligne ajoutée à leur bord. Vide : il n'en reste rien."""
        morceaux = []
        for morceau in re.split(r",(?=(?:[^']*'[^']*')*[^']*$)", texte):
            if decalage.perdue(morceau, False):
                continue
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
        sauts, vus = racine.find(f"{_M}{'rowBreaks' if d.ligne else 'colBreaks'}"), set()
        for saut in list(sauts) if sauts is not None else []:
            # « Après la ligne 5 » : la ligne 5 partie, la page se coupe après la ligne 4.
            rang = d.bouger(int(saut.get("id")), d.sens < 0)
            saut.set("id", str(rang))
            if rang < 1 or rang in vus:
                if saut.get("man") and sauts.get("manualBreakCount"):
                    sauts.set("manualBreakCount", str(int(sauts.get("manualBreakCount")) - 1))
                _oter(saut)
            vus.add(rang)

    def _decaler_les_regles(self, piece: str, racine: Any, d: Decalage, propre: bool) -> None:
        """Mises en forme conditionnelles, listes, liens, filtres, volets et extensions d'Excel 2010. Ce qui n'était que sur la ligne partie part avec elle."""
        partis: set[str | None] = set()
        for element in [e for grand in list(racine) if grand.tag != f"{_M}sheetData" for e in grand.iter()]:
            nom = _nom_local(element)
            if nom in ("sheetView", "customSheetView") and propre:
                _suivre_la_vue(element, d)
            elif nom in ("formula", "formula1", "formula2", "f") and element.text and not len(element):
                regle = next((a for a in element.iterancestors() if _nom_local(a) in ("cfRule", "dataValidation", "sparkline")), None)
                if regle is not None and d.perdue(element.text, propre, ancree=True):
                    _oter(regle)
                    continue
                bloc = next((a for a in element.iterancestors() if _nom_local(a) in ("conditionalFormatting", "dataValidation")), None)
                plage = "" if bloc is None else bloc.get("sqref") or next((x.text for x in bloc if _nom_local(x) == "sqref"), None) or ""
                element.text = d.regle(element.text, propre, plage)
            elif nom == "hyperlink" and element.get("location") and not d.perdue(element.get("location"), propre):
                element.set("location", d.formule(element.get("location"), propre))
            elif nom == "cfvo" and element.get("type") == "formula" and element.get("val"):
                element.set("val", d.formule(element.get("val"), propre))
            if not propre or nom in ("pane", "selection"):
                continue
            if nom == "sqref" and element.text:
                element.text = d.zone(element.text)
                if not element.text:
                    _oter(element.getparent())
            if nom == "autoFilter" and element.get("ref"):
                _suivre_les_filtres(element, d)
            for attribut, porteurs in (("sqref", None), ("ref", ("hyperlink", "autoFilter", "sortState", "sortCondition", "mergeCell")), ("r", ("cellWatch", "inputCells"))):
                if element.get(attribut) and (porteurs is None or nom in porteurs):
                    element.set(attribut, d.zone(element.get(attribut)))
                    if not element.get(attribut):
                        _oter(element)
                        partis.add(element.get(f"{_R}id"))
            if d.colonnes is None and element.tag == (f"{_XDR}row" if d.ligne else f"{_XDR}col"):
                element.text = str(_glisser(int(element.text or 0), d))
        self._oublier_les_liens(piece, racine, partis)

    def _oublier_les_liens(self, piece: str, racine: Any, partis: set[str | None]) -> None:
        """L'adresse mail d'une personne retirée ne reste pas dans le fichier, ni la photo d'une ligne partie."""
        encore = {v for e in racine.iter() for a, v in e.attrib.items() if a.startswith(_R)}
        perdus = {x for x in partis if x} - encore
        if not perdus:
            return
        cibles = [chemin for i, sorte, chemin in self._liees(piece) if i in perdus and sorte == "image"]
        relations = self._arbre(self._relations(piece))
        for lien in [x for x in relations if x.get("Id") in perdus]:
            relations.remove(lien)
        for cible in cibles:
            if not any(cible == c for n in self.pieces if n.endswith(".rels") for _, _, c in self._liees(_piece_de(n))):
                self.pieces.pop(cible, None)

    def _decaler_les_voisines(self, piece: str, d: Decalage, epaisseur: float) -> None:
        for _, sorte, voisine in self._liees(piece):
            if voisine not in self.pieces:
                continue
            if sorte == "table":
                _suivre_le_tableau(self._arbre(voisine), d)
            elif sorte in ("comments", "threadedComment"):
                for note in list(self._arbre(voisine).iter()):
                    if note.get("ref") and _nom_local(note) in ("comment", "threadedComment"):
                        note.set("ref", d.zone(note.get("ref")))
                        if not note.get("ref"):
                            note.getparent().remove(note)
            elif sorte == "drawing":
                self._decaler_les_dessins(voisine, d, epaisseur)
            elif sorte == "pivotTable":
                for lieu in self._arbre(voisine).iter(f"{_M}location"):
                    lieu.set("ref", d.zone(lieu.get("ref")) or lieu.get("ref"))
            elif sorte == "ctrlProp":
                racine = self._arbre(voisine)
                for attribut in ("fmlaLink", "fmlaRange"):
                    if racine.get(attribut):
                        racine.set(attribut, d.formule(racine.get(attribut), True))
            elif sorte == "vmlDrawing":
                _suivre_les_bulles(self._arbre(voisine), d)

    def _decaler_les_dessins(self, piece: str, d: Decalage, epaisseur: float) -> None:
        """Une photo posée dans une ligne part avec elle ; les autres suivent la case de leur coin, sans se déformer."""
        axe, racine, partis = ("row" if d.ligne else "col"), self._arbre(piece), set()
        for ancre in list(racine.iter(f"{_XDR}twoCellAnchor", f"{_XDR}oneCellAnchor")):
            debut, fin = ancre.find(f"{_XDR}from"), ancre.find(f"{_XDR}to")
            if debut is None or ancre.get("editAs") == "absolute":
                continue  # « Ne pas déplacer avec les cellules ».
            if not all(d.touche(int(x.find(f"{_XDR}col").text) + 1) for x in (debut, fin) if x is not None):
                continue
            rang, decalee = int(debut.find(f"{_XDR}{axe}").text), debut.find(f"{_XDR}{axe}Off")
            if fin is not None:
                bout, reste = int(fin.find(f"{_XDR}{axe}").text), int(fin.find(f"{_XDR}{axe}Off").text or 0)
                dedans = bout == rang or (bout == rang + 1 and not reste)
            else:
                dedans = int(ancre.find(f"{_XDR}ext").get("cy" if d.ligne else "cx") or 0) <= 1.5 * epaisseur
            if d.sens < 0 and rang + 1 == d.place and dedans and ancre.getparent() is racine:  # Un bouton de formulaire, plus profond, reste.
                racine.remove(ancre)
                partis |= {v for e in ancre.iter() for a, v in e.attrib.items() if a.startswith(_R)}
                continue
            neuf = _glisser(rang, d)
            debut.find(f"{_XDR}{axe}").text = str(neuf)
            if fin is not None:
                garde = ancre.get("editAs") == "oneCell" or ancre.find(f"{_XDR}pic") is not None
                arrivee = bout + neuf - rang if garde else _glisser(bout, d)
                fin.find(f"{_XDR}{axe}").text = str(max(neuf, arrivee))
                if arrivee <= neuf and int(decalee.text or 0) >= reste:
                    decalee.text = "0"
        self._oublier_les_liens(piece, racine, partis)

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
