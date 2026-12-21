"""Marques écrites dans le contenu d'un document, reconnues par les générateurs."""

import re

#: 0.93 (décision du 17/12) : « le corrigé sur une page à part ». La marque
#: annoncée au modèle est `[saut de page]`, seule sur sa ligne. Les autres
#: formes sont celles que les modèles écrivent d'eux-mêmes ; elles
#: s'imprimaient en clair dans le document.
_SAUT_DE_PAGE_RE = re.compile(
    r"^\s*(?:[*_-]{0,3}\s*\[?\s*(?:saut de page|nouvelle page|page break|pagebreak)\s*\]?\s*[*_-]{0,3}"
    r"|\\(?:newpage|pagebreak|clearpage)"
    r"|<div[^>]*page-break[^>]*>\s*(?:</div>)?"
    r"|<!--\s*(?:page-?break|saut de page|newpage)\s*-->)\s*$",
    re.IGNORECASE,
)


def est_un_saut_de_page(ligne: str) -> bool:
    return bool(_SAUT_DE_PAGE_RE.match(ligne))


def positions_des_sauts(lignes: list[str]) -> set[int]:
    """Les sauts utiles : ni en tête, ni en fin, ni deux de suite (une page
    blanche n'est jamais ce qui est demandé)."""
    utiles: set[int] = set()
    contenu_depuis = False
    for rang, ligne in enumerate(lignes):
        if est_un_saut_de_page(ligne):
            suite = any(autre.strip() and not est_un_saut_de_page(autre) for autre in lignes[rang + 1:])
            if contenu_depuis and suite:
                utiles.add(rang)
                contenu_depuis = False
        elif ligne.strip():
            contenu_depuis = True
    return utiles
