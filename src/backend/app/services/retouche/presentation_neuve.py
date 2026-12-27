"""« Il est moche, arrange-moi ça », « modernise », « c'est illisible » : un autre habillage, le même contenu (0.93, Plateau, passe 10).

Le modèle comprenait, puis le moteur rendait la copie du fichier, identique, ou un total imprimé deux fois. Un Word et un
PowerPoint se refont à la mise en page de THÉRÈSE, dans les couleurs de la personne. Un Excel garde ses lignes, ses formules
et ses feuilles : seul ce qui se voit change. Ce que la version neuve ne reprend pas se compte dans les deux textes.
"""

from __future__ import annotations

import re
from collections import Counter
from pathlib import Path
from typing import Any
from zipfile import ZipFile

from app.services.retouche.annonce import MARQUE_A_REVOIR
from app.services.retouche.commun import Bilan, cle, sans_marques
from app.services.style_document import _style_propose

NEUVE = "une nouvelle mise en forme"
_COULEURS = ("fond", "accents", "titres", "theme")
#: Au-delà de cette part oubliée, le modèle recopie le reste avant que la carte se pose.
_PART_OUBLIEE = 0.12


def couleurs_a_garder(style: dict[str, Any] | None, propose: str, sienne: str | None) -> dict[str, Any]:
    """Les couleurs demandées, sinon celle du fichier (`sienne`), sinon celles que le modèle propose : la personne s'en remet à lui."""
    rendu = dict(style or {})
    if any(rendu.get(c) for c in _COULEURS):
        return rendu
    if sienne:
        return {**rendu, "accents": [sienne]}
    lu = _style_propose(propose) if propose else {}
    return {**{c: lu[c] for c in (*_COULEURS, "police") if lu.get(c)}, **rendu}


def ce_qui_manque(source: Path, contenu: str) -> tuple[float, list[str]]:
    """La part des mots et des nombres du fichier absente de la version neuve, et les premières lignes concernées."""
    from app.services.file_parser import extract_text
    from app.services.retouche.controle import _jetons

    ecrits = set(_jetons(contenu, reperes=False))
    lus = absents = 0
    lignes: list[str] = []
    for ligne in (extract_text(source) or "").split("\n"):
        siens = [j for j in dict.fromkeys(_jetons(ligne)) if len(j) >= 4 or (j[0].isdigit() and len(j) >= 2)]
        partis = [j for j in siens if j not in ecrits]
        lus, absents = lus + len(siens), absents + len(partis)
        if partis and len(partis) >= 0.5 * len(siens):
            lignes.append(" ".join(ligne.replace("|", " ").split())[:70])
    return absents / max(1, lus), lignes


def manque_en_clair(lignes: list[str]) -> str:
    dits = " », « ".join(lignes[:3])
    return f"À vérifier, cette version ne reprend pas « {dits} »{f' et {len(lignes) - 3} autre(s) passage(s)' if len(lignes) > 3 else ''}." if lignes else ""


def a_recopier(part: float, lignes: list[str]) -> str | None:
    """Pour le modèle, à la place de la carte : un document refait qui perd du texte n'est pas « le même, en plus joli »."""
    if part <= _PART_OUBLIEE or not lignes:
        return None
    return (f"{MARQUE_A_REVOIR} : l'utilisateur veut le même document, mieux présenté, et ton contenu ne reprend pas « {' », « '.join(lignes[:4])} ». "
            "Aucune carte n'est posée. Rappelle generate_document avec tout le contenu du fichier. Si ces passages sont écartés exprès, garde ton contenu et dis lesquels.")


def _encre_des_titres(presentation: Any) -> str | None:
    """Un vote par diapositive. Le texte du titre prime sur les filets et les aplats."""
    from pptx.enum.dml import MSO_COLOR_TYPE
    from pptx.util import Pt

    teintes: Counter[str] = Counter()
    for diapo in presentation.slides:
        titre = diapo.shapes.title
        # Sur une diapositive vierge, le titre est souvent un grand cadre dessiné en haut.
        cadres = [titre] if titre is not None else [
            f for f in diapo.shapes if f.has_text_frame and f.top is not None and f.top < (presentation.slide_height or 0) / 3
        ]
        plus_grand, encre = -1, None
        for cadre in cadres:
            for p in cadre.text_frame.paragraphs:
                for r in p.runs:
                    taille = r.font.size or p.font.size or 0
                    if taille <= plus_grand or not r.text.strip():
                        continue
                    if titre is None and (taille < Pt(24) or not any(c.isalpha() for c in r.text)):
                        continue
                    plus_grand = taille
                    couleur = r.font.color if r.font.color.type is not None else p.font.color
                    encre = str(couleur.rgb) if couleur.type == MSO_COLOR_TYPE.RGB else None
        if encre:
            teintes[encre] += 1
    return teintes.most_common(1)[0][0] if teintes else None


