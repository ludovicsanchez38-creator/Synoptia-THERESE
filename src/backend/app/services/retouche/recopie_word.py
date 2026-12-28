"""Remettre dans les tableaux du fichier ce que le modèle recopie avec des tabulations ou des espaces.

Le même contrat revient tantôt en tableaux Markdown, tantôt avec des tabulations, tantôt avec deux espaces entre les cases. Lu seul, ce texte ne dit
plus où un tableau commence, ni quelles lignes d'une case vont ensemble : un devis à lots se refaisait au gabarit, et les signatures d'un contrat
s'imprimaient deux fois. Les lignes du fichier servent ici de patron. Une ligne reconnue reprend ses cases, et ce qui est écrit entre deux lignes
d'un tableau est à lui. Un tableau déjà écrit en Markdown ne se touche pas.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from typing import Any

from app.services.retouche.commun import (
    PUCE_RE,
    NonRetouchable,
    apparier,
    cle,
    ressemblance,
    sans_marques,
)

_ENTRE_CASES_RE = re.compile(r"\t|\s\|\s|(?<=\S)[ \u00a0]{2,}(?=\S)")
_RETOUR_RE = re.compile(r"\s*<br\s*/?>\s*", re.IGNORECASE)
_TIRETS_RE = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(?:\|\s*:?-{2,}:?\s*)*\|?\s*$")
#: Deux lignes de cette ressemblance sont la même, modifiée.
_PROCHE = 0.6
_Replier = Callable[[list[str], list[str]], tuple[float, list[str]]]


@dataclass
class _Patron:
    """Une ligne du fichier. `tableau` : le rang du passage quand c'est un tableau."""

    cases: list[str]
    tableau: int | None = None
    plat: str = ""

    def pleines(self) -> list[int]:
        return [c for c, x in enumerate(self.cases) if x.strip()]


@dataclass
class _Ligne:
    texte: str
    #: Les cases, quand elles sont connues.
    cases: list[str] | None = None
    patron: _Patron | None = None
    #: Le rang du tableau Markdown auquel elle appartient : rien à y reprendre.
    intouchable: int = 0
    plat: str = field(default="")


def _plat(texte: str) -> str:
    """Les mots, sans ce qui les sépare : tabulations, barres, retours et espaces doubles se valent."""
    nu = re.sub(r"[\t|\n]", " ", _RETOUR_RE.sub(" ", sans_marques(re.sub(r"^\s*#{1,6} +", "", texte))))
    dit: str = cle(nu).casefold()
    return dit


def _mots(texte: str) -> list[str]:
    return re.findall(r"\w+", sans_marques(texte).casefold())


def _fragments(texte: str) -> list[str]:
    return [x.strip() for y in _RETOUR_RE.split(texte) for x in _ENTRE_CASES_RE.split(y) if x.strip()]


def avec_ses_puces(cases: list[str], rang: Sequence[str]) -> list[str]:
    """« • Savoir l'utiliser », tapé dans l'encadré : le Markdown du modèle avale la puce, l'encadré la garde."""
    rendues = []
    for neuve, ancienne in zip(cases, rang, strict=True):
        lignes, avant = neuve.split("\n"), ancienne.split("\n")
        if len(lignes) == len(avant):
            lignes = [m[0] + PUCE_RE.sub("", x) if (m := PUCE_RE.match(a)) else x for x, a in zip(lignes, avant, strict=True)]
        rendues.append("\n".join(lignes))
    return rendues


def _patrons(anciens: Sequence[Any]) -> list[_Patron]:
    lus = []
    for rang, ancien in enumerate(anciens):
        lignes = ancien.grille if ancien.genre == "tableau" else [ancien.texte.split("\t")]
        lus += [_Patron(list(x), rang if ancien.genre == "tableau" else None, _plat(" ".join(y for y in x if y.strip()))) for x in lignes]
    return [x for x in lus if x.plat]


def _lignes(contenu: str) -> list[_Ligne]:
    """Les lignes pleines, celles des tableaux Markdown mises à part."""
    brutes = contenu.replace("\r\n", "\n").split("\n")
    lues: list[_Ligne] = []
    rang = tableaux = 0
    while rang < len(brutes):
        if "|" in brutes[rang] and rang + 1 < len(brutes) and "-" in brutes[rang + 1] and _TIRETS_RE.match(brutes[rang + 1]):
            tableaux += 1
            while rang < len(brutes) and "|" in brutes[rang]:
                lues.append(_Ligne(brutes[rang], intouchable=tableaux))
                rang += 1
            continue
        lues.append(_Ligne(brutes[rang], plat=_plat(brutes[rang])))
        rang += 1
    return lues


