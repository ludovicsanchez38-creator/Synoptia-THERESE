"""Un classeur qu'on peut montrer et imprimer (0.93).

Banc du 21/12 : les chiffres étaient justes et la feuille brute. Un devis de
huit colonnes s'imprimait sur trois pages, 52,2191780821918 s'affichait en
entier, le total ne se distinguait pas des lignes, rien ne disait quelles
cases se modifient.

L'habillage passe en dernier, sur le classeur calculé : il ne déplace aucune
ligne et ne change ni valeur ni formule, seulement ce qui se voit.
"""

from __future__ import annotations

import copy
import datetime
import logging
import math
import re
import unicodedata
from collections import defaultdict
from collections.abc import Iterable, Sequence
from types import SimpleNamespace
from typing import Any

from app.services.skills.apercu_classeur import (
    FORMAT_DU_MOIS,
    NOTE_DES_SAISIES,
    colonne_de_mois,
    valeur_affichee,
)
from app.services.skills.couleur_d_etat import colorer_l_etat, etat_vise
from app.services.skills.formules_tableur import references_de, valeurs_des_formules
from app.services.style_document import Palette, contraste, lisible_sur, melange, portions_colorees
from openpyxl.formatting.rule import CellIsRule, FormulaRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter, range_boundaries

logger = logging.getLogger(__name__)

_FOND_DE_SAISIE = "FFF8E1"
#: « Écris plus gros » : tout grandit ensemble, colonnes et lignes comprises.
_AGRANDIR = 1.35
#: Les mots d'une formule qui appellent un geste : « À recommander », « En retard ».
_ALERTE_RE = re.compile(
    r"\bà commander\b|\brecommander\b|réapprovisionn|\balerte\b|\brupture\b|\bretard\b|dépass|\burgent|insuffisant|\bmanqu|"
    r"impayé|\bà relancer\b|\bcritique\b|sous le seuil", re.IGNORECASE)
_SANS_ALERTE_RE = re.compile(r"\b(?:pas|aucune?|sans|hors)\b", re.IGNORECASE)
_FOND_D_ALERTE, _ENCRE_D_ALERTE = "FCE4D6", "9C2F0B"
_ENCRE_DE_SAISIE = "1F4FBF"
_TOTAL_RE = re.compile(
    r"^\s*(?:(?:montant|prix)\s+)?(?:(?:sous-)?total|net à payer|reste à payer|résultat|bénéfice|marge nette|solde)\b", re.IGNORECASE)
_TAUX_RE = re.compile(r"\b(?:taux|marge|part|pourcentage|proportion|occupation|remplissage)\b", re.IGNORECASE)
_COLONNE_SANS_MILLIERS_RE = re.compile(r"\b(?:année|an|exercice|code|réf|référence|n°|numéro|siret|téléphone|cp|postal)\b", re.IGNORECASE)


def _est_formule(valeur: Any) -> bool:
    return isinstance(valeur, str) and valeur.startswith("=") and len(valeur) > 1


def _cases_de_saisie(wb: Any, lignes_de_donnees: set[tuple[str, int]]) -> set[tuple[str, int, int]]:
    """Les nombres écrits qu'une formule lit un par un (une quantité, un prix,
    un taux) et les cases vides qu'une formule attend (un planning à remplir).
    Ceux qu'une somme parcourt en bloc sont des données."""
    lues: set[tuple[str, int, int]] = set()
    vides: set[tuple[str, int, int]] = set()
    for ws in wb.worksheets:
        for rangee in ws.iter_rows():
            for cellule in rangee:
                if _est_formule(cellule.value):
                    for feuille, c1, l1, c2, l2 in references_de(cellule.value, ws.title):
                        if feuille not in wb.sheetnames:
                            continue
                        if (c1, l1) == (c2, l2):
                            lues.add((feuille, l1, c1))
                        if (c2 - c1 + 1) * (l2 - l1 + 1) <= 600:
                            vides.update(
                                (feuille, ligne, colonne)
                                for ligne in range(l1, l2 + 1) if (feuille, ligne) in lignes_de_donnees
                                for colonne in range(c1, c2 + 1)
                                if wb[feuille].cell(row=ligne, column=colonne).value in (None, "")
                                and not _TOTAL_RE.match(str(wb[feuille].cell(row=ligne, column=1).value or "")))
    return vides | {
        (feuille, ligne, colonne) for feuille, ligne, colonne in lues
        if isinstance(valeur := wb[feuille].cell(row=ligne, column=colonne).value, (int, float, datetime.date))
        and not isinstance(valeur, bool)
    }


