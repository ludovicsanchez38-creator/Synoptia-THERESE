"""Reporter les différences d'un texte dans une présentation existante."""

from __future__ import annotations

import copy
import re
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from app.services.retouche.cartes import (
    _mesures,
    ajouter,
    deplier,
    deplier_les_paires,
    rangees,
)
from app.services.retouche.cartes_composees import (
    _NUMERO_RE,
    Grille,
    ajouter_une_carte,
    cadres_a_part,
    carte_courte,
    carte_restante,
    cartes_neuves,
    decouper,
    ecrit_carte_par_carte,
    formules_en_colonnes,
    garder_les_mots_entiers,
    glisser_les_numeros,
    grille,
    ordre_des_cadres,
    ranger_carte_par_carte,
    repartir,
    retirer_une_carte,
    une_carte_par_ligne,
)
from app.services.retouche.classeur import lire_un_nombre
from app.services.retouche.commun import (
    PART_RETROUVEE,
    PUCE_RE,
    Bilan,
    Bloc,
    NonRetouchable,
    Permis,
    aligner,
    apparier,
    blocs,
    cle,
    morceaux_en_gras,
    mots,
    passage_deplace,
    ranger_colonnes,
    rendre_la_case_vide,
    ressemblance,
    sans_marques,
)
from app.services.retouche.graphique import (
    corriger_un_graphique,
    grille_du_graphique,
    lire_un_graphique,
)
from app.services.retouche.schema import fermer, ouvrir, paragraphes
from app.services.retouche.texte_xml import poser_le_texte
from app.services.style_document import colorer_les_passages
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.oxml.ns import qn
from pptx.text.text import _Paragraph

#: Une diapositive proposée et une diapositive d'origine de cette ressemblance sont la même.
_MEME_DIAPOSITIVE = 0.45
_ENTRE_DIAPOS_RE = re.compile(r"^\s*-{3,}\s*(?:Diapositive \d+\s*-{3,}\s*)?$", re.MULTILINE | re.IGNORECASE)
_SANS_GRAPHIQUE_RE = re.compile(
    r"\b(?:enl[eè]ve|retire|supprime|vire|sans)\w*\s+(?:l[ea]s?|ces?|cette)\s+(?:\w+\s+)?(?:graphiques?|courbes?|camemberts?|diagrammes?)\b", re.IGNORECASE)
_GRAPHIQUE_RE = re.compile(r"^\s*Graphique\s*:", re.IGNORECASE)
_NOTES_RE = re.compile(r"^\s*(?:\[Notes\]|Notes?\s*(?:du présentateur|orateur)?\s*:)", re.IGNORECASE)


def _noeuds(paragraphe: Any) -> list[tuple[Any, str]]:
    morceaux: list[tuple[Any, str]] = []
    for enfant in paragraphe.iterchildren():
        if enfant.tag == qn("a:r"):
            texte = enfant.find(qn("a:t"))
            if texte is not None:
                morceaux.append((texte, texte.text or ""))
        elif enfant.tag == qn("a:br"):
            morceaux.append((None, "\n"))
        elif enfant.tag == qn("a:fld"):
            morceaux.append((None, "".join(t.text or "" for t in enfant.iter(qn("a:t")))))
    return morceaux


def _texte(paragraphe: Any) -> str:
    return "".join(t for _, t in _noeuds(paragraphe))

#: Puces, tirets et dièses en tête de ligne : une façon de présenter, pas du texte à corriger.
_MARQUES_EN_TETE_RE = re.compile(r"^(?:[•·▪◦‣*#>–—-]\s*)+")


@dataclass
class _Ligne:
    element: Any  # a:p, a:tr d'un tableau, ou rien pour une valeur de graphique
    texte: str
    tableau: bool = False
    #: Son rang dans un paragraphe à retours à la ligne : « 11 janvier ⏎ Relevé de cotes ».
    rang: int = 0
    seule: bool = True
    #: Date, pied et numéro, posés sur chaque diapositive : le modèle les oublie ou les répète.
    mobilier: bool = False


def _est_du_mobilier(forme: Any) -> bool:
    place = forme.find(f".//{qn('p:nvPr')}/{qn('p:ph')}")
    return place is not None and place.get("type") in ("dt", "ftr", "sldNum")


def _du_paragraphe(paragraphe: Any, mobilier: bool = False) -> Iterator[_Ligne]:
    lues = _texte(paragraphe).split("\n")
    for rang, ligne in enumerate(lues):
        if ligne.strip():
            yield _Ligne(paragraphe, ligne, rang=rang, seule=len(lues) == 1, mobilier=mobilier)


def _lignes_de(forme: Any) -> Iterator[_Ligne]:
    if forme.tag == qn("p:grpSp"):
        yield from _lignes(forme)
    elif forme.tag == qn("p:sp"):
        for paragraphe in forme.iter(qn("a:p")):
            yield from _du_paragraphe(paragraphe, _est_du_mobilier(forme))


def _lignes(arbre: Any) -> Iterator[_Ligne]:
    """Les paragraphes et les lignes de tableau, dans l'ordre où le modèle les a lus."""
    for forme in arbre.iterchildren():
        if forme.tag in (qn("p:grpSp"), qn("p:sp")):
            yield from _lignes_de(forme)
        elif forme.tag == qn("p:graphicFrame"):
            for rang in forme.iter(qn("a:tr")):
                textes = [_texte_de_case(tc) for tc in rang.iterchildren(qn("a:tc"))]
                if any(textes):
                    yield _Ligne(rang, " | ".join(textes), True)
            for paragraphe in paragraphes(forme):
                yield from _du_paragraphe(paragraphe)


def _cadre_de(ligne: _Ligne) -> Any:
    """La forme qui porte cette ligne."""
    return next((x for x in ligne.element.iterancestors(qn("p:sp"))), None) if ligne.element is not None else None


def _noeuds_de_case(case: Any) -> list[tuple[Any, str]]:
    """Tous les paragraphes d'une case, d'un trait : le modèle les a lus sur une seule ligne."""
    morceaux: list[tuple[Any, str]] = []
    for paragraphe in case.iter(qn("a:p")):
        if (lus := _noeuds(paragraphe)) and "".join(t for _, t in lus).strip():
            morceaux += [*([(None, "\n")] if morceaux else []), *lus]
    return morceaux


def _texte_de_case(case: Any) -> str:
    return " ".join("".join(t for _, t in _noeuds_de_case(case)).split())


@dataclass
class _Proposee:
    titre: str
    corps: list[Bloc] = field(default_factory=list)
    #: Les notes du présentateur : elles ne vont jamais sur la diapositive.
    notes: list[str] = field(default_factory=list)

    def lignes(self) -> list[Bloc]:
        """Titre compris ; une ligne de tableau compte pour une ligne."""
        lues = [Bloc("titre", self.titre)] if self.titre else []
        for bloc in self.corps:
            if bloc.genre == "tableau":
                lues += [Bloc("rang", " | ".join(rang), lignes=[rang]) for rang in bloc.lignes]
            else:
                lues.append(bloc)
        return lues


def _proposees(contenu: str) -> list[_Proposee]:
    """Les diapositives du texte : un « --- » ou un nouveau « ## » en ouvre une."""
    diapos: list[_Proposee] = []
    for morceau in _ENTRE_DIAPOS_RE.split(contenu):
        lus = [b for b in blocs(morceau) if b.genre != "regle" and b.lecture().strip()]
        while lus:
            coupe = next((r for r, b in enumerate(lus) if r and b.genre == "titre" and b.niveau <= 2
                          and lus[0].genre == "titre" and lus[0].niveau >= b.niveau), len(lus))
            bloc, lus = lus[:coupe], lus[coupe:]
            # Les notes ferment la diapositive, sur autant de lignes qu'il en faut.
            debut_des_notes = next((r for r, b in enumerate(bloc) if _NOTES_RE.match(b.texte)), len(bloc))
            notes = [_NOTES_RE.sub("", b.texte) for b in bloc[debut_des_notes:]]
            bloc = bloc[:debut_des_notes]
            titre = bloc[0].texte if bloc and bloc[0].genre == "titre" else ""
            if bloc or notes:
                diapos.append(_Proposee(titre, bloc[1:] if titre else bloc, [x for x in notes if x.strip()]))
    return diapos


