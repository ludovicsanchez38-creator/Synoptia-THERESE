"""Reporter les différences d'un texte dans un Word existant."""

from __future__ import annotations

import copy
import re
from collections import Counter
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path
from typing import Any

from app.services.images_word import images_declarees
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
    une_case,
)
from app.services.retouche.couleurs import ouvrir
from app.services.retouche.formulaire_word import (
    Formulaire,
    remplir_les_formulaires,
    rubriques_superposees,
)
from app.services.retouche.nombres_word import nombres_seuls
from app.services.retouche.numerotation import Numerotation
from app.services.retouche.pages_word import pages_pleines, refermer_les_pages
from app.services.retouche.recopie_word import avec_ses_puces, remettre_les_tableaux
from app.services.retouche.texte_xml import (
    XML_ESPACE,
    cases_du_rang,
    paragraphes_de,
    poser_le_texte,
    rangs_du_tableau,
    zones_de_texte,
)
from app.services.style_document import colorer_les_passages
from docx import Document
from docx.opc.constants import RELATIONSHIP_TYPE
from docx.opc.oxml import serialize_part_xml
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import RGBColor
from docx.text.paragraph import Paragraph

_NUMERO_DE_TITRE_RE = re.compile(r"^\s*(?P<nom>[^\W\d]*)\s*(?P<numero>\d+(?:\.\d+)*|[IVX]+)\s*(?P<signe>[.):–-]?)\s+\S")
_PROVENANCE = ("rédigé avec l'ia", "redige avec l'ia")
#: Ce qu'un paragraphe copié ne doit pas emporter.
_A_NE_PAS_COPIER = (
    "w:bookmarkStart", "w:bookmarkEnd", "w:drawing", "w:pict", "w:object", "w:commentRangeStart", "w:commentRangeEnd",
    "w:commentReference", "w:footnoteReference", "w:endnoteReference", "w:lastRenderedPageBreak", "w:ins", "w:del", "w:br",
)
_COMPATIBLE = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"
_ENVELOPPES = tuple(qn(x) for x in (
    "w:hyperlink", "w:ins", "w:moveTo", "w:fldSimple", "w:smartTag", "w:customXml", "w:sdtContent", "w:sdt"))
#: « [Note de bas de page] Relevé fait en décembre » : ainsi le modèle a lu la note.
#: « Réserves : aucune. », là où le fichier en listait trois.
_RIEN_RE = re.compile(r"^(?:aucune?s?|néant|sans objet|rien à signaler|r\.?a\.?s\.?)\b[^,;:]{0,25}$", re.IGNORECASE)
#: « M. Régis Amphoux », « Client | Cave Lou Tastevin » : à qui était le premier document.
_CIVILITE_ET_NOM_RE = re.compile(r"\b(?:M|MM|Mme|Mlle|Monsieur|Madame|Dr|Me)\.?\s+((?:[A-ZÀ-Þ][A-Za-zÀ-ÿ'’-]+\s?){1,3})")
_LIGNE_DU_CLIENT_RE = re.compile(r"^(?:client|cliente|destinataire|nom|société|entreprise|à l['’]attention de)\s*(?:\||:)\s*(.+)$", re.IGNORECASE | re.MULTILINE)
_GENRES_DE_CLIENTS = frozenset(["Cave", "Hôtel", "Mairie", "Restaurant", "Société", "Garage", "Cabinet", "Agence", "École", "Résidence", "Association", "Maison", "Domaine", "Madame", "Monsieur"])
_NOTE_RE = re.compile(r"^\s*(?:\[Notes? de (?:bas de page|fin)\]|\[\^\d+\]\s*:)\s*", re.IGNORECASE)
_APPEL_RE = re.compile(r"(?<=\S)\[\^?\d{1,3}\]")
#: La demande parle de l'en-tête ou du pied : ce que le modèle y change est voulu.
_PARLE_DU_BANDEAU_RE = re.compile(r"\b(?:en[- ]?t[êe]tes?|pieds?\s+de\s+pages?|(?:haut|bas)\s+(?:de|des)\s+(?:la\s+|chaque\s+|toutes?\s+(?:les\s+)?)?pages?|num[ée]ros?\s+(?:de\s+|des\s+)?pages?|"
                                  r"num[ée]rot\w+|pagination|header|footer|bandeau)\b", re.IGNORECASE)
#: « Enlève mon numéro partout » : une perte y est voulue.
_RETIRE_RE = re.compile(r"\b(?:enl[èe]v|retir|supprim|effac|vir|[ôo]t|sort)\w*|\bsans\b|\bplus\s+(?:de|d['’]|le|la|les)\b", re.IGNORECASE)
_PARLE_DU_NUMERO_RE = re.compile(r"\bnum[ée]ros?\s+(?:de\s+|des\s+)?pages?\b|\bnum[ée]rot|\bpagination\b|«\s*pages?\s*»", re.IGNORECASE)
#: « , page », « Page », « p. » : ce qui précède le numéro que Word calcule ; puis la même fin, avec ce que le modèle en a écrit.
_AVANT_LE_NUMERO_RE = re.compile(r"[\s,;:·•|–—-]*(?<!\w)(?:pages?|p\.|folio)\s*(?:n°)?\s*$", re.IGNORECASE)
_FIN_NUMEROTEE_RE = re.compile(r"[\s,;:·•|–—-]*(?<!\w)(?:pages?|p\.|folio)\s*(?:n°)?\s*\d*\s*(?:(?:sur|de|/)\s*\d*\s*)?$", re.IGNORECASE)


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
            elif enfant.tag in _ENVELOPPES:
                lire(enfant)

    lire(paragraphe)
    return morceaux


def _texte(paragraphe: Any) -> str:
    return "".join(texte for _, texte in _noeuds(paragraphe))


@dataclass
class _Rang:
    """Une ligne de tableau, dépliée colonne par colonne comme le modèle l'a lue."""

    element: Any
    cases: list[Any]
    textes: list[str]
    #: Pour chaque colonne : le rang de sa case, ou None quand une case fusionnée la couvre.
    places: list[int | None]


def _lire_un_rang(rang: Any) -> _Rang:
    lu = _Rang(rang, cases_du_rang(rang), [], [])
    for r, case in enumerate(lu.cases):
        suite = case.vMerge == "continue"
        lu.textes += ["" if suite else _contenu_de_cellule(case), *[""] * (case.grid_span - 1)]
        lu.places += [None if suite else r, *[None] * (case.grid_span - 1)]
    return lu


@dataclass
class _Unite:
    """Un paragraphe (ou une de ses lignes) ou un tableau du fichier."""

    element: Any
    genre: str  # paragraphe, tableau
    texte: str = ""
    ligne: int = 0  # rang de la ligne dans un paragraphe à retours
    lignes: int = 1
    grille: list[list[str]] = field(default_factory=list)
    rangs: list[_Rang] = field(default_factory=list)

    def lecture(self) -> str:
        return "\n".join(" | ".join(x) for x in self.grille) if self.genre == "tableau" else self.texte


def _ligne_lue(textes: Sequence[str]) -> str:
    """Une ligne de tableau sans ses cases vides ni répétées : chacun écrit une fusion à sa façon."""
    pleines = [x for x in textes if x.strip()]
    # Normaliser chaque case avant la jointure. Sinon les pointillés de
    # la valeur absorbent l’espace du séparateur et masquent le libellé.
    lue = " | ".join(cle(x) for r, x in enumerate(pleines) if not r or x != pleines[r - 1])
    return lue


def _regrouper(grille: list[list[str]], neuve: list[list[str]]) -> list[list[str]]:
    """« Claire Vasseur » sous « Pour l'entreprise », dans la même case : le modèle en
    fait parfois deux lignes de tableau. Elles n'en font qu'une."""
    lignes = [list(x) for x in neuve]
    for ancienne in grille:
        nombre = 1 + max((x.count("\n") for x in ancienne), default=0)
        voulue = _ligne_lue(ancienne)
        if nombre < 2 or len(lignes) <= len(grille):
            continue
        notes = []
        for debut in range(len(lignes) - nombre + 1):
            bloc = lignes[debut:debut + nombre]
            jointe = ["\n".join(x[c] for x in bloc if c < len(x) and x[c].strip()) for c in range(max(len(x) for x in bloc))]
            notes.append((ressemblance(voulue, _ligne_lue(jointe)), -debut, jointe))
        seule = max(ressemblance(voulue, _ligne_lue(x)) for x in lignes)
        note, debut, jointe = max(notes, default=(0.0, 0, []))
        if note >= 0.6 and note > seule:
            lignes[-debut:-debut + nombre] = [jointe]
    return lignes


def _replier(fragments: list[str], rang: list[str]) -> tuple[float, list[str]]:
    """Les lignes d'un bloc de signatures, écrites l'une sous l'autre, rendues à leurs
    cases : une case après l'autre, ou une ligne de chaque case à son tour."""
    comptes = [x.count("\n") + 1 for x in rang]
    if len(fragments) != sum(comptes):
        return 0.0, []
    reste, par_case = list(fragments), []
    for compte in comptes:
        par_case.append("\n".join(reste[:compte]))
        reste = reste[compte:]
    a_tour = [[] for _ in rang]  # type: list[list[str]]
    reste = list(fragments)
    for hauteur in range(max(comptes)):
        for c, compte in enumerate(comptes):
            if hauteur < compte:
                a_tour[c].append(reste.pop(0))

    def note(cases: list[str]) -> float:
        # « Le même contrat pour la mairie » : une partie reste, l'autre change de nom et de titre.
        gardees = sum(ressemblance(cle(a), cle(b)) >= 0.85 for a, b in zip(rang, cases, strict=True))
        proche: float = max(ressemblance(_ligne_lue(rang), _ligne_lue(cases)), 0.7 if 2 * gardees >= len(rang) else 0.0)
        return proche

    return max(((note(x), x) for x in (par_case, ["\n".join(x) for x in a_tour])), key=lambda x: x[0])


def _tableaux_d_une_ligne(nouveaux: list[Bloc], anciens: list[_Unite]) -> list[Bloc]:
    """Le bloc des signatures, recopié au fil du texte, reste le tableau d'une ligne qu'il est."""
    rendus = list(nouveaux)
    for ancien in anciens:
        # Un encadré, une seule case à plusieurs lignes, se recopie au fil du texte : il s'imprimait dans la case, puis dessous.
        if len(ancien.grille) != 1 or (len(ancien.grille[0]) < 2 and "\n" not in ancien.grille[0][0]):
            continue
        rang = ancien.grille[0]
        suivi, seul = cle(" ".join(rang)), _ligne_lue(rang)
        if any(b.genre == "tableau" and len(b.lignes) <= 1 + max(x.count("\n") for x in rang) and _ligne_lue(b.lignes[0]) == seul for b in rendus):
            continue
        deplies = []
        for debut, bloc in enumerate(rendus):
            signe = "\t" if "\t" in bloc.texte else "|"
            lignes = [[une_case(x) for x in bloc.texte.strip("|").split(signe)]]
            if bloc.genre == "texte" and len(lignes[0]) == len(rang) and (note := ressemblance(seul, _ligne_lue(lignes[0]))) >= 0.75:
                deplies.append((note, -debut, debut + 1, lignes))
            for fin in range(debut + 1, min(len(rendus), debut + 2 + sum(x.count("\n") + 1 for x in rang)) + 1):
                # « # PROCÈS-VERBAL », dans la case de droite de l'en-tête : le modèle en fait un titre, et l'en-tête s'imprimait deux fois (passe 11).
                # Trois cases à deux lignes, recopiées telles quelles, se lisaient comme un petit tableau.
                if any(x.genre not in ("texte", "titre", "tableau", "puce") for x in rendus[debut:fin]):
                    break
                fragments = [y.strip() for x in rendus[debut:fin] for y in ([z for r in x.lignes for z in r] if x.genre == "tableau" else re.split(r"\t|\|", x.texte)) if y.strip()]
                if cle(" ".join(fragments)) == suivi or [_sans_marques_tapees(y) for y in fragments] == [_sans_marques_tapees(y) for x in rang for y in x.split("\n") if y.strip()]:
                    deplies.append((0.99, -debut, fin, [list(rang)]))
                elif (replie := _replier(fragments, rang))[0] >= 0.7:
                    deplies.append((0.9 * replie[0], -debut, fin, [avec_ses_puces(replie[1], rang)]))
        if deplies:
            _, debut, fin, lignes = max(deplies, key=lambda x: x[:2])
            rendus[-debut:fin] = [Bloc("tableau", lignes=lignes)]
    return rendus


