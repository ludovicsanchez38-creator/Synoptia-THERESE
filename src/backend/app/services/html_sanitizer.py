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


_CACHE = re.compile(
    r"display\s*:\s*none|visibility\s*:\s*hidden|(?:opacity|max-height)\s*:\s*0(?:\.0+)?(?:px|em|%)?\s*(?:;|!|$)", re.IGNORECASE)
_TAILLE = re.compile(r"font-size\s*:\s*(\d*\.?\d+)(rem|em|%|pt)?", re.IGNORECASE)


def _sans_ce_qui_est_cache(page: BeautifulSoup) -> None:
    """0.94 : un bloc invisible à l'ouverture du mail (« display:none ») portait une consigne que seul le modèle lisait.

    Une grille à « font-size:0 » dont les cases reprennent une vraie taille reste : beaucoup de lettres sont construites ainsi."""
    # Le seuil est en pixels. « 1em » garde la taille du parent, y compris si elle est nulle.
    tailles: dict[int, float] = {}
    for balise in page.find_all(True):
        parent = tailles.get(id(balise.parent), 16.0)
        if lue := _TAILLE.search(str(balise.get("style") or "")):
            facteur = {"rem": 16.0, "em": parent, "%": parent / 100, "pt": 4 / 3}.get((lue[2] or "").lower(), 1.0)
            tailles[id(balise)] = float(lue[1]) * facteur
        else:
            tailles[id(balise)] = parent

    for balise in page.find_all(True):
        if balise.decomposed:
            continue
        minuscule = tailles[id(balise)] < 2 and not any(tailles[id(b)] >= 2 for b in balise.find_all(True))
        if balise.has_attr("hidden") or minuscule or _CACHE.search(str(balise.get("style") or "")):
            balise.decompose()


def texte_lisible(simple: str | None, html: str | None) -> str:
    """Ce que la personne lit en ouvrant le mail. Un mail porte souvent deux textes, le simple et le mis en page : l'écran montre
    le second, le modèle lisait le premier, où n'importe quoi pouvait s'écrire."""
    simple = simple.strip() if isinstance(simple, str) else ""
    if not isinstance(html, str) or not html:
        return simple
    vu = texte_du_mail(html)

    def mots(texte: str) -> set[str]:
        return set(re.findall(r"[^\W_]{3,}", re.sub(r"\S*(?:://|www\.|@)\S*", " ", texte).casefold()))

    return vu if vu and (not simple or len(mots(simple) - mots(vu)) > 8) else simple


def texte_du_mail(html: str, *, separateur: str | None = None) -> str:
    """Lire le texte visible. Dans une grille, seule une case sépare deux valeurs.

    Hors tableau, Gmail et Outlook gardent leur découpage habituel. Dans un
    tableau, couper à chaque balise casserait les chiffres mis en gras en partie.
    """
    page = BeautifulSoup(html, "html.parser")
    _sans_ce_qui_est_cache(page)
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
