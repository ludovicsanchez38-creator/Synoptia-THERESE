"""« Le carton passe à 62 €, touche pas au reste » : le modèle recopiait le contrat, et « représentée par »
y devenait « représenté par » (0.93, Plateau, passe 9). La copie portait cette faute, le reçu la comptait
parmi les changements demandés. Un mot écrit autrement d'une ou deux lettres, à la même place, que
personne n'a demandé, reprend ici l'orthographe du fichier avant que la copie ne s'écrive."""

from __future__ import annotations

import re
from collections import Counter
from difflib import SequenceMatcher

from app.services.retouche.commun import Permis

_JETON_RE = re.compile(r"[^\W_]+")
_LETTRES = 5


def _jetons(texte: str) -> list[str]:
    return [m[0].casefold() for m in _JETON_RE.finditer(texte)]


def _rendre_les_rangs(avant: str, contenu: str) -> str:
    """« Pour l'atelier — Pour la boutique », écrit en une ligne par le modèle, est le rang de tableau du fichier : il s'imprimait en plus, au-dessus
    des signatures (Mistral Large, passe 10)."""
    def lettres(texte: str) -> str:
        return " ".join(re.findall(r"\w+", texte.casefold()))

    rangs = {cle_: cases for x in avant.split("\n") if "\t" in x and len(cases := [c.strip() for c in x.split("\t") if c.strip()]) >= 2
             and len(cle_ := lettres(" ".join(cases))) >= 8}
    lignes = contenu.split("\n")
    for r, ligne in enumerate(lignes):
        if "|" in ligne or "\t" in ligne or not re.search(r"\s[-–—/•·]\s*", ligne):
            continue
        cases = rangs.get(lettres(re.sub(r"[*_#]", "", ligne)), [])
        if cases and not any(lettres(" ".join(cases)) == lettres(x) for k, x in enumerate(lignes) if k != r):
            lignes[r] = "\t".join(cases)  # Comme le fichier se lit : `recopie_word` lui rend son tableau, avec les lignes qui l'entourent.
    return "\n".join(lignes)


def rendre_les_mots_du_fichier(avant: str, contenu: str, permis: Permis) -> str:
    """`contenu`, où un mot du fichier recopié de travers retrouve son orthographe."""
    contenu = _rendre_les_rangs(avant, contenu)
    if permis.traduction or permis.reecriture:
        return contenu
    du_fichier = [m[0] for m in _JETON_RE.finditer(avant)]
    plats = [m.casefold() for m in du_fichier]

    def voisins(suite: list[str], rang: int) -> tuple[str, str]:
        return suite[rang - 1] if rang else "", suite[rang + 1] if rang + 1 < len(suite) else ""

    # La même place : le même mot avant, le même mot après.
    places: dict[tuple[str, str], set[str]] = {}
    for rang, mot in enumerate(plats):
        if mot.isalpha():
            places.setdefault(voisins(plats, rang), set()).add(du_fichier[rang])
    trouves = list(_JETON_RE.finditer(contenu))
    lus = [m[0].casefold() for m in trouves]
    reprises: list[tuple[int, int, str]] = []
    casse: list[tuple[int, int, str]] = []
    demandes = {x[0] for x in _JETON_RE.finditer(permis.message)}
    for rang, mot in enumerate(lus):
        siens = places.get(voisins(lus, rang), set())
        ecrit = trouves[rang][0]
        if ecrit[0].islower() and not ecrit.islower() and ecrit not in demandes:
            # « dU » retrouve « du » ou « Du » selon sa place. Une
            # graphie fournie dans la demande ou ambiguë reste intacte.
            memes = [s for s in siens if s.casefold() == mot]
            if len(memes) == 1 and ecrit != memes[0]:
                casse.append((trouves[rang].start(), trouves[rang].end(), memes[0]))
                continue
        if not rang or rang == len(lus) - 1 or len(mot) < _LETTRES or not mot.isalpha() or mot in permis.mots:
            continue
        if mot in {s.casefold() for s in siens}:
            continue
        for sien in sorted(siens):
            if len(sien.casefold()) < _LETTRES:
                continue
            if abs(len(sien) - len(mot)) <= 2 and SequenceMatcher(None, sien.casefold(), mot, autojunk=False).ratio() >= 0.8:
                reprises.append((trouves[rang].start(), trouves[rang].end(), sien))
                break

    def reprendre(changements: list[tuple[int, int, str]]) -> str:
        rendu = contenu
        for debut, fin, sien in sorted(changements, reverse=True):
            rendu = rendu[:debut] + sien + rendu[fin:]
        return rendu

    rendu = reprendre(reprises + casse)
    # Si les seules lettres différentes sont la correction demandée, on
    # les garde. La casse parasite reste indépendante de cette correction.
    return reprendre(casse) if reprises and Counter(_jetons(rendu)) == Counter(plats) else rendu