def _contenu_de_cellule(cellule: Any) -> str:
    return "\n".join(u.lecture() for u in _unites(cellule) if u.lecture().strip())


def _unites(element: Any) -> Iterator[_Unite]:
    """Ce que le modèle a lu, dans le même ordre : `file_parser._extract_docx` suit les mêmes règles."""
    for enfant in element.iterchildren():
        if enfant.tag == qn("w:p"):
            for zone in zones_de_texte(enfant):
                yield from _unites(zone)
            lignes = _texte(enfant).split("\n")
            for rang, ligne in enumerate(lignes):
                if ligne.strip():
                    yield _Unite(enfant, "paragraphe", ligne, rang, len(lignes))
        elif enfant.tag == qn("w:tbl"):
            rangs: list[_Rang] = []
            for tr in rangs_du_tableau(enfant):
                if next(tr.iter(qn("w:tbl")), None) is None:
                    rangs.append(_lire_un_rang(tr))
                    continue
                if rangs:
                    yield _Unite(enfant, "tableau", grille=[r.textes for r in rangs], rangs=rangs)
                    rangs = []
                for tc in cases_du_rang(tr):  # Une ligne de mise en page : des tableaux côte à côte.
                    yield from _unites(tc)
            if rangs:
                yield _Unite(enfant, "tableau", grille=[r.textes for r in rangs], rangs=rangs)
        elif enfant.tag in (qn("w:sdt"), qn("w:sdtContent")):
            yield from _unites(enfant)


# --- Rendre au texte du modèle la forme du fichier ---------------------------------


def _rang_ecrit(ligne: Sequence[str]) -> str:
    return "\t".join(ligne).rstrip("\t")


def _rendre_les_tabulations(nouveaux: list[Bloc], anciens: list[_Unite]) -> list[Bloc]:
    """« Le mandant ⇥⇥⇥ Le mandataire », que le modèle écrit sur deux lignes, reste une ligne."""
    rendus = list(nouveaux)
    autres = {cle(a.texte) for a in anciens if a.genre == "paragraphe" and "\t" not in a.texte}
    for ancien in anciens:
        parts = ancien.texte.split("\t") if ancien.genre == "paragraphe" else []
        pleines = [r for r, x in enumerate(parts) if x.strip()]
        if len(pleines) < 2 or any(cle(b.texte) == cle(ancien.texte) for b in rendus if b.genre != "tableau"):
            continue
        for debut in range(len(rendus) - len(pleines) + 1):
            suite = rendus[debut:debut + len(pleines)]
            if all(b.genre != "tableau" and "\t" not in b.texte for b in suite) and all(
                    ressemblance(cle(b.texte), cle(parts[r])) >= 0.6 for b, r in zip(suite, pleines, strict=True)) and not any(
                    cle(b.texte) in autres for b in suite):
                for b, r in zip(suite, pleines, strict=True):
                    parts[r] = sans_marques(b.texte)
                rendus[debut:debut + len(pleines)] = [Bloc("texte", "\t".join(parts))]
                break
    return rendus


def _blocs_du_word(contenu: str, anciens: list[_Unite]) -> Iterator[Bloc]:
    """Les barres d'un dessin recopié appartiennent au paragraphe. En les
    lisant en Markdown, deux lignes du dessin devenaient un tableau de plus."""
    dessins = {cle(a.texte) for a in anciens if a.genre == "paragraphe" and "|" in a.texte}
    if not dessins:
        yield from blocs(contenu)
        return
    lignes = contenu.split("\n")
    debut = 0
    for i, ligne in enumerate(lignes):
        if "|" in ligne and cle(ligne) in dessins:
            yield from blocs("\n".join(lignes[debut:i]))
            yield Bloc("texte", ligne.strip())
            debut = i + 1
    yield from blocs("\n".join(lignes[debut:]))


def _lignes_a_tabulations(nouveaux: list[Bloc], anciens: list[_Unite], dictes: frozenset[str] = frozenset()) -> list[Bloc]:
    """Un sommaire, « Réf. : ⇥ F-097 ⇥ Échéance : ⇥ 30/11 » : des paragraphes à tabulations, que le
    modèle recopie en tableau. Ils redeviennent des lignes de texte. `dictes` : les mots de la demande."""
    alignees = [cle(a.texte) for a in anciens if a.genre == "paragraphe" and "\t" in a.texte.strip()]
    if not alignees:
        return nouveaux
    comptes = [len([y for y in a.texte.split("\t") if y.strip()]) for a in anciens if a.genre == "paragraphe" and "\t" in a.texte.strip()]
    parties = max(comptes, key=comptes.count)
    tableaux = [_ligne_lue(x) for a in anciens if a.genre == "tableau" for x in a.grille]
    rendus: list[Bloc] = []
    for bloc in _rendre_les_tabulations(nouveaux, anciens):
        if bloc.genre != "tableau":
            rendus.append(bloc)
            continue
        lues = [_rang_ecrit(x) for x in bloc.lignes if any(y.strip() for y in x)]
        fidele = [max(ressemblance(a, cle(x)) for a in alignees) for x in lues]
        en_tableau = [max((ressemblance(t, _ligne_lue(x)) for t in tableaux), default=0.0) for x in bloc.lignes if any(y.strip() for y in x)]
        # Un fichier sans aucun tableau, dont les lignes ont autant de parties : une carte, tous les plats changés.
        meme_forme = not tableaux and lues and sum(len(x.split("\t")) == parties for x in lues) >= 0.8 * len(lues)
        if meme_forme or 2 * sum(f >= 0.7 and f >= t for f, t in zip(fidele, en_tableau, strict=True)) >= len(lues) > 0:
            # « Article | Titre | Page » : un en-tête que le modèle ajoute au sommaire, et que le fichier n'a pas. « Remise ⇥ -20,00 € », au-dessus de
            # « TVA 10 % ⇥ 82,00 € », n'en est pas un : il porte un montant, ou la personne l'a dicté.
            de_trop = len(lues) > 2 and not meme_forme and fidele[0] < 0.5 and min(fidele[1:3]) >= 0.7 and not re.search(r"\d", lues[0]) and not mots(lues[0]) <= dictes
            rendus += [Bloc("texte", x) for x in lues[de_trop:]]
        else:
            rendus.append(bloc)
    return rendus


def _tableaux_dits_en_lignes(nouveaux: list[Bloc], anciens: list[_Unite]) -> list[Bloc]:
    """« Date | 18/12/2026 » dans un petit tableau à deux colonnes : le modèle l'écrit « Date : 18/12/2026 »,
    et l'adresse du client sur les lignes d'après. Les lignes retrouvent leur tableau."""
    rendus = list(nouveaux)
    paragraphes = [cle(a.texte) for a in anciens if a.genre == "paragraphe"]
    for ancien in anciens:
        rangs = [x for x in ancien.grille if len(x) == 2 and x[0].strip() and "\n" not in x[0]]
        if ancien.genre != "tableau" or len(rangs) < 2 or len(rangs) < len(ancien.grille):
            continue
        for debut in range(len(rendus)):
            place, trouves = debut, []
            for intitule, valeur in rangs:
                hauteur = valeur.count("\n") + 1
                suite = rendus[place:place + hauteur]
                if any(b.genre == "tableau" for b in suite) or not suite:
                    break
                if not valeur.strip():
                    # « Nom ⇥ », « Prénom ⇥ » : une fiche à remplir. Chaque intitulé s'imprimait dans sa case, puis sous le tableau (passe 11).
                    vide = re.fullmatch(rf"{re.escape(cle(intitule).rstrip(' :'))}\s*:?\s*(.*)", cle(suite[0].texte), re.IGNORECASE)
                    if vide is None:
                        break
                    trouves.append([intitule, vide[1] if re.search(r"\w", vide[1]) else ""])
                    place += 1
                    continue
                if cle(suite[0].texte).rstrip(" :").casefold() == cle(intitule).rstrip(" :").casefold():
                    # « Service », et « Restauration » à la ligne d'après.
                    valeurs = rendus[place + 1:place + 1 + hauteur]
                    if len(valeurs) < hauteur or any(b.genre == "tableau" for b in valeurs):
                        break
                    trouves.append([intitule, "\n".join(sans_marques(b.texte) for b in valeurs)])
                    place += 1 + hauteur
                    continue
                dite = "\n".join(sans_marques(b.texte) for b in suite)
                debut_dit = re.match(rf"\s*{re.escape(cle(intitule))}\s*:?\s*", cle(suite[0].texte), re.IGNORECASE)
                lue = cle(dite.split("\n")[0])
                if debut_dit is None and re.search(r"\s:\s", sans_marques(suite[0].texte)) and trouves and ressemblance(
                        cle(sans_marques(suite[0].texte).partition(":")[0]), cle(intitule)) >= 0.6:
                    # « TVA 20 % : 1 080 € », pour la ligne « TVA 10 % | 540 € ».
                    dits = sans_marques(suite[0].texte).partition(":")
                    trouves.append([dits[0].strip(), "\n".join([dits[2].strip(), *dite.split("\n")[1:]])])
                    place += hauteur
                    continue
                if debut_dit is None or max((ressemblance(p, lue) for p in paragraphes), default=0.0) >= 0.95:
                    break
                # Lettre par lettre : « TVA 10 % » et « TVA 10% », l'apostrophe droite et la courbe, sont le même intitulé.
                etiquette = r"\s*".join("['’]" if x == "'" else re.escape(x) for x in cle(intitule) if not x.isspace())
                premiere = re.sub(rf"^\W*{etiquette}\s*:?\s*", "", dite.split("\n")[0], flags=re.IGNORECASE)
                trouves.append([intitule, "\n".join([premiere, *dite.split("\n")[1:]]).strip()])
                place += hauteur
            if len(trouves) == len(rangs):
                rendus[debut:place] = [Bloc("tableau", lignes=trouves)]
                break
    return rendus


def _rentrer_la_ligne_sortie(nouveaux: list[Bloc], anciens: list[_Unite]) -> list[Bloc]:
    """« Devis n° | D-2026-118 », première ligne du tableau : le modèle en fait un titre, « # Devis n° D-2027-001 »,
    au-dessus d'un tableau qui commence à la date. La ligne retrouve sa place."""
    rendus = list(nouveaux)
    ecrits = {cle(a.texte) for a in anciens if a.genre == "paragraphe"}
    for ancien in anciens:
        noms = [cle(x[0]).rstrip(" :").casefold() for x in ancien.grille if len(x) == 2] if ancien.genre == "tableau" else []
        if len(noms) < 3 or len(noms) < len(ancien.grille) or len(set(noms)) < len(noms):
            continue
        for bloc in [b for b in rendus if b.genre == "tableau" and b.lignes and len(b.lignes[0]) == 2]:
            places = [noms.index(n) if (n := cle(x[0]).rstrip(" :").casefold()) in noms else -1 for x in bloc.lignes]
            if 2 * sum(p >= 0 for p in places) < len(noms):
                continue
            for r in [r for r in range(len(noms)) if r not in places and noms[r]]:
                sortie = next((b for b in rendus if b.genre != "tableau" and cle(b.texte) not in ecrits and cle(b.texte).casefold().startswith(noms[r] + " ")), None)
                if sortie is None:
                    continue
                valeur = cle(sortie.texte)[len(noms[r]):].strip(" :")
                rendus = [b for b in rendus if b is not sortie]
                place = next((k for k, p in enumerate(places) if p > r), len(places))
                bloc.lignes.insert(place, [ancien.grille[r][0], valeur])
                places.insert(place, r)
    return rendus


