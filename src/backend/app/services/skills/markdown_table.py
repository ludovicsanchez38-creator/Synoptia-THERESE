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


def page_a_coucher(contenu: str) -> bool:
    """« Le prévisionnel sur douze mois » : au-delà de huit colonnes, un tableau ne se lit plus sur une page en hauteur (0.94).
    Un long contrat qui en porte un de dix colonnes reste debout, le tableau s'y resserre."""
    traits = (cellules_markdown(ligne) for ligne in contenu.splitlines() if "|" in ligne and "---" in ligne)
    colonnes = max((len(t) for t in traits if all(re.fullmatch(r":?-{3,}:?", c) for c in t)), default=0)
    return colonnes > 12 or (colonnes > 8 and sum(len(ligne) for ligne in contenu.splitlines() if "|" not in ligne) < 3000)


_PIED_DE_TABLEAU_RE = re.compile(r"^[\s*_]*(?:(?:montant|prix)\s+)?(?:(?:sous-)?total|net|t\.?v\.?a|remise|acompte|solde|reste)\b", re.IGNORECASE)


def rang_complet(cellules: list[str], largeur: int) -> list[str]:
    """« | Total TTC | 1 543,20 € | » sous quatre colonnes : le montant va dans la dernière, pas sous « Quantité » (0.94)."""
    manque = largeur - len(cellules)
    if manque <= 0:
        return cellules
    if len(cellules) >= 2 and _PIED_DE_TABLEAU_RE.match(cellules[0]):
        return [cellules[0], *[""] * manque, *cellules[1:]]
    return [*cellules, *[""] * manque]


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
