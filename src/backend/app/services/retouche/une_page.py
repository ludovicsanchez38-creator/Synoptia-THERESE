"""« Que ça tienne sur une page » pour le fichier de la personne (0.93, Plateau, passe 10).

La copie sortait « sans aucun changement », ou le modèle abrégeait le texte pour le faire tenir. Le Word se
resserre, l'Excel s'imprime entier dans sa largeur. Le compte des pages vient du fichier, pas de la réponse.
"""

from __future__ import annotations

import re
from pathlib import Path
from shutil import move
from typing import Any
from zipfile import ZIP_DEFLATED, ZipFile

from app.services.retouche.commun import Bilan

SERRE = "une mise en page resserrée pour tenir sur une page"
_M = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
#: Les frères d'une feuille de classeur, dans l'ordre du format : ce qui vient après `pageSetup`.
_APRES_LA_PAGE = ("headerFooter", "rowBreaks", "colBreaks", "customProperties", "cellWatches", "ignoredErrors", "smartTags", "drawing", "legacyDrawing",
                  "legacyDrawingHF", "drawingHF", "picture", "oleObjects", "controls", "webPublishItems", "tableParts", "extLst")
#: Au-delà, une feuille réduite à une seule page ne se lit plus.
_LIGNES_PAR_PAGE = 60


def pages_du_fichier(chemin: Path) -> int:
    """Le nombre de pages que Word a compté à son dernier enregistrement ; 1 ne prouve rien, c'est aussi la valeur par défaut."""
    with ZipFile(chemin) as archive:
        noms = set(archive.namelist())
        proprietes = archive.read("docProps/app.xml").decode("utf-8", "replace") if "docProps/app.xml" in noms else ""
        corps = archive.read("word/document.xml").decode("utf-8", "replace") if "word/document.xml" in noms else ""
    comptees = re.search(r"<Pages>(\d{1,4})</Pages>", proprietes)
    return max(int(comptees[1]) if comptees else 1, 1 + corps.count("<w:lastRenderedPageBreak/>"))


def resserrement_demande(chemin: Path, message: str) -> bool:
    """Après un changement de nombres, respecter les pages délibérément séparées."""
    from app.services.skills.une_page import une_page_demandee

    if not une_page_demandee([message]) or pages_du_fichier(chemin) > 1:
        return False
    with ZipFile(chemin) as archive:
        return b'w:type="page"' not in archive.read("word/document.xml")


def tient_deja(fmt: str, chemin: Path) -> bool:
    """Ce Word tient déjà sur une page, avec de la marge : il n'y a rien à resserrer."""
    from app.services.skills.une_page import pages_estimees
    from docx import Document

    return fmt == "docx" and pages_du_fichier(chemin) == 1 and pages_estimees(Document(str(chemin))) <= 0.85


def rien_a_resserrer(nom: str, fmt: str, chemin: Path, bilan: Bilan) -> str:
    """À la place d'une carte qui rendrait une copie identique."""
    motif = f"il tient déjà sur une page A4. {'Si la personne en voit deux, demande-lui ce qui déborde' if fmt == 'docx' else 'Dis-le'}" if (
        tient_deja(fmt, chemin)) else f"{' '.join(bilan.avis) or 'je ne sais pas le resserrer'} Propose de le raccourcir, en disant ce que tu enlèverais"
    return f"DOCUMENT NON CRÉÉ, « {nom} » n'a pas changé : {motif}. Dis-le en une phrase. Ne prépare aucun autre document à la place."


def tenir(fmt: str, sortie: Path, bilan: Bilan) -> None:
    """Resserre la copie déjà écrite, et le dit dans le bilan."""
    if fmt == "docx":
        _le_word(sortie, bilan)
    elif fmt == "xlsx" and sortie.suffix.lower() in (".xlsx", ".xlsm"):
        _le_classeur(sortie, bilan)


def coucher(sortie: Path, bilan: Bilan) -> None:
    """« Mets-le en paysage » : la feuille se couche, le texte ne change pas."""
    from app.services.skills.une_page import mettre_en_paysage
    from docx import Document

    document = Document(str(sortie))
    if mettre_en_paysage(document):
        document.save(str(sortie))
        bilan.habit = "la page en paysage"


def _le_word(sortie: Path, bilan: Bilan) -> None:
    from app.services.skills.une_page import pages_estimees, tenir_sur_une_page
    from docx import Document

    if tient_deja("docx", sortie):
        return
    document = Document(str(sortie))
    comptees, estimees = pages_du_fichier(sortie), pages_estimees(document)
    # Word a compté deux pages là où le calcul en voit une : une image, un en-tête haut. On le croit, lui.
    echelle = max(1.0, (comptees - 0.9) / max(estimees, 0.05)) if comptees > 1 else 1.0
    if (avis := tenir_sur_une_page(document, echelle=echelle)) is not None:
        # Sept pages serrées en quatre ne sont pas une page : la copie garde sa mise en page, et c'est dit.
        bilan.avis.append(avis[0].upper() + avis[1:])
        return
    bilan.page = SERRE
    document.save(str(sortie))