def _nom_et_valeur(cases: Sequence[str]) -> tuple[str, str] | None:
    """« | | | Total HT | 3 200,00 € » : un intitulé et son montant, dans deux cases quelconques d'un rang par ailleurs vide."""
    pleines = [sans_marques(x).strip() for x in cases if sans_marques(x).strip()]
    return (pleines[0], pleines[1]) if len(pleines) == 2 and not re.fullmatch(r"[\d\s\u00a0\u202f.,€%]+", pleines[0]) and re.search(r"\d", pleines[1]) else None


def _rentrer_les_totaux(nouveaux: list[Bloc], anciens: list[_Unite]) -> list[Bloc]:
    """« Total HT | | | 1 020,00 € », au bas du tableau : le modèle l'écrit dessous, « Total HT : 528,00 € », dans un second tableau, ou dans une autre colonne.
    Les totaux du bon refait pour un autre client sortaient du tableau, ou s'y imprimaient sous l'ancien intitulé (passe 11)."""
    rendus = list(nouveaux)
    ecrits = {cle(a.texte) for a in anciens if a.genre == "paragraphe"}
    for ancien in anciens:
        if ancien.genre != "tableau" or not ancien.grille or len(ancien.grille[0]) < 3:
            continue
        large = len(ancien.grille[0])
        noms: list[str] = []
        for rang in reversed(ancien.grille[1:]):
            if len(rang) != large or not rang[0].strip() or not rang[-1].strip() or any(x.strip() for x in rang[1:-1]):
                break
            noms.insert(0, cle(rang[0]).casefold())
        tete = _ligne_lue(ancien.grille[0])
        place = next((r for r, b in enumerate(rendus) if b.genre == "tableau" and b.lignes and len(b.lignes[0]) == large
                      and ressemblance(_ligne_lue(b.lignes[0]), tete) >= 0.75), None)
        if not noms or place is None:
            continue

        def est_un_total(paire: tuple[str, str] | None, connus: list[str] = noms) -> bool:
            return paire is not None and max(ressemblance(cle(paire[0]).casefold(), n) for n in connus) >= 0.6

        corps = list(rendus[place].lignes)
        trouves: list[tuple[str, str]] = []
        while len(corps) > 1 and (paire := _nom_et_valeur(corps[-1])) is not None and est_un_total(paire):
            trouves.insert(0, paire)
            corps.pop()
        fin = place + 1
        for bloc in rendus[place + 1:]:
            if bloc.genre == "tableau":
                paires = [_nom_et_valeur(x) for x in bloc.lignes]
            else:
                nom, separe, valeur = sans_marques(bloc.texte).partition(" : ")
                paires = [(nom.strip(), valeur.strip()) if separe and re.search(r"\d", valeur) and cle(bloc.texte) not in ecrits else None]
            if not all(est_un_total(p) for p in paires):
                break
            trouves += [p for p in paires if p is not None]
            fin += 1
        if len(trouves) == len(noms):
            rendus[place:fin] = [Bloc("tableau", lignes=[*corps, *([nom, *[""] * (large - 2), valeur] for nom, valeur in trouves)])]
    return rendus


def _separer_les_tableaux(nouveaux: list[Bloc], anciens: list[_Unite]) -> list[Bloc]:
    """Deux tableaux qui se suivent dans le fichier se lisent d'un trait, et se recopient en un seul."""
    tableaux = [a.grille for a in anciens if a.genre == "tableau"]
    connus = [[_ligne_lue(x) for x in grille] for grille in tableaux]
    rendus: list[Bloc] = []
    for bloc in nouveaux:
        if bloc.genre != "tableau" or len(connus) < 2:
            rendus.append(bloc)
            continue
        actuel, debut = -1, 0
        for r, ligne in enumerate(bloc.lignes):
            lue = _ligne_lue(ligne)
            notes = [max((ressemblance(x, lue) for x in connu), default=0.0) for connu in connus]
            note = max(notes)
            voisin = notes.index(note)
            # Un en-tête que deux tableaux partagent (« Café, En tasse, Prix ») ne dit pas duquel il s'agit.
            if note < 0.75 or notes.count(note) > 1 or voisin == actuel or (actuel >= 0 and notes[actuel] >= note):
                continue
            if voisin > actuel >= 0:
                coupe = _debut_du_tableau(bloc.lignes, r, debut, connus[voisin])
                rendus.append(_sans_colonnes_vides(bloc.lignes[debut:coupe], tableaux[actuel]))
                debut = coupe
            actuel = max(actuel, voisin)
        rendus.append(_sans_colonnes_vides(bloc.lignes[debut:], tableaux[actuel]) if debut else bloc)
    return rendus


def _debut_du_tableau(lignes: list[list[str]], rang: int, debut: int, connu: list[str]) -> int:
    """La ligne reconnue n'est pas toujours la première : son en-tête, commun aux deux tableaux, part avec elle."""
    lue = _ligne_lue(lignes[rang])
    place = max(range(len(connu)), key=lambda k: ressemblance(connu[k], lue))
    while place > 0 and rang - 1 > debut and ressemblance(connu[place - 1], _ligne_lue(lignes[rang - 1])) >= 0.75:
        place, rang = place - 1, rang - 1
    return rang


def _sans_colonnes_vides(lignes: list[list[str]], origine: list[list[str]]) -> Bloc:
    """La fin des lignes les plus courtes, complétée pour suivre celles de l'autre tableau."""
    largeur = max((1 + r for x in lignes for r, texte in enumerate(x) if texte.strip()), default=1)
    # Un tableau de totaux lu dans la largeur du précédent : seules les
    # colonnes de remplissage entièrement vides peuvent en sortir.
    pleines = sorted({c for x in lignes for c, valeur in enumerate(x) if valeur.strip()})
    if largeur > len(pleines) == 2 and all(len(x) == 2 for x in origine):
        return Bloc("tableau", lignes=[[x[c] if c < len(x) else "" for c in pleines] for x in lignes])
    return Bloc("tableau", lignes=[x[:largeur] for x in lignes])


def _en_ligne(bloc: Bloc, largeur: int, *, connues: list[str], seules: list[str], paragraphes: list[str]) -> list[list[str]]:
    """Les lignes de tableau que porte ce bloc ; aucune s'il n'est pas de ce tableau."""
    if bloc.genre == "tableau":
        proches = sum(max(ressemblance(c, _ligne_lue(x)) for c in connues) >= 0.75 for x in bloc.lignes)
        return bloc.lignes if 2 * proches >= len(bloc.lignes) else []
    texte = cle(bloc.texte)
    note = max(ressemblance(c, texte) for c in seules)
    if note < 0.75 or max((ressemblance(p, texte) for p in paragraphes), default=0.0) >= note:
        return []
    return [[sans_marques(bloc.texte), *[""] * (largeur - 1)]]


def _recoller_les_tableaux(nouveaux: list[Bloc], anciens: list[_Unite]) -> list[Bloc]:
    """« Prix valables jusqu'en juin », seule sur la largeur du tableau : le modèle l'écrit au-dessus
    ou au-dessous, comme un texte. Elle redevient une ligne de ce tableau."""
    rendus = list(nouveaux)
    paragraphes = [cle(a.texte) for a in anciens if a.genre == "paragraphe"]
    for ancien in anciens:
        seules = [_ligne_lue(x) for x in ancien.grille if len({y for y in x if y.strip()}) == 1]
        if ancien.genre != "tableau" or not seules:
            continue
        en_ligne = partial(_en_ligne, connues=[_ligne_lue(x) for x in ancien.grille], seules=seules, paragraphes=paragraphes)
        rang = next((r for r, b in enumerate(rendus) if b.genre == "tableau" and en_ligne(b, 1)), None)
        if rang is None:
            continue
        largeur = max(len(x) for x in rendus[rang].lignes)
        debut, fin, lignes = rang, rang + 1, list(rendus[rang].lignes)
        while debut and (dessus := en_ligne(rendus[debut - 1], largeur)):
            debut, lignes = debut - 1, [*dessus, *lignes]
        while fin < len(rendus) and (dessous := en_ligne(rendus[fin], largeur)):
            fin, lignes = fin + 1, [*lignes, *dessous]
        if fin - debut > 1:
            rendus[debut:fin] = [Bloc("tableau", lignes=lignes)]
    return rendus


def _intitule(ligne: Sequence[str]) -> str:
    lu: str = cle(next((x for x in ligne if x.strip()), ""))
    return lu


def _rentrer_la_case_fusionnee(nouveaux: list[Bloc], anciens: list[_Unite]) -> None:
    """« Renault Clio », une case à gauche des quatre lignes « Client, Téléphone, Entrée, Sortie » : le modèle en fait une ligne de plus, « Véhicule | … ».
    Le tableau du nouveau client ne se reconnaissait plus, et celui de l'ancien restait dessous."""
    for ancien in anciens:
        grille = ancien.grille
        if ancien.genre != "tableau" or len(grille) < 3 or len(ancien.rangs) != len(grille) or not all(len(x) == len(grille[0]) >= 3 for x in grille):
            continue
        if not grille[0][0].strip() or any(x[0].strip() or r.places[0] is not None for x, r in zip(grille[1:], ancien.rangs[1:], strict=True)):
            continue
        noms = [cle(x[1]) for x in grille]
        for bloc in nouveaux:
            lignes = bloc.lignes
            if bloc.genre != "tableau" or len(lignes) != len(grille) + 1 or any(len(x) != len(grille[0]) - 1 for x in lignes):
                continue
            en_plus = [r for r, x in enumerate(lignes) if cle(x[0]) not in noms]
            if len(en_plus) == 1 and [cle(x[0]) for r, x in enumerate(lignes) if r != en_plus[0]] == noms:
                siennes = next((x for x in lignes[en_plus[0]][1:] if x.strip()), "")
                bloc.lignes = [[siennes if r == 0 else "", *x] for r, x in enumerate(x for r, x in enumerate(lignes) if r != en_plus[0])]


_NOM_ET_NOMBRE_RE = re.compile(r"^\s*(.+?)\s*:\s*(.*\d.*)$", re.DOTALL)


def _remettre_les_totaux_sur_leur_ligne(nouveaux: list[Bloc], anciens: list[_Unite]) -> None:
    """« Total HT : 189,00 € ⇥ TVA 20 % : 37,80 € ⇥ Total TTC : 226,80 € », sur une ligne : le modèle en fait un tableau, les noms puis les montants.
    L'ancien total restait sous le nouveau."""
    for ancien in anciens:
        une_ligne = ancien.genre == "tableau" and len(ancien.grille) == 1
        cases = ancien.grille[0] if une_ligne else ancien.texte.split("\t") if ancien.genre == "paragraphe" else []
        lues = [_NOM_ET_NOMBRE_RE.match(x) for x in cases]
        if len(lues) < 2 or not all(lues):
            continue
        noms = [m[1] for m in lues if m]
        for rang, bloc in enumerate(nouveaux):
            lignes = bloc.lignes
            if bloc.genre != "tableau" or len(lignes) != 2 or not len(lignes[0]) == len(lignes[1]) == len(noms):
                continue
            if all(ressemblance(cle(a), cle(b)) >= 0.8 for a, b in zip(noms, lignes[0], strict=True)) and all(re.search(r"\d", x) for x in lignes[1]):
                refaite = [f"{nom} : {sans_marques(valeur).strip()}" for nom, valeur in zip(noms, lignes[1], strict=True)]
                nouveaux[rang] = Bloc("tableau", lignes=[refaite]) if une_ligne else Bloc("texte", "\t".join(refaite))


