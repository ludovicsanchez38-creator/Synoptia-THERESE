"""Sanitizer HTML pour signatures email et contenus utilisateur."""

import re

import nh3
from bs4 import BeautifulSoup
from bs4.element import NavigableString

ALLOWED_TAGS = {
    "p", "br", "a", "img", "strong", "em", "b", "i", "u", "span", "div",
    "table", "tr", "td", "th", "thead", "tbody",
    "ul", "ol", "li", "h1", "h2", "h3", "h4", "blockquote", "hr",
}
# Pas d'attribut `style` : nh3 ne filtre pas le CSS inline, ce qui laisserait
# passer background-image:url(http://...) (exfiltration réseau au rendu, contraire
# à la promesse « 100 % local ») et position:fixed (overlay). On ne garde que des
# attributs de présentation HTML inoffensifs, alignés sur la politique déjà
# appliquée aux emails reçus (sanitizeEmailHtml côté frontend, qui interdit style).
ALLOWED_ATTRIBUTES: dict[str, set[str]] = {
    "a": {"href", "title", "target"},
    "img": {"src", "alt", "width", "height"},
    "td": {"colspan", "rowspan"},
    "th": {"colspan", "rowspan"},
    "table": {"border", "cellpadding", "cellspacing"},
}


def sanitize_html(html: str) -> str:
    """Nettoie le HTML en ne gardant que les tags/attributs autorisés."""
    return nh3.clean(
        html,
        tags=ALLOWED_TAGS,
        attributes=ALLOWED_ATTRIBUTES,
        # rel=noopener noreferrer sur les liens (anti tab-nabbing / fuite referrer)
        link_rel="noopener noreferrer",
    )


def texte_du_mail(html: str, *, separateur: str | None = None) -> str:
    """Lire le texte visible. Dans une grille, seule une case sépare deux valeurs.

    Hors tableau, Gmail et Outlook gardent leur découpage habituel. Dans un
    tableau, couper à chaque balise casserait les chiffres mis en gras en partie.
    """
    page = BeautifulSoup(html, "html.parser")
    if separateur is not None and page.find(["td", "th"]) is None:
        return page.get_text(separator=separateur, strip=separateur == " ").strip()

    # Le retrait du HTML et les paragraphes dans une case ne doivent
    # pas isoler le montant de sa désignation.
    for fragment in page.find_all(string=re.compile(r"[\r\n\t]")):
        if fragment.find_parent("tr") and type(fragment) is NavigableString:
            fragment.replace_with(re.sub(r"[ \t\r\n]+", " ", fragment))
    for bloc in page.find_all(["p", "div", "li", "h1", "h2", "h3", "h4", "h5", "h6", "br"]):
        bloc.insert_after(" " if bloc.find_parent("tr") else "\n")
    for tableau in page.find_all("table"):
        tableau.insert_after("\n")
    for ligne in page.find_all("tr"):
        # Les fins de ligne et de case sont facultatives en HTML.
        ligne.insert_before("\n")
    for case in page.find_all(["td", "th"]):
        case.insert_before("\t")
    lignes = [ligne.strip() for ligne in page.get_text().splitlines()]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lignes)).strip()