def _sans_les_bandeaux(lignes: list[_Ligne], bandeaux: Sequence[str], patrons: Sequence[_Patron]) -> list[_Ligne]:
    """L'en-tête et le pied recopiés tels quels ne changent rien : ils sortent du texte."""
    voulus = {x for x in map(_plat, bandeaux) if x}
    restants = Counter(p.plat for p in patrons)
    rendues: list[_Ligne] = []
    rang = 0
    while rang < len(lignes):
        ligne = lignes[rang]
        if ligne.intouchable or not ligne.plat:
            rendues.append(ligne)
            rang += 1
            continue
        if restants[ligne.plat]:
            restants[ligne.plat] -= 1
            rendues.append(ligne)
            rang += 1
            continue
        lot: list[str] = []
        fin = rang
        while fin < len(lignes) and len(lot) < 6 and not lignes[fin].intouchable:
            if lignes[fin].plat:
                lot.append(lignes[fin].plat)
                if " ".join(lot) in voulus:
                    break
            fin += 1
        if lot and " ".join(lot) in voulus:
            rang = fin + 1
        else:
            rendues.append(ligne)
            rang += 1
    return rendues


def _rangs_sur_plusieurs_lignes(lignes: list[_Ligne], patrons: Sequence[_Patron], replier: _Replier) -> None:
    """« Pour l'entreprise ⏎ Denis Mazaud ⇥ Le client ⏎ Étienne Roubeyrie » : trois lignes du modèle pour deux cases du fichier."""
    connus = {p.plat for p in patrons}
    for patron in patrons:
        pleines = [patron.cases[c] for c in patron.pleines()]
        if patron.tableau is None or not any("\n" in x for x in pleines):
            continue
        attendus = sum(len([y for y in x.split("\n") if y.strip()]) for x in pleines)
        choix: tuple[float, int, int, list[str]] | None = None
        for debut, ligne in enumerate(lignes):
            if ligne.intouchable or not ligne.plat or ligne.patron is not None:
                continue
            lus: list[str] = []
            fin = debut
            while fin < len(lignes) and len(lus) < attendus and not lignes[fin].intouchable and lignes[fin].patron is None:
                lus += _fragments(lignes[fin].texte)
                fin += 1
            if len(lus) != attendus:
                continue
            note, cases = replier(lus, ["\n".join(y for y in x.split("\n") if y.strip()) for x in pleines])
            # Une ligne du fichier, mot pour mot, n'est pas un morceau d'une autre ; et sans rien qui sépare deux cases, il faut tous les mots du rang.
            sur = any(_ENTRE_CASES_RE.search(lignes[r].texte) for r in range(debut, fin)) or _mots(" ".join(lus)) == _mots(patron.plat)
            if sur and not any(lignes[r].plat in connus and lignes[r].plat != patron.plat for r in range(debut, fin)) and note >= 0.7 and (
                    choix is None or note > choix[0]):
                choix = (note, debut, fin, cases)
        if choix is None:
            continue
        _, debut, fin, cases = choix
        rang = [""] * len(patron.cases)
        for c, texte in zip(patron.pleines(), cases, strict=True):
            rang[c] = texte
        lignes[debut:fin] = [_Ligne("", rang, patron, plat=patron.plat)]


def _rapprocher(lignes: list[_Ligne], patrons: Sequence[_Patron]) -> None:
    """À chaque ligne du modèle, celle du fichier : la même, puis, entre deux lignes retrouvées, la plus proche."""
    rangs = [r for r, x in enumerate(lignes) if x.plat and not x.intouchable]
    couples = [(i + k, j + k) for i, j, n in SequenceMatcher(None, [p.plat for p in patrons], [lignes[r].plat for r in rangs], autojunk=False).get_matching_blocks()
               for k in range(n)]
    for (i0, j0), (i1, j1) in zip([(-1, -1), *couples], [*couples, (len(patrons), len(rangs))], strict=True):
        vieux, neufs = list(range(i0 + 1, i1)), list(range(j0 + 1, j1))
        if vieux and neufs and len(vieux) * len(neufs) <= 10_000:
            couples += [(vieux[a], neufs[b]) for a, b in apparier(
                [patrons[i] for i in vieux], [lignes[rangs[j]] for j in neufs], _note, _PROCHE)]
    for i, j in couples:
        lignes[rangs[j]].patron = lignes[rangs[j]].patron or patrons[i]
    # « Date : 19/12/2026 », pour un petit tableau à deux colonnes : `word` sait lire ces lignes-là, à condition d'avoir le tableau entier.
    lus = Counter(p.tableau for p in patrons)
    retrouves = Counter(p.tableau for x in lignes if (p := x.patron) is not None)
    for ligne in lignes:
        if ligne.patron is not None and ligne.patron.tableau is not None and ligne.cases is None and 2 * retrouves[ligne.patron.tableau] < lus[ligne.patron.tableau]:
            ligne.patron = None