def _score(ancien: _Unite, nouveau: Bloc) -> float:
    if (ancien.genre == "tableau") != (nouveau.genre == "tableau"):
        return 0.0
    if isinstance(nouveau, Formulaire):
        return 1.0 if nouveau.source is ancien else 0.0
    note: float = ressemblance(cle(ancien.lecture()), cle(nouveau.lecture()))
    if ancien.genre == "tableau" and nouveau.lignes:
        # Le même en-tête, ou les mêmes intitulés : le même tableau, si court et si changé soit-il.
        # Une case fusionnée à gauche (« Renault Clio », sur quatre lignes) laisse la première vide dessous : l'intitulé est alors la suivante.
        noms = {x for ligne in ancien.grille[1:] if (x := _intitule(ligne))}
        communs = noms & {_intitule(ligne) for ligne in nouveau.lignes if ligne}
        if (len(ancien.grille) > 1 and _ligne_lue(ancien.grille[0]) == _ligne_lue(nouveau.lignes[0])) or 2 * len(communs) >= max(2, len(noms)):
            note = max(note, 0.6 + 0.4 * note)
    return note


def _tableaux_d_une_colonne(nouveaux: list[Bloc], anciens: list[_Unite]) -> list[Bloc]:
    """Une colonne de lignes encadrées, « Compétences validées » : le modèle en fait des lignes ou des puces, et elles s'imprimaient sous l'encadré."""
    rendus = list(nouveaux)
    for ancien in anciens:
        if ancien.genre != "tableau" or len(ancien.grille) < 2 or any(len(x) != 1 for x in ancien.grille):
            continue
        rangs = [x[0] for x in ancien.grille]
        hauteurs = [sum(bool(y.strip()) for y in x.split("\n")) for x in rangs]
        total, connues = sum(hauteurs), [_sans_marques_tapees(y) for x in rangs for y in x.split("\n") if y.strip()]
        for debut in range(len(rendus) - total + 1):
            suite = rendus[debut:debut + total]
            if any(b.genre == "tableau" for b in suite):
                continue
            lues = [_sans_marques_tapees(b.texte) for b in suite]
            if sum(ressemblance(a, b) >= 0.85 for a, b in zip(connues, lues, strict=True)) < max(2, 0.6 * total):
                continue
            lignes, place = [], 0
            for texte, hauteur in zip(rangs, hauteurs, strict=True):
                lignes.append(avec_ses_puces(["\n".join(sans_marques(b.texte) for b in suite[place:place + hauteur])], [texte]))
                place += hauteur
            rendus[debut:debut + total] = [Bloc("tableau", lignes=lignes)]
            break
    return rendus


def _sans_marques_tapees(texte: str) -> str:
    return re.sub(r"^(?:[•·▪◦‣*#>–—-]\s*)+", "", cle(texte))


def _allure(texte: str) -> tuple[bool, ...]:
    """Ce qui distingue à l'œil un titre, une phrase et une ligne de prix."""
    texte = sans_marques(texte).strip()
    return (texte[:1].islower(), re.search(r"\d", texte) is not None, re.search(r"[€%]", texte) is not None, " : " in texte,
            texte.endswith((".", ";", "!", "?")), texte.endswith(":"), len(texte) > 90)


def _de_meme_allure(texte: str, apres: Any) -> Any:
    """« Forfait 40 h : 2 090 € », ajouté sans puce entre deux puces, est une puce de plus ; « Femme enceinte ⇥ 60 € » a ses points de conduite.

    La ligne d'avant et ses voisines disent la forme, pas la façon dont le modèle recopie. None : aucune ne lui ressemble tout à fait."""
    parent = apres.getparent() if apres is not None and apres.tag == qn("w:p") else None
    if parent is None:
        return None
    voisines = [p for p in parent.iterchildren(qn("w:p")) if _texte(p).strip()]
    rang = next((r for r, p in enumerate(voisines) if p is apres), None)
    if rang is None:
        return None
    colonnes, voulue = texte.count("\t"), _allure(texte)
    # De la plus proche à la plus lointaine, celle du dessus d'abord.
    for ecart in range(9):
        for r in (rang - ecart, rang + 1 + ecart):
            if 0 <= r < len(voisines) and _texte(voisines[r]).count("\t") == colonnes and _allure(_texte(voisines[r])) == voulue:
                return voisines[r]
    # Une énumération se poursuit, même quand sa dernière ligne finit autrement que les autres.
    return apres if _est_puce(apres) and _allure(_texte(apres))[:4] == voulue[:4] and _texte(apres).count("\t") == colonnes else None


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


def _recoller_les_bandeaux(nouveaux: list[Bloc], bandeaux: list[str], du_corps: set[str]) -> list[Bloc]:
    """« GARAGE DU LAC   12 route de Mane », une seule ligne d'en-tête que le modèle recopie en deux : le nom quittait l'en-tête et
    s'imprimait dans la page, sans sa couleur. Les morceaux se recollent quand ils refont la ligne mot pour mot."""
    connus = {x for x in bandeaux if x}
    rendus: list[Bloc] = []
    j = 0
    while j < len(nouveaux):
        for combien in (3, 2):
            lot = nouveaux[j:j + combien]
            if len(lot) == combien and all(b.genre != "tableau" and cle(b.texte) not in connus | du_corps for b in lot) and cle(
                    " ".join(sans_marques(b.texte) for b in lot)) in connus:
                rendus.append(Bloc("texte", " ".join(sans_marques(b.texte).strip() for b in lot)))
                j += combien
                break
        else:
            rendus.append(nouveaux[j])
            j += 1
    return rendus


_LIGNE_DE_TOTAL_RE = re.compile(r"^\W*(?:sous-)?(?:total|montant total|net)\b", re.IGNORECASE)


def _sortie_du_total(avant: list[list[str]], apres: list[list[str]], rang: int) -> bool:
    """« Refaire pour l'agence : 48 mugs » : les bols du premier client restaient au-dessus d'un total qui ne les compte plus. Le calcul le prouve :
    l'ancien total additionnait cette ligne, le nouveau est la somme exacte des autres. Si un autre article du tableau est resté, le modèle a pu
    oublier celui-ci : il reste, et la réponse le dit (passe 10)."""
    from app.services.retouche.classeur import lire_un_nombre

    def somme(grille: list[list[str]], c: int) -> tuple[float, float, set[int]] | None:
        fin = next((r for r, x in enumerate(grille) if r and x and _LIGNE_DE_TOTAL_RE.match(sans_marques(x[0]))), None)
        if fin is None or c >= len(grille[fin]) or (total := lire_un_nombre(sans_marques(grille[fin][c]))) is None:
            return None
        lus = {r: n for r in range(1, fin) if c < len(grille[r]) and (n := lire_un_nombre(sans_marques(grille[r][c]))) is not None}
        return total, sum(lus.values()), set(lus)

    for c in range(len(avant[0]) - 1, 0, -1):
        a, b = somme(avant, c), somme(apres, c)
        if a and b and rang in a[2] and b[2]:
            restes = {cle(sans_marques(avant[r][0])) for r in a[2]} & {cle(sans_marques(apres[r][0])) for r in b[2]}
            return not restes and abs(a[0] - a[1]) < 0.005 and abs(b[0] - b[1]) < 0.005 and abs(a[0] - b[0]) >= 0.005
    return False


