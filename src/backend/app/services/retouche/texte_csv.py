"""Reporter les différences dans un .csv, pour qu'il retourne dans le logiciel d'où il vient.

Même séparateur, même encodage, mêmes guillemets, même façon d'écrire un montant : seules les
cases changées bougent. Une ligne que le modèle n'a pas lue (au-delà de cinq cents) reste.
"""

from __future__ import annotations

import csv
import re
from collections import Counter
from io import StringIO
from pathlib import Path

from app.services.retouche.classeur import (
    _montre,
    _valeur_a_ecrire,
    _valeur_lue,
    lire_un_nombre,
)
from app.services.retouche.commun import (
    PART_RETROUVEE,
    Bilan,
    NonRetouchable,
    Permis,
    aligner,
    blocs,
    cle,
    ranger_colonnes,
    ressemblance,
    sans_marques,
)

#: `file_parser._extract_csv` s'arrête là : le modèle n'a pas vu la suite.
_LIGNES_LUES = 502


def _encodage(brut: bytes) -> str:
    if brut.startswith((b"\xff\xfe", b"\xfe\xff")):
        return "utf-16"
    for nom in ("utf-8-sig" if brut.startswith(b"\xef\xbb\xbf") else "utf-8", "cp1252"):
        try:
            brut.decode(nom)
            return nom
        except UnicodeDecodeError:
            continue
    return "latin-1"


def _enregistrements(texte: str) -> list[str]:
    """Les lignes du fichier, fins comprises ; un retour entre guillemets n'en ouvre pas une."""
    lues: list[str] = []
    en_cours = ""
    for ligne in texte.splitlines(keepends=True):
        en_cours += ligne
        if en_cours.count('"') % 2 == 0:
            lues.append(en_cours)
            en_cours = ""
    return [*lues, en_cours] if en_cours else lues


def _champs(ligne: str, signe: str) -> list[str]:
    """Les champs bruts, guillemets compris."""
    return re.findall(rf'(?:^|(?<={re.escape(signe)}))((?:"(?:[^"]|"")*"|[^{re.escape(signe)}"]*)*)(?={re.escape(signe)}|$)', ligne)


def _lu(champ: str) -> str:
    return champ[1:-1].replace('""', '"') if len(champ) > 1 and champ[0] == champ[-1] == '"' else champ


def _a_la_maniere(texte: str, modele: str) -> str:
    """« 430 € » dans une colonne qui écrit « 1 842,00 » s'écrit « 430,00 »."""
    nombre, exemple = lire_un_nombre(texte), re.fullmatch(r"-?(\d+|\d{1,3}(?:[ \u00a0\u202f]\d{3})+)(?:([.,])(\d+))?", modele.strip())
    if nombre is None or exemple is None:
        return texte
    ecrites = re.search(r"[.,](\d+)\D*$", texte)
    decimales = len(exemple[3] or "") or (len(ecrites[1]) if ecrites else 0)
    groupe = next((x for x in exemple[1] if not x.isdigit()), "")
    ecrit = f"{nombre:,.{decimales}f}".replace(",", "\0").replace(".", exemple[2] or ",").replace("\0", groupe)
    return ecrit


def _brut(texte: str, signe: str, avant: str) -> str:
    cite = avant.startswith('"') or any(x in texte for x in (signe, '"', "\n"))
    return '"' + texte.replace('"', '""') + '"' if cite else texte


def _sans_formules(grille: list[list[str]]) -> list[list[str]]:
    """Un .csv ne calcule rien : « =E2-C3+D3 », que le modèle écrit pour un solde, devient sa valeur."""
    if not any(x.strip().startswith("=") for ligne in grille for x in ligne):
        return grille
    from app.services.retouche.calcul import Calcul, EnErreur
    from openpyxl import Workbook

    feuille = Workbook().active
    for r, ligne in enumerate(grille, 1):
        for c, texte in enumerate(ligne, 1):
            feuille.cell(r, c).value = texte.strip() if texte.strip().startswith("=") else _valeur_a_ecrire(texte) if texte.strip() else None
    calcul = Calcul(feuille.parent)

    def valeur(r: int, c: int, texte: str) -> str:
        if not texte.strip().startswith("="):
            return texte
        try:
            calcule = calcul.valeur(feuille, r, c)
        except EnErreur:
            calcule = None
        if calcule is None:
            raise NonRetouchable("formule dans un csv", 1.0)
        return f"{calcule:.2f}".replace(".", ",") if isinstance(calcule, int | float) else str(calcule)

    return [[valeur(r, c, x) for c, x in enumerate(ligne, 1)] for r, ligne in enumerate(grille, 1)]


