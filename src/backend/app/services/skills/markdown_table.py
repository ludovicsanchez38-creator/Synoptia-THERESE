"""Découpage des lignes de tableau Markdown pour les documents générés."""

import re


def cellules_markdown(ligne: str) -> list[str]:
    """Garde les cellules vides et les barres échappées, avec ou sans bordures."""
    ligne = ligne.strip().removeprefix("|")
    if ligne.endswith("|") and not ligne.endswith(r"\|"):
        ligne = ligne[:-1]
    return [cellule.strip().replace(r"\|", "|") for cellule in re.split(r"(?<!\\)\|", ligne)]