class _Copie:
    """Une copie du Word, et les gestes qui y reportent les différences."""

    def __init__(self, chemin: Path, permis: Permis) -> None:
        with ouvrir(chemin) as archive:
            corrige = images_declarees(archive)
        self.document = Document(corrige or str(chemin))
        self.corps = self.document.element.body
        self.permis = permis
        self.bilan = Bilan()
        self.bandeaux: list[Any] = []
        #: En-têtes, pieds et notes déjà retrouvés : le modèle les répète parfois.
        self.hors_du_corps: set[str] = set()
        #: Rang du passage proposé -> rang de l'original, pour ceux qui ont seulement changé de place.
        self.deplaces: dict[int, int] = {}
        #: Le texte proposé marque ses puces.
        self.puces_ecrites = False
        self.numerotation = Numerotation(self.document)
        self.motifs = self.numerotation.motifs(list(self.corps.iter(qn("w:p"))))
        self.notes = [(partie, parse_xml(partie.blob)) for relation in self.document.part.rels.values()
                      if relation.reltype in (RELATIONSHIP_TYPE.FOOTNOTES, RELATIONSHIP_TYPE.ENDNOTES) and not relation.is_external
                      for partie in [relation.target_part]]
        #: Les zones de texte sont écrites deux fois ; la seconde suivra la première.
        self.doubles = [(a, b) for x in self.document.element.iter(f"{_COMPATIBLE}AlternateContent")
                        for a, b in [(list(x[0].iter(qn("w:txbxContent"))), list(x[-1].iter(qn("w:txbxContent"))))]
                        if len(x) > 1 and len(a) == len(b) and [_lu(z) for z in a] == [_lu(z) for z in b]]

    def enregistrer(self, sortie: Path) -> None:
        for originaux, doubles in self.doubles:
            for original, double in zip(originaux, doubles, strict=True):
                if _lu(original) != _lu(double):
                    double[:] = [copy.deepcopy(x) for x in original]
        for partie, racine in self.notes:
            partie._blob = serialize_part_xml(racine)
        self.document.save(str(sortie))

    def reporter(self, contenu: str, titre: str | None) -> Bilan:
        calendriers = {d: _texte_du_calendrier(d) for d in self.corps.iter(qn("w:date"))}
        anciens = list(_unites(self.corps))
        if not anciens:
            raise NonRetouchable("document sans texte")
        contenu = remettre_les_tableaux(contenu, anciens, self._textes_des_bandeaux(), _replier, self.permis.message)
        nouveaux = [b for b in _blocs_du_word(contenu, anciens) if b.genre != "regle" and b.lecture().strip()]
        for bloc in nouveaux:
            while len(bloc.lignes) > 1 and not any(x.strip() for x in bloc.lignes[0]):
                bloc.lignes = bloc.lignes[1:]  # « | | | » : un tableau sans en-tête, comme le Markdown l'exige.
        rendre_la_case_vide(nouveaux, [a.grille[0] for a in anciens if a.genre == "tableau" and a.grille])
        nouveaux = _lignes_a_tabulations(nouveaux, anciens, self.permis.mots)
        self._sans_numeros(nouveaux, anciens)
        nouveaux = _tableaux_d_une_colonne(nouveaux, anciens)
        nouveaux = _tableaux_dits_en_lignes(nouveaux, anciens)
        nouveaux = _separer_les_tableaux(nouveaux, anciens)
        nouveaux = _recoller_les_tableaux(nouveaux, anciens)
        _rentrer_la_case_fusionnee(nouveaux, anciens)
        _remettre_les_totaux_sur_leur_ligne(nouveaux, anciens)
        nouveaux = _rentrer_la_ligne_sortie(nouveaux, anciens)
        nouveaux = _rentrer_les_totaux(nouveaux, anciens)
        nouveaux = self._hors_du_corps(nouveaux, anciens)
        if self.permis.traduction:
            nouveaux = self._bandeaux_traduits(nouveaux, anciens)
        nouveaux = _tableaux_d_une_ligne(nouveaux, anciens)
        nouveaux = remplir_les_formulaires(anciens, nouveaux, self.permis)
        if any(isinstance(b, Formulaire) and b.valeurs for b in nouveaux):
            # Un titre ajouté juste au-dessus de la même tête de colonne.
            titres = {cle(a.texte) for a in anciens if a.genre == "paragraphe"}
            for titre_propose, tableau in zip(nouveaux, nouveaux[1:], strict=False):
                if not self.permis.autre or titre_propose.genre != "titre" or cle(titre_propose.texte) in titres or not tableau.lignes:
                    continue
                tete = tableau.lignes[0]
                # L'ancienne première colonne est devenue un titre, les autres sont à leur place.
                if (len(tete) >= 3 and cle(tete[0]).casefold() not in cle(self.permis.message).casefold()
                        and any(a.grille and cle(a.grille[0][0]) == cle(titre_propose.texte)
                                and list(map(cle, a.grille[0][1:])) == list(map(cle, tete[1:])) for a in anciens)):
                    tete[0] = titre_propose.texte
            nouveaux = [b for i, b in enumerate(nouveaux) if not (
                b.genre == "titre" and cle(b.texte) not in titres and i + 1 < len(nouveaux)
                and nouveaux[i + 1].lignes and cle(b.texte) == cle(nouveaux[i + 1].lignes[0][0]))]
            for b in nouveaux:
                if "☐" in b.texte or "☒" in b.texte:
                    b.texte = b.texte.replace("&nbsp;", " ")
        fixes = rubriques_superposees(anciens, nouveaux, self.permis)
        libres = [i for i in range(len(anciens)) if i not in fixes]
        couples = [(libres[i], j) for i, j in self._rapprocher([anciens[i] for i in libres], nouveaux)]
        self.deplaces = {j: libres[i] for j, i in self.deplaces.items()}
        for i, valeur in fixes.items():
            couples.append((i, len(nouveaux)))
            nouveaux.append(Bloc("texte", valeur))
        self._verifier(anciens, couples)
        connus = dict(couples)
        inverses = {j: i for i, j in couples}
        self._modifier(anciens, nouveaux, connus)
        self._inserer(anciens, nouveaux, inverses, titre)
        pages = pages_pleines(self.corps)
        self._retirer(anciens, connus, self._remplaces_par_rien(anciens, nouveaux, inverses) | self._d_un_autre_destinataire(
            anciens, nouveaux, inverses))
        if self.bilan.retires:
            refermer_les_pages(self.corps, pages)
        for date, texte in calendriers.items():
            if (valeur := _texte_du_calendrier(date)) != texte:
                _dater(date, valeur)
        self._mettre_en_valeur(contenu)
        return self.bilan

    def _textes_des_bandeaux(self) -> list[str]:
        """Chaque ligne des en-têtes et des pieds, comme le modèle l'a lue."""
        lus = []
        for section in self.document.sections:
            for zone in (section.header, section.footer, section.first_page_header, section.first_page_footer, section.even_page_header, section.even_page_footer):
                if not zone.is_linked_to_previous:
                    lus += [x for u in _unites(zone._element) for x in ([" ".join(y) for y in u.grille] if u.genre == "tableau" else [u.texte])]
        return lus

    def _mettre_en_valeur(self, contenu: str) -> None:
        def poser(run: Any, couleur: str) -> None:
            run.font.color.rgb = RGBColor.from_string(couleur)

        for mot in self.permis.mises_en_valeur(contenu):
            # Liste, et non générateur : chaque paragraphe reçoit la couleur.
            if any([colorer_les_passages(Paragraph(p, self.document._body), {"mots": [mot]}, "FFFFFF", poser)
                    for p in self.corps.iter(qn("w:p"))]):
                self.bilan.aspects.append(mot["texte"])

    # -- rapprocher

    def _sans_numeros(self, nouveaux: list[Bloc], anciens: list[_Unite]) -> None:
        """« 2.3 Tout retard… » : Word calcule ce numéro, il ne s'écrit pas une seconde fois."""
        if not self.motifs:
            return
        a_la_main = [cle(a.texte) for a in anciens if a.genre == "paragraphe" and any(m.match(a.texte) for _, m in self.motifs)]
        nus = [cle(a.texte) for a in anciens if a.genre == "paragraphe"]
        ecrits = {cle(a.texte) for a in anciens if a.genre == "paragraphe"} | {cle(x) for a in anciens for y in a.grille for x in y}
        for bloc in nouveaux:
            if bloc.genre == "tableau":
                bloc.lignes = [[x if cle(x) in ecrits else self._sans_son_numero(x)[0] for x in ligne] for ligne in bloc.lignes]
            elif cle(bloc.texte) not in ecrits and "\t" not in bloc.texte:
                nu, liste = self._sans_son_numero(bloc.texte)
                if not liste:
                    continue
                # « Article 1 Objet 1 », la ligne du sommaire, porte un numéro écrit : elle le garde.
                sans_tiret = cle(re.sub(r"\s+[—–-]\s+", " ", bloc.texte))
                ecrit = max((ressemblance(sans_tiret, x) for x in a_la_main), default=0.0)
                if ecrit >= 0.7 and ecrit > max(ressemblance(cle(nu), x) for x in nus):
                    continue
                bloc.texte, bloc.liste = nu, liste

    def _sans_son_numero(self, texte: str) -> tuple[str, str]:
        lu = sans_marques(texte)
        liste, trouve = next(((nom, m) for nom, motif in self.motifs if (m := motif.match(lu))), ("", None))
        if trouve is None:
            return texte, ""
        numero = re.escape(trouve[0].strip())
        for motif, suite in ((rf"^\s*\*\*\s*{numero}\s*\*\*\s*", ""), (rf"^\s*\*\*\s*{numero}\s*", "**"), (rf"^\s*{numero}\s*", "")):
            if (nu := re.sub(motif, suite, texte)) != texte:
                return nu, liste
        return lu[trouve.end():], liste

    def _hors_du_corps(self, nouveaux: list[Bloc], anciens: list[_Unite]) -> list[Bloc]:
        """L'en-tête, le pied de page et les notes, que le modèle recopie dans le texte : ce qui
        y change se reporte chez eux, le reste n'a pas à entrer dans le corps."""
        restants: list[tuple[str, Any]] = []
        for section in self.document.sections:
            for zone in (section.header, section.footer, section.first_page_header, section.first_page_footer,
                         section.even_page_header, section.even_page_footer):
                if zone.is_linked_to_previous:
                    continue
                for unite in _unites(zone._element):
                    restants += [("bandeau", x) for x in (unite.rangs if unite.genre == "tableau" else [unite.element]) if not any(x is y for _, y in restants)]
        self.bandeaux = [x for _, x in restants if not isinstance(x, _Rang)]
        dits_ailleurs = " ".join(_ligne_lue(x.textes) if isinstance(x, _Rang) else _texte(x) for _, x in restants)
        restants += [("note", p) for _, racine in self.notes for note in racine if note.get(qn("w:type")) in (None, "normal")
                     for p in note.iter(qn("w:p")) if _texte(p).strip()]
        nouveaux = _recoller_les_bandeaux(nouveaux, [_lu_hors_corps(x) for _, x in restants], {cle(a.lecture()) for a in anciens})
        du_corps = Counter(cle(a.lecture()) for a in anciens)
        lignes_du_corps = [_ligne_lue(x) for a in anciens for x in a.grille]
        gardes: list[Bloc] = []

        def place(texte: str, sorte: str, minimum: float) -> int | None:
            notes = [(ressemblance(_lu_hors_corps(x), texte), -r) for r, (s, x) in enumerate(restants) if s == sorte]
            note, rang = max(notes, default=(0.0, 0))
            corps = max([*(ressemblance(cle(a.texte), texte) for a in anciens if a.genre == "paragraphe"),
                         *(ressemblance(x, texte) for x in lignes_du_corps)], default=0.0)
            return -rang if note >= minimum and (sorte == "note" or corps < note) else None

        def reporter(rang: int, cases: list[str]) -> None:
            sorte, cible = restants.pop(rang)
            self.hors_du_corps.add(_lu_hors_corps(cible))
            if isinstance(cible, _Rang):
                pleines = [r for r, x in enumerate(cible.textes) if x.strip()]
                if len(pleines) == len(cases):
                    self._cases(cible, dict(zip(pleines, cases, strict=True)))
                return
            avant = _texte(cible)
            if self._simple_recopie(avant, " ".join(cases), dits_ailleurs):
                return
            # « … SIRET 908 315 472 00018, page 2 » : le numéro est un champ que le modèle ne voit pas, il ôtait « , page » et le 2 se collait au SIRET.
            if (fin := _fin_numerotee(cible)) and not _PARLE_DU_NUMERO_RE.search(self.permis.message):
                cases = [*cases[:-1], _FIN_NUMEROTEE_RE.sub("", sans_marques(cases[-1])).rstrip() + fin]
            # « Tél : … | SIRET : … » : les barres sont les siennes. Prises pour des colonnes, elles disparaissaient du pied à chaque retouche (passe 11).
            barres = "|" in avant and "\t" not in avant
            if cle(avant) != cle((" | " if barres else " ").join(cases)) and poser_le_texte(
                    _noeuds(cible), ("" if avant == avant.lstrip() else " ") + (" | " if barres else "\t").join(cases)):
                self.bilan.modifies.append((avant.strip(), _texte(cible).strip()))

        #: « Paraphes : __ ⇥ Page 2 » ou deux cases côte à côte : le modèle en fait deux lignes.
        morceaux = [(x, r, y) for s, x in restants if s == "bandeau" for r, y in enumerate(
            x.textes if isinstance(x, _Rang) else _texte(x).split("\t")) if y.strip()]

        def reporter_un_morceau(texte: str, ecrit: str) -> bool:
            notes = [(ressemblance(cle(y), texte), -r) for r, (_, _, y) in enumerate(morceaux)]
            note, rang = max(notes, default=(0.0, 0))
            if note < 0.8 or max((ressemblance(cle(a.texte), texte) for a in anciens if a.genre == "paragraphe"), default=0.0) >= note:
                return False
            cible, r, avant = morceaux.pop(-rang)
            restants[:] = [(s, x) for s, x in restants if x is not cible]
            if cle(avant) == texte or self._simple_recopie(avant, ecrit, dits_ailleurs):
                return True
            if isinstance(cible, _Rang):
                self._cases(cible, {r: ecrit})
            else:
                parts = _texte(cible).split("\t")
                parts[r] = sans_marques(ecrit)
                if poser_le_texte(_noeuds(cible), "\t".join(parts)):
                    self.bilan.modifies.append((avant.strip(), ecrit))
            return True

        for bloc in nouveaux:
            texte = cle(bloc.texte)
            if texte.casefold().startswith(_PROVENANCE) or (texte.startswith("[") and texte.endswith("]") and (
                    "en-tête" in texte.casefold() or "pied de page" in texte.casefold())):
                continue
            if self.notes and bloc.genre != "tableau":
                bloc.texte = _APPEL_RE.sub("", bloc.texte)
                note = _NOTE_RE.sub("", bloc.texte)
                texte = cle(note)
                if (rang := place(texte, "note", 0.3 if note != bloc.texte else 0.75)) is not None and not du_corps[texte]:
                    reporter(rang, [note])
                    continue
                if note != bloc.texte:
                    raise NonRetouchable("note de bas de page à créer", 1.0)
            if bloc.genre == "tableau":
                restantes = []
                for ligne in bloc.lignes:
                    lue = _ligne_lue(ligne)
                    if lue and (rang := place(cle(lue.replace("|", " ")), "bandeau", 0.75)) is not None:
                        reporter(rang, [x for x in ligne if x.strip()])
                    else:
                        restantes.append(ligne)
                if len(restantes) < len(bloc.lignes):
                    bloc = Bloc("tableau", lignes=restantes)
                if any(x.strip() for y in bloc.lignes for x in y):
                    gardes.append(bloc)
                continue
            if du_corps[texte]:
                du_corps[texte] -= 1
            elif (rang := place(texte, "bandeau", 0.75)) is not None:
                reporter(rang, [x for x in re.split(r"\t|\s\|\s", bloc.texte) if x.strip()])
                continue
            elif any(texte == _lu_hors_corps(x) for _, x in restants) or texte in self.hors_du_corps or reporter_un_morceau(texte, bloc.texte):
                continue
            gardes.append(bloc)
        return gardes

    def _simple_recopie(self, avant: str, ecrit: str, bandeaux: str) -> bool:
        """« Révision à 178 €, touche à rien d'autre » : le modèle recopie l'en-tête et le pied dans son texte, souvent à moitié ou à deux sur une ligne.
        Rien de neuf n'y est écrit : ils restent tels quels, sauf si la demande parle d'eux ou retire quelque chose."""
        message = self.permis.message
        if self.permis.traduction or _PARLE_DU_BANDEAU_RE.search(message):
            return False

        def mots(texte: str) -> Counter[str]:
            return Counter(re.findall(r"\w+", cle(texte)))

        if set(mots(ecrit)) - set(mots(bandeaux)):
            return False
        return bool(mots(ecrit) - mots(avant)) or not _RETIRE_RE.search(message)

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
            if passage_deplace([a.lecture() for a in anciens], [b.lecture() for b in nouveaux]):
                raise NonRetouchable("passages déplacés dans la traduction")
            return [(r, r) for r in range(len(anciens))]
        couples = aligner(anciens, nouveaux, lambda x: cle(x.lecture()), _score)
        if self._meme_plan(anciens, nouveaux, couples):
            return [(r, r) for r in range(len(anciens))]
        self._reperer_les_deplaces(anciens, nouveaux, couples)
        # Entre deux passages retrouvés, ce qui reste des deux côtés est une réécriture.
        bornes = [(-1, -1), *couples, (len(anciens), len(nouveaux))]
        for (i0, j0), (i1, j1) in zip(bornes, bornes[1:], strict=False):
            restes = ([i for i in range(i0 + 1, i1) if i not in self.deplaces.values()], [j for j in range(j0 + 1, j1) if j not in self.deplaces])
            if len(restes[0]) == len(restes[1]) <= 3 and (i0, i1) != (-1, len(anciens)) and all(
                    self._meme_genre(anciens[i], nouveaux[j]) for i, j in zip(*restes, strict=True)):
                couples += zip(*restes, strict=True)  # « Délais » devenu « Calendrier », à la même place.
            elif restes[0] and restes[1] and (i0, i1) != (-1, len(anciens)):
                genres = apparier([anciens[i] for i in restes[0]], [nouveaux[j] for j in restes[1]], self._reecriture,
                                  0.1 if self.permis.reecriture else 0.8)
                couples += [(restes[0][a], restes[1][b]) for a, b in genres]
        return sorted([*couples, *((i, j) for j, i in self.deplaces.items())])

    def _meme_plan(self, anciens: list[_Unite], nouveaux: list[Bloc], couples: list[tuple[int, int]]) -> bool:
        """« Fais-en la carte de printemps » : tous les plats changent, la carte est la même. Autant de
        passages, de même forme et dans le même ordre : chacun prend la place de l'ancien."""
        total = sum(len(a.lecture()) for a in anciens)
        retrouve = sum(len(anciens[i].lecture()) for i, _ in couples)
        if len(anciens) != len(nouveaux) or len(anciens) < 5 or not 0.15 * total <= retrouve < 0.7 * total:
            return False
        if passage_deplace([a.lecture() for a in anciens], [b.lecture() for b in nouveaux]):
            return False

        def forme(texte: str, tableau: bool) -> tuple[bool, int, bool]:
            return tableau, texte.count("\t"), len(texte) > 120

        memes = sum(forme(a.texte, a.genre == "tableau") == forme(b.texte, b.genre == "tableau") for a, b in zip(anciens, nouveaux, strict=True))
        return memes >= 0.9 * len(anciens) and all(
            (a.genre == "tableau") == (b.genre == "tableau") for a, b in zip(anciens, nouveaux, strict=True))

    def _reperer_les_deplaces(self, anciens: list[_Unite], nouveaux: list[Bloc], couples: list[tuple[int, int]]) -> None:
        """Le même paragraphe, mot pour mot, à une autre place : il se déplace, il ne se recopie pas."""
        pris, places = {i for i, _ in couples}, {j for _, j in couples}
        libres = {cle(a.texte): i for i, a in enumerate(anciens) if i not in pris and a.genre == "paragraphe" and a.lignes == 1
                  and len(a.texte) >= 8 and a.element.find(f"{qn('w:pPr')}/{qn('w:sectPr')}") is None}
        for j, bloc in enumerate(nouveaux):
            if j not in places and bloc.genre != "tableau" and (i := libres.pop(cle(bloc.texte), None)) is not None:
                self.deplaces[j] = i

    @staticmethod
    def _meme_genre(ancien: _Unite, nouveau: Bloc) -> bool:
        return ancien.genre != "tableau" != nouveau.genre and (nouveau.genre != "titre" or _est_titre(ancien.element) or len(ancien.texte) < 60) and (
            len(nouveau.texte) <= 4 * len(ancien.texte) + 40)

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
                suite = connus.get(i + 1)
                totaux = None
                if suite == j + 1 and anciens[i + 1].grille and nouveaux[suite].lignes:
                    totaux = (anciens[i + 1].grille[0], nouveaux[suite].lignes[0])
                self._tableau(ancien, nouveau, totaux)
            elif _sans_marques_tapees(ancien.texte) == _sans_marques_tapees(nouveau.texte):
                continue  # « > Installation », « # Ajouter dans… », tapés à la main : ces signes restent, le Markdown du modèle les avait avalés (passe 11).
            elif cle(ancien.texte) != cle(ecrit := _comme_a_l_origine(ancien.texte, nouveau.texte)):
                nouveau.texte = ecrit
                par_paragraphe.setdefault(ancien.element, []).append((ancien.ligne, nouveau.texte))
        for paragraphe, changes in par_paragraphe.items():
            lignes = _texte(paragraphe).split("\n")
            avant = list(lignes)
            for rang, texte in changes:
                lignes[rang] = sans_marques(texte)
            proposition = "\n".join(lignes)
            controles = [s for s in paragraphe.iter(qn("w:sdt")) if s.find(".//" + qn("w14:checked")) is not None]
            if controles and re.sub("[☒☐☑]", "☐", proposition) == re.sub("[☒☐☑]", "☐", "\n".join(avant)):
                coches = re.findall("[☒☐☑]", proposition)
                if len(coches) != len(controles):
                    raise NonRetouchable("plusieurs cases à cocher ambiguës", 1.0)
                for controle, valeur in zip(controles, coches, strict=True):
                    _ecrire_champ(controle, valeur)
            elif not poser_le_texte(_noeuds(paragraphe), proposition):
                continue
            if lignes != avant:
                self.bilan.modifies += [(avant[rang], lignes[rang]) for rang, _ in changes]

    def _tableau(self, ancien: _Unite, nouveau: Bloc, totaux: tuple[list[str], list[str]] | None) -> None:
        if isinstance(nouveau, Formulaire) and nouveau.source is ancien:
            self.bilan.gardes.extend(nouveau.gardes)
            if nouveau.valeurs:
                for (r, c), valeur in nouveau.valeurs.items():
                    rang = ancien.rangs[r]
                    place = rang.places[c]
                    if place is None:
                        raise NonRetouchable("champ sans case", 1.0)
                    paragraphe = nouveau.controles.get((r, c), paragraphes_de(rang.cases[place])[-1])
                    if cle(_texte(paragraphe)) != cle(valeur):
                        _ecrire_champ(paragraphe, valeur)
                        self.bilan.modifies.append((ancien.grille[r][c], nouveau.lignes[r][c]))
                return
            for rang, ligne in zip(ancien.rangs, nouveau.lignes, strict=True):
                self._cases(rang, dict(enumerate(ligne)))
            return
        tableau, rangs, grille = ancien.element, ancien.rangs, ancien.grille
        neuve = _regrouper(grille, nouveau.lignes)
        if not grille or not neuve:
            return
        largeur = max(len(x) for x in grille)
        if len(grille) > 1 and len(neuve) > 1:
            neuve = ranger_colonnes(grille[0], neuve)
        colonnes = {b: a for a, b in aligner(grille[0], neuve[0], cle, ressemblance)}
        if largeur == len(neuve[0]):
            colonnes = {r: r for r in range(largeur)}
        nouvelles = [b for b in range(len(neuve[0])) if b not in colonnes]

        def communes(ligne: list[str]) -> str:
            return _ligne_lue([ligne[b] if b < len(ligne) else "" for b in sorted(colonnes)])

        intitules = Counter(_ligne_lue(x).partition(" | ")[0] for x in grille)

        def meme_ligne(a: str, b: str) -> float:
            """« Fermeture | Non | Porte 3 à régler » devenue « Fermeture | Oui » : le même intitulé, la même ligne."""
            nom = a.partition(" | ")[0]
            note: float = max(ressemblance(a, b), 0.8 if nom == b.partition(" | ")[0] and intitules[nom] == 1 and not nom[:1].isdigit() else 0.0)
            return note

        paires = aligner([_ligne_lue(x) for x in grille], [communes(x) for x in neuve], str, meme_ligne)
        if self.permis.traduction and len(grille) == len(neuve):
            if passage_deplace([x[0] for x in grille], [x[0] for x in neuve]):
                raise NonRetouchable("lignes déplacées dans la traduction")
            paires = [(r, r) for r in range(len(neuve))]
        # Un tableau sans en-tête, dont le modèle a oublié la première ligne : « Date » reste « Date ».
        decales = [a for a, b in paires if b == 0 and a and intitules[_ligne_lue(grille[a]).partition(" | ")[0]] == 1 and _ligne_lue(
            grille[a]).partition(" | ")[0] == communes(neuve[0]).partition(" | ")[0]]
        paires = [*([(0, 0)] if not decales else []), *[(a, b) for a, b in paires if a and (b or decales)]]
        connues = {b: a for a, b in paires}
        simples = [r for r in range(1, len(rangs)) if None not in rangs[r].places] or [len(rangs) - 1]
        dernier: Any = None
        teintes = [[(cle(t), _teinte(rang.cases[p])) for t, p in zip(rang.textes, rang.places, strict=True) if p is not None] for rang in rangs[1:]]
        for b, ligne in enumerate(neuve):
            valeurs = {colonnes[c]: ligne[c] if c < len(ligne) else "" for c in sorted(colonnes)}
            if b in connues:
                places = rangs[connues[b]].places
                for c in [c for c, x in valeurs.items() if x.strip() and c < len(places) and places[c] is None]:
                    # « Fenêtres », écrit une fois sur trois lignes fusionnées, que le modèle répète à chaque ligne.
                    dessus = next((cle(neuve[k][c]) for k in range(b - 1, 0, -1) if c < len(neuve[k]) and connues.get(k, 0) and (
                        rangs[connues[k]].places[c] is not None)), "") if len(colonnes) == largeur else ""
                    if dessus and dessus == cle(valeurs[c]):
                        valeurs[c] = ""
                dernier = rangs[connues[b]].element
                teintees = [(cle(_contenu_de_cellule(c)), _teinte(c)) for c in rangs[connues[b]].cases]
                self._cases(rangs[connues[b]], valeurs)
                if connues[b]:
                    _teindre(rangs[connues[b]].cases, teintees, teintes)
                continue
            if not any(x.strip() for x in ligne) and not self.permis.vide and not re.search(r"\blignes?\b", self.permis.message, re.IGNORECASE):
                continue  # « Pour le domaine | Pour la cave », et une ligne vide dessous que le modèle ajoute pour signer.
            # Une ligne nouvelle imite sa voisine du dessus, jamais une ligne à cases fusionnées si une autre existe.
            avant = max((connues[k] for k in connues if k < b), default=0)
            modele = max((r for r in simples if r <= avant), default=min(simples))
            copie = _copie_nue(rangs[modele].element)
            if dernier is None:
                rangs[0].element.addprevious(copie)
            else:
                dernier.addnext(copie)
            posees = _lire_un_rang(copie)
            voulues = dict(self._par_case(posees, valeurs))
            for r, case in enumerate(posees.cases):
                _ecrire_case(case, voulues.get(r, ""))
            _teindre(posees.cases, [(None, "") for _ in posees.cases], teintes)
            dernier = copie
            self.bilan.ajoutes.append(" | ".join(ligne))
        # Les montants HT peuvent être dans un petit tableau indépendant.
        # Les rapprocher uniquement pour vérifier le calcul, sans les déplacer.
        preuve_avant, preuve_apres = grille, neuve
        if totaux and largeur > 1 and all(len(x) == 2 and _LIGNE_DE_TOTAL_RE.match(cle(x[0])) for x in totaux):
            preuve_avant = [*grille, [totaux[0][0], *([""] * (largeur - 2)), totaux[0][1]]]
            preuve_apres = [*neuve, [totaux[1][0], *([""] * (largeur - 2)), totaux[1][1]]]
        for a, rang in enumerate(rangs):
            if a in {x for x, _ in paires}:
                continue
            dite = " | ".join(x for x in grille[a] if x)
            # « Le même pour Mme X : plaquettes et disques » : les travaux du premier client laissent la place aux siens.
            d_un_autre = self.permis.autre and (len(connues) < len(neuve) or any(
                r and cle(neuve[k][0] if neuve[k] else "") != cle(grille[r][0]) for k, r in connues.items() if grille[r]))
            if (d_un_autre and dite.strip()) or self.permis.retire(dite) or _sortie_du_total(preuve_avant, preuve_apres, a):
                self.bilan.retires.append(dite)
                rang.element.getparent().remove(rang.element)
            elif dite:
                self.bilan.gardes.append(dite)
        for b in nouvelles:
            self._colonne(tableau, neuve, b)

    @staticmethod
    def _par_case(rang: _Rang, valeurs: dict[int, str]) -> list[tuple[int, str]]:
        """Le texte voulu pour chaque case du rang. Une valeur qui ne trouve pas sa case
        n'est jamais perdue en silence : le tableau ne se retouche pas."""
        places = rang.places
        posees = [(place, texte) for c, texte in valeurs.items() if c < len(places) and (place := places[c]) is not None]
        egarees = [(c, x) for c, x in valeurs.items() if x.strip() and (c >= len(places) or places[c] is None)]
        connues = {cle(x) for _, x in posees} | {cle(_contenu_de_cellule(c)) for c in rang.cases}
        if all(cle(x) in connues for _, x in egarees):
            return posees  # La même valeur, répétée sur la largeur ou la hauteur de la case fusionnée.
        # « | Total | 6 780 € | | | » pour une case « Total » sur trois colonnes : les valeurs se suivent.
        pleines = [x for _, x in sorted(valeurs.items()) if x.strip()]
        libres = [p for p in places if p is not None]
        if len(pleines) == len(libres):
            return list(zip(libres, pleines, strict=True))
        raise NonRetouchable("valeur sans case dans un tableau à cases fusionnées", 1.0)

    def _cases(self, rang: _Rang, valeurs: dict[int, str]) -> None:
        poses = self._par_case(rang, valeurs)
        lus = {r: cle(_contenu_de_cellule(rang.cases[r])) for r, _ in poses}
        # « Total HT » écrit devant son montant, quand le fichier l'a en tête de ligne : il s'imprimait aux deux endroits. Il garde sa place.
        voulus = {cle(texte) for r, texte in poses if texte.strip() and not lus[r]}
        ailleurs = {lus[r] for r, texte in poses if lus[r] and not texte.strip()} & voulus
        for r, texte in poses:
            avant = _contenu_de_cellule(rang.cases[r])
            if ailleurs and ((not lus[r] and cle(texte) in ailleurs) or (not texte.strip() and lus[r] in ailleurs)):
                continue
            if _d_un_trait(avant) == _d_un_trait(texte):
                continue
            if not texte.strip():
                if not self.permis.retrait and not self.permis.vide:
                    self.bilan.gardes.append(avant)
                    continue
                self.bilan.retires.append(avant)
            else:
                self.bilan.modifies.append((avant, sans_marques(texte)))
            _ecrire_case(rang.cases[r], texte)

    def _colonne(self, tableau: Any, neuve: list[list[str]], b: int) -> None:
        """Une colonne de plus : une case fusionnée qui passe par là s'élargit."""
        rangs = [_lire_un_rang(tr) for tr in rangs_du_tableau(tableau)]
        if len(rangs) != len(neuve):
            raise NonRetouchable("colonne à ajouter sans correspondance des lignes", 1.0)
        for rang, ligne in zip(rangs, neuve, strict=True):
            texte = ligne[b] if b < len(ligne) else ""
            place = min(max(b - 1, 0), len(rang.places) - 1)
            gauche = next((r for c in range(place, -1, -1) if (r := rang.places[c]) is not None), None)
            if gauche is None:
                raise NonRetouchable("colonne à ajouter dans une case fusionnée", 1.0)
            voisine = rang.cases[gauche]
            if b and b < len(rang.places) and rang.places[b] is None and voisine.grid_span > 1:
                if texte.strip():
                    raise NonRetouchable("valeur sous une case fusionnée", 1.0)
                voisine.grid_span += 1
                continue
            copie = _copie_nue(voisine)
            copie.grid_span = 1
            _ecrire_case(copie, texte)
            voisine.addnext(copie)
        nombre = max(len(x.places) for x in rangs) + 1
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
        self.puces_ecrites = any(b.genre == "puce" for b in nouveaux)
        for j, bloc in enumerate(nouveaux):
            if j in self.deplaces:
                element = anciens[self.deplaces[j]].element
                suivant = next((anciens[inverses[k]].element for k in range(j + 1, len(nouveaux)) if k in inverses and k not in self.deplaces), None)
                if dernier is not None:
                    dernier.addnext(element)
                elif suivant is not None:
                    suivant.addprevious(element)
                dernier = element
                self.bilan.modifies.append((bloc.texte, f"{sans_marques(bloc.texte)} (déplacé)"))
                continue
            if j in inverses:
                dernier = anciens[inverses[j]].element
                continue
            if bloc.genre == "titre" and titre and cle(bloc.texte).casefold() == cle(titre).casefold():
                continue  # Le titre du document, que le modèle répète en tête.
            if bloc.genre == "texte" and not bloc.liste and self._suit_les_titres(bloc.texte, anciens):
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
        _ecrire_paragraphe(copie, texte, garder_le_gras=bloc.genre == "titre" or _est_titre(modele) or (_entierement_gras(modele) and "**" not in texte))
        return copie

    def _modele(self, bloc: Bloc, apres: Any) -> Any:
        """Le paragraphe du même genre le plus proche au-dessus, sinon au-dessous."""
        if bloc.genre == "texte" and not bloc.liste and (pareil := _de_meme_allure(bloc.texte, apres)) is not None and not (
                self.puces_ecrites and _est_puce(pareil)):
            return pareil  # Quand le modèle marque ses puces, une ligne sans puce n'en est pas une.
        tous = [p for p in self.corps.iterchildren(qn("w:p")) if _texte(p).strip()]
        if not tous:
            # La page entière est parfois un tableau. Rester dans la case d’insertion,
            # sans prendre les contrôles du formulaire comme modèles de texte.
            case = apres.getparent() if apres is not None else next(self.corps.iter(qn("w:tc")), None)
            if case is not None and case.tag == qn("w:tc"):
                tous = [p for p in case.iterchildren(qn("w:p")) if _texte(p).strip() and p.find(qn("w:sdt")) is None]
        if bloc.liste and (soeurs := [p for p in tous if self.numerotation.forme(p) == bloc.liste]):
            return next((p for p in reversed(soeurs) if p is apres or (apres is not None and _precede(p, apres))), soeurs[0])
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
                     if len(rangs_du_tableau(t)) >= 2 and not t.findall(".//" + qn("w:gridSpan"))
                     and len(cases_du_rang(rangs_du_tableau(t)[0])) == largeur]
        if existants:
            copie = copy.deepcopy(existants[0])
            rangs = rangs_du_tableau(copie)
            modeles = [_copie_nue(rangs[0]), _copie_nue(rangs[1])]
            for rang in rangs:
                rang.getparent().remove(rang)
        else:
            table = self.document.add_table(rows=2, cols=largeur)
            noms = {s.name for s in self.document.styles}
            if "Table Grid" in noms:
                table.style = "Table Grid"
            copie = table._tbl
            copie.getparent().remove(copie)
            rangs = rangs_du_tableau(copie)
            modeles = [copy.deepcopy(rangs[0]), copy.deepcopy(rangs[1])]
            for rang in rangs:
                rang.getparent().remove(rang)
        for r, ligne in enumerate(bloc.lignes):
            rang = copy.deepcopy(modeles[min(r, 1)])
            for c, case in enumerate(cases_du_rang(rang)):
                _ecrire_case(case, ligne[c] if c < len(ligne) else "")
            copie.append(rang)
        return copie

    def _d_un_autre_destinataire(self, anciens: list[_Unite], nouveaux: list[Bloc], inverses: dict[int, int]) -> set[int]:
        """« La même lettre pour la SCI Les Pins » : de l'adresse du premier client, rien ne reste au-dessus de la nouvelle."""
        if not self.permis.autre:
            return set()
        voulus = {i: cle(nouveaux[j].texte) for j, i in inverses.items()}
        partis: set[int] = self._qui_nomment_le_premier(anciens, nouveaux, voulus)
        debut = 0
        while debut < len(anciens):
            fin = debut
            # Des lignes courtes qui se suivent, oubliées ou changées du tout au tout : c'est l'adresse d'un autre.
            while fin < len(anciens) and anciens[fin].genre == "paragraphe" and len(cle(anciens[fin].texte)) < 45 and not _est_titre(
                    anciens[fin].element) and not re.search(r"[:;.!?]$", cle(anciens[fin].texte)) and (
                    fin not in voulus or ressemblance(voulus[fin], cle(anciens[fin].texte)) < 0.5):
                fin += 1
            bloc = range(debut, fin)
            if 2 <= len(bloc) <= 7 and any(i in voulus for i in bloc):
                partis |= {i for i in bloc if i not in voulus}
            debut = fin + 1
        return partis

    @staticmethod
    def _qui_nomment_le_premier(anciens: list[_Unite], nouveaux: list[Bloc], voulus: dict[int, str]) -> set[int]:
        """« Refais ce bon pour l'hôtel » : « M. Amphoux rend les 20 caisses », que le modèle n'a pas recopié, partait chez l'hôtel (0.93, passe 8).
        Un nom propre du premier document, absent du second, et un passage qui le porte encore : ce passage ne le concerne pas."""
        def lu(unite: _Unite) -> str:
            return "\n".join(" | ".join(x) for x in unite.grille) if unite.genre == "tableau" else unite.texte

        def noms(texte: str) -> set[str]:
            apres_civilite = " ".join(m[1] for m in _CIVILITE_ET_NOM_RE.finditer(texte))
            nomme = " ".join(m[1] for m in _LIGNE_DU_CLIENT_RE.finditer(texte))
            return {x for x in re.findall(r"\b[A-ZÀ-Þ][A-Za-zÀ-ÿ'’-]{3,}", f"{apres_civilite} {nomme}") if x not in _GENRES_DE_CLIENTS}

        nouveau = "\n".join("\n".join(" | ".join(x) for x in b.lignes) if b.genre == "tableau" else b.texte for b in nouveaux)
        partis = {n for i, a in enumerate(anciens) if i in voulus for n in noms(lu(a)) if n not in nouveau}
        return {i for i, a in enumerate(anciens) if i not in voulus and a.genre == "paragraphe" and not _est_titre(a.element)
                and any(re.search(rf"\b{re.escape(n)}\b", a.texte) for n in partis)}

    @staticmethod
    def _remplaces_par_rien(anciens: list[_Unite], nouveaux: list[Bloc], inverses: dict[int, int]) -> set[int]:
        """« Aucune. » à la place des trois réserves : elles s'en vont."""
        partis: set[int] = set()
        pris = set(inverses.values())
        for j, bloc in enumerate(nouveaux):
            if bloc.genre == "tableau" or not _RIEN_RE.match(cle(bloc.texte)) or not j or j - 1 not in inverses:
                continue
            i = inverses[j] if j in inverses else inverses[j - 1]
            style = None
            while (i := i + 1) < len(anciens) and i not in pris and anciens[i].genre == "paragraphe" and not _est_titre(anciens[i].element):
                sien = anciens[i].element.find(f"{qn('w:pPr')}/{qn('w:pStyle')}")
                if style is not None and style != (sien.get(qn("w:val")) if sien is not None else ""):
                    break  # La liste seulement, pas la phrase qui la suit.
                style = sien.get(qn("w:val")) if sien is not None else ""
                partis.add(i)
        return partis

    def _retirer(self, anciens: list[_Unite], connus: dict[int, int], remplaces: set[int]) -> None:
        absents = [(i, a) for i, a in enumerate(anciens) if i not in connus]
        for i, ancien in absents:
            freres = [k for k, a in enumerate(anciens) if a.element is ancien.element]
            seul = all(k not in connus for k in freres)
            if seul and (i in remplaces or self.permis.retire(ancien.lecture())):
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


