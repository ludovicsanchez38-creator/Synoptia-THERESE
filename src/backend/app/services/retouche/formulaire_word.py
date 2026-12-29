"""Replacer des paires intitulé et valeur dans les cases du formulaire Word."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from docx.oxml.ns import qn

from .commun import Bloc, NonRetouchable, Permis, cle, sans_marques
from .texte_xml import paragraphes_de

if TYPE_CHECKING:
    from app.services.retouche.word import _Unite


@dataclass
class Formulaire(Bloc):
    """Les coordonnées viennent des cases de la grille, fusions comprises."""

    source: _Unite | None = None
    gardes: list[str] = field(default_factory=list)
    # Seul le paragraphe de valeur doit être récrit, même quand il est vide.
    valeurs: dict[tuple[int, int], str] = field(default_factory=dict)
    controles: dict[tuple[int, int], Any] = field(default_factory=dict)


def _nom(texte: str) -> str:
    return cle(texte).rstrip(" :").casefold()


def _champs(source: _Unite) -> tuple[dict[str, tuple[int, int]], set[str]]:
    """Une rubrique verticale peut précéder les paires et se poursuivre sur les rangs suivants."""
    champs: dict[str, tuple[int, int]] = {}
    rubriques: set[str] = set()
    doubles: set[str] = set()
    for r, rang in enumerate(source.rangs):
        places = [i for i, p in enumerate(rang.places) if p is not None]
        if len(places) % 2:
            rubriques.add(_nom(rang.textes[places.pop(0)]))
        for a, b in zip(places[::2], places[1::2], strict=True):
            nom = _nom(rang.textes[a])
            if nom in champs or not nom:
                doubles.add(nom)
            champs[nom] = (r, b)
    return {k: v for k, v in champs.items() if k not in doubles}, rubriques


def _paires(bloc: Bloc, champs: dict[str, tuple[int, int]]) -> list[tuple[str, str]]:
    """Une ligne à deux paires, ou deux emplacements de signature avec les noms dessous."""
    lignes = bloc.lignes
    if not lignes:
        return []
    noms = [_nom(t) for t in lignes[0]]
    if len(lignes) <= 2 and len(noms) == 2 and all(n in champs for n in noms):
        return list(zip(noms, lignes[1] if len(lignes) == 2 else ["", ""], strict=False))
    paires = []
    for ligne in lignes:
        for i in range(0, len(ligne), 2):
            nom = _nom(ligne[i])
            valeur = ligne[i + 1] if i + 1 < len(ligne) else ""
            if not nom and not valeur.strip():
                continue
            if nom not in champs:
                return []
            paires.append((nom, valeur))
    return paires


def _remplir(source: _Unite, blocs: list[Bloc]) -> list[Bloc]:
    if len(source.rangs) < 2 or not any(len(r.cases) >= 4 for r in source.rangs):
        return blocs
    champs, rubriques = _champs(source)
    if len(champs) < 4:
        return blocs
    valeurs: dict[str, str] = {}
    pris: set[int] = set()
    for i, bloc in enumerate(blocs):
        if i in pris or isinstance(bloc, Formulaire):
            continue
        paires = _paires(bloc, champs)
        if not bloc.lignes:
            texte = sans_marques(bloc.texte)
            label, separateur, valeur = texte.partition(":")
            nom = _nom(label)
            if _nom(texte) in rubriques:
                pris.add(i)
                continue
            if nom not in champs:
                continue
            if separateur:
                paires = [(nom, valeur.strip())]
            elif i + 1 < len(blocs) and blocs[i + 1].genre == "texte" and _nom(blocs[i + 1].texte) not in champs:
                paires = [(nom, blocs[i + 1].texte)]
                pris.add(i + 1)
        if paires:
            if any(k in valeurs for k, _ in paires) or len(dict(paires)) != len(paires):
                return blocs
            pris.add(i)
            valeurs.update(paires)
    # Plusieurs fragments du même formulaire, pas un tableau de données courant.
    if len(pris) < 2 or len(valeurs) < 4 or 2 * len(valeurs) < len(champs):
        return blocs
    debut, fin = min(pris), max(pris)
    if len(pris) != fin - debut + 1:
        return blocs
    grille = [list(ligne) for ligne in source.grille]
    gardes = []
    for nom, (r, c) in champs.items():
        if nom in valeurs:
            grille[r][c] = valeurs[nom]
        elif grille[r][c].strip():
            gardes.append(grille[r][c])
    return [*blocs[:debut], Formulaire("tableau", lignes=grille, source=source, gardes=gardes), *blocs[fin + 1:]]


def _valeur(texte: str) -> str:
    return "" if re.fullmatch(r"[.…_·\s]{2,}", texte) else sans_marques(texte).strip()


def _lire_les_valeurs(blocs: list[Bloc], champs: dict[str, tuple[int, int]]) -> tuple[dict[str, str], list[int]]:
    lus: dict[str, str] = {}
    pris: list[int] = []
    for i, bloc in enumerate(blocs):
        if isinstance(bloc, Formulaire) or (pris and pris[-1] == i):
            continue
        fin = i
        if not bloc.lignes:
            etiquette, sep, valeur = sans_marques(bloc.texte).partition(":")
            nom = _nom(etiquette)
            if nom not in champs:
                continue
            if not valeur.strip() and i + 1 < len(blocs) and blocs[i + 1].genre == "texte" and _nom(
                    blocs[i + 1].texte.partition(":")[0]) not in champs:
                fin += 1
                valeur = blocs[fin].texte
            elif not sep:
                continue
            paires = [(nom, valeur.strip())]
        elif len(bloc.lignes) == 2 and all(_nom(t) in champs for t in bloc.lignes[0]):
            titres, valeurs = bloc.lignes
            paires = list(zip(map(_nom, titres), valeurs, strict=True)) if len(titres) == len(valeurs) else []
        else:
            paires = _paires(bloc, champs)
        if not paires:
            continue
        if len(dict(paires)) != len(paires) or any(n in lus for n, _ in paires):
            raise NonRetouchable("deux valeurs pour une même case", 1.0)
        lus.update(paires)
        pris.extend(range(i, fin + 1))
    return lus, pris


def rubriques_superposees(anciens: list[_Unite], blocs: list[Bloc], permis: Permis) -> dict[int, str]:
    """Isoler les paires avant l’alignement du corps, même si la colonne a été dictée en dernier."""
    champs: dict[str, tuple[int, int]] = {}
    controles: set[str] = set()
    doubles: set[str] = set()
    for i, (titre, valeur) in enumerate(zip(anciens, anciens[1:], strict=False)):
        if (titre.genre != "paragraphe" or valeur.genre != "paragraphe" or titre.lignes != 1 or valeur.lignes != 1
                or titre.element.getparent() is not valeur.element.getparent() or titre.element.find(qn("w:sdt")) is not None):
            continue
        nom = _nom(titre.texte)
        if not nom or len(nom) > 60:
            continue
        controle = valeur.element.find(qn("w:sdt"))
        if controle is not None:
            alias = controle.find(f"{qn('w:sdtPr')}/{qn('w:alias')}")
            if (alias is not None and _nom(alias.get(qn("w:val"), "")) != nom
                    or "".join(t.text or "" for t in controle.iter(qn("w:t"))) != valeur.texte):
                continue
            controles.add(nom)
        elif (titre.element.getparent().tag != qn("w:tc") or not (titre.texte.isupper() or titre.texte.endswith(":")
                or titre.element.find(f"{qn('w:r')}/{qn('w:rPr')}/{qn('w:b')}") is not None)):
            continue
        if nom in champs:
            doubles.add(nom)
        champs[nom] = (i, i + 1)
    if not champs:
        return {}
    lus, pris = _lire_les_valeurs(blocs, champs)
    if not lus or (len(lus) < 2 and not controles.intersection(lus)):
        return {}
    places = {champs[nom][0] for nom in lus}
    voisines = {nom for nom, (i, _) in champs.items() if i - 2 in places or i + 2 in places}
    if doubles.intersection(lus) or (permis.autre and (controles | voisines) - lus.keys()):
        raise NonRetouchable("rubriques ambiguës ou incomplètes", 1.0)
    fixes: dict[int, str] = {}
    for nom, texte in lus.items():
        i, j = champs[nom]
        if i in fixes or j in fixes:
            raise NonRetouchable("rubriques superposées ambiguës", 1.0)
        fixes[i] = anciens[i].texte
        # Des pointillés explicites remplacent le paragraphe, comme dans le corps du document.
        fixes[j] = texte if texte.strip() or permis.autre or permis.vide or permis.retire(anciens[j].texte) else anciens[j].texte
    for rang in reversed(pris):
        blocs.pop(rang)
    return fixes


def _etiquettes(source: _Unite, blocs: list[Bloc], permis: Permis) -> list[Bloc]:
    """Un intitulé au-dessus du champ, sur sa ligne, ou dans la cellule à gauche."""
    champs: dict[str, tuple[int, int]] = {}
    controles: dict[tuple[int, int], Any] = {}
    for r, rang in enumerate(source.rangs):
        voisines = len(rang.cases) == 2 and rang.cases[0].find(".//" + qn("w:sdt")) is None and (
            rang.cases[1].find(".//" + qn("w:sdt")) is not None and len(paragraphes_de(rang.cases[0])) == 1)
        for c, place in enumerate(rang.places):
            if place is None or (voisines and place == 0):
                continue
            paragraphes = paragraphes_de(rang.cases[place])
            nom = _nom(rang.textes[c].partition("\n")[0])
            if len(paragraphes) == 1:
                # Le contrôle doit être seul après l'intitulé. Ne jamais écrire dans son libellé.
                sdts = paragraphes[0].findall(qn("w:sdt"))
                if len(sdts) != 1:
                    return blocs
                sdt = sdts[0]
                avant = "".join(t.text or "" for t in sdt.iter(qn("w:t")))
                etiquette = rang.textes[c].removesuffix(avant)
                nom = _nom(rang.textes[0] if voisines else etiquette)
                alias = sdt.find(f"{qn('w:sdtPr')}/{qn('w:alias')}")
                if (not rang.textes[c].endswith(avant) or (voisines and etiquette.strip())
                        or alias is None or _nom(alias.get(qn("w:val"), "")) != nom):
                    return blocs
                controles[r, c] = sdt
            elif voisines or len(paragraphes) != 2 or paragraphes[0].find(".//" + qn("w:t")) is None:
                return blocs
            if not nom or nom in champs:
                return blocs
            champs[nom] = (r, c)
    if len(champs) < 2:
        return blocs
    lus, pris = _lire_les_valeurs(blocs, champs)
    if len(lus) < 2 or 2 * len(lus) < len(champs) or pris[-1] - pris[0] + 1 != len(pris):
        return blocs
    fiche = Formulaire("tableau", lignes=[list(ligne) for ligne in source.grille], source=source, controles=controles)
    for nom, (r, c) in champs.items():
        case = source.grille[r][c]
        if (r, c) in controles:
            avant = "".join(t.text or "" for t in controles[r, c].iter(qn("w:t")))
            prefixe = case.removesuffix(avant)
        else:
            titre, _, avant = case.partition("\n")
            prefixe = titre + "\n"
        valeur = _valeur(lus.get(nom, ""))
        if not valeur and avant and not (permis.autre or permis.vide or permis.retire(avant)):
            fiche.gardes.append(avant)
            continue
        fiche.valeurs[r, c] = valeur
        fiche.lignes[r][c] = prefixe + valeur
    return [*blocs[:pris[0]], fiche, *blocs[pris[-1] + 1:]]


def _cadre(source: _Unite, blocs: list[Bloc], permis: Permis) -> None:
    """Un champ seul dans son cadre, identifié par son titre dans le texte."""
    if len(source.rangs) != 1 or len(source.rangs[0].cases) != 1:
        return
    case = source.rangs[0].cases[0]
    alias = case.find(f".//{qn('w:sdtPr')}/{qn('w:alias')}")
    if alias is None or len(paragraphes_de(case)) != 1:
        return
    nom = _nom(alias.get(qn("w:val"), ""))
    titres = [i for i, b in enumerate(blocs) if nom and _nom(b.texte) == nom]
    if len(titres) != 1:
        return
    debut = titres[0] + 1
    if debut >= len(blocs) or blocs[debut].genre != "texte":
        return
    valeur = _valeur(blocs[debut].texte)
    fin = debut + 1
    if not valeur:
        if not (permis.autre or permis.vide or permis.retire(source.grille[0][0])):
            return
        while fin < len(blocs) and blocs[fin].genre == "texte" and not _valeur(blocs[fin].texte):
            fin += 1
    blocs[debut:fin] = [Formulaire("tableau", lignes=[[valeur]], source=source, valeurs={(0, 0): valeur})]


def _rubriques_en_gras(anciens: list[_Unite], blocs: list[Bloc]) -> list[Bloc]:
    """Un groupe de paragraphes avec libellés en gras, recopié en tableau pour un autre destinataire."""
    champs: dict[str, tuple[int, int]] = {}
    for i, a in enumerate(anciens):
        if a.genre != "paragraphe" or a.lignes != 1 or ":" not in a.texte:
            continue
        titre = _nom(a.texte.partition(":")[0])
        debut = a.element.find(qn("w:r"))
        gras = debut.find(f"{qn('w:rPr')}/{qn('w:b')}") if debut is not None else None
        if (not titre or gras is None or gras.get(qn("w:val")) in ("0", "false", "off")
                or _nom("".join(t.text or "" for t in debut.iter(qn("w:t")))) != titre):
            continue
        if titre in champs:
            return blocs
        champs[titre] = (i, 0)
    if len(champs) < 2:
        return blocs
    indices = [i for i, _ in champs.values()]
    if indices[-1] - indices[0] + 1 != len(indices):
        return blocs
    lus, pris = _lire_les_valeurs(blocs, champs)
    if len(lus) < 2 or 2 * len(lus) < len(champs) or pris[-1] - pris[0] + 1 != len(pris):
        return blocs
    if not any(blocs[i].lignes for i in pris) and len(lus) < len(champs):
        return blocs  # Un autre paragraphe en gras peut être une condition du contrat.
    lignes = []
    for nom, (i, _) in champs.items():
        if nom not in lus and re.match(r"(?:conditions?|clauses?|modalités?)\b", nom):
            # Une clause omise reste un paragraphe, soumis aux règles de retrait et de bilan.
            continue
        titre, _, ancien = anciens[i].texte.partition(":")
        valeur = _valeur(lus.get(nom, ""))
        if not valeur and ancien.strip() in ("☑", "☒", "☐"):
            valeur = "☐"
        lignes.append(Bloc("texte", f"{titre}: {valeur}".rstrip()))
    return [*blocs[:pris[0]], *lignes, *blocs[pris[-1] + 1:]]


def _sortir_les_choix(anciens: list[_Unite], blocs: list[Bloc]) -> list[Bloc]:
    """Le dernier couple de la grille peut être une rangée de coches sous le cadre."""
    coches = re.compile("[☒☐☑]")
    voisins = [b.texte for a, b in zip(anciens, anciens[1:], strict=False)
               if a.grille and b.genre == "paragraphe" and ":" in b.texte and coches.search(b.texte)]
    if not voisins:
        return blocs

    def cocher(ligne: str, choix: str) -> str:
        valeurs = iter(coches.findall(choix))
        return coches.sub(lambda _: next(valeurs), ligne)

    rendus = []
    for bloc in blocs:
        rendus.append(bloc)
        if len(bloc.lignes) < 3 or len(bloc.lignes[-1]) != 2:
            continue
        titre, choix = map(sans_marques, bloc.lignes[-1])
        if not coches.search(choix):
            continue
        propose = cle(coches.sub("☐", f"{titre.rstrip(' :')} : {choix}"))
        trouves = [p for p in voisins if cle(coches.sub("☐", p)) == propose]
        if len(trouves) == 1:
            rendus[-1] = Bloc("tableau", lignes=bloc.lignes[:-1])
            rendus.append(Bloc("texte", cocher(trouves[0], choix)))
    return rendus


def remplir_les_formulaires(anciens: list[_Unite], nouveaux: list[Bloc], permis: Permis) -> list[Bloc]:
    nouveaux = _sortir_les_choix(anciens, nouveaux)
    if permis.autre or permis.vide:
        nouveaux = _rubriques_en_gras(anciens, nouveaux)
    for source in anciens:
        if source.genre == "tableau":
            _cadre(source, nouveaux, permis)
            replie = _etiquettes(source, nouveaux, permis)
            nouveaux = _remplir(source, nouveaux) if replie is nouveaux else replie
    return nouveaux
