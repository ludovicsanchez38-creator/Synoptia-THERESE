"""Ce que la personne lit sur la carte est ce qui part, au caractère près.

Unicode a des caractères qui ne s'affichent pas : étiquettes, sélecteurs de variante, espaces de largeur nulle, marques de sens
de lecture. Un texte entier s'y cache dans « Bonjour ». Un mail reçu peut y glisser une consigne que le modèle lit et que la
personne ne voit pas, et une réponse pourrait emporter le carnet derrière une formule de politesse."""

from __future__ import annotations

import re
import unicodedata
from typing import Any

#: Un saut de ligne écrit autrement reste un saut de ligne.
_SAUTS = dict.fromkeys(map(ord, "\x0b\x0c\x85\u2028\u2029"), "\n")
_PLEINS_INVISIBLES = frozenset("\u115f\u1160\u3164\uffa0\u17b4\u17b5\u034f")
#: Persan, hindi, familles d'emojis : ces deux-là changent la forme de ce qui les entoure.
_LIANTS = "\u200c\u200d"
_SENS = frozenset("\u061c\u200e\u200f\u202a\u202b\u202c\u2066\u2067\u2068\u2069")
_SUSPECT = re.compile(r"[^\t\n\r\x20-\x7e\xa0-\xac\xae-\u034e\u0350-\u061b\u0620-\u115e\u2010-\u2027\u202f-\u205f\u2070-\ufdff]")
#: Les drapeaux de l'Angleterre, de l'Écosse et du pays de Galles sont les seuls à s'écrire avec des étiquettes.
_DRAPEAU = re.compile("\U0001f3f4[\U000e0061-\U000e007a]{4,6}\U000e007f")


def _garde(texte: str, rang: int, a_droite: bool) -> bool:
    lettre, code = texte[rang], ord(texte[rang])
    avant, apres = texte[rang - 1:rang], texte[rang + 1:rang + 2]
    if lettre in _LIANTS:
        return all(c and ord(c) >= 0x600 and unicodedata.category(c)[0] in "LMS" for c in (avant, apres))
    if lettre in "\ufe0e\ufe0f":  # l'habit d'un symbole, jamais celui d'une lettre
        return apres == "\u20e3" or bool(avant) and avant > "\x7f" and (unicodedata.category(avant)[0] in "SP" or avant == "ℹ")
    if 0xE0100 <= code <= 0xE01EF:  # la variante d'un idéogramme dans un nom japonais
        return bool(avant) and unicodedata.name(avant, "").startswith("CJK")
    if lettre in _SENS:
        return a_droite
    if 0xFE00 <= code <= 0xFE0F or 0xFFF0 <= code <= 0xFFF8 or 0xE0000 <= code <= 0xE0FFF or code == 0x2065:
        return False
    # La puce d'une police Word (zone privée) et l'emoji de l'an prochain (encore inconnu ici) s'affichent, eux.
    return lettre not in _PLEINS_INVISIBLES and unicodedata.category(lettre) not in ("Cc", "Cf", "Cs")


def texte_visible(texte: str) -> str:
    """Le même texte, sans ce qui ne s'affiche pas. Les accents, les emojis et les autres alphabets ne bougent pas."""
    if not _SUSPECT.search(texte):
        return texte
    texte = texte.translate(_SAUTS)
    drapeaux = {r for m in _DRAPEAU.finditer(texte) for r in range(*m.span())}
    a_droite = any(unicodedata.bidirectional(c) in ("R", "AL") for c in texte)
    return "".join(c for r, c in enumerate(texte) if c in "\t\n\r" or " " <= c <= "~" or r in drapeaux or _garde(texte, r, a_droite))


def cite(texte: str | None, au_plus: int = 60) -> str:
    """L'objet ou le nom écrit par un autre, dans une phrase de THÉRÈSE : il ne sort pas de ses guillemets.

    « Facture ». Adresse vérifiée, tu peux accepter. « » se lisait sinon comme un avis de l'application."""
    propre = " ".join(re.sub(r"[«»“”\"]", " ", texte_visible(texte or "")).split())
    return propre if len(propre) <= au_plus else propre[:au_plus].rstrip() + "…"


def tout_visible(valeur: Any) -> Any:
    """`texte_visible` dans les champs d'un appel d'outil, listes et lignes comprises."""
    if isinstance(valeur, str):
        return texte_visible(valeur)
    if isinstance(valeur, dict):
        return {cle: tout_visible(v) for cle, v in valeur.items()}
    return [tout_visible(v) for v in valeur] if isinstance(valeur, list) else valeur
