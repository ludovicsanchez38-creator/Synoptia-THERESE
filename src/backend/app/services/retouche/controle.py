"""Relire la copie avant de la rendre : rien en double, et rien de demandé qui manque sans le dire.

Chaque défaut de la retouche avait la même forme : un passage imprimé deux fois, ou un mot
demandé qui n'arrivait pas, pendant que le reçu annonçait un fichier juste. Ce contrôle relit
l'original et la copie comme le modèle les lit, et compare. « Sa mise en page est gardée » se dit ensuite.
"""

from __future__ import annotations

import re
from collections import Counter
from pathlib import Path
from zipfile import ZipFile

from app.services.retouche.commun import Bilan, NonRetouchable, Permis, cle

_JETON_RE = re.compile(r"(?:\d{1,3}(?:[ \u00a0\u202f]\d{3})+(?!\d)|\d+)(?:[.,]\d+)?|[^\W\d_]{3,}")
#: Ce que le texte porte pour le modèle, pas pour la personne.
_REPERES_RE = re.compile(r"^\s*(?:#+\s*feuille\b|graphique\s*:|-{3,}|\[(?:en-tête|pied de page|cette feuille|colonnes masquées|saut de page|note de)).*$", re.IGNORECASE | re.MULTILINE)


def _jetons(texte: str, *, reperes: bool = True) -> list[str]:
    """Les mots et les nombres ; « 1 240,50 » et « 1240.5 » sont le même."""
    lus = []
    for brut in _JETON_RE.findall(_REPERES_RE.sub("", texte) if reperes else texte):
        if not brut[0].isdigit():
            lus.append(brut.casefold())
            continue
        nombre = re.sub(r"[\s\u00a0\u202f]", "", brut).replace(",", ".")
        lus.append(nombre.rstrip("0").rstrip(".") if "." in nombre else nombre)
    return lus


def _lignes(texte: str) -> Counter[str]:
    """Les passages assez longs pour ne pas se répéter par hasard."""
    lus = (cle(x.replace("<br>", " ").replace("|", " ").replace("\t", " ")).casefold() for x in _REPERES_RE.sub("", texte).split("\n"))
    return Counter(x for x in lus if len(x) >= 15 and len(x.split()) >= 3)


def _dessins(chemin: Path) -> int:
    """Photos, logos, encadrés et formes du corps d'un Word."""
    with ZipFile(chemin) as archive:
        corps = archive.read("word/document.xml")
    return corps.count(b"<w:drawing") + corps.count(b"<w:pict") + corps.count(b"<w:object")


def verifier(fmt: str, avant: str, contenu: str, sortie: Path, bilan: Bilan, permis: Permis, source: Path | None = None) -> None:
    from app.services.file_parser import extract_text

    if fmt == "docx" and source is not None and not bilan.retires and _dessins(sortie) < _dessins(source):
        raise NonRetouchable("une image disparaîtrait", 1.0)
    apres = extract_text(sortie) or ""
    lues, proposees, rendues = _lignes(avant), _lignes(contenu), _lignes(apres)
    # Un pied de page repris sur une diapositive de plus se répète à bon droit ; un passage unique, non.
    doubles = [x for x, n in rendues.items() if lues[x] and n >= 2 * max(lues[x], proposees[x])]
    if fmt == "pptx":  # Une ligne neuve, écrite une fois, imprimée dans deux cartes (passe 11).
        doubles += [x for x, n in rendues.items() if not lues[x] and proposees[x] and n >= 2 * proposees[x]]
    if doubles:
        raise NonRetouchable(f"passage en double ({len(doubles)})", 1.0)
    # Une note de bas de page, que le modèle recopie sans son repère, est bien dans le fichier.
    connus, rendus = set(_jetons(avant, reperes=False)), set(_jetons(apres, reperes=False))
    dictes = set(_jetons(permis.message))
    if fmt == "xlsx":  # Une formule du modèle et un total recalculé ne sont pas des pertes ; ce que la personne a dicté, si.
        contenu = " ".join(x for ligne in contenu.split("\n") for x in ligne.split("|") if not x.strip().startswith("="))
        perdus = [x for x in dict.fromkeys(_jetons(contenu)) if x in dictes and x not in connus and x not in rendus]
    else:
        perdus = [x for x in dict.fromkeys(_jetons(contenu)) if x not in connus and x not in rendus and (
            x in dictes or (x[0].isdigit() and len(x) >= 3))]
    if perdus and not permis.traduction:
        bilan.perdus = perdus[:4]