def _comme_a_l_origine(ancien: str, nouveau: str) -> str:
    """« Article 1 — Objet — 1 » ou « Objet ........ 1 », pour une ligne de sommaire à tabulation."""
    if "\t" not in ancien or re.search(r"[—–]|\.{4,}", ancien):
        return nouveau
    return re.sub(r"\s+[—–]\s+|\s*\.{4,}\s*", " ", nouveau)


def _d_un_trait(texte: str) -> str:
    """Deux lignes d'une case, que le modèle réunit d'un tiret ou d'une barre, disent la même chose."""
    lu: str = cle(re.sub(r"\s*\n\s*|\s+[—–/-]\s+|\s*;\s+", " ", texte))
    return lu


def _teinte(case: Any) -> str:
    fond = case.find(f"{qn('w:tcPr')}/{qn('w:shd')}")
    return (fond.get(qn("w:fill")) or "") if fond is not None else ""


def _teindre(cases: list[Any], avant: Sequence[tuple[str | None, str]], teintes: list[list[tuple[str, str]]]) -> None:
    """« Repos » en jaune, « CFA » en bleu : dans un planning, la couleur suit le mot. Une ligne
    ajoutée ne garde pas celles de sa voisine, une case changée ne garde pas celle de l'ancien mot."""
    couleurs: dict[str, set[str]] = {}
    for mot, couleur in (x for rang in teintes for x in rang):
        couleurs.setdefault(mot, set()).add(couleur)
    # Des couleurs portées par les mots : chacun a la sienne, et une ligne en mêle plusieurs.
    if not any(len({t for _, t in rang}) > 1 for rang in teintes) or any(len(x) > 1 for t, x in couleurs.items() if t):
        return
    for r, (case, (texte, teinte)) in enumerate(zip(cases, avant, strict=True)):
        nouveau = cle(_contenu_de_cellule(case))
        if nouveau == texte or (texte and not teinte and nouveau not in couleurs):
            continue
        colonne = [rang[r][1] for rang in teintes if r < len(rang)]
        voulue: str = next(iter(couleurs[nouveau])) if nouveau in couleurs else "" if "" in colonne or not colonne else max(colonne, key=colonne.count)
        fond = case.find(f"{qn('w:tcPr')}/{qn('w:shd')}")
        if voulue == _teinte(case):
            continue
        if fond is not None and not voulue:
            fond.getparent().remove(fond)
        elif fond is not None:
            fond.set(qn("w:fill"), voulue)
        else:
            case.get_or_add_tcPr().append(parse_xml(f'<w:shd {nsdecls("w")} w:val="clear" w:color="auto" w:fill="{voulue}"/>'))