def _format_lisible(cellule: Any, valeur: Any, entete: str, libelle: str) -> str | None:
    """Un format pour un nombre qui n'en a pas : milliers séparés, deux
    décimales au plus, un taux en pourcentage. Les années et les codes restent
    tels quels."""
    if cellule.number_format not in ("General", "0"):
        return None
    if (valeur is None and _est_formule(cellule.value) and "/" in cellule.value and "100" not in cellule.value
            and "€" not in entete + libelle and _TAUX_RE.search(libelle or entete)):
        return "0.0%"
    if valeur is None and _est_formule(cellule.value) and re.search(r"€|\bEUR\b", libelle or entete):
        return '#,##0.00" €"'
    if valeur is None and _est_formule(cellule.value) and re.search(r"/|AVERAGE\(", cellule.value):
        return "#,##0.00"  # un quotient que le moteur ne sait pas calculer d'avance
    if not isinstance(valeur, (int, float)) or isinstance(valeur, bool):
        return None
    if (0 < abs(valeur) < 1 and "%" not in entete + libelle and _TAUX_RE.search(f"{entete} | {libelle}")):
        return "0%" if abs(valeur * 100 - round(valeur * 100)) < 1e-6 else "0.0%"
    if _COLONNE_SANS_MILLIERS_RE.search(entete) or (float(valeur).is_integer() and 1900 <= abs(valeur) <= 2100):
        return None
    arrondi = round(float(valeur), 2)
    if arrondi.is_integer():
        return "#,##0" if abs(arrondi) >= 1000 or _est_formule(cellule.value) else None
    return "#,##0.00" if round(arrondi, 1) != arrondi or abs(arrondi) < 10 else "#,##0.0"


def _pourcentage_herite(wb: Any, ws: Any, cellule: Any) -> str | None:
    """Une formule qui recopie un taux, ou qui divise au pied d'une colonne de
    taux, est un taux : « 52,2 % », pas « 0,52 ». Un seul taux au-dessus ne
    dit rien : sous « Marge » vient « Chiffre d'affaires moyen par mois »."""
    if cellule.number_format != "General" or not _est_formule(cellule.value):
        return None
    source, pied, copie = None, False, None
    if copie := re.fullmatch(r"=(?:'([^']+)'!|([^'!]+)!)?\$?([A-Z]{1,3})\$?(\d+)", cellule.value):
        nom = copie.group(1) or copie.group(2) or ws.title
        source = wb[nom][f"{copie.group(3)}{copie.group(4)}"] if nom in wb.sheetnames else None
    elif "/" in cellule.value and cellule.row > 3:
        source, pied = ws.cell(row=cellule.row - 1, column=cellule.column), True
    if copie and source is not None and source.number_format not in ("General", "@") and not source.is_date:
        return str(source.number_format)  # un montant recopié reste un montant
    if source is None or "%" not in str(source.number_format):
        return None
    if pied and not all("%" in str(ws.cell(row=cellule.row - pas, column=cellule.column).number_format) for pas in (2, 3)):
        return None
    return str(source.number_format)


def _largeurs(ws: Any, lignes: Iterable[int], entetes: Iterable[int], affiches: dict[tuple[int, int], str]) -> dict[int, float]:
    """Largeur de chaque colonne d'après ce qui s'affiche. Un en-tête se plie
    sur deux lignes plutôt que d'élargir une colonne de chiffres."""
    largeurs: dict[int, float] = defaultdict(lambda: 9.0)
    for ligne in lignes:
        for (rang, colonne), texte in affiches.items():
            if rang == ligne:
                largeurs[colonne] = max(largeurs[colonne], min(max(map(len, texte.split("\n"))) + 2.5, 46))
    for ligne in entetes:
        for cellule in ws[ligne]:
            texte = str(cellule.value or "")
            mot = max((len(m) for m in texte.split()), default=0)
            largeurs[cellule.column] = max(largeurs[cellule.column], min(max(mot, math.ceil(len(texte) / 2)) + 3, 32))
    return largeurs


def _montrer_les_alertes(ws: Any, donnees: list[int]) -> None:
    """Une formule qui répond « À recommander » se voit d'un coup d'œil : la
    couleur suit le résultat quand les chiffres changent."""
    if not donnees:
        return
    alertes: dict[int, set[str]] = defaultdict(set)
    debuts: set[str] = set()  # « Recommander » & 3 & « bouteilles » : le mot ouvre la réponse
    for ligne in donnees:
        for cellule in ws[ligne]:
            if _est_formule(cellule.value):
                for mot in re.findall(r'"([^"]{2,40})"', cellule.value):
                    if _ALERTE_RE.search(mot) and not _SANS_ALERTE_RE.search(mot):
                        alertes[cellule.column].add(mot)
                        if "&" in cellule.value:
                            debuts.add(mot)
    for colonne, mots in alertes.items():
        lettre = get_column_letter(colonne)
        # En gras et parfois en capitales, le mot doit tenir dans sa colonne.
        ws.column_dimensions[lettre].width = max(ws.column_dimensions[lettre].width, max(map(len, mots)) * 1.35 + 3)
        for mot in sorted(mots):
            aspect = {"font": Font(bold=True, color=_ENCRE_D_ALERTE),
                      "fill": PatternFill("solid", bgColor=_FOND_D_ALERTE, fgColor=_FOND_D_ALERTE)}
            ws.conditional_formatting.add(
                f"{lettre}{min(donnees)}:{lettre}{max(donnees)}",
                FormulaRule(formula=[f'ISNUMBER(SEARCH("{mot.strip()}",{lettre}{min(donnees)}))'], **aspect) if mot in debuts
                else CellIsRule(operator="equal", formula=[f'"{mot}"'], **aspect))


