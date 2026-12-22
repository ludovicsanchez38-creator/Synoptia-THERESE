"""0.93 (Plateau, passe 6) : « Livraison effectuée : ☐ » sortait avec un carré noir plein, comme si c'était fait.

Les polices de base d'un PDF n'ont que l'alphabet d'Europe de l'Ouest ; tout autre signe s'y imprime « ■ ».
Les cases, coches, flèches et comparaisons se prennent dans les deux polices de signes que tout lecteur PDF a ;
une lettre d'ailleurs (« Łukasz », « Çelik » passe, « Şahin » non) perd son accent plutôt que de devenir un carré."""

import re
import unicodedata

from reportlab.pdfbase import pdfmetrics

_DINGBATS = {"☐": "❏", "□": "❏", "▢": "❏", "☑": "✔", "✅": "✔", "✓": "✔", "✔": "✔", "☒": "✘", "❌": "✘", "✗": "✘", "✘": "✘", "✖": "✘", "★": "★", "⭐": "★",
             "☎": "☎", "📞": "☎", "✉": "✉", "📧": "✉", "■": "■", "▪": "■", "●": "●", "○": "❍", "◦": "❍", "▶": "➤", "►": "➤", "➤": "➤", "◆": "◆"}
_SYMBOLES = {**{c: c for c in "→←↑↓⇒≤≥≠≈∑√πα∞Ω∆"}, "➜": "→", "➔": "→", "➡": "→"}
_SIMPLES = {"\u202f": "\u00a0", "\u2009": "\u00a0", "\u2007": "\u00a0", "\u2011": "-", "\u2212": "-", "\u200b": "", "\ufe0f": "", "\ufe0e": "",
            "Ł": "L", "ł": "l", "Đ": "D", "đ": "d", "ı": "i", "Ħ": "H", "ħ": "h"}


def _connu(signe: str, police: str) -> bool:
    try:
        face = pdfmetrics.getFont(police).face
    except KeyError:
        face = None
    if glyphes := getattr(face, "charToGlyph", None):
        return ord(signe) in glyphes
    try:
        signe.encode("cp1252")
    except UnicodeEncodeError:
        return False
    return True


def signes_imprimables(texte: str, police: str = "Helvetica") -> str:
    """Le texte d'un `Paragraph`, déjà échappé, où chaque signe a de quoi s'imprimer."""

    def un(trouve: re.Match[str]) -> str:
        signe = trouve[0]
        if signe in _DINGBATS:
            return f'<font name="ZapfDingbats">{_DINGBATS[signe]}</font>'
        if signe in _SYMBOLES:
            return f'<font name="Symbol">{_SYMBOLES[signe]}</font>'
        if signe in _SIMPLES:
            return _SIMPLES[signe]
        if _connu(signe, police):
            return signe
        nu = "".join(c for c in unicodedata.normalize("NFKD", signe) if not unicodedata.combining(c))
        if nu and all(_connu(c, police) for c in nu):
            return nu
        # Un émoji ne dit rien de plus que son carré noir ; une autre écriture, si : elle reste visible.
        return "" if unicodedata.category(signe) in ("So", "Sk", "Cn") else signe

    return re.sub(r"[^\x00-\x7f\xa0-\xff]", un, texte)
