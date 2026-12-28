"""Marques écrites dans le contenu d'un document, reconnues par les générateurs."""

import re
import unicodedata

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


def meme_titre(du_contenu: str, du_fichier: str) -> bool:
    """« Conditions de dépôt-vente » et « Conditions de dépôt-vente - Atelier Fictif » : l'un reprend tous les mots de l'autre."""
    a, b = (set(re.findall(r"\w+", unicodedata.normalize("NFC", x).casefold())) for x in (du_contenu, du_fichier))
    return bool(a) and bool(b) and (a <= b or b <= a)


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


_COUPURE_DE_MONTANT_RE = re.compile(
    r"(?<=\d) (?=\d{3}(?!\d)|(?:€|%|k€|M€|°C|m²|m2|m³|m3|km|kg|cm|mm)(?!\w))|(?<=«) | (?=[?!»])")


def montants_insecables(texte: str) -> str:
    """Ni « 19 000 € » ni « ? » ne se coupent en fin de ligne."""
    return _COUPURE_DE_MONTANT_RE.sub("\u00a0", texte)


#: Trois tirets, étoiles ou soulignés séparent deux parties. Une longue ligne de
#: soulignés est une place pour écrire à la main (0.93, Plateau, passe 3) : prise
#: pour un séparateur, elle disparaissait et le bon à imprimer n'avait plus de lignes.
SEPARATEUR = r"(?:-{3,}|\*{3,}|_{3,7})"


_CASE_A_COCHER_RE = re.compile(r"(?m)^([ \t]*)[-*+][ \t]+\[([ xX]?)\][ \t]+(?=\S)")
#: « Compte rendu », puis « ===== » dessous : l'autre façon d'écrire un titre en Markdown.
_TITRE_SOULIGNE_RE = re.compile(r"(?m)^(?![ \t]*[|#>*+-])([^\n|]{2,120})\n={3,}[ \t]*$")


def rendre_les_lignes_a_remplir(texte: str) -> str:
    """« \\_\\_\\_\\_ », que certains modèles échappent, redevient une ligne à remplir, « - [ ] » une case à cocher (0.94)."""
    texte = _CASE_A_COCHER_RE.sub(lambda m: f"{m[1]}{'☑' if m[2].strip() else '☐'} ", texte)
    texte = _TITRE_SOULIGNE_RE.sub(r"# \1", texte)
    return re.sub(r"(?:\\_){3,}", lambda m: "_" * (len(m[0]) // 2), texte)