def _lignes_a_remplir(wb: Any, poses: list[Any]) -> list[Any]:
    """0.94 : « une vingtaine de lignes » vides, entre l'en-tête et le total : des cases où écrire. Le quadrillage est masqué, il
    ne restait qu'un grand blanc. Une seule ligne vide reste une respiration."""
    blanches: dict[tuple[str, int], int] = defaultdict(int)
    for p in poses:
        if p.genre == "vide" and not wb[p.feuille].cell(row=p.ligne, column=1).value:
            blanches[p.feuille, p.table] += 1
    return [SimpleNamespace(feuille=p.feuille, ligne=p.ligne, genre="donnee", table=p.table, markdown=p.markdown)
            if p.genre == "vide" and blanches[p.feuille, p.table] >= 2 and not wb[p.feuille].cell(row=p.ligne, column=1).value else p
            for p in poses]


def _format_a_la_saisie(entete: str) -> str | None:
    """Le format d'une case encore vide : « 45 » tapé sous « Prix (€) » se lit « 45,00 € »."""
    if re.search(r"€|\bEUR\b", entete):
        return '#,##0.00" €"'
    return "DD/MM/YYYY" if re.match(r"\s*(?:date|échéance)\b", entete, re.IGNORECASE) else None


def habiller(wb: Any, poses: list[Any], palette: Palette) -> None:
    """Couleurs du document, totaux, formats, largeurs."""
    poses = _lignes_a_remplir(wb, poses)
    try:
        calcules = valeurs_des_formules(wb)
    except Exception:  # noqa: BLE001 - sans calcul, les formats se devinent moins bien
        calcules = {}
    saisies = _cases_de_saisie(wb, {(p.feuille, p.ligne) for p in poses if p.genre == "donnee"})
    accent = palette.accent if contraste("FFFFFF", palette.accent) >= 4.5 or contraste("111111", palette.accent) >= 7 else palette.accent_texte
    encre = "FFFFFF" if contraste("FFFFFF", accent) >= 4.5 else "111111"
    fond_entete, fond_total = PatternFill("solid", fgColor=accent), PatternFill("solid", fgColor=melange("FFFFFF", accent, 0.1))
    fond_saisie, sans_fond = PatternFill("solid", fgColor=_FOND_DE_SAISIE), PatternFill(fill_type=None)
    filet = Side(style="thin", color=melange(palette.filet, "FFFFFF", 0.15))
    trait = Side(style="medium", color=palette.seconde or accent)
    corps, titres = palette.police_corps, palette.police_titre

    for ws in wb.worksheets:
        rangs = [p for p in poses if p.feuille == ws.title]
        entetes = [p.ligne for p in rangs if p.genre == "entete"]
        donnees = [p.ligne for p in rangs if p.genre == "donnee"]
        if not rangs:
            continue
        ws.sheet_view.showGridLines = False
        for plage in [str(m) for m in ws.merged_cells.ranges if m.min_row == m.max_row == 1]:
            ws.unmerge_cells(plage)
        titre = ws.cell(row=1, column=1)
        titre.font = Font(name=titres, size=17, bold=True, color=palette.titre)
        titre.alignment = Alignment(horizontal="left", vertical="center")

        affiches: dict[tuple[int, int], str] = {}
        entete_de: dict[int, dict[int, str]] = {}
        courant: dict[int, str] = {}
        for pose in rangs:
            if pose.genre == "entete":
                rang = [c for c in ws[pose.ligne]]
                while rang and rang[-1].value in (None, ""):
                    rang.pop()
                courant = {c.column: str(c.value or "") for c in rang}
            elif pose.genre == "donnee" and courant:
                # Un récapitulatif dont l'en-tête est plus court que ses lignes :
                # tout le tableau prend la même largeur.
                plein = max((c.column for c in ws[pose.ligne] if c.value not in (None, "")), default=0)
                for colonne in range(max(courant) + 1, plein + 1):
                    courant[colonne] = ""
            entete_de[pose.ligne] = courant
        for colonne in {c for ligne in donnees for c in entete_de[ligne]}:
            siennes = [ws.cell(row=ligne, column=colonne) for ligne in donnees if colonne in entete_de[ligne]]
            if colonne_de_mois(entete_de[siennes[0].row][colonne], [c.value for c in siennes]):
                for cellule in siennes:
                    if isinstance(cellule.value, datetime.date):
                        cellule.number_format = FORMAT_DU_MOIS
        for ligne in donnees:
            largeur = max([*entete_de[ligne], 1]) if entete_de[ligne] else ws.max_column
            cellules = [ws.cell(row=ligne, column=c) for c in range(1, largeur + 1)]
            total = any(isinstance(c.value, str) and _TOTAL_RE.match(c.value) for c in cellules)
            for cellule in cellules:
                valeur = calcules.get((ws.title, ligne, cellule.column), cellule.value) if _est_formule(cellule.value) else cellule.value
                if cellule.value in (None, "") and not total and cellule.number_format == "General" and (
                        saisi := _format_a_la_saisie(entete_de[ligne].get(cellule.column, ""))):
                    cellule.number_format = saisi
                if herite := _pourcentage_herite(wb, ws, cellule):
                    cellule.number_format = herite
                if nouveau := _format_lisible(cellule, valeur, entete_de[ligne].get(cellule.column, ""),
                                                  str(cellules[0].value or "") if cellule.column > 1 else ""):
                    cellule.number_format = nouveau
                try:
                    affiches[(ligne, cellule.column)] = str(valeur_affichee(valeur, cellule.number_format))
                except Exception:  # noqa: BLE001 - une valeur inattendue garde une largeur moyenne
                    affiches[(ligne, cellule.column)] = str(valeur or "")[:14]
                if valeur is None and _est_formule(cellule.value):
                    # Un résultat que THÉRÈSE ne sait pas calculer garde la place d'un montant : « ### » à la place du total, sinon.
                    affiches[(ligne, cellule.column)] = "1 234 567,00 €"
                saisie = (ws.title, ligne, cellule.column) in saisies
                cellule.font = Font(
                    name=corps, size=11, bold=bool(cellule.font.bold) or total, italic=bool(cellule.font.italic),
                    color=_ENCRE_DE_SAISIE if saisie else palette.titre if total else palette.texte)
                cellule.fill = fond_saisie if saisie else fond_total if total else sans_fond
                cellule.border = Border(bottom=filet, top=trait if total else None)
                alignement = cellule.alignment.horizontal
                if _est_formule(cellule.value) and isinstance(valeur, str) and re.search(r"[^\W\d_]{2}", valeur):
                    alignement = "left"  # la réponse d'une formule en mots, « Stock OK »
                longue = isinstance(valeur, str) and (len(valeur) > 44 or "\n" in valeur)
                # Un texte après une colonne de chiffres ne se colle pas à eux.
                retrait = 1 if alignement == "left" and cellule.column > 1 else 0
                cellule.alignment = Alignment(horizontal=alignement, vertical="center", wrap_text=longue or None, indent=retrait)

        largeurs = _largeurs(ws, donnees, entetes, affiches)
        for colonne, largeur_colonne in largeurs.items():
            ws.column_dimensions[get_column_letter(colonne)].width = round(largeur_colonne, 1)
        for ligne in donnees:
            plis = max((sum(max(1, math.ceil(len(x) * 1.05 / largeurs[colonne])) for x in texte.split("\n"))
                        for (rang_lu, colonne), texte in affiches.items() if rang_lu == ligne), default=1)
            # Un planning vide se remplit aussi au stylo : des lignes hautes.
            vides = sum(ws.cell(row=ligne, column=c).value in (None, "") for c in entete_de[ligne])
            # Une ligne qui ne fait que totaliser n'attend rien de la personne.
            attendue = (not any(_est_formule(ws.cell(row=ligne, column=c).value) for c in entete_de[ligne])
                        or any((ws.title, ligne, c) in saisies for c in entete_de[ligne]))
            a_remplir = len(entete_de[ligne]) >= 5 and vides >= 0.6 * len(entete_de[ligne]) and attendue
            if a_remplir:
                # Des cases, pas seulement des lignes : on y écrit.
                for c in entete_de[ligne]:
                    case = ws.cell(row=ligne, column=c)
                    case.border = Border(left=filet, right=filet, top=filet, bottom=filet)
                    ws.column_dimensions[get_column_letter(c)].width = max(largeurs[c], 14)
            ws.row_dimensions[ligne].height = 34 if a_remplir else 18 if plis <= 1 else 15 * plis + 4
        for ligne in entetes:
            plis = 1
            for cellule in ws[ligne]:
                if cellule.column > max(entete_de[ligne] or {1: ""}):
                    continue
                dessous = next((ws.cell(row=r, column=cellule.column) for r in donnees if r > ligne), None)
                a_droite = dessous is not None and dessous.alignment.horizontal == "right"
                cellule.font = Font(name=corps, size=11, bold=True, color=encre)
                cellule.fill = fond_entete
                cellule.border = Border()
                cellule.alignment = Alignment(
                    horizontal="right" if a_droite else "left", vertical="center", wrap_text=True,
                    indent=0 if a_droite or cellule.column == 1 else 1)
                plis = max(plis, math.ceil((len(str(cellule.value or "")) + 1) / largeurs[cellule.column]))
            ws.row_dimensions[ligne].height = 22 if plis == 1 else 16 * min(plis, 3) + 4
        _montrer_les_alertes(ws, donnees)
        for pose in rangs:
            if pose.genre == "vide" and ws.cell(row=pose.ligne, column=1).value:
                ws.cell(row=pose.ligne, column=1).font = Font(name=titres, size=13, bold=True, color=palette.titre)

        # La mention reste en bas ; la règle des cases à modifier la précède.
        derniere = max(donnees + entetes)
        for ligne in range(derniere + 1, ws.max_row + 1):
            mention = ws.cell(row=ligne, column=1)
            if isinstance(mention.value, str) and mention.value.startswith("Rédigé avec"):
                mention.font = Font(name=corps, size=8, italic=True, color="808080")
                if any(feuille == ws.title for feuille, _, _ in saisies) and ligne - 1 > derniere:
                    note = ws.cell(row=ligne - 1, column=1)
                    if note.value is None:
                        note.value = NOTE_DES_SAISIES
                        note.font = Font(name=corps, size=10, italic=True, color=palette.doux)
        if entetes:
            large = max(entete_de[entetes[0]] or {1: ""}) > 7
            ws.freeze_panes = f"{'B' if large else 'A'}{entetes[0] + 1}"