def _note(patron: _Patron, ligne: _Ligne) -> float:
    """Une ligne sans séparateur ne passe pour un rang modifié que s'il s'agit d'un bandeau, seul sur sa ligne d'un grand tableau."""
    if patron.tableau is not None and ligne.cases is None and not _ENTRE_CASES_RE.search(ligne.texte) and not (len(patron.pleines()) == 1 and len(patron.cases) > 2):
        return 0.0
    note: float = ressemblance(patron.plat, ligne.plat)
    return note


def _en_cases(ligne: _Ligne, sien: _Patron | None, dessus: _Patron | None, largeur: int, *, colonne: bool = False) -> list[str] | None:
    """Les cases d'une ligne, dans les colonnes de la sienne quand le fichier la connaît, sinon de celle du dessus. `colonne` : l'en-tête en a une de plus.
    None : rien ne dit dans quelle colonne va chaque valeur. « Arrosage  2  2  2 », dans un calendrier, ne se devine pas."""
    if ligne.cases is not None:
        return ligne.cases
    texte = _RETOUR_RE.sub("\n", re.sub(r"^\s*#{1,6} +", "", ligne.texte))
    modele = sien or dessus
    if "\t" in texte or re.search(r"\S\s\|\s", texte):
        cases = [x.strip() for x in (texte.split("\t") if "\t" in texte else texte.strip().strip("|").split("|"))]
        dites = [x for x in cases if x]
        # Une première case vide que le modèle n'a pas recopiée décalait toute la ligne d'un cran.
        if len(cases) < largeur and modele is not None and len(modele.pleines()) == len(dites):
            return _poser(dites, modele.pleines(), largeur)
        return [*cases, *[""] * (largeur - len(cases))]
    dites = [x.strip() for x in re.split(r"[ \u00a0]{2,}", texte) if x.strip()]
    if modele is not None and len(modele.pleines()) == len(dites):
        return _poser(dites, modele.pleines(), largeur)
    if sien is not None:
        connues = _reconnues(dites, sien.cases)
        if len(connues) == len(dites):
            return _poser(dites, connues, largeur)  # Des cases vidées, les autres telles quelles.
        if colonne and len(dites) == len(sien.pleines()) + 1:
            return _poser(dites, [*sien.pleines(), largeur], largeur + 1)  # Une colonne de plus, à droite.
        # Une case remplie de plus : la ligne du dessus dit où elle va, si les valeurs connues y tombent à leur place.
        if dessus is not None and len(dessus.pleines()) == len(dites) and all(
                not (avant := sien.cases[c] if c < len(sien.cases) else "").strip() or cle(avant) == cle(x) for c, x in zip(dessus.pleines(), dites, strict=True)):
            return _poser(dites, dessus.pleines(), largeur)
    if len(dites) == largeur:
        return dites
    return _poser(dites, [0], largeur) if len(dites) == 1 and sien is None else None


def _reconnues(dites: Sequence[str], cases: Sequence[str]) -> list[int]:
    """Les colonnes où ces valeurs sont déjà écrites, dans le même ordre."""
    places: list[int] = []
    for x in dites:
        place = next((c for c in range(places[-1] + 1 if places else 0, len(cases)) if cle(cases[c]) == cle(x)), None)
        if place is None:
            break
        places.append(place)
    return places


def _poser(valeurs: Sequence[str], colonnes: Sequence[int], largeur: int) -> list[str]:
    cases = [""] * max(largeur, max(colonnes) + 1)
    for c, valeur in zip(colonnes, valeurs, strict=True):
        cases[c] = valeur
    return cases


def _en_markdown(rangs: Sequence[Sequence[str]]) -> list[str]:
    largeur = max(map(len, rangs))
    lignes = ["| " + " | ".join([*(x.replace("|", "\\|").replace("\n", "<br>") for x in rang), *[""] * (largeur - len(rang))]) + " |" for rang in rangs]
    return ["", lignes[0], "|" + " --- |" * largeur, *lignes[1:], ""]


#: Ce qui ferme un tableau de prix : rien ne s'y ajoute dessous.
_FERME_RE = re.compile(r"\b(?:sous-)?total\b|\bnet\b|\bttc\b|\bà payer\b|\breste\b|\bsolde\b", re.IGNORECASE)
#: « Ajoute sous le tableau : … »
_SOUS_LE_TABLEAU_RE = re.compile(r"\b(?:sous|dessous|après|apres|hors)\s+(?:d[ue]\s+|l[ea]s?\s+|ce\s+)*(?:tableau|grille)\b", re.IGNORECASE)