def cartes_en_colonnes(source: Path, contenu: str, *, style_repris: dict[str, Any] | None = None) -> str:
    """« 1, Découverte, Trois vins, 8 €, 2, Vigneronne… », lues à la suite dans trois cartes : le gabarit en faisait une liste à puces, numéros compris."""
    from app.services.retouche.cartes_composees import _texte, grille
    from pptx import Presentation

    presentation = Presentation(str(source))
    if style_repris is not None and "titres" not in style_repris and (encre := _encre_des_titres(presentation)):
        style_repris["titres"] = encre
    noms: dict[str, int] = {}
    numeros = set()
    for diapo in presentation.slides:
        cartes = grille(diapo.shapes._spTree)
        for carte in cartes.cartes if cartes is not None else []:
            textes = [t for f in carte if (t := _texte(f))]
            numeros |= {t for t in textes if re.fullmatch(r"\W*\d{1,2}\W*", t)}
            if nom := next((t for t in textes if t not in numeros), None):
                noms[cle(nom).casefold()] = len(textes)
    if not noms:
        return contenu
    rendues: list[str] = []
    dans_une_carte = False
    for ligne in contenu.split("\n"):
        nue = sans_marques(re.sub(r"^\s*(?:#{1,6}|[-*•])\s+", "", ligne)).strip()
        if re.match(r"\s*(?:-{3,}\s*$|##?\s|\|)", ligne) and cle(nue).casefold() not in noms:
            dans_une_carte = False
            rendues.append(ligne)
        elif cle(nue).casefold() in noms:
            dans_une_carte = True
            rendues += ["", f"**{nue}**"]
        elif nue in numeros:
            continue
        else:
            rendues.append(f"- {nue}" if dans_une_carte and nue else ligne)
    return "\n".join(rendues)


def se_rhabille(chemin: Path) -> bool:
    """Un classeur sans graphique, image ni tableau croisé : ce que la mise en forme ne saurait pas rendre intact."""
    with ZipFile(chemin) as archive:
        return chemin.suffix.lower() == ".xlsx" and not any(re.match(r"xl/(?:charts|drawings|media|pivot|externalLinks|slicers)", n) for n in archive.namelist())


def rhabiller(sortie: Path, bilan: Bilan, style: dict[str, Any] | None) -> None:
    """Titre, en-têtes, totaux, largeurs, formats et impression ; aucune valeur, aucune formule ne change."""
    from app.services.retouche.classeur import _Pose, _premier_entete
    from app.services.skills.habillage_classeur import (
        _FOND_DE_SAISIE,
        habiller,
        preparer_l_impression,
    )
    from app.services.skills.xlsx_generator import _entete_monetaire
    from app.services.style_document import palette_des_pages
    from openpyxl import load_workbook
    from openpyxl.styles import Alignment, Font, PatternFill

    classeur = load_workbook(sortie)
    avant = {(f.title, c.coordinate): c.value for f in classeur.worksheets for r in f.iter_rows() for c in r if c.value is not None}
    poses = []
    for feuille in classeur.worksheets:
        entete, _ = _premier_entete(feuille)
        for rangee in feuille.iter_rows(min_row=entete):
            pleines = [c for c in rangee if c.value not in (None, "")]
            if pleines:
                genre = "entete" if rangee[0].row == entete else "vide" if len(pleines) == 1 and pleines[0].column == 1 and isinstance(pleines[0].value, str) else "donnee"
                poses.append(_Pose(feuille.title, rangee[0].row, genre))
            for case in pleines:
                if isinstance(case.value, str) and not case.value.startswith("=") and case.alignment.horizontal is None:
                    case.alignment = Alignment(horizontal="left")  # « 68,40 € » et « non » ne se collent plus.
                titre = str(feuille.cell(entete, case.column).value or "")
                if rangee[0].row > entete and _entete_monetaire(titre) and case.number_format == "General" and (
                        isinstance(case.value, (int, float)) or str(case.value).startswith("=")):
                    case.number_format = '#,##0.00" €"'
                if case.is_date and re.search(r"y+-m+-d", str(case.number_format), re.IGNORECASE):
                    case.number_format = "DD/MM/YYYY" if not (getattr(case.value, "hour", 0) or getattr(case.value, "minute", 0)) else "DD/MM/YYYY HH:MM"
    palette = palette_des_pages(style)
    habiller(classeur, poses, palette)
    for case in (c for f in classeur.worksheets for r in f.iter_rows() for c in r if c.fill.fgColor.rgb == f"00{_FOND_DE_SAISIE}"):
        # Le jaune des cases à remplir explique un classeur de THÉRÈSE ; dans le sien, elle ne l'a pas demandé.
        case.fill = PatternFill(fill_type=None)
        case.font = Font(name=case.font.name, size=case.font.sz, bold=case.font.b, italic=case.font.i, color=palette.texte)
    preparer_l_impression(classeur, poses)
    apres = {(f.title, c.coordinate): c.value for f in classeur.worksheets for r in f.iter_rows() for c in r if c.value is not None}
    if apres != avant and {x: v for x, v in apres.items() if avant.get(x) != v and not str(v).startswith("Les cases à fond jaune")}:
        return  # La mise en forme ne touche à aucune valeur : au moindre écart, la copie reste comme elle est.
    with ZipFile(sortie) as archive:
        perdues = any(re.search(rb"<x14:(?:dataValidation|sparkline)", archive.read(n)) for n in archive.namelist() if n.startswith("xl/worksheets/"))
    classeur.save(sortie)
    bilan.habit = NEUVE
    if perdues:
        bilan.avis.append("À vérifier : certaines listes déroulantes ou mini-graphiques de ce fichier ne sont pas repris dans la copie.")
