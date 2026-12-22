"""Reporter les différences d'un texte dans une présentation existante."""

from __future__ import annotations

import copy
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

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
    ressemblance,
    sans_marques,
)
from app.services.retouche.graphique import (
    corriger_un_graphique,
    grille_du_graphique,
    lire_un_graphique,
)
from app.services.retouche.texte_xml import poser_le_texte
from app.services.style_document import colorer_les_passages
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.oxml.ns import qn
from pptx.text.text import _Paragraph

#: Une diapositive proposée et une diapositive d'origine de cette ressemblance sont la même.
_MEME_DIAPOSITIVE = 0.45
_ENTRE_DIAPOS_RE = re.compile(r"^\s*-{3,}\s*(?:Diapositive \d+\s*-{3,}\s*)?$", re.MULTILINE | re.IGNORECASE)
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


@dataclass
class _Ligne:
    element: Any  # a:p, a:tr d'un tableau, ou rien pour une valeur de graphique
    texte: str
    tableau: bool = False


def _lignes(arbre: Any) -> Iterator[_Ligne]:
    """Les paragraphes et les lignes de tableau, dans l'ordre où le modèle les a lus."""
    for forme in arbre.iterchildren():
        if forme.tag == qn("p:grpSp"):
            yield from _lignes(forme)
        elif forme.tag == qn("p:sp"):
            for paragraphe in forme.iter(qn("a:p")):
                if _texte(paragraphe).strip():
                    yield _Ligne(paragraphe, _texte(paragraphe))
        elif forme.tag == qn("p:graphicFrame"):
            for rang in forme.iter(qn("a:tr")):
                textes = [" ".join(_texte(p) for p in tc.iter(qn("a:p"))).strip() for tc in rang.iterchildren(qn("a:tc"))]
                if any(textes):
                    yield _Ligne(rang, " | ".join(textes), True)


@dataclass
class _Proposee:
    titre: str
    corps: list[Bloc] = field(default_factory=list)

    def lignes(self) -> list[Bloc]:
        """Titre compris ; une ligne de tableau compte pour une ligne."""
        lues = [Bloc("titre", self.titre)] if self.titre else []
        for bloc in self.corps:
            if bloc.genre == "tableau":
                lues += [Bloc("rang", " | ".join(rang)) for rang in bloc.lignes]
            else:
                lues.append(bloc)
        return lues