def _va_dessous(lignes: list[_Ligne], debut: int, fin: int, siens: list[_Patron]) -> bool:
    """« Remise fidélité  -20,00 € », entre le « Total HT » qui ferme le tableau et la « TVA 10 %  82,00 € » alignée dessous par deux espaces : elle
    est avec la TVA, pas dans le tableau. Un poste ajouté sous le dernier poste, lui, y entre, même quand le total est écrit dessous."""
    apres = next((x for x in lignes[fin + 1:] if x.patron is not None or x.intouchable), None)
    if apres is None or apres.patron is None or apres.patron.tableau is not None or len(alignes := [y for x in apres.patron.cases for y in _fragments(x)]) < 2:
        return False
    dernier = next(x.patron for x in reversed(lignes[debut:fin + 1]) if x.patron is not None)
    neuve = len(_fragments(lignes[fin + 1].texte))
    return _FERME_RE.search(" ".join(dernier.cases)) is not None or (neuve == len(alignes) and neuve not in {len(x.pleines()) for x in siens})


def remettre_les_tableaux(contenu: str, anciens: Sequence[Any], bandeaux: Sequence[str], replier: _Replier, demande: str = "") -> str:
    """Le même texte, ses lignes de tableau écrites en Markdown. Une ligne qui ne trouve pas ses colonnes arrête la retouche : le modèle la récrira."""
    patrons = _patrons(anciens)
    if not any(p.tableau is not None or len(p.cases) > 1 for p in patrons):
        return contenu
    lignes = _lignes(contenu)
    if not any(_ENTRE_CASES_RE.search(x.texte) for x in lignes if not x.intouchable):
        return contenu
    lignes = _sans_les_bandeaux(lignes, bandeaux, patrons)
    _rangs_sur_plusieurs_lignes(lignes, patrons, replier)
    _rapprocher(lignes, patrons)
    lignes = [x for x in lignes if x.plat or x.intouchable]
    par_tableau: dict[int, list[_Patron]] = {}
    for patron in patrons:
        if patron.tableau is not None:
            par_tableau.setdefault(patron.tableau, []).append(patron)
    rendues: list[str] = []
    rang = 0
    while rang < len(lignes):
        ligne = lignes[rang]
        tableau = ligne.patron.tableau if ligne.patron is not None else None
        if ligne.intouchable or tableau is None:
            suite = rang + 1 < len(lignes) and lignes[rang + 1].intouchable == ligne.intouchable
            rendues += [ligne.texte, *([] if suite else [""])] if ligne.intouchable else ["", _a_tabulations(ligne, lignes[rang - 1] if rang else None), ""]
            rang += 1
            continue
        siens = par_tableau[tableau]
        largeur = max(len(x.cases) for x in siens)
        fin = max(r for r in range(rang, len(lignes)) if (p := lignes[r].patron) is not None and p.tableau == tableau and all(
            q is None or q.tableau == tableau for q in (x.patron for x in lignes[rang:r + 1])) and not any(x.intouchable for x in lignes[rang:r + 1]))
        # Une ligne ajoutée au bas du tableau : elle a des cases, et rien dans le fichier ne lui ressemble.
        while fin + 1 < len(lignes) and (suivante := lignes[fin + 1]).patron is None and not suivante.intouchable and (
                len(_fragments(suivante.texte)) > 1 and _ENTRE_CASES_RE.search(suivante.texte)) and not (
                _SOUS_LE_TABLEAU_RE.search(demande) or _va_dessous(lignes, rang, fin, siens)):
            fin += 1
        rangs = []
        dessus: _Patron | None = None
        colonne = ligne.cases is None and "\t" not in ligne.texte and len(_fragments(ligne.texte)) == largeur + 1
        for courante in lignes[rang:fin + 1]:
            sien = courante.patron
            cases = _en_cases(courante, sien, dessus, largeur, colonne=colonne)
            if cases is None:
                raise NonRetouchable("ligne de tableau sans ses colonnes", 1.0)
            rangs.append(avec_ses_puces(cases, sien.cases) if sien is not None and len(cases) == len(sien.cases) else cases)
            dessus = _Patron(cases)
        rendues += _en_markdown(rangs)
        rang = fin + 1
    return "\n".join(rendues)


def _a_tabulations(ligne: _Ligne, dessus: _Ligne | None) -> str:
    """« Consultation de suivi  58 € », pour une ligne à points de conduite : la tabulation du fichier revient entre les deux."""
    patron = ligne.patron or (dessus.patron if dessus is not None and dessus.patron is not None and dessus.patron.tableau is None else None)
    if patron is None or len(patron.cases) < 2 or "\t" in ligne.texte or "|" in ligne.texte:
        return ligne.texte
    dites = _fragments(ligne.texte)
    return "\t".join(_poser(dites, patron.pleines(), len(patron.cases))) if len(dites) == len(patron.pleines()) > 1 else ligne.texte
