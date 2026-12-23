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


#: « é » tout seul, « jé », « lé », « dé », « ké » : une seule lettre et un é. Le français n'écrit ainsi que « né », « dé » et « thé ».
_AU_SON_RE = re.compile(r"(?<![\w'’-])(?:é|[cdfjklmsv]é|k(?:e|i|el|an|oi|on|onb\w+)|koi|sa fé)(?![\w'’-])", re.IGNORECASE)

NOTE_AU_SON = """
## Ce message est écrit au son
Avant d'agir, relis-le à voix haute et récris-le pour toi en français correct, mot par mot, sans en laisser un de côté.
- « lé », « dé », « mé » sont des pluriels : les, des, mes. « é » vaut et, est ou ai ; « on » vaut on ou ont ; « a » vaut a ou à. Une liaison se colle au mot : « dé zami » = des amis.
- Un mot que tu ne reconnais pas a la bonne prononciation et la mauvaise orthographe : cherche tous les mots qui sonnent pareil (« kour » : cour, cours, court) et garde celui qui va avec la phrase et le métier de la personne, même s'il est rare. Vérifie-le en le prononçant : les mêmes sons, dans le même ordre (« ch » reste « ch », « k » reste « k »). Un mot qui sonne autrement est faux.
- Dans le mail, le rappel ou le document, écris le mot juste, et n'en remplace aucun par autre chose.
- Encore un doute ? Agis avec la lecture la plus probable et dis-la en une phrase."""


def note_de_lecture(messages: Iterable[str]) -> str:
    """La consigne de lecture, si la personne écrit comme elle parle. Elle ne change ni un mot ni un geste : elle demande au modèle de relire."""
    return NOTE_AU_SON if any(_AU_SON_RE.search(m or "") for m in messages) else ""