def retoucher_csv(chemin: Path, contenu: str, sortie: Path, *, permis: Permis | None = None) -> Bilan:
    from app.services.file_parser import separateur_du_csv

    permis, bilan, brut = permis or Permis(), Bilan(), chemin.read_bytes()
    encodage = _encodage(brut)
    texte = brut.decode(encodage)
    signe = separateur_du_csv(texte, chemin.suffix)
    lignes = _enregistrements(texte)
    fin = next((x for x in ("\r\n", "\n", "\r") if lignes and lignes[0].endswith(x)), "\r\n")
    anciennes = [[_lu(x) for x in _champs(ligne.rstrip("\r\n"), signe)] for ligne in lignes[:_LIGNES_LUES]]
    if any(a != next(csv.reader(StringIO(x), delimiter=signe), []) for a, x in zip(anciennes, lignes, strict=False)):
        raise NonRetouchable("csv écrit d'une façon inattendue")
    tableaux = [b.lignes for b in blocs(contenu) if b.genre == "tableau"]
    if not tableaux or not anciennes:
        raise NonRetouchable("aucun tableau proposé")
    nouvelles = _sans_formules([[sans_marques(x) for x in ligne] for ligne in max(tableaux, key=len) if any(x.strip() for x in ligne)])
    largeur = max(len(x) for x in anciennes)
    # « Ajoute une colonne Catégorie » : elle se pose au bout de chaque ligne, le reste ne bouge pas.
    de_plus = [x[largeur:] for x in nouvelles] if len(lignes) <= _LIGNES_LUES and [cle(x) for x in nouvelles[0][:largeur]] == [
        cle(x) for x in anciennes[0]] and len(nouvelles[0]) > largeur else []
    nombre = len(de_plus[0]) if de_plus else 0
    if de_plus:
        nouvelles = [x[:largeur] for x in nouvelles]
        bilan.ajoutes += [f"colonne « {x} »" for x in de_plus[0]]

    def bout(b: int) -> str:
        cases = [*(x.strip() for x in de_plus[b]), *[""] * nombre][:nombre] if de_plus else []
        return "".join(signe + _brut(_a_la_maniere(x, ""), signe, "") for x in cases)

    if max(len(x) for x in nouvelles) != largeur:
        raise NonRetouchable("colonnes différentes de celles du fichier", 1.0)
    nouvelles = ranger_colonnes(anciennes[0], nouvelles)

    def lue(ligne: list[str]) -> tuple[str, ...]:
        return tuple(_valeur_lue(x).casefold() for x in [*ligne, *[""] * (largeur - len(ligne))])

    premiers = Counter(lue(x)[0] for x in anciennes)

    def score(a: list[str], b: list[str]) -> float:
        x, y = lue(a), lue(b)
        utiles = [(u, v) for u, v in zip(x, y, strict=True) if u or v]
        egales = sum(u == v for u, v in utiles) / len(utiles) if utiles else 0.0
        note: float = max(egales, 0.8 if x[0] and x[0] == y[0] and premiers[x[0]] == 1 else 0.0, ressemblance(" ".join(x), " ".join(y)))
        return note

    paires = dict(aligner(anciennes, nouvelles, lue, score))
    if len(paires) < PART_RETROUVEE * len(anciennes):
        raise NonRetouchable("lignes trop différentes de l'original", len(paires) / len(anciennes))
    rendues: list[tuple[int, str]] = []
    for a, b in paires.items():
        bruts, change = _champs(lignes[a].rstrip("\r\n"), signe), False
        for c, propose in enumerate(nouvelles[b]):
            ancien = anciennes[a][c] if c < len(anciennes[a]) else ""
            if _valeur_lue(propose).casefold() == _valeur_lue(ancien).casefold() or c >= len(bruts) or cle(propose) == cle(ancien) or (
                    a == 0 and not permis.renomme(ancien, propose)):
                continue
            modele = ancien if ancien.strip() else next((x[c] for x in anciennes[1:] if c < len(x) and x[c].strip()), "")
            ecrit = _a_la_maniere(propose, modele)
            bruts[c], change = _brut(ecrit, signe, bruts[c]), True
            nom = next((x for x in anciennes[a] if x.strip() and lire_un_nombre(x) is None and not re.fullmatch(r"[\d/.-]+", x)), "")
            bilan.modifies.append((f"{nom} : {_montre(ancien) or 'vide'}" if nom != ancien else ancien, ecrit or "vide"))
        corps, saut = lignes[a].rstrip("\r\n"), lignes[a][len(lignes[a].rstrip("\r\n")):]
        if de_plus:  # Une ligne plus courte que les autres se complète d'abord.
            bruts += [""] * (largeur - len(bruts))
            change = change or len(anciennes[a]) < largeur
        rendues.append((a, (signe.join(bruts) if change else corps) + bout(b) + saut))
    neuves: dict[int, list[str]] = {}
    inverses = {b: a for a, b in paires.items()}
    for b, ligne in enumerate(nouvelles):
        if b in inverses:
            continue
        dessus = max((inverses[k] for k in inverses if k < b), default=0)
        modeles = anciennes[max(dessus, 1)] if len(anciennes) > 1 else anciennes[0]
        exemples = [modeles[c] if c < len(modeles) and modeles[c].strip() else next((x[c] for x in anciennes[1:] if c < len(x) and x[c].strip()), "")
                    for c in range(largeur)]
        neuves.setdefault(dessus, []).append(signe.join(_brut(_a_la_maniere(x, e), signe, "") for x, e in zip(ligne, exemples, strict=False)) + bout(b) + fin)
        bilan.ajoutes.append("ligne « " + " | ".join(x for x in ligne if x.strip())[:120] + " »")
    par_rang = dict(rendues)
    ecrites: list[str] = []
    for a, origine in enumerate(lignes):
        if a not in par_rang and a < len(anciennes) and any(x.strip() for x in anciennes[a]):
            dite = " | ".join(x for x in anciennes[a] if x.strip())[:120]
            (bilan.retires if permis.retire(dite) else bilan.gardes).append(f"ligne « {dite} »")
            if permis.retire(dite):
                continue
        ecrite = par_rang.get(a, origine)
        if neuves.get(a) and not ecrite.endswith(("\n", "\r")):
            ecrite += fin
        ecrites += [ecrite, *neuves.get(a, [])]
    sortie.write_bytes("".join(ecrites).encode(encodage, errors="xmlcharrefreplace" if encodage in ("cp1252", "latin-1") else "strict"))
    return bilan