def _score(ancienne: _Ligne, nouvelle: Bloc) -> float:
    if ancienne.tableau != (nouvelle.genre == "rang"):
        return 0.0
    note: float = ressemblance(cle(ancienne.texte), cle(nouvelle.texte))
    return note


def _couples(anciennes: list[_Ligne], nouvelles: list[Bloc]) -> list[tuple[int, int]]:
    couples: list[tuple[int, int]] = aligner(anciennes, nouvelles, lambda x: cle(x.texte), _score)
    return couples


class _Copie:
    def __init__(self, chemin: Path, permis: Permis) -> None:
        self.presentation = Presentation(str(chemin))
        self.permis = permis
        self.bilan = Bilan()
        #: Les badges relus tels quels.
        self.immobiles: list[Any] = []

    def reporter(self, contenu: str) -> Bilan:
        diapos = list(self.presentation.slides)
        self.schemas = ouvrir(diapos)
        lues = [list(_lignes(d.shapes._spTree)) for d in diapos]
        proposees = _proposees(contenu)
        tableaux = [[[_texte_de_case(tc) for tc in r.iterchildren(qn("a:tc"))] for r in t.iterchildren(qn("a:tr"))]
                    for d in diapos for t in d.shapes._spTree.iter(qn("a:tbl"))]
        rendre_la_case_vide([b for p in proposees for b in p.corps], [t[0] for t in tableaux if t])
        if not proposees or not any(lues):
            raise NonRetouchable("présentation sans texte")
        graphiques = [[f.chart for f in d.shapes if f.has_chart] for d in diapos]
        avec_graphiques = [[*x, *(_Ligne(None, " | ".join(t.split("\t")), "\t" in t) for g in gs for t in lire_un_graphique(g))]
                           for x, gs in zip(lues, graphiques, strict=True)]
        modeles = [m for d in diapos for m in self._cartes_lues(d.shapes._spTree)]
        alignees = [x.texte for lue in lues for x in lue if not x.tableau and "\t" in x.texte.strip()]
        for proposee in proposees:
            proposee.corps = _lignes_alignees(proposee.corps, alignees, [y for t in tableaux for y in t])
            if self.permis.retrait:
                for cartes in modeles:
                    proposee.corps = carte_restante(proposee.corps, cartes)
            for lignes in tableaux:
                proposee.corps = formules_en_colonnes(proposee.corps, lignes)
            proposee.corps = max((une_carte_par_ligne(proposee.corps, m) for m in modeles), key=len, default=proposee.corps)
            proposee.corps = next((x for lue in lues if len(x := _deplier_les_colonnes(lue, proposee.corps)) > len(proposee.corps)), proposee.corps)
            proposee.corps = max((deplier_les_paires([(x.texte, _cadre_de(x)) for x in lue if not x.tableau], proposee.corps) for lue in lues), key=len)
        paires = self._rapprocher(avec_graphiques, proposees)
        inverses = {j: i for i, j in paires.items()}
        for i, j in paires.items():
            self._graphiques(graphiques[i], proposees[j], diapos[i])
            self._colonnes(diapos[i], proposees[j])
            self._sans_titre_invente(diapos[i], lues[i], proposees[j])
            self._cartes(diapos[i], proposees[j])
            lues[i] = self._lignes_a_reporter(diapos[i].shapes._spTree)
            self._reporter_dans(lues[i], proposees[j])
            self._notes(diapos[i], proposees[j].notes)
        ordre: list[Any] = []
        ids = {id(d): x for d, x in zip(diapos, list(self.presentation.slides._sldIdLst), strict=True)}
        for j, proposee in enumerate(proposees):
            if j in inverses:
                ordre.append(ids[id(diapos[inverses[j]])])
            elif any(_GRAPHIQUE_RE.match(b.texte) for b in proposee.corps):
                raise NonRetouchable("graphique à dessiner", 1.0)
            else:
                modele = self._modele(diapos, lues, inverses, j)
                ordre.append(self._diapo_neuve(diapos[modele], lues[modele], proposee))
        self._ranger(diapos, lues, ids, paires, ordre)
        self._mettre_en_valeur(contenu)
        fermer(self.schemas)
        return self.bilan

    def _mettre_en_valeur(self, contenu: str) -> None:
        def poser(run: Any, couleur: str) -> None:
            run.font.color.rgb = RGBColor.from_string(couleur)  # type: ignore[no-untyped-call]

        paragraphes = [_Paragraph(p, d) for d in self.presentation.slides for p in d.shapes._spTree.iter(qn("a:p"))]
        for mot in self.permis.mises_en_valeur(contenu):
            if any([colorer_les_passages(p, {"mots": [mot]}, "FFFFFF", poser) for p in paragraphes]):
                self.bilan.aspects.append(mot["texte"])

    def _rapprocher(self, lues: list[list[_Ligne]], proposees: list[_Proposee]) -> dict[int, int]:
        lignes = [p.lignes() for p in proposees]
        if self.permis.traduction and len(lues) == len(lignes) and all(abs(len(x) - len(y)) <= max(0, len(x) // 6) for x, y in zip(lues, lignes, strict=True)):
            if passage_deplace([x[0].texte if x else "" for x in lues], [y[0].texte if y else "" for y in lignes]):
                raise NonRetouchable("diapositives déplacées dans la traduction")
            return {r: r for r in range(len(lues))}
        notes = []
        for i, ancienne in enumerate(lues):
            total = sum(len(x.texte) for x in ancienne) or 1
            for j, nouvelle in enumerate(lignes):
                autre = sum(len(b.texte) for b in nouvelle) or 1
                communs = _couples(ancienne, nouvelle)
                part = (sum(len(ancienne[a].texte) for a, _ in communs) / total
                        + sum(len(nouvelle[b].texte) for _, b in communs) / autre) / 2
                if nouvelle and ancienne and cle(ancienne[0].texte) == cle(nouvelle[0].texte):
                    part += 0.25  # Le même titre : la même diapositive, même réécrite.
                notes.append((part, -abs(i - j), i, j))
        paires: dict[int, int] = {}
        for part, _, i, j in sorted(notes, reverse=True):
            if part >= _MEME_DIAPOSITIVE and i not in paires and j not in paires.values():
                paires[i] = j
        total = sum(len(x.texte) for ancienne in lues for x in ancienne)
        retrouve = sum(len(x.texte) for i in paires for x in lues[i])
        if retrouve < PART_RETROUVEE * total:
            raise NonRetouchable("présentation trop différente de l'original", retrouve / total)
        return dict(sorted(paires.items()))

    @staticmethod
    def _cartes_lues(arbre: Any) -> list[list[list[str]]]:
        """Les lignes de chaque carte, rangée par rangée : celles à plusieurs cadres, puis celles d'une seule forme. Le numéro n'en est pas une."""
        lues = []
        composee = grille(arbre)
        if composee is not None:
            lues.append([[x.texte for x in _lignes(arbre) if composee.carte_de(x.element) == c and not _NUMERO_RE.match(x.texte)] for c in range(composee.nombre)])
        return [*lues, *(r.textes for r in rangees(arbre, lambda f: [x.texte for x in _lignes_de(f)]))]

    # -- les graphiques et les colonnes d'une diapositive retrouvée

    def _graphiques(self, graphiques: list[Any], proposee: _Proposee, diapo: Any) -> None:
        """Le tableau qui précède « Graphique : … » porte les valeurs du graphique, pas un tableau de la diapositive."""
        for graphique in graphiques:
            grille = grille_du_graphique(graphique)
            noms = {cle(x[0]).casefold() for x in grille[1:]}
            proposee.corps = [x for b in proposee.corps for x in _separer(b, [cle(str(y)).casefold() for x in grille[:1] for y in x])]
            tableaux = [r for r, b in enumerate(proposee.corps) if b.genre == "tableau"]
            suivis = [r for r in tableaux if r + 1 < len(proposee.corps) and _GRAPHIQUE_RE.match(proposee.corps[r + 1].texte)]
            semblables = [r for r in tableaux if noms and 2 * len(
                noms & {cle(x[0]).casefold() for x in proposee.corps[r].lignes}) >= len(noms)]
            choix = next((r for r in suivis if r in semblables), None)
            if choix is None:
                choix = suivis[0] if suivis and (self.permis.traduction or not semblables) else semblables[0] if semblables else None
            if choix is None or choix not in suivis:
                if _SANS_GRAPHIQUE_RE.search(self.permis.message):
                    if choix is not None:
                        proposee.corps.pop(choix)  # Ses valeurs, que le modèle garde en tableau, partent avec lui.
                    for cadre in [f for f in diapo.shapes if f.has_chart and f.chart.part is graphique.part]:
                        cadre._element.getparent().remove(cadre._element)
                    self.bilan.retires.append("graphique")
                    continue
            if choix is None:
                continue
            bloc = proposee.corps.pop(choix)
            if choix < len(proposee.corps) and _GRAPHIQUE_RE.match(proposee.corps[choix].texte):
                proposee.corps.pop(choix)
            corriger_un_graphique(graphique, bloc.lignes, self.permis, self.bilan)
        if any(_GRAPHIQUE_RE.match(b.texte) for b in proposee.corps):
            raise NonRetouchable("graphique à dessiner", 1.0)

    def _colonnes(self, diapo: Any, proposee: _Proposee) -> None:
        """Une colonne de plus (ou de moins, si la personne le demande) dans un tableau de la diapositive."""
        for tableau in diapo.shapes._spTree.iter(qn("a:tbl")):
            rangs = list(tableau.iterchildren(qn("a:tr")))
            grille = [[" ".join(_texte(p) for p in tc.iter(qn("a:p"))).strip() for tc in r.iterchildren(qn("a:tc"))] for r in rangs]
            premiers = {cle(x[0]).casefold() for x in grille if x and x[0]}
            toutes = {cle(y).casefold() for x in grille for y in x if y}
            for bloc in proposee.corps:
                if bloc.genre != "tableau" or (2 * len(premiers & {cle(x[0]).casefold() for x in bloc.lignes if x}) < len(premiers)
                                               # Une formule par colonne : celle qui arrive ou s'en va peut être la première.
                                               and 2 * len(toutes & {cle(y).casefold() for x in bloc.lignes for y in x}) < len(toutes)):
                    continue
                if len(grille[0]) == len(bloc.lignes[0]):
                    bloc.lignes = ranger_colonnes(grille[0], bloc.lignes)
                    break
                tete = bloc.lignes[0]
                connues = {b: a for a, b in aligner(grille[0], tete, cle, ressemblance)}
                en_trop = [a for a in range(len(grille[0])) if a not in connues.values()]
                neuves = [b for b in range(len(tete)) if b not in connues]
                if en_trop and (neuves or not self.permis.retrait):
                    break
                if any(tc.get("gridSpan") or tc.get("hMerge") or tc.get("vMerge") for tc in tableau.iter(qn("a:tc"))):
                    raise NonRetouchable("colonne à changer dans un tableau à cases fusionnées", 1.0)
                lignes = dict(aligner([x[0] for x in grille], [x[0] if x else "" for x in bloc.lignes], cle, ressemblance))
                largeurs = tableau.find(qn("a:tblGrid"))
                total = sum(int(c.get("w") or 0) for c in largeurs)
                for a in reversed(en_trop):
                    for rang in [largeurs, *rangs]:
                        rang.remove([x for x in rang if x.tag in (qn("a:gridCol"), qn("a:tc"))][a])
                    self.bilan.retires.append(f"colonne « {grille[0][a]} »")
                for b in neuves:
                    for r, rang in enumerate([largeurs, *rangs]):
                        cases = [x for x in rang if x.tag in (qn("a:gridCol"), qn("a:tc"))]
                        voisine = cases[max(b - 1, 0)]
                        copie = copy.deepcopy(voisine)
                        (voisine.addnext if b else voisine.addprevious)(copie)
                        if r:
                            ligne = bloc.lignes[lignes[r - 1]] if r - 1 in lignes else []
                            _ecrire(next(copie.iter(qn("a:p"))), ligne[b] if b < len(ligne) else "")
                    self.bilan.ajoutes.append(f"colonne « {sans_marques(tete[b])} »")
                actuelles = sum(int(c.get("w") or 0) for c in largeurs)
                for colonne in largeurs:
                    colonne.set("w", str(int(colonne.get("w") or 0) * total // max(1, actuelles)))
                break

    def _sans_titre_invente(self, diapo: Any, lues: list[_Ligne], proposee: _Proposee) -> None:
        """Trois grands chiffres, sans titre : le modèle en écrit un pour nommer la diapositive, « ## Chiffres clés »."""
        titre = cle(proposee.titre)
        if not titre or diapo.shapes.title is not None or len(proposee.lignes()) <= len(lues) or mots(titre) & self.permis.mots:
            return
        if lues and any(len(x) > 3 for x in mots(titre) & mots(lues[0].texte)):
            return  # « Deux formules » devenu « Trois formules », au-dessus d'une carte de plus : c'est le même titre, compté juste.
        if max((ressemblance(cle(x.texte), titre) for x in lues), default=0.0) < 0.6 and not any(
                titre.startswith(cle(x.texte) + " ") for x in lues):
            proposee.titre = ""

    def _cartes(self, diapo: Any, proposee: _Proposee) -> None:
        """« Ajoute une formule Solo » : une carte de plus, à l'image de ses voisines."""
        arbre = diapo.shapes._spTree
        composee = grille(arbre, retrait=bool(self.permis.a_retirer or self.permis.retrait))
        if composee is not None:
            self._cartes_composees(arbre, composee, proposee)
        deja = {id(f) for f in composee.formes} if composee is not None else set()
        for rangee in rangees(arbre, lambda f: [x.texte for x in _lignes_de(f)]):
            if any(id(f) in deja for f in rangee.formes):
                continue  # Un nom ou un prix d'une carte à plusieurs cadres n'est pas une carte à lui seul.
            proposee.corps = deplier(proposee.corps, rangee)
            lues = [cle(x.texte) for x in _lignes(arbre)]
            textes = [cle(b.texte) for b in proposee.lignes()]
            connues, hauteur = set(lues), rangee.hauteur
            dernieres = {cle(x[-1]): r for r, x in enumerate(rangee.textes)}
            premieres = {cle(x[0]): r for r, x in enumerate(rangee.textes)}
            if len(dernieres) < len(rangee.textes) or len(premieres) < len(rangee.textes):
                continue  # Deux cartes de même texte : rien ne dit après laquelle.
            j = 0
            while j < len(textes):
                fin = next((k for k in range(j, len(textes)) if textes[k] in connues), len(textes))
                suite = [b.texte for b in proposee.lignes()[j:fin]]
                avant = dernieres.get(textes[j - 1]) if j else None
                apres = premieres.get(textes[fin]) if fin < len(textes) else None
                if not suite or (avant is None and apres is None) or len(textes) <= len(lues):
                    j = fin + 1
                    continue
                if avant is None:  # « Quatre formules », le titre corrigé, puis la carte neuve : elle touche la première.
                    suite = suite[-min(hauteur, len(textes) - len(lues)):]
                rang = avant if avant is not None else (apres or 0) - 1
                suite = suite[:hauteur]
                reparties = suite if len(suite) == hauteur else carte_courte(suite, rangee.textes[max(rang, 0)])
                if reparties is None:
                    j = fin + 1
                    continue
                neuve = ajouter(arbre, rangee, rang, self.presentation.slide_width or 0, self.presentation.slide_height or 0)
                lignes = list(_lignes_de(neuve))
                if (not reparties[-1] and len(suite) > 2 and neuve.tag == qn("p:grpSp")
                        and lignes[-1].element.getparent() is not lignes[-2].element.getparent()
                        and lignes[-2].element.getparent() is lignes[-3].element.getparent()):
                    # Un bandeau sous la description porte la dernière ligne.
                    dernier = max(i for i, t in enumerate(reparties) if t)
                    if lignes[dernier].element.getparent() is lignes[-2].element.getparent():
                        reparties[-1], reparties[dernier] = reparties[dernier], ""
                for ligne, texte in zip(lignes, reparties, strict=True):
                    self._changer(ligne, Bloc("texte", texte), dite=False)
                self.bilan.ajoutes.append(f"« {' / '.join(sans_marques(x) for x in suite)} »")
                rangee.formes.insert(rang + 1, neuve)
                rangee.textes.insert(rang + 1, suite)
                dernieres = {cle(x[-1]): r for r, x in enumerate(rangee.textes)}
                premieres = {cle(x[0]): r for r, x in enumerate(rangee.textes)}
                lues = [cle(x.texte) for x in _lignes(arbre)]
                connues = set(lues)
                j = fin + 1 if avant is None else j + len(suite)

    @staticmethod
    def _sur(element: Any, cadres: list[Any]) -> bool:
        siens = {id(f) for f in cadres}
        return any(id(p) in siens for p in element.iterancestors())

    def _cartes_composees(self, arbre: Any, cartes: Grille, proposee: _Proposee) -> None:
        """Un fond, un nom, un prix : les cadres d'une carte s'ajoutent et s'enlèvent ensemble."""
        numerotees, pastilles_neuves = self._pastilles_a_part(arbre, cartes, proposee), []
        self._badges_en_place(arbre, cartes, proposee)
        if not cartes.par_rangee(arbre):
            proposee.corps = ordre_des_cadres(proposee.corps, [
                [x.texte for x in _lignes(arbre) if cartes.carte_de(x.element) == c] for c in range(cartes.nombre)])
        nouvelles = proposee.lignes()
        premiers = [next((cle(x.texte) for x in _lignes(arbre) if cartes.carte_de(x.element) == c and not _NUMERO_RE.match(x.texte)), "") for c in range(cartes.nombre)]
        if cartes.par_rangee(arbre) and ecrit_carte_par_carte(premiers, [cle(x.texte) for x in _lignes(arbre)], [cle(b.texte) for b in nouvelles]):
            ranger_carte_par_carte(arbre, cartes)
        lues = [x for x in self._lignes_a_reporter(arbre) if not x.mobilier]
        couples = dict(_couples(lues, nouvelles))
        portees = [(x.texte, cartes.carte_de(x.element)) for x in lues]
        modeles = {c: [t for t, porte in portees if porte == c] for c in range(cartes.nombre)}
        parties = [c for c, textes in modeles.items() if textes and all(self.permis.retire(t) for t in textes[:1])
                   and not any(r in couples and not self._sur(lues[r].element, cadres_a_part(cartes, c)) for r, (_, porte) in enumerate(portees) if porte == c)]
        couples = glisser_les_numeros(portees, couples, [b.texte for b in nouvelles])
        remplacees = [c for c in modeles if self._remplacer_une_carte(lues, portees, couples, nouvelles, modeles, c)]
        parties = [c for c in parties if c not in remplacees]
        neuves = cartes_neuves(portees, couples, [b.texte for b in nouvelles], cartes.nombre, cartes.par_rangee(arbre))
        # « Vire la Batterie et ajoute la Vidange » au bout de la rangée : les cartes neuves décalent celles qui s'en vont.
        sortantes = [cartes.cartes[c] for c in parties]
        dits = {id(cartes.cartes[c]): modeles[c] for c in parties}
        taille = (self.presentation.slide_width or 0, self.presentation.slide_height or 0)
        for apres, suite in sorted(neuves, key=lambda x: -x[0]):
            modele = modeles[max(apres, 0)]
            if len(suite) < min(2, len(modele)) or (len(suite) == 1 and len(modele) > 1):
                continue
            for lignes in reversed(decouper(suite, max(modeles.values(), key=len))):
                rang = cartes.modele(max(apres, 0), len(lignes), {c: len(t) for c, t in modeles.items()})
                modele = modeles[rang]
                textes = repartir([sans_marques(x) for x in lignes], modele)
                if textes is None:
                    raise NonRetouchable("carte de forme différente", 1.0)
                cadres = ajouter_une_carte(arbre, cartes, apres, taille, rang)
                siens = {id(f) for f in cadres}
                places = [x for x in _lignes(arbre) if any(id(p) in siens for p in x.element.iterancestors())] if len(cadres) else []
                if numerotees:
                    pastilles_neuves += (siennes := [x.element for x in places if _NUMERO_RE.match(x.texte)])
                    self.immobiles += siennes
                    places = [x for x in places if not _NUMERO_RE.match(x.texte)]
                for ligne, texte in reversed(list(zip(places, textes, strict=True))):
                    if texte:
                        self._changer(ligne, Bloc("texte", texte), dite=False)
                    else:
                        self._oter(ligne, dite=False)
                garder_les_mots_entiers(cartes)
                self.bilan.ajoutes.append(f"« {' / '.join(x for x in textes if x)} »")
        for sortante in reversed(sortantes):
            rang = next((k for k, c in enumerate(cartes.cartes) if c is sortante), None)
            if rang is not None and cartes.nombre - 1 >= 1:
                # « Le plus choisi », que le modèle a laissé alors que sa carte s'en va.
                badge = {cle(x.texte) for x in lues if self._sur(x.element, cadres_a_part(cartes, rang))}
                proposee.corps = [b for b in proposee.corps if cle(b.texte) not in badge]
                retirer_une_carte(cartes, rang)
                self.bilan.retires.append(" / ".join(dits[id(sortante)]))
        if numerotees:
            self._renumeroter(arbre, cartes, pastilles_neuves)

    def _pastilles_a_part(self, arbre: Any, cartes: Grille, proposee: _Proposee) -> bool:
        """« 1 », « 2 », « 3 » dans un rond : la place de la carte, pas son texte. Le modèle les oublie, ou les décale ; elles se recomptent à la fin."""
        siennes = [[x for x in _lignes(arbre) if cartes.carte_de(x.element) == c and _NUMERO_RE.match(x.texte)] for c in range(cartes.nombre)]
        if any(len(x) != 1 for x in siennes) or [int(re.sub(r"\D", "", x[0].texte)) for x in siennes] != list(range(1, cartes.nombre + 1)):
            return False
        # Le « 2 » du pied de page n'est pas celui de la carte : gardé pour lui, il s'imprimait au bas de la carte neuve (passe 11).
        places = {str(r) for r in range(1, cartes.nombre + 3)}
        ailleurs = [x for x in _lignes(arbre) if cartes.carte_de(x.element) is None and _NUMERO_RE.match(x.texte) and re.sub(r"\D", "", x.texte).lstrip("0") in places]
        proposee.corps = [b for b in proposee.corps if b.genre == "tableau" or not _NUMERO_RE.match(b.texte) or re.sub(r"\D", "", b.texte).lstrip("0") not in places]
        self.immobiles += [*(x[0].element for x in siennes), *(x.element for x in ailleurs)]
        return True

    def _renumeroter(self, arbre: Any, cartes: Grille, neuves: list[Any]) -> None:
        for rang in range(cartes.nombre):
            pastille = next((x for x in _lignes(arbre) if cartes.carte_de(x.element) == rang and _NUMERO_RE.match(x.texte)), None)
            if pastille is not None:
                ancien = re.sub(r"\D", "", pastille.texte)
                neuf = str(rang + 1).zfill(len(ancien) if ancien.startswith("0") else 1)
                self._changer(pastille, Bloc("texte", pastille.texte.replace(ancien, neuf)), dite=not any(pastille.element is e for e in neuves))

    def _badges_en_place(self, arbre: Any, cartes: Grille, proposee: _Proposee) -> None:
        """« Le plus choisi », dessiné après toutes les cartes : le modèle l'écrit avec la sienne, ou tout à la fin. Redit mot pour mot, il reste où il est,
        et ne compte ni comme une ligne de sa carte ni comme la fin d'une autre (passe 11)."""
        ordinaire = Counter(len(c) for c in cartes.cartes).most_common(1)[0][0]
        for carte in (c for c in range(cartes.nombre) if len(cartes.cartes[c]) > ordinaire):
            for cadre in cadres_a_part(cartes, carte):
                siens = [x for x in _lignes(arbre) if self._sur(x.element, [cadre])]
                redits = [r for r, b in enumerate(proposee.corps) if len(siens) == 1 and cle(b.texte) == cle(siens[0].texte)]
                if len(redits) == 1:
                    proposee.corps.pop(redits[0])
                    self.immobiles.append(siens[0].element)
                elif not redits and len(siens) == 1 and not self.permis.retire(siens[0].texte):
                    self.immobiles.append(siens[0].element)  # Oublié par le modèle : il reste, comme tout ce que personne n'a demandé d'enlever.

    def _lignes_a_reporter(self, arbre: Any) -> list[_Ligne]:
        return [replace(x, mobilier=True) if any(x.element is e for e in self.immobiles) else x for x in _lignes(arbre)]

    def _remplacer_une_carte(self, lues: list[_Ligne], portees: list[tuple[str, int | None]], couples: dict[int, int], nouvelles: list[Bloc],
                             modeles: dict[int, list[str]], carte: int) -> bool:
        """« Vire le forfait Batterie et ajoute un forfait Vidange », écrit à sa place : le nouveau prend la carte de l'ancien. La carte partait seule, et
        « Vidange, 75 € » s'imprimait sous le prix de sa voisine (passe 10)."""
        rangs = [r for r, (_, porte) in enumerate(portees) if porte == carte]
        nom = next((r for r in rangs if not _NUMERO_RE.match(lues[r].texte)), None)
        if nom is None or rangs != list(range(rangs[0], rangs[-1] + 1)) or nom in couples or not self.permis.retire(lues[nom].texte):
            return False
        # « 178 € TTC » se reconnaissait dans « 75 € TTC » : le prix suivait, le nom restait chez la voisine.
        debut = max((j for i, j in couples.items() if i < rangs[0]), default=-1) + 1
        fin = min((j for i, j in couples.items() if i > rangs[-1]), default=len(nouvelles))
        suite = [sans_marques(b.texte) for b in nouvelles[debut:fin] if b.genre != "tableau"]
        if len(suite) < 2 or (textes := repartir(suite, modeles[carte])) is None:
            return False
        couples |= dict(zip([r for r, t in zip(rangs, textes, strict=True) if t], range(debut, fin), strict=False))
        for r, texte in zip(rangs, textes, strict=True):
            if texte:
                self._changer(lues[r], Bloc("texte", texte), dite=False)
            else:
                for noeud, _ in _noeuds(lues[r].element):
                    if noeud is not None:
                        noeud.text = ""
        self.bilan.retires.append(" / ".join(modeles[carte]))
        self.bilan.ajoutes.append(f"« {' / '.join(x for x in textes if x)} »")
        return True

    # -- dans une diapositive retrouvée

    def _notes(self, diapo: Any, proposees: list[str]) -> None:
        """Une note du présentateur corrigée se corrige dans les notes ; une note oubliée reste."""
        zone = diapo.notes_slide.notes_text_frame if proposees and diapo.has_notes_slide else None
        if zone is None:
            if proposees:
                raise NonRetouchable("notes à créer", 1.0)
            return
        anciennes = [x for p in zone._txBody.iterchildren(qn("a:p")) for x in _du_paragraphe(p)]
        nouvelles = [Bloc("texte", x) for x in proposees]
        connues = dict(_couples(anciennes, nouvelles))
        if len(anciennes) == len(nouvelles):
            connues = {r: r for r in range(len(anciennes))}
        for i, j in connues.items():
            self._changer(anciennes[i], nouvelles[j])
        dernier = anciennes[-1].element if anciennes else None
        for j, nouvelle in enumerate(nouvelles):
            if j not in connues.values() and dernier is not None:
                copie = copy.deepcopy(dernier)
                _ecrire(copie, nouvelle.texte)
                dernier.addnext(copie)
                dernier = copie
                self.bilan.ajoutes.append(f"note : {sans_marques(nouvelle.texte)}")

    def _reporter_dans(self, anciennes: list[_Ligne], proposee: _Proposee) -> None:
        nouvelles = proposee.lignes()
        nouvelles = _separer_les_lignes_jointes(anciennes, nouvelles, traduites=self.permis.traduction and len(nouvelles) < len(anciennes))
        if self.permis.traduction and len(anciennes) == len(nouvelles) and passage_deplace(
                [a.texte for a in anciennes], [b.texte for b in nouvelles]):
            raise NonRetouchable("passages déplacés dans la traduction")
        couples = [(r, r) for r in range(len(anciennes))] if (
            self.permis.traduction and len(anciennes) == len(nouvelles)) else _couples(anciennes, nouvelles)
        bornes = [(-1, -1), *couples, (len(anciennes), len(nouvelles))]
        for (i0, j0), (i1, j1) in zip(bornes, bornes[1:], strict=False):
            vieux, neufs = list(range(i0 + 1, i1)), list(range(j0 + 1, j1))
            if not vieux or not neufs:
                continue
            dit = " ".join(cle(nouvelles[j].texte) for j in neufs).casefold()
            if sum(cle(anciennes[i].texte).casefold() in dit for i in vieux) >= len(vieux) and len(neufs) < len(vieux):
                raise NonRetouchable("lignes regroupées par le modèle")
            couples += [(vieux[a], neufs[b]) for a, b in apparier(
                [anciennes[i] for i in vieux], [nouvelles[j] for j in neufs],
                lambda x, y: 0.0 if x.tableau or y.genre == "rang" else 0.5 + ressemblance(cle(x.texte), cle(y.texte)),
                0.5 if self.permis.reecriture or len(vieux) == len(neufs) == 1 else 0.8)]
        connus = dict(sorted(couples))
        inverses = {j: i for i, j in connus.items()}
        for i, j in connus.items():
            self._changer(anciennes[i], nouvelles[j])
        dernier: Any = None
        for j, bloc in enumerate(nouvelles):
            if j in inverses:
                dernier = anciennes[inverses[j]]
                continue
            if bloc.genre == "titre" and not j:
                raise NonRetouchable("titre sans place dans la diapositive")
            dernier = self._ajouter(dernier, anciennes, inverses, j, bloc)
        for i, ancienne in enumerate(anciennes):
            if i in connus or ancienne.mobilier:
                continue
            if self.permis.retire(ancienne.texte):
                self._oter(ancienne)
            else:
                self.bilan.gardes.append(ancienne.texte)

    def _changer(self, ancienne: _Ligne, bloc: Bloc, *, dite: bool = True) -> None:
        if cle(ancienne.texte) == cle(bloc.texte) or (ancienne.mobilier and ancienne.element.find(qn("a:fld")) is not None):
            return  # Le numéro de la diapositive suit tout seul.
        if _MARQUES_EN_TETE_RE.sub("", cle(ancienne.texte)) == _MARQUES_EN_TETE_RE.sub("", cle(bloc.texte)):
            return  # « •   - Noms, dates », tapé à la main : les tirets et les puces de la personne restent (0.93, passe 8).
        if not ancienne.tableau:
            lignes = _texte(ancienne.element).split("\n")
            lignes[ancienne.rang] = sans_marques(bloc.texte)
            if poser_le_texte(_noeuds(ancienne.element), "\n".join(lignes)) and dite:
                self.bilan.modifies.append((ancienne.texte, _texte(ancienne.element).split("\n")[ancienne.rang]))
            return
        cases, textes = list(ancienne.element.iterchildren(qn("a:tc"))), _cases_ecrites(bloc)
        if len(cases) != len(textes):
            raise NonRetouchable("tableau de forme différente")
        for case, texte in zip(cases, textes, strict=True):
            avant = _texte_de_case(case)
            if cle(avant) == cle(texte) or not texte.strip():
                continue
            if avant:
                # Mot par mot, dans le paragraphe où il est : les autres lignes de la case ne bougent pas.
                poser_le_texte(_noeuds_de_case(case), texte)
            else:
                _ecrire(next(case.iter(qn("a:p"))), texte)
            self.bilan.modifies.append((avant or "vide", texte))

    def _ajouter(self, dernier: _Ligne | None, anciennes: list[_Ligne], inverses: dict[int, int], j: int, bloc: Bloc) -> _Ligne:
        voisine = dernier
        if voisine is not None and voisine.mobilier:  # Le nouveau point va au-dessus du pied, avec les autres.
            dernier = voisine = next((x for x in reversed(anciennes) if not x.mobilier and x.tableau == (bloc.genre == "rang")), None)
        if voisine is not None and not voisine.tableau and voisine is anciennes[0] and len(anciennes) > 1 and bloc.genre != "rang":
            voisine = anciennes[1]  # Sous le titre : l'aspect du corps, pas celui du titre.
        if voisine is None:
            voisine = next((anciennes[inverses[k]] for k in sorted(inverses) if k > j), None)
        if voisine is None or voisine.tableau != (bloc.genre == "rang") or (len(anciennes) == 1 and not voisine.tableau):
            raise NonRetouchable("ligne sans voisine du même genre")
        if not voisine.tableau and _NUMERO_RE.match(voisine.texte) and not _NUMERO_RE.match(bloc.texte):
            # Une phrase de plus dans la pastille « 3 » s'imprime lettre sous lettre, en travers de la carte.
            raise NonRetouchable("texte à placer dans un numéro", 1.0)
        copie = copy.deepcopy(voisine.element)
        if voisine.tableau:
            cases, textes = list(copie.iterchildren(qn("a:tc"))), _cases_ecrites(bloc)
            if len(cases) != len(textes):
                raise NonRetouchable("tableau de forme différente")
            for case, texte in zip(cases, textes, strict=True):
                _ecrire_case(case, texte)
        else:
            _ecrire(copie, bloc.texte)
        if voisine is dernier:
            voisine.element.addnext(copie)
        else:
            voisine.element.addprevious(copie)
        self.bilan.ajoutes.append(sans_marques(bloc.texte))
        return _Ligne(copie, bloc.texte, voisine.tableau)

    def _oter(self, ligne: _Ligne, *, dite: bool = True) -> None:
        parent = ligne.element.getparent()
        if parent is None:
            return
        if not ligne.seule and not ligne.tableau:
            _oter_une_ligne(ligne)
        elif ligne.tableau or len(list(parent.iterchildren(qn("a:p")))) > 1:
            parent.remove(ligne.element)
        else:
            for noeud, _ in _noeuds(ligne.element):
                if noeud is not None:
                    noeud.text = ""
        if dite:
            self.bilan.retires.append(ligne.texte)

    # -- diapositives nouvelles, retirées, déplacées

    def _modele(self, diapos: list[Any], lues: list[list[_Ligne]], inverses: dict[int, int], j: int) -> int:
        """Une diapositive simple à imiter : la plus proche avant, jamais la première si une autre convient."""
        def simple(i: int) -> bool:
            arbre, utiles = diapos[i].shapes._spTree, [x for x in lues[i] if not x.mobilier]
            # Les zones restent tenues : libérées, elles se partageraient le même numéro, et trois cartes passeraient pour un seul texte (passe 10).
            corps = [x.element.getparent() for x in utiles[1:]]
            return (len(utiles) >= 2 and len({id(c) for c in corps}) == 1 and not any(x.tableau for x in utiles)
                    and not list(arbre.iter(qn("p:pic"))) and not list(arbre.iter(qn("p:graphicFrame"))))

        def en_place(i: int) -> bool:
            """Le texte est dans l'emplacement prévu par le modèle, pas dans une petite zone posée à la main."""
            corps = next(x.element for x in lues[i][1:] if not x.mobilier)
            return next(corps.iterancestors(qn("p:sp"))).find(f".//{qn('p:nvPr')}/{qn('p:ph')}") is not None

        avant = next((inverses[k] for k in range(j - 1, -1, -1) if k in inverses), 0)
        ordre = sorted((i for i in range(len(diapos)) if simple(i)), key=lambda i: (i == 0, not en_place(i), abs(i - avant), i > avant))
        # Que des cartes et des graphiques : le titre de l'une d'elles et un texte dessous, plutôt qu'une seconde couverture.
        titrees = [i for i in range(1, len(diapos)) if any(not x.mobilier and not x.tableau for x in lues[i][:1]) and len(lues[i]) >= 2]
        if ordre and (ordre[0] or not titrees):
            return ordre[0]
        if not titrees:
            raise NonRetouchable("aucune diapositive simple à imiter")
        return min(titrees, key=lambda i: (abs(i - avant), i > avant))

    def _ne_garder_que_le_titre(self, arbre: Any, lues: list[_Ligne]) -> None:
        """Une diapositive à cartes, imitée pour un texte simple, gardait deux cartes vides."""
        titre = next(lues[0].element.iterancestors(qn("p:sp")))
        meubles = [c for x in lues if x.mobilier and (c := next(x.element.iterancestors(qn("p:sp")), None)) is not None]
        exemple = max((x for x in lues[1:] if not x.mobilier and not x.tableau), key=lambda x: len(x.texte), default=lues[0]).element
        zone = copy.deepcopy(titre)
        for forme in list(arbre.iterchildren(*(qn(x) for x in ("p:sp", "p:grpSp", "p:pic", "p:cxnSp", "p:graphicFrame")))):
            if forme is not titre and not any(forme is m for m in meubles):
                arbre.remove(forme)
        titre.addnext(zone)
        for lieu in zone.findall(f".//{qn('p:nvPr')}/{qn('p:ph')}"):
            lieu.getparent().remove(lieu)
        zone.find(f".//{qn('p:cNvPr')}").set("id", str(max(int(x.get("id")) for x in arbre.iter(qn("p:cNvPr")) if (x.get("id") or "").isdigit()) + 1))
        mesure = _mesures(titre)
        large, haut = self.presentation.slide_width or 0, self.presentation.slide_height or 0
        gauche, dessous = (mesure[0], mesure[1] + mesure[3]) if mesure else (large // 15, haut // 5)
        proprietes = zone.find(qn("p:spPr"))
        for ancienne in proprietes.findall(qn("a:xfrm")):
            proprietes.remove(ancienne)
        cadre = proprietes.makeelement(qn("a:xfrm"), {})
        for nom, valeurs in (("a:off", {"x": str(gauche), "y": str(dessous + haut // 40)}), ("a:ext", {"cx": str(large - 2 * gauche), "cy": str(max(haut // 5, haut - dessous - haut // 8))})):
            cadre.append(cadre.makeelement(qn(nom), valeurs))
        proprietes.insert(0, cadre)
        corps = zone.find(qn("p:txBody"))
        for ancien in corps.findall(qn("a:p")):
            corps.remove(ancien)
        corps.append(copy.deepcopy(exemple))
        for marque in corps.iter(qn("a:rPr"), qn("a:endParaRPr")):
            marque.set("sz", str(max(1800, int(marque.get("sz") or 1800))))

    def _diapo_neuve(self, modele: Any, lues: list[_Ligne], proposee: _Proposee) -> Any:
        tableaux = [b for b in proposee.corps if b.genre == "tableau"]
        if len(tableaux) > 1 or not proposee.titre:
            raise NonRetouchable("diapositive nouvelle à plusieurs tableaux, ou sans titre", 1.0)
        neuve = self.presentation.slides.add_slide(modele.slide_layout)
        arbre = neuve.shapes._spTree
        for forme in list(arbre.iterchildren()):
            if forme.tag not in (qn("p:nvGrpSpPr"), qn("p:grpSpPr")):
                arbre.remove(forme)
        correspondances = {}
        for forme in modele.shapes._spTree.iterchildren():
            if forme.tag in (qn("p:nvGrpSpPr"), qn("p:grpSpPr")):
                continue
            copie = copy.deepcopy(forme)
            if list(copie.iter(qn("a:hlinkClick"))):
                for lien in list(copie.iter(qn("a:hlinkClick"))):
                    lien.getparent().remove(lien)
            arbre.append(copie)
            for avant, apres in zip(forme.iter(qn("a:p")), copie.iter(qn("a:p")), strict=True):
                correspondances[id(avant)] = apres
        seule = {id(c) for c in [x.element.getparent() for x in lues[1:] if not x.mobilier]}
        if len(seule) > 1 or any(x.tableau for x in lues) or list(arbre.iter(qn("p:graphicFrame"))):
            copies = [replace(x, element=correspondances[id(x.element)]) for x in lues if id(x.element) in correspondances]
            self._ne_garder_que_le_titre(arbre, copies)
            zone = correspondances[id(lues[0].element)].getparent().getparent().getnext()
            lues = [lues[0], *(x for x in lues[1:] if x.mobilier), replace(next((x for x in lues[1:] if not x.mobilier), lues[0]), rang=0, tableau=False)]
            correspondances[id(lues[-1].element)] = next(zone.iter(qn("a:p")))
        fond = modele._element.cSld.find(qn("p:bg"))
        if fond is not None and not list(fond.iter(qn("a:blip"))):
            neuve._element.cSld.insert(0, copy.deepcopy(fond))
        _ecrire(correspondances[id(lues[0].element)], proposee.titre)
        meubles = {cle(x.texte) for x in lues if x.mobilier}
        corps = [correspondances[id(x.element)] for x in lues[1:] if not x.mobilier and not x.rang]
        textes = [b.texte for b in proposee.corps if b.genre != "tableau" and cle(b.texte) not in meubles
                  and not (meubles and b.texte.strip().isdigit())] or [""]
        for paragraphe, texte in zip(corps, textes, strict=False):
            _ecrire(paragraphe, texte)
        for texte in textes[len(corps):]:
            suivant = copy.deepcopy(corps[-1])
            _ecrire(suivant, texte)
            corps[-1].addnext(suivant)
            corps.append(suivant)
        for paragraphe in corps[len(textes):]:
            paragraphe.getparent().remove(paragraphe)
        if tableaux:
            self._tableau_neuf(neuve, corps[0], tableaux[0].lignes, seul=not any(x.strip() for x in textes))
        self.bilan.ajoutes.append(f"diapositive « {sans_marques(proposee.titre)} »")
        return list(self.presentation.slides._sldIdLst)[-1]

    def _tableau_neuf(self, diapo: Any, corps: Any, lignes: list[list[str]], *, seul: bool) -> None:
        """Le tableau d'une diapositive ajoutée : à la place du texte, à l'aspect d'un tableau de la présentation."""
        zone = next(f for f in diapo.shapes if any(p is corps for p in f._element.iter(qn("a:p"))))
        gauche, haut, largeur, hauteur = zone.left, zone.top, zone.width, zone.height
        if seul:
            zone._element.getparent().remove(zone._element)
        else:
            zone.height = hauteur // 3
            haut, hauteur = haut + hauteur // 3, hauteur - hauteur // 3
        colonnes = max(len(x) for x in lignes)
        cadre = diapo.shapes.add_table(len(lignes), colonnes, gauche, haut, largeur, min(hauteur, len(lignes) * 420_000))
        modele = next((t for d in self.presentation.slides if d is not diapo for t in d.shapes._spTree.iter(qn("a:tbl"))
                       if t is not cadre.table._tbl and len(t.findall(qn("a:tr"))) >= 2), None)
        if modele is not None and (style := modele.find(qn("a:tblPr"))) is not None:
            neuf = cadre.table._tbl.find(qn("a:tblPr"))
            neuf.getparent().replace(neuf, copy.deepcopy(style))
        for r, ligne in enumerate(lignes):
            rang = modele.findall(qn("a:tr"))[min(r, 1)] if modele is not None else None
            for c in range(colonnes):
                case, texte = cadre.table.cell(r, c)._tc, ligne[c] if c < len(ligne) else ""
                voisines = rang.findall(qn("a:tc")) if rang is not None else []
                if voisines:  # Fond, marges, police et alignement de la case de même rang.
                    copie = copy.deepcopy(voisines[min(c, len(voisines) - 1)])
                    for attribut in ("gridSpan", "rowSpan", "hMerge", "vMerge"):
                        copie.attrib.pop(attribut, None)
                    case.getparent().replace(case, copie)
                    case = copie
                _ecrire_case(case, texte)

    def _ranger(self, diapos: list[Any], lues: list[list[_Ligne]], ids: dict[int, Any], paires: dict[int, int], ordre: list[Any]) -> None:
        liste = self.presentation.slides._sldIdLst
        avant = [ids[id(d)] for i, d in enumerate(diapos) if i in paires]
        self.bilan.deplaces = _deplacees(avant, [x for x in ordre if any(x is y for y in avant)])
        for i, diapo in enumerate(diapos):
            if i in paires:
                continue
            element = ids[id(diapo)]
            nom = lues[i][0].texte if lues[i] else f"diapositive {i + 1}"
            if lues[i] and self.permis.retire("\n".join(x.texte for x in lues[i])):
                self.presentation.part.drop_rel(element.rId)
                liste.remove(element)
                self.bilan.retires.append(f"diapositive « {nom} »")
                continue
            # Une diapositive d'image, que le modèle n'a pas lue, garde sa place.
            place = len(ordre) if i > max(paires) else next((r + 1 for k in range(i - 1, -1, -1) for r, x in enumerate(ordre) if x is ids[id(diapos[k])]), 0)
            ordre.insert(place, element)
            if lues[i]:
                self.bilan.gardes.append(f"diapositive « {nom} »")
        for element in ordre:
            liste.remove(element)
        for element in ordre:
            liste.append(element)


def _deplacees(avant: list[Any], apres: list[Any]) -> int:
    """Le plus petit nombre de diapositives à bouger pour passer d'un ordre à l'autre."""
    rangs = [next(r for r, x in enumerate(avant) if x is y) for y in apres]
    longueurs: list[int] = []
    for r, valeur in enumerate(rangs):
        longueurs.append(1 + max((longueurs[k] for k in range(r) if rangs[k] < valeur), default=0))
    return len(rangs) - max(longueurs, default=0)


def _lignes_alignees(corps: list[Bloc], alignees: list[str], rangs: list[list[str]]) -> list[Bloc]:
    """« Soin éclat ⇥ 48 € », aligné par une tabulation dans un cadre de texte : recopié, même tel quel, il se lisait comme un tableau. Plus rien ne se
    retrouvait dans la présentation, et la demande ne rendait aucun fichier."""
    if not alignees:
        return corps
    du_texte, du_tableau = [cle(x) for x in alignees], [cle(" ".join(x)) for x in rangs]
    rendus: list[Bloc] = []
    for bloc in corps:
        lignes = ["\t".join(x).rstrip("\t") for x in bloc.lignes if any(y.strip() for y in x)]
        proches = sum(max(ressemblance(a, cle(x)) for a in du_texte) >= max(0.7, *(ressemblance(b, cle(x)) for b in du_tableau), 0.0) for x in lignes)
        rendus += [Bloc("texte", x) for x in lignes] if lignes and 2 * proches >= len(lignes) else [bloc]
    return rendus


def _deplier_les_colonnes(anciennes: list[_Ligne], corps: list[Bloc]) -> list[Bloc]:
    """« Avant » et « Après », deux colonnes de texte : le modèle en fait un tableau. Chaque
    colonne redevient sa zone."""
    lues = [cle(x.texte) for x in anciennes if not x.tableau]
    rendus: list[Bloc] = []
    for bloc in corps:
        cases = [x for ligne in bloc.lignes for x in ligne if x.strip()] if bloc.genre == "tableau" else []
        if not cases or any(x.tableau for x in anciennes) or sum(cle(x) in lues for x in cases) < 0.6 * len(cases):
            rendus.append(bloc)
            continue
        largeur = max(len(x) for x in bloc.lignes)
        par_colonne = [ligne[c] for c in range(largeur) for ligne in bloc.lignes if c < len(ligne) and ligne[c].strip()]
        # Des cartes côte à côte se lisent l'une après l'autre ; une frise, ligne par ligne : l'ordre du fichier tranche.
        ordres = [par_colonne, cases]
        suites = [sum(lues.index(a) < lues.index(b) for a, b in zip(x, x[1:], strict=False) if a in lues and b in lues)
                  for x in ([cle(y) for y in z] for z in ordres)]
        rendus += [Bloc("texte", y) for x in ordres[suites[1] > suites[0]] for y in x.split("\n")]
    return rendus


def _separer_les_lignes_jointes(anciennes: list[_Ligne], nouvelles: list[Bloc], *, traduites: bool = False) -> list[Bloc]:
    """« 42 » en grand, « portes posées » dessous : le modèle écrit « 45 portes posées », et l'ancien
    chiffre restait à côté du neuf. Chaque morceau retrouve sa zone."""
    lues = [cle(x.texte) for x in anciennes]
    connues = {cle(b.texte) for b in nouvelles}
    rendues: list[Bloc] = []
    for bloc in nouvelles:
        texte = cle(bloc.texte)
        couple = None
        if bloc.genre != "rang" and texte not in lues:
            for a, b in zip(lues, lues[1:], strict=False):
                if a in connues or b in connues or len(b) < 3:
                    continue
                seule = max(ressemblance(a, texte), ressemblance(b, texte))
                if texte.casefold().endswith(" " + b.casefold()) and lire_un_nombre(a) is not None:
                    couple = (texte[:-len(b)].strip(" :-–—"), b)
                elif texte.casefold().startswith(a.casefold() + " ") and ressemblance(f"{a} {b}", texte) > max(seule, 0.75):
                    couple = (a, texte[len(a):].strip(" :-–—"))
                elif traduites and lire_un_nombre(a) is not None and texte.startswith(a + " "):
                    couple = (a, texte[len(a):].strip())  # « 42 doors installed » : le chiffre, puis sa légende traduite.
                if couple is not None:
                    break
        rendues += [Bloc(bloc.genre, x, bloc.niveau) for x in couple] if couple is not None else [bloc]
    return rendues


def _separer(bloc: Bloc, entete: list[str]) -> list[Bloc]:
    """Un tableau de la diapositive, puis les valeurs du graphique : sans ligne vide entre eux, ils se lisent d'un trait."""
    coupe = next((r for r, x in enumerate(bloc.lignes) if r and [cle(y).casefold() for y in x if y.strip()] == entete), None) if (
        bloc.genre == "tableau" and entete) else None
    return [bloc] if coupe is None else [Bloc("tableau", lignes=bloc.lignes[:coupe]), Bloc("tableau", lignes=bloc.lignes[coupe:])]


def _cases_ecrites(bloc: Bloc) -> list[str]:
    cases: list[str] = bloc.lignes[0] if bloc.lignes else bloc.texte.split(" | ")
    return cases


def _ecrire_case(case: Any, texte: str) -> None:
    """Une case neuve : un paragraphe par ligne, à l'aspect du premier."""
    premier, *autres = list(case.iter(qn("a:p")))
    for autre in autres:
        autre.getparent().remove(autre)
    lignes = texte.split("\n")
    for ligne in reversed(lignes[1:]):
        copie = copy.deepcopy(premier)
        _ecrire(copie, ligne)
        premier.addnext(copie)
    _ecrire(premier, lignes[0])


def _oter_une_ligne(ligne: _Ligne) -> None:
    """Une ligne d'un paragraphe à retours, et le retour qui la suivait."""
    rang = 0
    morceaux: list[Any] = []
    for enfant in ligne.element.iterchildren(qn("a:r"), qn("a:br"), qn("a:fld")):
        if enfant.tag == qn("a:br"):
            rang += 1
            if rang in (ligne.rang + 1, ligne.rang) and not any(x.tag == qn("a:br") for x in morceaux):
                morceaux.append(enfant)
        elif rang == ligne.rang:
            morceaux.append(enfant)
    for morceau in morceaux:
        ligne.element.remove(morceau)


def _ecrire(paragraphe: Any, texte: str) -> None:
    """Remplace tout le texte, avec l'aspect du premier morceau et la puce écrite de l'original."""
    ancien = _texte(paragraphe)
    puce = PUCE_RE.match(ancien)
    runs = paragraphe.findall(qn("a:r"))
    modele = copy.deepcopy(max(runs, key=lambda r: len(r.findtext(qn("a:t")) or ""))) if runs else None
    fin = paragraphe.find(qn("a:endParaRPr"))
    for enfant in list(paragraphe):
        if enfant.tag in (qn("a:r"), qn("a:br"), qn("a:fld")):
            paragraphe.remove(enfant)
    if modele is None:
        modele = paragraphe.makeelement(qn("a:r"), {})
        if fin is not None:
            proprietes = copy.deepcopy(fin)
            proprietes.tag = qn("a:rPr")
            modele.append(proprietes)
        modele.append(modele.makeelement(qn("a:t"), {}))
    proprietes = modele.find(qn("a:rPr"))
    deja_gras = proprietes is not None and proprietes.get("b") == "1"
    morceaux = [(sans_marques(texte), False)] if deja_gras else morceaux_en_gras(texte)
    if puce:
        morceaux = [(puce[0], False), *morceaux]
    for passage, gras in morceaux or [("", False)]:
        run = copy.deepcopy(modele)
        if gras:
            if (propre := run.find(qn("a:rPr"))) is None:
                propre = run.makeelement(qn("a:rPr"), {})
                run.insert(0, propre)
            propre.set("b", "1")
        run.find(qn("a:t")).text = passage
        if fin is not None:
            fin.addprevious(run)
        else:
            paragraphe.append(run)


def retoucher_presentation(chemin: Path, contenu: str, sortie: Path, *, permis: Permis | None = None) -> Bilan:
    copie = _Copie(chemin, permis or Permis())
    bilan = copie.reporter(contenu)
    copie.presentation.save(str(sortie))
    return bilan
