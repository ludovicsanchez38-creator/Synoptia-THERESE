"""Comparer une somme dictée avec les centimes proposés sur la carte de paiement."""

from __future__ import annotations

import re

from app.services.memory_cards import normaliser
from app.services.tarifs import _en_lettres

_DIZAINES = {normaliser(_en_lettres(i)).replace("vingts", "vingt"): i for i in range(100)}
_MOTS = {mot for nombre in _DIZAINES for mot in nombre.split()} | {"cent", "cents", "mille", "vingts", "million", "millions"}
# Un groupe de trois chiffres peut inclure « et » (vingt et un), jamais en tête ou à la fin.
_CHIFFRE = r"(?:\b(?:" + "|".join(sorted(_MOTS - {"et"})) + r")\b)"
_NOMBRE = rf"{_CHIFFRE}(?:[ -]+(?:et[ -]+)?{_CHIFFRE}){{0,23}}"
_SOMME = re.compile(
    rf"(?P<euros>{_NOMBRE}|(?<![\w.,+-])\d+(?: \d{{3}}){{0,4}}) *(?:euros?\b|€)"
    rf"(?: (?:et )?(?P<centimes>{_NOMBRE}|\d{{1,2}}) centimes?\b"
    rf"| (?:et )?(?P<suite>{_NOMBRE}|\d{{1,2}})(?=$|[,;.!?]))?"
)


def _groupe(texte: str) -> int:
    avant, cent, apres = texte.partition("cent")
    if not cent:
        return _DIZAINES[texte]
    centaines = _DIZAINES[avant.strip()] if avant else 1
    if not 1 <= centaines <= 19:  # « Douze cents euros » se dit autant que « mille deux cents ».
        raise ValueError
    return centaines * 100 + (_DIZAINES[apres.strip()] if apres else 0)


def _entier(texte: str) -> int:
    mots = " ".join(texte.replace("-", " ").split()).replace("vingts", "vingt").replace("cents", "cent")
    millions, _, suite = mots.replace("millions", "million").rpartition("million")
    milliers, mille, fin = suite.strip().partition("mille")
    total = _groupe(millions.strip()) * 1_000_000 if millions else 0
    if mille:
        total += (_groupe(milliers.strip()) if milliers else 1) * 1_000
    else:
        fin = milliers
    return total + (_groupe(fin.strip()) if fin else 0)


def somme_dictee(texte: str) -> bool:
    return bool(_SOMME.search(texte))


def chiffres_dans_les_sommes(texte: str) -> str:
    """Ne pas confondre « cent » avec la fin de « quatre cents euros »."""
    def convertir(trouve: re.Match[str]) -> str:
        entier = trouve["euros"].replace(" ", "")
        euros = int(entier) if entier.isdigit() else _entier(trouve["euros"])
        suite = (trouve["centimes"] or trouve["suite"] or "").strip()
        centimes = int(suite) if suite.isdigit() else _entier(suite)
        if centimes >= 100:
            raise ValueError
        return f"{euros},{centimes:02d} euros "

    return _SOMME.sub(convertir, texte)