def _lu(element: Any) -> str:
    return "\n".join(u.lecture() for u in _unites(element))


def _fin_numerotee(paragraphe: Any) -> str:
    """« , page 2 », « Page 2 sur 5 » en bout de ligne : le mot, et le numéro que Word y calcule et y laisse. Vide sinon."""
    avant, trouve = "", False
    for x in paragraphe.iter():
        if x.tag in (qn("w:instrText"), qn("w:fldSimple")):
            champ = (x.text if x.tag == qn("w:instrText") else x.get(qn("w:instr"))) or ""
            if trouve := re.match(r"\s*(?:PAGE|NUMPAGES|SECTIONPAGES)\b", champ, re.IGNORECASE) is not None:
                break
        elif x.tag == qn("w:t"):
            avant += x.text or ""
        elif x.tag == qn("w:tab") and x.getparent().tag == qn("w:r"):
            avant += "\t"
    mot, lu = _AVANT_LE_NUMERO_RE.search(avant) if trouve else None, _texte(paragraphe)
    if mot is None or not lu.startswith(avant) or not re.fullmatch(r"\s*\d*\s*(?:(?:sur|de|/)\s*\d*\s*)?", lu[len(avant):], re.IGNORECASE):
        return ""  # Du texte après le numéro (« page 2, version de mars ») : il ne se recolle pas en bout de ligne.
    return lu[mot.start():]


