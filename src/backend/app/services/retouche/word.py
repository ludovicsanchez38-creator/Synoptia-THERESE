"""Reporter les différences d'un texte dans un Word existant."""

from __future__ import annotations

import copy
import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.services.retouche.commun import (
    PART_RETROUVEE,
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
from app.services.retouche.texte_xml import XML_ESPACE, poser_le_texte
from app.services.style_document import colorer_les_passages
from docx import Document
from docx.oxml.ns import qn
from docx.shared import RGBColor
from docx.text.paragraph import Paragraph

_NUMERO_DE_TITRE_RE = re.compile(r"^\s*(?P<nom>[^\W\d]*)\s*(?P<numero>\d+(?:\.\d+)*|[IVX]+)\s*(?P<signe>[.):–-]?)\s+\S")
_PROVENANCE = ("rédigé avec l'ia", "redige avec l'ia")
#: Ce qu'un paragraphe copié ne doit pas emporter.
_A_NE_PAS_COPIER = (
    "w:bookmarkStart", "w:bookmarkEnd", "w:drawing", "w:pict", "w:object", "w:commentRangeStart", "w:commentRangeEnd",
    "w:commentReference", "w:footnoteReference", "w:endnoteReference", "w:lastRenderedPageBreak", "w:ins", "w:del", "w:br",
)


def _noeuds(paragraphe: Any) -> list[tuple[Any, str]]:
    """Les morceaux de texte d'un paragraphe, tels que la personne les lit."""
    morceaux: list[tuple[Any, str]] = []

    def lire(element: Any) -> None:
        for enfant in element.iterchildren():
            if enfant.tag == qn("w:r"):
                for piece in enfant.iterchildren():
                    if piece.tag == qn("w:t"):
                        morceaux.append((piece, piece.text or ""))
                    elif piece.tag == qn("w:tab"):
                        morceaux.append((None, "\t"))
                    elif piece.tag in (qn("w:br"), qn("w:cr")):
                        morceaux.append((None, "\n"))
                    elif piece.tag == qn("w:noBreakHyphen"):
                        morceaux.append((None, "-"))
            elif enfant.tag in (qn("w:hyperlink"), qn("w:ins"), qn("w:smartTag"), qn("w:sdtContent"), qn("w:sdt")):
                lire(enfant)

    lire(paragraphe)
    return morceaux


def _texte(paragraphe: Any) -> str:
    return "".join(texte for _, texte in _noeuds(paragraphe))


@dataclass
class _Unite:
    """Un paragraphe (ou une de ses lignes) ou un tableau du fichier."""

    element: Any
    genre: str  # paragraphe, tableau
    texte: str = ""
    ligne: int = 0  # rang de la ligne dans un paragraphe à retours
    lignes: int = 1
    grille: list[list[str]] = field(default_factory=list)

    def lecture(self) -> str:
        return "\n".join(" | ".join(x) for x in self.grille) if self.genre == "tableau" else self.texte


def _contenu_de_cellule(cellule: Any) -> str:
    return "\n".join(t for p in cellule.iter(qn("w:p")) if (t := _texte(p)).strip())


def _unites(element: Any) -> Iterator[_Unite]:
    for enfant in element.iterchildren():
        if enfant.tag == qn("w:p"):
            lignes = _texte(enfant).split("\n")
            for rang, ligne in enumerate(lignes):
                if ligne.strip():
                    yield _Unite(enfant, "paragraphe", ligne, rang, len(lignes))
        elif enfant.tag == qn("w:tbl"):
            grille = [[_contenu_de_cellule(tc) for tc in tr.iterchildren(qn("w:tc"))] for tr in enfant.iterchildren(qn("w:tr"))]
            yield _Unite(enfant, "tableau", grille=grille)
        elif enfant.tag in (qn("w:sdt"), qn("w:sdtContent")):
            yield from _unites(enfant)


def _score(ancien: _Unite, nouveau: Bloc) -> float:
    if (ancien.genre == "tableau") != (nouveau.genre == "tableau"):
        return 0.0
    note: float = ressemblance(cle(ancien.lecture()), cle(nouveau.lecture()))
    return note


def _style(paragraphe: Any) -> str:
    proprietes = paragraphe.find(qn("w:pPr"))
    style = proprietes.find(qn("w:pStyle")) if proprietes is not None else None
    return (style.get(qn("w:val")) or "") if style is not None else ""


def _est_titre(paragraphe: Any) -> bool:
    return any(debut in _style(paragraphe).casefold() for debut in ("heading", "titre", "title"))


def _est_puce(paragraphe: Any) -> bool:
    proprietes = paragraphe.find(qn("w:pPr"))
    return "list" in _style(paragraphe).casefold() or (
        proprietes is not None and proprietes.find(qn("w:numPr")) is not None and not _est_titre(paragraphe))


def _entierement_gras(paragraphe: Any) -> bool:
    runs = [r for r in paragraphe.iter(qn("w:r")) if "".join(t.text or "" for t in r.iter(qn("w:t"))).strip()]
    return bool(runs) and all((p := r.find(qn("w:rPr"))) is not None and p.find(qn("w:b")) is not None for r in runs)


class _Copie:
    """Une copie du Word, et les gestes qui y reportent les différences."""

    def __init__(self, chemin: Path, permis: Permis) -> None:
        self.document = Document(str(chemin))
        self.corps = self.document.element.body
        self.permis = permis
        self.bilan = Bilan()
        self.bandeaux: list[Any] = []

    def reporter(self, contenu: str, titre: str | None) -> Bilan:
        anciens = list(_unites(self.corps))
        if not anciens:
            raise NonRetouchable("document sans texte")
        nouveaux = [b for b in blocs(contenu) if b.genre != "regle" and b.lecture().strip()]
        nouveaux = self._hors_du_corps(nouveaux, anciens)
        if self.permis.traduction:
            nouveaux = self._bandeaux_traduits(nouveaux, anciens)
        couples = self._rapprocher(anciens, nouveaux)
        self._verifier(anciens, couples)
        connus = dict(couples)
        inverses = {j: i for i, j in couples}
        self._modifier(anciens, nouveaux, connus)
        self._inserer(anciens, nouveaux, inverses, titre)
        self._retirer(anciens, connus)
        self._mettre_en_valeur(contenu)
        return self.bilan

    def _mettre_en_valeur(self, contenu: str) -> None:
        def poser(run: Any, couleur: str) -> None:
            run.font.color.rgb = RGBColor.from_string(couleur)

        for mot in self.permis.mises_en_valeur(contenu):
            # Liste, et non générateur : chaque paragraphe reçoit la couleur.
            if any([colorer_les_passages(Paragraph(p, self.document._body), {"mots": [mot]}, "FFFFFF", poser)
                    for p in self.corps.iter(qn("w:p"))]):
                self.bilan.aspects.append(mot["texte"])

    # -- rapprocher

    def _hors_du_corps(self, nouveaux: list[Bloc], anciens: list[_Unite]) -> list[Bloc]:
        """L'en-tête et le pied de page, que le modèle recopie dans le texte."""
        bandeaux = [p for section in self.document.sections
                    for zone in (section.header, section.footer, section.first_page_header, section.first_page_footer)
                    if not zone.is_linked_to_previous for p in zone._element.iter(qn("w:p")) if _texte(p).strip()]
        du_corps = {cle(a.lecture()) for a in anciens}
        gardes, restants = [], list(bandeaux)
        self.bandeaux = restants
        for bloc in nouveaux:
            texte = cle(bloc.texte)
            if texte.casefold().startswith(_PROVENANCE) or (texte.startswith("[") and texte.endswith("]") and (
                    "en-tête" in texte.casefold() or "pied de page" in texte.casefold())):
                continue
            if bloc.genre != "tableau" and texte not in du_corps:
                notes = [(ressemblance(cle(_texte(p)), texte), r) for r, p in enumerate(restants)]
                meilleure = max(notes, default=(0.0, 0))
                if meilleure[0] >= 0.75 and max(
                        (ressemblance(cle(a.texte), texte) for a in anciens if a.genre == "paragraphe"), default=0) < meilleure[0]:
                    paragraphe = restants.pop(meilleure[1])
                    avant = _texte(paragraphe)
                    if cle(avant) != texte and poser_le_texte(_noeuds(paragraphe), bloc.texte):
                        self.bilan.modifies.append((avant, _texte(paragraphe)))
                    continue
            gardes.append(bloc)
        return gardes

    def _bandeaux_traduits(self, nouveaux: list[Bloc], anciens: list[_Unite]) -> list[Bloc]:
        """Un en-tête ou un pied traduits ne se reconnaissent plus à leur texte : ils sont
        en trop, avant ou après un corps de même forme que l'original."""
        en_trop = len(nouveaux) - len(anciens)
        if not 0 < en_trop <= len(self.bandeaux):
            return nouveaux
        formes = [(a.genre == "tableau", a.genre != "tableau" and _est_titre(a.element)) for a in anciens]

        def accord(debut: int) -> int:
            return sum(f == (b.genre == "tableau", b.genre == "titre") for f, b in zip(
                formes, nouveaux[debut:debut + len(anciens)], strict=True))

        debut = max(range(en_trop + 1), key=accord)
        for bloc, paragraphe in zip([*nouveaux[:debut], *nouveaux[debut + len(anciens):]], self.bandeaux[-en_trop:], strict=True):
            avant = _texte(paragraphe)
            if poser_le_texte(_noeuds(paragraphe), bloc.texte):
                self.bilan.modifies.append((avant, _texte(paragraphe)))
        return nouveaux[debut:debut + len(anciens)]

    def _rapprocher(self, anciens: list[_Unite], nouveaux: list[Bloc]) -> list[tuple[int, int]]:
        if self.permis.traduction and [a.genre == "tableau" for a in anciens] == [b.genre == "tableau" for b in nouveaux]:
            return [(r, r) for r in range(len(anciens))]
        couples = aligner(anciens, nouveaux, lambda x: cle(x.lecture()), _score)
        # Entre deux passages retrouvés, ce qui reste des deux côtés est une réécriture.
        bornes = [(-1, -1), *couples, (len(anciens), len(nouveaux))]
        for (i0, j0), (i1, j1) in zip(bornes, bornes[1:], strict=False):
            restes = [i for i in range(i0 + 1, i1)], [j for j in range(j0 + 1, j1)]
            if restes[0] and restes[1] and (i0, i1) != (-1, len(anciens)):
                genres = apparier([anciens[i] for i in restes[0]], [nouveaux[j] for j in restes[1]], self._reecriture,
                                  0.1 if self.permis.reecriture else 0.8)
                couples += [(restes[0][a], restes[1][b]) for a, b in genres]
        return sorted(couples)

    @staticmethod
    def _reecriture(ancien: _Unite, nouveau: Bloc) -> float:
        if ancien.genre == "tableau" or nouveau.genre == "tableau":
            return 0.0
        return 0.5 + ressemblance(cle(ancien.texte), cle(nouveau.texte)) if (
            _est_titre(ancien.element) == (nouveau.genre == "titre")) else 0.0

    def _verifier(self, anciens: list[_Unite], couples: list[tuple[int, int]]) -> None:
        total = sum(len(a.lecture()) for a in anciens)
        retrouve = sum(len(anciens[i].lecture()) for i, _ in couples)
        if retrouve < PART_RETROUVEE * total:
            raise NonRetouchable("texte trop différent de l'original", retrouve / total)

    # -- modifier

    def _modifier(self, anciens: list[_Unite], nouveaux: list[Bloc], connus: dict[int, int]) -> None:
        par_paragraphe: dict[Any, list[tuple[int, str]]] = {}
        for i, j in connus.items():
            ancien, nouveau = anciens[i], nouveaux[j]
            if ancien.genre == "tableau":
                self._tableau(ancien, nouveau)
            elif cle(ancien.texte) != cle(nouveau.texte):
                par_paragraphe.setdefault(ancien.element, []).append((ancien.ligne, nouveau.texte))
        for paragraphe, changes in par_paragraphe.items():
            lignes = _texte(paragraphe).split("\n")
            avant = list(lignes)
            for rang, texte in changes:
                lignes[rang] = sans_marques(texte)
            if poser_le_texte(_noeuds(paragraphe), "\n".join(lignes)):
                self.bilan.modifies += [(avant[rang], lignes[rang]) for rang, _ in changes]

    def _tableau(self, ancien: _Unite, nouveau: Bloc) -> None:
        tableau = ancien.element
        rangs = list(tableau.iterchildren(qn("w:tr")))
        grille, neuve = ancien.grille, nouveau.lignes
        if not grille or not neuve:
            return
        colonnes = {b: a for a, b in aligner(grille[0], neuve[0], cle, ressemblance)}
        if len(grille[0]) == len(neuve[0]):
            colonnes = {r: r for r in range(len(neuve[0]))}
        nouvelles = [b for b in range(len(neuve[0])) if b not in colonnes]
        if nouvelles and (len({len(x) for x in grille}) != 1 or tableau.findall(".//" + qn("w:gridSpan"))):
            raise NonRetouchable("colonne à ajouter dans un tableau à cases fusionnées")

        def communes(ligne: list[str]) -> str:
            texte: str = cle(" | ".join(ligne[b] if b < len(ligne) else "" for b in sorted(colonnes)))
            return texte

        paires = aligner([cle(" | ".join(x)) for x in grille], [communes(x) for x in neuve], str, ressemblance)
        if self.permis.traduction and len(grille) == len(neuve):
            paires = [(r, r) for r in range(len(neuve))]
        paires = [(0, 0), *[(a, b) for a, b in paires if a and b]]
        connues = {b: a for a, b in paires}
        dernier: Any = None
        modele: Any = None
        for b, ligne in enumerate(neuve):
            if b in connues:
                dernier = rangs[connues[b]]
                modele = dernier if b else modele
                self._cases(dernier, [ligne[c] if c < len(ligne) else "" for c in sorted(colonnes)], sorted(colonnes.values()))
                continue
            source = modele if modele is not None else rangs[-1]
            copie = _copie_nue(source)
            dernier.addnext(copie)
            cases = list(copie.iterchildren(qn("w:tc")))
            for c, case in enumerate(cases):
                voulue = next((b2 for b2, a2 in colonnes.items() if a2 == c), None)
                _ecrire_case(case, ligne[voulue] if voulue is not None and voulue < len(ligne) else "")
            dernier = copie
            self.bilan.ajoutes.append(" | ".join(ligne))
        if self.permis.retrait:
            for a, rang in enumerate(rangs):
                if a not in {x for x, _ in paires}:
                    self.bilan.retires.append(" | ".join(grille[a]))
                    tableau.remove(rang)
        for b in nouvelles:
            self._colonne(tableau, neuve, b)

    def _cases(self, rang: Any, textes: Sequence[str], colonnes: Sequence[int]) -> None:
        cases = list(rang.iterchildren(qn("w:tc")))
        for texte, colonne in zip(textes, colonnes, strict=True):
            if colonne >= len(cases):
                continue
            avant = _contenu_de_cellule(cases[colonne])
            if cle(avant) == cle(texte) or not texte.strip():
                continue
            _ecrire_case(cases[colonne], texte)
            self.bilan.modifies.append((avant, texte))

    def _colonne(self, tableau: Any, neuve: list[list[str]], b: int) -> None:
        rangs = list(tableau.iterchildren(qn("w:tr")))
        if len(rangs) != len(neuve):
            raise NonRetouchable("colonne à ajouter sans correspondance des lignes")
        for rang, ligne in zip(rangs, neuve, strict=True):
            cases = list(rang.iterchildren(qn("w:tc")))
            voisine = cases[min(max(b - 1, 0), len(cases) - 1)]
            copie = _copie_nue(voisine)
            _ecrire_case(copie, ligne[b] if b < len(ligne) else "")
            voisine.addnext(copie)
        nombre = len(list(rangs[0].iterchildren(qn("w:tc"))))
        grille = tableau.find(qn("w:tblGrid"))
        if grille is not None and len(grille):
            grille.append(copy.deepcopy(grille[-1]))
            for largeur in [*grille, *[w for tc in tableau.iter(qn("w:tc")) for w in tc.iter(qn("w:tcW"))]]:
                valeur = largeur.get(qn("w:w")) or ""
                if valeur.isdigit() and largeur.get(qn("w:type"), "dxa") == "dxa":
                    largeur.set(qn("w:w"), str(int(valeur) * (nombre - 1) // nombre))
        self.bilan.ajoutes.append(f"colonne {neuve[0][b]}")

    # -- insérer, retirer

    def _inserer(self, anciens: list[_Unite], nouveaux: list[Bloc], inverses: dict[int, int], titre: str | None) -> None:
        dernier: Any = None
        for j, bloc in enumerate(nouveaux):
            if j in inverses:
                dernier = anciens[inverses[j]].element
                continue
            if bloc.genre == "titre" and titre and cle(bloc.texte).casefold() == cle(titre).casefold():
                continue  # Le titre du document, que le modèle répète en tête.
            if bloc.genre == "texte" and self._suit_les_titres(bloc.texte, anciens):
                bloc = Bloc("titre", bloc.texte, 2)
            neuf = self._element_neuf(bloc, dernier)
            if dernier is None:
                premier = next((anciens[inverses[k]].element for k in range(j, len(nouveaux)) if k in inverses), None)
                if premier is None:
                    raise NonRetouchable("passage sans voisin")
                premier.addprevious(neuf)
            else:
                dernier.addnext(neuf)
            dernier = neuf
            self.bilan.ajoutes.append(sans_marques(bloc.lecture()))

    @staticmethod
    def _suit_les_titres(texte: str, anciens: list[_Unite]) -> bool:
        """« Article 5. Annulation », écrit sans dièse, est un titre comme « Article 4. Assurance »."""
        forme = _NUMERO_DE_TITRE_RE.match(sans_marques(texte))
        return forme is not None and len(texte) < 90 and any(
            (autre := _NUMERO_DE_TITRE_RE.match(a.texte)) and autre["nom"].casefold() == forme["nom"].casefold()
            and autre["signe"] == forme["signe"] for a in anciens if a.genre == "paragraphe"
            and (_est_titre(a.element) or _entierement_gras(a.element)))

    def _element_neuf(self, bloc: Bloc, apres: Any) -> Any:
        if bloc.genre == "tableau":
            return self._tableau_neuf(bloc, apres)
        modele = self._modele(bloc, apres)
        if modele is None:
            raise NonRetouchable("aucun paragraphe à imiter")
        copie = _copie_nue(modele)
        texte = bloc.texte
        if bloc.genre == "puce" and not _est_puce(modele):
            texte = f"• {texte}"
        elif bloc.genre == "titre":
            texte = sans_marques(texte)
        _ecrire_paragraphe(copie, texte, garder_le_gras=bloc.genre == "titre" or _est_titre(modele))
        return copie

    def _modele(self, bloc: Bloc, apres: Any) -> Any:
        """Le paragraphe du même genre le plus proche au-dessus, sinon au-dessous."""
        tous = [p for p in self.corps.iterchildren(qn("w:p")) if _texte(p).strip()]
        rang = next((r for r, p in enumerate(tous) if p is apres), None)
        if rang is None:
            avant = [p for p in tous if apres is None or _precede(p, apres)]
            rang = len(avant) - 1
        ordre = [*reversed(tous[: rang + 1]), *tous[rang + 1:]]
        titres = [p for p in ordre if _est_titre(p) and "title" not in _style(p).casefold()] or [
            p for p in ordre if _est_titre(p)] or [p for p in ordre if _entierement_gras(p) and len(_texte(p)) < 90]
        if bloc.genre == "titre":
            return titres[0] if titres else (ordre[0] if ordre else None)
        textes = [p for p in ordre if not any(p is t for t in titres) and not _est_titre(p)]
        if bloc.genre == "puce":
            puces = [p for p in textes if _est_puce(p) or _texte(p).lstrip().startswith(("•", "-", "–"))]
            return puces[0] if puces else (textes[0] if textes else None)
        simples = [p for p in textes if not _est_puce(p)]
        return simples[0] if simples else (textes[0] if textes else None)

    def _tableau_neuf(self, bloc: Bloc, apres: Any) -> Any:
        largeur = max(len(x) for x in bloc.lignes)
        existants = [t for t in self.corps.iterchildren(qn("w:tbl"))
                     if len(list(t.iterchildren(qn("w:tr")))) >= 2 and not t.findall(".//" + qn("w:gridSpan"))
                     and len(list(next(t.iterchildren(qn("w:tr"))).iterchildren(qn("w:tc")))) == largeur]
        if existants:
            copie = copy.deepcopy(existants[0])
            rangs = list(copie.iterchildren(qn("w:tr")))
            modeles = [_copie_nue(rangs[0]), _copie_nue(rangs[1])]
            for rang in rangs:
                copie.remove(rang)
        else:
            table = self.document.add_table(rows=2, cols=largeur)
            noms = {s.name for s in self.document.styles}
            if "Table Grid" in noms:
                table.style = "Table Grid"
            copie = table._tbl
            copie.getparent().remove(copie)
            rangs = list(copie.iterchildren(qn("w:tr")))
            modeles = [copy.deepcopy(rangs[0]), copy.deepcopy(rangs[1])]
            for rang in rangs:
                copie.remove(rang)
        for r, ligne in enumerate(bloc.lignes):
            rang = copy.deepcopy(modeles[min(r, 1)])
            for c, case in enumerate(rang.iterchildren(qn("w:tc"))):
                _ecrire_case(case, ligne[c] if c < len(ligne) else "")
            copie.append(rang)
        return copie

    def _retirer(self, anciens: list[_Unite], connus: dict[int, int]) -> None:
        absents = [(i, a) for i, a in enumerate(anciens) if i not in connus]
        for i, ancien in absents:
            freres = [k for k, a in enumerate(anciens) if a.element is ancien.element]
            seul = all(k not in connus for k in freres)
            if self.permis.retrait and seul:
                parent = ancien.element.getparent()
                if parent is not None and i == freres[0]:
                    proprietes = ancien.element.find(qn("w:pPr"))
                    if proprietes is not None and proprietes.find(qn("w:sectPr")) is not None:
                        for piece in list(ancien.element.iterchildren(qn("w:r"))):
                            ancien.element.remove(piece)
                    else:
                        parent.remove(ancien.element)
                self.bilan.retires.append(ancien.lecture())
            else:
                self.bilan.gardes.append(ancien.lecture())


def _precede(a: Any, b: Any) -> bool:
    parent = a.getparent()
    return bool(parent is b.getparent() and parent.index(a) < parent.index(b))


def _copie_nue(element: Any) -> Any:
    """Copie sans signets, images, sauts ni renvois."""
    copie = copy.deepcopy(element)
    for balise in _A_NE_PAS_COPIER:
        for noeud in list(copie.iter(qn(balise))):
            noeud.getparent().remove(noeud)
    for noeud in copie.iter():
        for attribut in [a for a in noeud.attrib if a.endswith("}paraId") or a.endswith("}textId")]:
            del noeud.attrib[attribut]
    for proprietes in copie.iter(qn("w:pPr")):
        for balise in ("w:sectPr", "w:pageBreakBefore"):
            if (noeud := proprietes.find(qn(balise))) is not None:
                proprietes.remove(noeud)
    return copie


def _ecrire_paragraphe(paragraphe: Any, texte: str, *, garder_le_gras: bool) -> None:
    """Remplace tout le texte, avec l'aspect du morceau le plus long."""
    runs = [r for r in paragraphe.iter(qn("w:r")) if r.find(qn("w:t")) is not None]
    modele = copy.deepcopy(max(runs, key=lambda r: len("".join(t.text or "" for t in r.iter(qn("w:t"))))) if runs
                           else paragraphe.makeelement(qn("w:r"), {}))
    for enfant in list(paragraphe):
        if enfant.tag != qn("w:pPr"):
            paragraphe.remove(enfant)
    for piece in list(modele):
        if piece.tag != qn("w:rPr"):
            modele.remove(piece)
    for passage, gras in ([(sans_marques(texte), False)] if garder_le_gras else morceaux_en_gras(texte)):
        run = copy.deepcopy(modele)
        proprietes = run.find(qn("w:rPr"))
        if proprietes is None:
            proprietes = run.makeelement(qn("w:rPr"), {})
            run.insert(0, proprietes)
        if not garder_le_gras:
            for ancien in proprietes.findall(qn("w:b")):
                proprietes.remove(ancien)
            if gras:
                marque = proprietes.makeelement(qn("w:b"), {})
                police = proprietes.find(qn("w:rFonts"))
                if police is not None:
                    police.addnext(marque)
                else:
                    proprietes.insert(1 if proprietes.find(qn("w:rStyle")) is not None else 0, marque)
        noeud = run.makeelement(qn("w:t"), {})
        noeud.text = passage
        noeud.set(XML_ESPACE, "preserve")
        run.append(noeud)
        paragraphe.append(run)


def _ecrire_case(case: Any, texte: str) -> None:
    paragraphes = list(case.iterchildren(qn("w:p")))
    if not paragraphes:
        return
    garder = _entierement_gras(paragraphes[0])
    remplis = [p for p in paragraphes if _texte(p).strip()] or paragraphes[:1]
    if len(remplis) == 1 and _noeuds(remplis[0]) and any(n is not None for n, _ in _noeuds(remplis[0])) and texte.strip():
        poser_le_texte(_noeuds(remplis[0]), texte)
        return
    _ecrire_paragraphe(remplis[0], texte, garder_le_gras=garder)
    for autre in remplis[1:]:
        case.remove(autre)


def retoucher_word(chemin: Path, contenu: str, sortie: Path, *, titre: str | None = None, permis: Permis | None = None) -> Bilan:
    copie = _Copie(chemin, permis or Permis())
    bilan = copie.reporter(contenu, titre)
    copie.document.save(str(sortie))
    return bilan