def _plat(texte: Any) -> str:
    # « Lozac'h » que le modèle recopie, « Lozac’h » dans le fichier : la même personne.
    lu = unicodedata.normalize("NFKD", str(texte if texte is not None else "").casefold())
    return re.sub("[’‘ʼ`´]", "'", "".join(c for c in lu if not unicodedata.combining(c))).strip()


def _dit(cellule: Any) -> str:
    """Ce que la case dit : « 68,40 € », « 68.4 » et 68,4 sont le même."""
    valeur = cellule.value
    if isinstance(valeur, bool):
        return "oui" if valeur else "non"
    if isinstance(valeur, (int, float)):
        return f"{round(float(valeur), 2):g}"
    if isinstance(valeur, datetime.date):
        return valeur.strftime("%d/%m/%Y")
    texte = _plat(valeur)
    nombre = re.fullmatch(r"(-?\d[\d\s\u00a0\u202f]*(?:[.,]\d+)?)\s*(?:€|eur|euros?)?", texte)
    return f"{round(float(re.sub(r'[^0-9.-]', '', nombre[1].replace(',', '.'))), 2):g}" if nombre and nombre[1].count(".") <= 1 else texte


def _listes_accolees(titres: list[str], debut: int, criteres: set[str]) -> list[range]:
    """Deux intitulés communs ancrent les listes, même si les achats diffèrent.

    Le retour du premier intitulé délimite aussi les listes de largeurs
    différentes. À défaut, le critère commun en fin de liste ou un motif
    périodique permettent de retrouver les limites.
    """
    largeur = len(titres)
    departs = [i for i, t in enumerate(titres) if t and t == titres[0]]
    if len(departs) > 1:
        bornes = [*departs, largeur]
        blocs = [range(i, j) for i, j in zip(bornes, bornes[1:], strict=False)]
        communs = set.intersection(*({titres[i] for i in bloc if titres[i]} for bloc in blocs))
        if len(communs) >= 2:
            return [range(debut + b.start, debut + b.stop) for b in blocs]
    # Le même critère clôt chaque tableau. L’un peut comporter un prix
    # ou une description de plus. Il faut au moins une colonne avant l’état.
    if titres[-1] in criteres:
        fins = [i + 1 for i, t in enumerate(titres) if t == titres[-1]]
        bornes = [0, *fins]
        if len(fins) > 1 and all(b - a >= 2 for a, b in zip(bornes, fins, strict=False)):
            return [range(debut + a, debut + b) for a, b in zip(bornes, fins, strict=False)]
    for pas in range(2, largeur // 2 + 1):
        if largeur % pas:
            continue
        stables = {t for i, t in enumerate(titres[:pas]) if t and all(x == t for x in titres[i::pas])}
        if len(stables) >= 2:
            return [range(c, c + pas) for c in range(debut, debut + largeur, pas)]
    return [range(debut, debut + largeur)]


def _listes(ws: Any, titre: int, lignes: list[int], criteres: set[str]) -> list[range]:
    """Une colonne entièrement vide sépare deux listes. Sans gouttière,
    la répétition de la suite des titres marque le début de la suivante."""
    titres = [_plat(c.value) for c in ws[titre]]
    occupees = {c for c, t in enumerate(titres, 1) if t}
    libres = set(range(1, len(titres) + 1)) - occupees
    for r in lignes:
        if not libres:
            break
        pleines = {c for c in libres if ws.cell(r, c).value not in (None, "")}
        occupees.update(pleines)
        libres -= pleines
    # Les bornes fournies par Excel priment sur les ressemblances des titres.
    tableaux = {a: b + 1 for table in ws.tables.values()
                for a, r, b, _ in [range_boundaries(table.ref)] if r == titre}
    listes: list[range] = []
    debut = 1
    for fin in range(1, len(titres) + 2):
        if fin < debut or (fin in occupees and fin not in tableaux):
            continue
        if debut < fin:
            listes.extend(_listes_accolees(titres[debut - 1:fin - 1], debut, criteres))
        if fin in tableaux:
            debut = tableaux[fin]
            listes.append(range(fin, debut))
        else:
            debut = fin + 1
    return listes


def _colonnes_du_critere(ws: Any, titre: int, colonnes: range, nom: str) -> list[int]:
    titres = {c: _plat(ws.cell(titre, c).value) for c in colonnes}
    return [c for c, t in titres.items() if t == nom] or [
        c for c, t in titres.items() if t and nom and (t in nom or nom in t)]


#: « samedi 5 décembre », « lundi », « 9 h 30 », « semaine 12 » : le titre d'une colonne de planning. Une ligne y tient plusieurs personnes.
_MOMENT_RE = re.compile(
    r"^(?:(?:lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche)s?|(?:lun|mar|mer|jeu|ven|sam|dim)\.?)\b|"
    r"\b(?:janvier|fevrier|mars|avril|mai|juin|juillet|aout|septembre|octobre|novembre|decembre)\b|"
    r"^(?:semaine|sem\.?|s)\s*\d{1,2}\b|^\d{1,2}\s*h(?:\s*\d{2})?\b|^\d{1,2}[/.-]\d{1,2}(?:[/.-]\d{2,4})?$|^(?:matin|midi|apres-midi|soir)\b")
#: Ce qui dit l'état d'une ligne entière, et non le nom de quelqu'un.
_ETAT_RE = re.compile(r"^(?:oui|non|x|ok|ko|vide|libre|(?:pas |non |deja )?(?:regle|paye|impaye|solde|fait|livre|signe|rendu|valide|recu)e?s?|a \w+|en \w+(?: \w+)?|annule\w*|[\W\d]*)$")


#: « Mme Lozac’h », « M. Riou », « Dr Blanc ».
_PERSONNE_RE = re.compile(r"^(?:m\.|mr|mme|mlle|monsieur|madame|dr|me)\s+\w")


def _seulement_la_case(ws: Any, titre: int, plage: range, col: int, voulu: str, lignes: Sequence[int]) -> bool:
    """« Leurs noms en rouge », sur un planning de trois samedis : chaque ligne tient trois clients, seule la case nommée se colore.

    Toute la ligne prise, sept clients à jour passaient pour des impayés. Dans une liste ordinaire (« Réglé : non »), la ligne reste celle d'une personne."""
    if _ETAT_RE.match(voulu):
        return False
    titres = {c: _plat(ws.cell(titre, c).value) for c in plage}
    # « samedi 5 décembre », « samedi 12 décembre » ; « Pont 1 », « Pont 2 » : des colonnes qui se valent.
    racines = {c: "moment" if _MOMENT_RE.search(t) else re.sub(r"\s*(?:n°\s*)?(?:\d+|\b[a-z])$", "", t) for c, t in titres.items() if t}
    if racines.get(col) and racines[col] != titres[col] and sum(r == racines[col] for r in racines.values()) >= 2:
        return True
    # Un nom désigné, et d'autres personnes dans une autre colonne de la même liste.
    return _PERSONNE_RE.match(voulu) is not None and any(_PERSONNE_RE.match(_plat(ws.cell(r, c).value)) for c in plage if c != col for r in lignes)


def _nom_de_ligne(ws: Any, titre: int, ligne: int, colonnes: range, *, par_critere: bool) -> str:
    """Conserver la référence citée. Pour un critère, préférer le nom dans les limites de la liste."""
    noms = [c for c in colonnes if _plat(ws.cell(titre, c).value) in ("nom", "client")] if par_critere else []
    if len(noms) == 1:
        nom = ws.cell(ligne, noms[0]).value
        if isinstance(nom, str) and nom.strip() and not _est_formule(nom):
            return nom
    cases = [ws.cell(ligne, c).value for c in colonnes]
    return str(next((v for v in cases if isinstance(v, str) and not _est_formule(v) and re.search(r"[^\W\d_]", v)), cases[0]))


def _sous_ce_titre(ws: Any, cellule: Any, titre: str, entetes: set[tuple[str, int]]) -> bool:
    """La colonne de cette case porte ce titre, ou aucune ne le porte."""
    rang = max((ligne for feuille, ligne in entetes if feuille == ws.title and ligne < cellule.row), default=0)
    titres = [str(ws.cell(rang, c).value or "").strip().casefold() for c in range(1, ws.max_column + 1)] if rang else []
    return titre.casefold() not in titres or titres[cellule.column - 1] == titre.casefold()


def retoucher_l_aspect(wb: Any, poses: Sequence[Any], demande: dict[str, Any] | None, *, dites: list[str] | None = None, vues: set[str] | None = None, avis: list[str] | None = None) -> bool:
    """Les passages colorés et les gros caractères demandés. Un libellé de
    ligne colore sa ligne, un en-tête les valeurs de sa colonne : « mets le
    total en rouge » vise le montant autant que le mot. L'en-tête garde son
    encre, faite pour son bandeau. « Mets sa case en orange » remplit la case.
    Vrai si un passage a été trouvé. `dites` reçoit le nom des lignes colorées,
    `vues` ce que contient la colonne d'un critère."""
    trouve = False
    tous = (demande or {}).get("mots") or []
    criteres = [m for m in tous if "critere" in m]
    calcules: dict[tuple[str, int, int], Any] = {}
    if criteres:
        # 0.94 : « les restes de 180 et 190 en rouge » : ces restes sont des formules. Annoncés en couleur, ils restaient noirs.
        try:
            calcules = {cle: v for cle, v in valeurs_des_formules(wb).items() if v is not None}
        except Exception:  # noqa: BLE001 - sans calcul, les cases saisies se lisent encore
            logger.debug("Valeurs calculées illisibles pour le coloriage", exc_info=True)
    demande = {**(demande or {}), "mots": [m for m in tous if "critere" not in m]}
    entetes = {(p.feuille, p.ligne) for p in poses if p.genre == "entete"}
    donnees = {(p.feuille, p.ligne) for p in poses if p.genre == "donnee"}
    for ws in wb.worksheets:
        a_colorer: dict[tuple[int, int], dict[str, Any]] = {}
        par_ligne: dict[int, list[range]] = {}
        cases_nommees: set[tuple[int, int]] = set()
        groupes: list[tuple[int, list[int], range]] = []
        citees = [(mot, [v for x in mot["texte"].split("|") if (v := _dit(SimpleNamespace(value=x.strip())))])
                  for mot in demande["mots"] if "|" in mot["texte"]]
        titres = sorted(r for f, r in entetes if f == ws.title)
        for i, titre in enumerate(titres):
            fin = titres[i + 1] if i + 1 < len(titres) else math.inf
            suivantes = sorted({p.ligne for p in poses if p.feuille == ws.title and p.genre in ("donnee", "vide")
                                and titre < p.ligne < fin})
            colonnes = {_plat(m["colonne"]) for m in tous if m.get("colonne")}
            entete = [str(c.value or "") for c in ws[titre]]
            for mot in demande["mots"]:
                if not mot.get("colonne") and (etat := etat_vise(mot["texte"], entete)):
                    colonnes.add(_plat(entete[etat[0]]))
            candidates = _listes(ws, titre, [r for r in suivantes if (ws.title, r) in donnees], colonnes)
            listes = []
            for plage in candidates:
                # Si les bornes restent incertaines, ne jamais désigner le
                # voisin comme impayé en prenant le premier état de la ligne.
                doublon = next((cs for nom in sorted(colonnes)
                                if len(cs := _colonnes_du_critere(ws, titre, plage, nom)) > 1), None)
                if doublon:
                    if avis is not None:
                        nom = entete[doublon[0] - 1]
                        avis.append(f"Dans « {ws.title} », « {nom} » figure plusieurs fois. Je ne peux pas séparer les listes. "
                                    "Ces lignes gardent leurs couleurs. Laisse une colonne vide entre les listes.")
                    continue
                listes.append(plage)
            groupes.extend((titre, suivantes, plage) for plage in listes)
            filtres = [(plage, mot, col, _dit(SimpleNamespace(value=mot["critere"])))
                       for plage in listes for mot in criteres
                       for col in _colonnes_du_critere(ws, titre, plage, _plat(mot["colonne"]))]
            par_case = {(plage, col, voulu) for plage, _, col, voulu in filtres if _seulement_la_case(ws, titre, plage, col, voulu, suivantes)}
            for ligne in suivantes:
                if (ws.title, ligne) not in donnees:
                    continue
                par_ligne[ligne] = listes
                for plage, mot, col, voulu in filtres:
                    valeurs = [ws.cell(ligne, c).value for c in plage]
                    if all(v in (None, "") for v in valeurs) or any(isinstance(v, str) and _TOTAL_RE.match(v) for v in valeurs):
                        continue
                    case = ws.cell(ligne, col)
                    lue = calcules.get((ws.title, ligne, col), case.value)
                    dit = _dit(SimpleNamespace(value=lue))
                    if vues is not None:
                        vues.add(str(lue if dit else "vide"))
                    if dit == voulu:
                        nommee = (plage, col, voulu) in par_case
                        for c in [col] if nommee else plage:
                            a_colorer.setdefault((ligne, c), mot)
                        if nommee:
                            cases_nommees.add((ligne, col))
                for mot, voulues in citees:
                    for plage in listes:
                        if len(voulues) >= 2 and [v for c in plage if (v := _dit(ws.cell(ligne, c)))][:len(voulues)] == voulues:
                            for c in plage:
                                a_colorer.setdefault((ligne, c), mot)
        for rangee in (ws.iter_rows() if demande["mots"] else ()):
            for cellule in rangee:
                if not isinstance(cellule.value, str) or _est_formule(cellule.value):
                    continue
                for debut, fin, mot in portions_colorees(cellule.value, demande):
                    cases = {(cellule.row, cellule.column)}
                    libelle = re.sub(r"\s*\([^)]*\)\s*$", "", cellule.value).strip()
                    entier = fin - debut >= len(libelle)
                    if (ws.title, cellule.row) in entetes:
                        cases = set()
                        rang = cellule.row + 1
                        while entier and (ws.title, rang) in donnees:
                            cases.add((rang, cellule.column))
                            rang += 1
                    elif entier and (ws.title, cellule.row) in donnees:
                        liste = next((p for p in par_ligne.get(cellule.row, []) if cellule.column in p), None)
                        if liste is None and mot.get("ligne"):
                            continue
                        if liste and (mot.get("ligne") or (cellule.column == liste.start and not mot.get("case"))):
                            if mot.get("colonne") and cellule.column != liste.start and not _sous_ce_titre(ws, cellule, mot["colonne"], entetes):
                                continue
                            cases = {(cellule.row, c) for c in liste}
                    for case in cases:
                        a_colorer.setdefault(case, mot)
        trouve = trouve or bool(a_colorer)
        for mot in (demande or {}).get("mots") or []:
            # « Les impayés en rouge » : l'état d'une colonne, souvent encore vide.
            if not any(m is mot for m in a_colorer.values()) and mot.get("couleur"):
                for titre, suivantes, plage in groupes:
                    trouve = colorer_l_etat(ws, titre, suivantes, plage, mot, lisible_sur(mot["couleur"], "FFFFFF", 3.0)) or trouve
        if dites is not None:
            for titre, lignes, plage in groupes:
                for ligne in lignes:
                    if ligne not in par_ligne:
                        continue
                    if nommees := [c for c in plage if (ligne, c) in cases_nommees]:
                        dites.extend(str(ws.cell(ligne, c).value) for c in nommees)
                        continue
                    marque = next((a_colorer[ligne, c] for c in plage if (ligne, c) in a_colorer), None)
                    if marque is not None:
                        dites.append(_nom_de_ligne(ws, titre, ligne, plage, par_critere="critere" in marque))
        for (ligne, colonne), mot in a_colorer.items():
            case = ws.cell(row=ligne, column=colonne)
            police = copy.copy(case.font)
            if mot.get("couleur") and mot.get("case"):
                case.fill = PatternFill("solid", fgColor=mot["couleur"])
                police.color = lisible_sur("111111", mot["couleur"])
            elif mot.get("couleur"):
                police.color = lisible_sur(mot["couleur"], "FFFFFF", 3.0)
            if mot.get("gras"):
                police.b = True
            if mot.get("italique"):
                police.i = True
            if mot.get("souligne"):
                police.u = "single"
            case.font = police
        if (demande or {}).get("grand"):
            for rangee in ws.iter_rows():
                for case in rangee:
                    if case.value is not None or case.font.sz:
                        police = copy.copy(case.font)
                        police.sz = round((case.font.sz or 11) * _AGRANDIR)
                        case.font = police
            for dimension in [*ws.column_dimensions.values()]:
                dimension.width = round((dimension.width or 9) * _AGRANDIR, 1)
            for rang in ws.row_dimensions.values():
                if rang.height:
                    rang.height = round(rang.height * _AGRANDIR, 1)
    return trouve


def preparer_l_impression(wb: Any, poses: list[Any]) -> None:
    """A4, toute la largeur sur une page, l'en-tête répété à chaque page.
    Après la pose des graphiques, qui comptent dans la largeur."""
    from openpyxl.worksheet.properties import PageSetupProperties

    for ws in wb.worksheets:
        entetes = [p.ligne for p in poses if p.feuille == ws.title and p.genre == "entete"]
        largeur = sum(d.width or 0 for d in ws.column_dimensions.values())
        ws.page_setup.paperSize = 9
        ws.page_setup.orientation = "landscape" if largeur > 88 or ws._charts else "portrait"
        if ws.max_row <= 45 and not ws._charts:
            # Vingt lignes hautes à remplir tiennent mieux debout : couchée, la feuille sortait à la moitié de sa taille.
            large, haut = largeur * 5.4, sum(ws.row_dimensions[r].height or 15 for r in range(1, ws.max_row + 1))
            if large and haut and min(523 / large, 755 / haut) > min(770 / large, 508 / haut):
                ws.page_setup.orientation = "portrait"
        ws.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)
        ws.page_setup.fitToWidth = 1
        # Une feuille qui tient presque sur une page y tient tout à fait.
        ws.page_setup.fitToHeight = 1 if ws.max_row <= 45 else 0
        ws.page_margins.left = ws.page_margins.right = 0.5
        ws.page_margins.top = ws.page_margins.bottom = 0.6
        ws.oddFooter.right.text = "&P / &N"
        ws.oddFooter.right.size = 8
        if len(entetes) == 1 and ws.max_row > 45:
            ws.print_title_rows = f"{entetes[0]}:{entetes[0]}"