def _lu_hors_corps(cible: Any) -> str:
    lu: str = cle(_ligne_lue(cible.textes).replace("|", " ") if isinstance(cible, _Rang) else _texte(cible))
    return lu


def _precede(a: Any, b: Any) -> bool:
    parent = a.getparent()
    return bool(parent is b.getparent() and parent.index(a) < parent.index(b))


def _copie_nue(element: Any) -> Any:
    """Copie sans signets, images, sauts ni renvois."""
    copie = copy.deepcopy(element)
    for balise in (f"{_COMPATIBLE}AlternateContent", *map(qn, _A_NE_PAS_COPIER)):
        for noeud in list(copie.iter(balise)):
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
        for signe in re.split(r"([\t\n])", passage):
            if signe in ("\t", "\n"):
                run.append(run.makeelement(qn("w:tab" if signe == "\t" else "w:br"), {}))
            elif signe:
                noeud = run.makeelement(qn("w:t"), {})
                noeud.text = signe
                noeud.set(XML_ESPACE, "preserve")
                run.append(noeud)
        paragraphe.append(run)


def _recouper(texte: str, anciennes: list[str]) -> list[str]:
    """« Prévoir : deux personnes ; un accès par la cour. Le camion fait 19 tonnes. », pour une case
    à trois paragraphes : chacun retrouve le sien, et la phrase de plus prend le sien aussi."""
    debuts, position, lu = [], 0, texte.casefold()
    for ligne in anciennes:
        cherche = PUCE_RE.sub("", ligne).strip().casefold()
        trouve = lu.find(cherche, position) if cherche else -1
        if trouve < 0:
            return [texte]
        debuts.append(trouve)
        position = trouve + len(cherche)
    coupes = [*debuts, *([position] if texte[position:].strip(" .;") else []), len(texte)]
    if texte[:debuts[0]].strip():
        coupes.insert(0, 0)
    return [x for a, b in zip(coupes, coupes[1:], strict=False) if (x := texte[a:b].strip())]


def _texte_du_calendrier(date: Any) -> str:
    """Lire le contrôle seul, même lorsque son paragraphe porte deux dates."""
    controle = date.getparent().getparent()
    return "".join(t.text or "" for t in controle.iter(qn("w:t"))).strip()


def _dater(date: Any, valeur: str) -> None:
    from app.services.skills.xlsx_generator import _date_a_la_francaise

    jour = _date_a_la_francaise(re.sub(r"^(?:lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche)\s+", "", valeur, flags=re.IGNORECASE))
    date.attrib.pop(qn("w:fullDate"), None)
    if jour is not None:
        date.set(qn("w:fullDate"), jour.isoformat() + "Z")


def _ecrire_champ(paragraphe: Any, valeur: str) -> None:
    """Conserver le contrôle et son style, sans laisser l'ancienne date ou coche dans Word."""

    date = paragraphe.find(".//" + qn("w:date"))
    if date is not None:
        _dater(date, valeur)
    coche = paragraphe.find(".//" + qn("w14:checked"))
    if coche is not None:
        if valeur not in ("", "☐", "☑", "☒"):
            raise NonRetouchable("valeur de case à cocher ambiguë", 1.0)
        coche.set(qn("w14:val"), "1" if valeur in ("☑", "☒") else "0")
        valeur = valeur or "☐"
    if not _noeuds(paragraphe):
        cible = paragraphe.find(".//" + qn("w:sdtContent"))
        cible = cible if cible is not None else paragraphe
        cible.append(parse_xml(f'<w:r {nsdecls("w")}><w:t/></w:r>'))
    poser_le_texte(_noeuds(paragraphe), valeur)
    if cle(_texte(paragraphe)) != cle(valeur):
        raise NonRetouchable("champ non modifiable", 1.0)


def _ecrire_case(case: Any, texte: str) -> None:
    """Le nouveau texte de la case, chaque ligne à sa place."""
    paragraphes = paragraphes_de(case)
    if not paragraphes:
        return
    garder = _entierement_gras(paragraphes[0])
    remplis = [p for p in paragraphes if _texte(p).strip()] or paragraphes[:1]
    lignes = texte.split("\n")
    comptes = [_texte(p).count("\n") + 1 for p in remplis]
    # Le texte extrait ne montre pas les lignes vides entre le nom et la signature.
    # Si seuls les mots changent, rétablir les blancs avant de répartir les lignes.
    if texte.strip() and len(lignes) < sum(comptes):
        avant = [x for p in remplis for x in _texte(p).split("\n")]
        if sum(bool(x.strip()) for x in avant) == len(lignes) and all(x.strip() for x in lignes):
            a_poser = iter(lignes)
            lignes = [next(a_poser) if x.strip() else x for x in avant]
    if len(lignes) == 1 < sum(comptes):
        lignes = _recouper(texte, [x for p in remplis for x in _texte(p).split("\n")])
    if texte.strip() and sum(comptes) == len(lignes) and all(any(n is not None for n, _ in _noeuds(p)) for p in remplis):
        for paragraphe, compte in zip(remplis, comptes, strict=True):
            poser_le_texte(_noeuds(paragraphe), "\n".join(lignes[:compte]))
            lignes = lignes[compte:]
        return
    while len(remplis) < len(lignes):
        copie = _copie_nue(remplis[-1])
        remplis[-1].addnext(copie)
        remplis.append(copie)
    for paragraphe, ligne in zip(remplis, lignes, strict=False):
        _ecrire_paragraphe(paragraphe, ligne, garder_le_gras=garder)
    for autre in remplis[len(lignes):]:
        autre.getparent().remove(autre)


def retoucher_word(chemin: Path, contenu: str, sortie: Path, *, titre: str | None = None, permis: Permis | None = None) -> Bilan:
    from app.services.skills.additions import erreurs_des_tableaux

    copie = _Copie(chemin, permis or Permis())
    droits = copie.permis
    bilan = None
    if not (droits.passages or droits.autre or droits.traduction or droits.a_retirer or droits.vide):
        bilan = nombres_seuls(copie.document, contenu, _noeuds)
    if bilan is None:
        bilan = copie.reporter(contenu, titre)
    if bilan.modifies or bilan.ajoutes or bilan.retires:
        grilles = []
        for unite in _unites(copie.corps):
            grille = unite.grille
            if not grille or not any("€" in case for ligne in grille for case in ligne):
                continue
            if sum(bool(c.strip()) for c in grille[0]) == 1:
                grille = grille[1:]  # Un bandeau fusionné au-dessus des en-têtes.
            if len(grille) >= 3 and all(len(r) == len(grille[0]) for r in grille):
                grilles.append(grille)
        bilan.erreurs_de_calcul = erreurs_des_tableaux(grilles, entete_facultative=True)
    copie.enregistrer(sortie)
    return bilan
