"""Découpage des lignes de tableau Markdown pour les documents générés."""

import re

_RETOUR_RE = re.compile(r"\s*<br\s*/?>\s*", re.IGNORECASE)


def cellules_markdown(ligne: str) -> list[str]:
    """Garde les cellules vides et les barres échappées, avec ou sans bordures.

    « <br> » est la seule façon d'écrire deux lignes dans une case en Markdown :
    il devient un retour à la ligne, jamais un texte à imprimer."""
    ligne = ligne.strip().removeprefix("|")
    if ligne.endswith("|") and not ligne.endswith(r"\|"):
        ligne = ligne[:-1]
    return [_RETOUR_RE.sub("\n", cellule.strip()).strip().replace(r"\|", "|") for cellule in re.split(r"(?<!\\)\|", ligne)]


#: En tête de ligne, la balise n'ouvre aucune ligne nouvelle : elle reste ce que la personne a écrit.
_RETOUR_APRES_UN_TEXTE_RE = re.compile(r"(?<=\S)\s*<br\s*/?>\s*", re.IGNORECASE)
_PUCE_OU_TITRE_RE = re.compile(r"\s*(?:[-*+•]|\d+[.)]|#{1,6})\s")


def sans_balises_de_retour(contenu: str) -> str:
    """Hors d'un tableau, « <br> » passe à la ligne ; dans une puce ou un titre, il se lit comme une espace."""
    if "<br" not in contenu.casefold():
        return contenu
    return "\n".join(
        ligne if "|" in ligne else _RETOUR_APRES_UN_TEXTE_RE.sub(" " if _PUCE_OU_TITRE_RE.match(ligne) else "\n", ligne)
        for ligne in contenu.split("\n"))