def _le_classeur(sortie: Path, bilan: Bilan) -> None:
    """Chaque feuille entière dans sa largeur, en paysage si elle est large ; la ligne de titres se répète."""
    from app.services.retouche.classeur import _premier_entete
    from app.services.retouche.couleurs import lire_xml
    from lxml import etree
    from openpyxl import load_workbook
    from openpyxl.utils import get_column_letter

    classeur = load_workbook(sortie)
    reglages: dict[str, tuple[bool, int, int]] = {}
    for feuille in classeur.worksheets:
        large = sum((feuille.column_dimensions[get_column_letter(c)].width or 9) for c in range(1, feuille.max_column + 1))
        reglages[feuille.title] = (large > 88, feuille.max_row, _premier_entete(feuille)[0])
    chemins = _parties_des_feuilles(sortie)
    provisoire = sortie.with_name(f"{sortie.stem}.une-page{sortie.suffix}")
    longues = 0
    with ZipFile(sortie) as lu, ZipFile(provisoire, "w", ZIP_DEFLATED) as ecrit:
        for info in lu.infolist():
            octets = lu.read(info)
            nom = next((n for n, c in chemins.items() if c == info.filename), None)
            if nom in reglages:
                paysage, lignes, _ = reglages[nom]
                longues += lignes > _LIGNES_PAR_PAGE
                octets = etree.tostring(_regler(lire_xml(octets), paysage, lignes), xml_declaration=True, encoding="UTF-8", standalone=True)
            elif info.filename == "xl/workbook.xml":
                racine = lire_xml(octets)
                _repeter_les_titres(racine, {n: e for n, (_, lignes, e) in reglages.items() if lignes > _LIGNES_PAR_PAGE})
                octets = etree.tostring(racine, xml_declaration=True, encoding="UTF-8", standalone=True)
            ecrit.writestr(info, octets)
    move(str(provisoire), str(sortie))
    bilan.page = "une impression réglée sur " + ("toute sa largeur, avec les titres répétés à chaque page" if longues else "une seule page")


def _parties_des_feuilles(chemin: Path) -> dict[str, str]:
    """« Ventes 2026 » -> xl/worksheets/sheet1.xml."""
    from app.services.retouche.couleurs import lire_xml

    with ZipFile(chemin) as archive:
        liens = {r.get("Id"): str(r.get("Target")) for r in lire_xml(archive.read("xl/_rels/workbook.xml.rels"))}
        feuilles = [(f.get("name"), next((v for c, v in f.attrib.items() if str(c).endswith("}id")), "")) for f in lire_xml(archive.read("xl/workbook.xml")).iter(f"{_M}sheet")]
    return {str(nom): (cible.lstrip("/") if cible.startswith("/") else f"xl/{cible}") for nom, lien in feuilles if (cible := liens.get(lien, ""))}


def _regler(racine: Any, paysage: bool, lignes: int) -> Any:
    from lxml import etree

    proprietes = racine.find(f"{_M}sheetPr")
    if proprietes is None:
        proprietes = etree.Element(f"{_M}sheetPr")
        racine.insert(0, proprietes)
    ajuster = proprietes.find(f"{_M}pageSetUpPr")
    if ajuster is None:
        ajuster = etree.SubElement(proprietes, f"{_M}pageSetUpPr")
    ajuster.set("fitToPage", "1")
    page = racine.find(f"{_M}pageSetup")
    if page is None:
        page = etree.Element(f"{_M}pageSetup")
        suivant = next((e for e in racine if etree.QName(e).localname in _APRES_LA_PAGE), None)
        if suivant is not None:
            suivant.addprevious(page)
        else:
            racine.append(page)
        page.set("paperSize", "9")
    page.attrib.pop("scale", None)
    if paysage or page.get("orientation") is None:
        page.set("orientation", "landscape" if paysage else "portrait")
    page.set("fitToWidth", "1")
    page.set("fitToHeight", "0" if lignes > _LIGNES_PAR_PAGE else "1")
    for coupure in racine.findall(f"{_M}colBreaks"):
        racine.remove(coupure)
    return racine


def _repeter_les_titres(racine: Any, entetes: dict[str, int]) -> None:
    from lxml import etree

    noms = [f.get("name") for f in racine.iter(f"{_M}sheet")]
    definis = racine.find(f"{_M}definedNames")
    for nom, ligne in entetes.items():
        rang = str(noms.index(nom))
        if definis is not None and any(d.get("name") == "_xlnm.Print_Titles" and d.get("localSheetId") == rang for d in definis):
            continue
        if definis is None:
            definis = etree.Element(f"{_M}definedNames")
            avant = racine.find(f"{_M}externalReferences")
            (racine.find(f"{_M}sheets") if avant is None else avant).addnext(definis)
        titre = etree.SubElement(definis, f"{_M}definedName", name="_xlnm.Print_Titles", localSheetId=rang)
        titre.text = "'" + str(nom).replace("'", "''") + f"'!${ligne}:${ligne}"