def _proposees(contenu: str) -> list[_Proposee]:
    """Les diapositives du texte : un « --- » ou un nouveau « ## » en ouvre une."""
    diapos: list[_Proposee] = []
    for morceau in _ENTRE_DIAPOS_RE.split(contenu):
        lus = [b for b in blocs(morceau) if b.genre != "regle" and b.lecture().strip() and not _NOTES_RE.match(b.texte)]
        while lus:
            coupe = next((r for r, b in enumerate(lus) if r and b.genre == "titre" and b.niveau <= 2
                          and lus[0].genre == "titre" and lus[0].niveau >= b.niveau), len(lus))
            bloc, lus = lus[:coupe], lus[coupe:]
            titre = bloc[0].texte if bloc[0].genre == "titre" else ""
            diapos.append(_Proposee(titre, bloc[1:] if titre else bloc))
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

    def reporter(self, contenu: str) -> Bilan:
        diapos = list(self.presentation.slides)
        lues = [list(_lignes(d.shapes._spTree)) for d in diapos]
        proposees = _proposees(contenu)
        if not proposees or not any(lues):
            raise NonRetouchable("présentation sans texte")
        graphiques = [[f.chart for f in d.shapes if f.has_chart] for d in diapos]
        avec_graphiques = [[*x, *(_Ligne(None, " | ".join(t.split("\t")), "\t" in t) for g in gs for t in lire_un_graphique(g))]
                           for x, gs in zip(lues, graphiques, strict=True)]
        paires = self._rapprocher(avec_graphiques, proposees)
        inverses = {j: i for i, j in paires.items()}
        for i, j in paires.items():
            self._graphiques(graphiques[i], proposees[j])
            self._colonnes(diapos[i], proposees[j])
            lues[i] = list(_lignes(diapos[i].shapes._spTree))
            self._reporter_dans(lues[i], proposees[j])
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
        if self.permis.traduction and [len(x) for x in lues] == [len(x) for x in lignes]:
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

    # -- les graphiques et les colonnes d'une diapositive retrouvée

    def _graphiques(self, graphiques: list[Any], proposee: _Proposee) -> None:
        """Le tableau qui précède « Graphique : … » porte les valeurs du graphique, pas un tableau de la diapositive."""
        for graphique in graphiques:
            grille = grille_du_graphique(graphique)
            noms = {cle(x[0]).casefold() for x in grille[1:]}
            tableaux = [r for r, b in enumerate(proposee.corps) if b.genre == "tableau"]
            suivis = [r for r in tableaux if r + 1 < len(proposee.corps) and _GRAPHIQUE_RE.match(proposee.corps[r + 1].texte)]
            semblables = [r for r in tableaux if noms and 2 * len(
                noms & {cle(x[0]).casefold() for x in proposee.corps[r].lignes}) >= len(noms)]
            choix = next((r for r in suivis if r in semblables), None)
            if choix is None:
                choix = suivis[0] if suivis and (self.permis.traduction or not semblables) else semblables[0] if semblables else None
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
            for bloc in proposee.corps:
                if bloc.genre != "tableau" or 2 * len(premiers & {cle(x[0]).casefold() for x in bloc.lignes if x}) < len(premiers):
                    continue
                tete = bloc.lignes[0]
                connues = {b: a for a, b in aligner(grille[0], tete, cle, ressemblance)}
                en_trop = [a for a in range(len(grille[0])) if a not in connues.values()]
                neuves = [b for b in range(len(tete)) if b not in connues]
                if len(tete) == len(grille[0]) or (en_trop and neuves) or (en_trop and not self.permis.retrait):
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

    # -- dans une diapositive retrouvée

    def _reporter_dans(self, anciennes: list[_Ligne], proposee: _Proposee) -> None:
        nouvelles = proposee.lignes()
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
            if i in connus:
                continue
            if self.permis.retrait:
                self._oter(ancienne)
            else:
                self.bilan.gardes.append(ancienne.texte)

    def _changer(self, ancienne: _Ligne, bloc: Bloc) -> None:
        if cle(ancienne.texte) == cle(bloc.texte):
            return
        if not ancienne.tableau:
            if poser_le_texte(_noeuds(ancienne.element), bloc.texte):
                self.bilan.modifies.append((ancienne.texte, _texte(ancienne.element)))
            return
        cases = list(ancienne.element.iterchildren(qn("a:tc")))
        textes = bloc.texte.split(" | ")
        if len(cases) != len(textes):
            raise NonRetouchable("tableau de forme différente")
        for case, texte in zip(cases, textes, strict=True):
            paragraphes = [p for p in case.iter(qn("a:p"))]
            if paragraphes and cle(" ".join(_texte(p) for p in paragraphes)) != cle(texte) and texte.strip():
                _ecrire(paragraphes[0], texte)
        self.bilan.modifies.append((ancienne.texte, bloc.texte))

    def _ajouter(self, dernier: _Ligne | None, anciennes: list[_Ligne], inverses: dict[int, int], j: int, bloc: Bloc) -> _Ligne:
        voisine = dernier
        if voisine is not None and not voisine.tableau and voisine is anciennes[0] and len(anciennes) > 1 and bloc.genre != "rang":
            voisine = anciennes[1]  # Sous le titre : l'aspect du corps, pas celui du titre.
        if voisine is None:
            voisine = next((anciennes[inverses[k]] for k in sorted(inverses) if k > j), None)
        if voisine is None or voisine.tableau != (bloc.genre == "rang") or (len(anciennes) == 1 and not voisine.tableau):
            raise NonRetouchable("ligne sans voisine du même genre")
        copie = copy.deepcopy(voisine.element)
        if voisine.tableau:
            cases, textes = list(copie.iterchildren(qn("a:tc"))), bloc.texte.split(" | ")
            if len(cases) != len(textes):
                raise NonRetouchable("tableau de forme différente")
            for case, texte in zip(cases, textes, strict=True):
                _ecrire(next(case.iter(qn("a:p"))), texte)
        else:
            _ecrire(copie, bloc.texte)
        if voisine is dernier:
            voisine.element.addnext(copie)
        else:
            voisine.element.addprevious(copie)
        self.bilan.ajoutes.append(sans_marques(bloc.texte))
        return _Ligne(copie, bloc.texte, voisine.tableau)

    def _oter(self, ligne: _Ligne) -> None:
        parent = ligne.element.getparent()
        if parent is None:
            return
        if ligne.tableau or len(list(parent.iterchildren(qn("a:p")))) > 1:
            parent.remove(ligne.element)
        else:
            for noeud, _ in _noeuds(ligne.element):
                if noeud is not None:
                    noeud.text = ""
        self.bilan.retires.append(ligne.texte)

    # -- diapositives nouvelles, retirées, déplacées

    def _modele(self, diapos: list[Any], lues: list[list[_Ligne]], inverses: dict[int, int], j: int) -> int:
        """Une diapositive simple à imiter : la plus proche avant, jamais la première si une autre convient."""
        def simple(i: int) -> bool:
            arbre = diapos[i].shapes._spTree
            corps = {id(x.element.getparent()) for x in lues[i][1:]}
            return (len(lues[i]) >= 2 and len(corps) == 1 and not any(x.tableau for x in lues[i])
                    and not list(arbre.iter(qn("p:pic"))) and not list(arbre.iter(qn("p:graphicFrame"))))

        avant = next((inverses[k] for k in range(j - 1, -1, -1) if k in inverses), 0)
        ordre = sorted((i for i in range(len(diapos)) if simple(i)), key=lambda i: (i == 0, abs(i - avant), i > avant))
        if not ordre:
            raise NonRetouchable("aucune diapositive simple à imiter")
        return ordre[0]

    def _diapo_neuve(self, modele: Any, lues: list[_Ligne], proposee: _Proposee) -> Any:
        if any(b.genre == "tableau" for b in proposee.corps) or not proposee.titre:
            raise NonRetouchable("diapositive nouvelle avec tableau, ou sans titre")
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
        fond = modele._element.cSld.find(qn("p:bg"))
        if fond is not None and not list(fond.iter(qn("a:blip"))):
            neuve._element.cSld.insert(0, copy.deepcopy(fond))
        _ecrire(correspondances[id(lues[0].element)], proposee.titre)
        corps = [correspondances[id(x.element)] for x in lues[1:]]
        textes = [b.texte for b in proposee.corps] or [""]
        for paragraphe, texte in zip(corps, textes, strict=False):
            _ecrire(paragraphe, texte)
        for texte in textes[len(corps):]:
            suivant = copy.deepcopy(corps[-1])
            _ecrire(suivant, texte)
            corps[-1].addnext(suivant)
            corps.append(suivant)
        for paragraphe in corps[len(textes):]:
            paragraphe.getparent().remove(paragraphe)
        self.bilan.ajoutes.append(f"diapositive « {sans_marques(proposee.titre)} »")
        return list(self.presentation.slides._sldIdLst)[-1]

    def _ranger(self, diapos: list[Any], lues: list[list[_Ligne]], ids: dict[int, Any], paires: dict[int, int], ordre: list[Any]) -> None:
        liste = self.presentation.slides._sldIdLst
        avant = [ids[id(d)] for i, d in enumerate(diapos) if i in paires]
        self.bilan.deplaces = _deplacees(avant, [x for x in ordre if any(x is y for y in avant)])
        for i, diapo in enumerate(diapos):
            if i in paires:
                continue
            element = ids[id(diapo)]
            nom = lues[i][0].texte if lues[i] else f"diapositive {i + 1}"
            if self.permis.retrait and lues[i]:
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
