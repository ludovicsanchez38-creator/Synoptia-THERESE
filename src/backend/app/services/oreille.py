"""Lire un mot comme il s'entend : « konbien », « rouje », « tonelier » (0.93, Plateau, passe 9).

Un dirigeant pressé écrit avec des fautes, et la dictée en ajoute. Le modèle les lit sans peine ; le moteur, qui cherche des mots
entiers, passait à côté. Rien ici ne décide de ce que veut la personne : on rapproche un mot d'un autre qui sonne pareil."""

from __future__ import annotations

import re
from collections.abc import Iterable

from app.services.memory_cards import normaliser

#: L'ordre des règles compte : un groupe de lettres passe avant ses lettres.
_SONS = (
    (r"eaux?|aux?", "o"), (r"ph", "f"), (r"ch", "C"), (r"qu|q|ck", "k"), (r"c(?=[eiy])", "s"), (r"c", "k"), (r"gu(?=[eiy])", "G"), (r"g(?=[eiy])", "j"),
    (r"m(?=[bp])", "n"), (r"h", ""), (r"y", "i"), (r"xs|ks", "x"), (r"ai|ei", "e"), (r"(?:er|ez|et|es|ee|ees)$", "e"), (r"(\w)\1+", r"\1"), (r"[stdxpz]+$", ""), (r"e$", ""),
)


def cle_sonore(mot: str) -> str:
    """Comment ce mot s'entend, à peu près : « tonnelier », « tonelier » et « tonellié » ont la même clé."""
    lu = normaliser(mot)
    for motif, son in _SONS:
        lu = re.sub(motif, son, lu)
    return lu


def bien_ecrit(texte: str, vocabulaire: Iterable[str]) -> str:
    """Le même texte, où un mot de même son qu'un mot du vocabulaire en prend l'orthographe : « konbien de comande » -> « combien de commande »."""
    sons = {cle_sonore(mot): mot for mot in vocabulaire}
    connus = set(sons.values())
    return re.sub(r"[^\W\d_]{2,}", lambda m: m[0] if normaliser(m[0]) in connus else sons.get(cle_sonore(m[0]), m[0]), texte)


def entendu(motif: re.Pattern[str], texte: str, vocabulaire: Iterable[str]) -> re.Match[str] | None:
    """`motif`, dans le texte tel qu'il est écrit, puis tel qu'il s'entend. Pour proposer un outil ou une consigne, jamais pour agir."""
    return motif.search(texte) or motif.search(bien_ecrit(texte, vocabulaire))
