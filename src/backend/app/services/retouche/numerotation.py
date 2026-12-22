"""Les numéros que Word calcule : « Article 2 », « 2.3 », « b) ».

Ils ne sont écrits nulle part dans le fichier. Sans eux, « supprime l'article 2.3 » laissait le
modèle compter les paragraphes, et la réponse à « que dit l'article 4 ? » se devinait.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

from docx.oxml.ns import qn


def _lettres(n: int) -> str:
    return chr(96 + (n - 1) % 26 + 1) * ((n - 1) // 26 + 1)


def _romain(n: int) -> str:
    rendu = ""
    for valeur, signe in ((1000, "m"), (900, "cm"), (500, "d"), (400, "cd"), (100, "c"), (90, "xc"), (50, "l"), (40, "xl"), (10, "x"), (9, "ix"), (5, "v"), (4, "iv"), (1, "i")):
        while n >= valeur:
            rendu, n = rendu + signe, n - valeur
    return rendu


_FORMES: dict[str, Callable[[int], str]] = {
    "decimal": str, "decimalZero": lambda n: f"{n:02d}", "lowerLetter": _lettres, "upperLetter": lambda n: _lettres(n).upper(),
    "lowerRoman": _romain, "upperRoman": lambda n: _romain(n).upper(),
}
_MOTIFS = {"decimal": r"\d{1,3}", "decimalZero": r"\d{2,3}", "lowerLetter": "[a-z]{1,2}", "upperLetter": "[A-Z]{1,2}", "lowerRoman": "[ivxl]{1,6}", "upperRoman": "[IVXL]{1,6}"}


def _valeur(element: Any, balise: str) -> str | None:
    trouve = element.find(qn(balise)) if element is not None else None
    return trouve.get(qn("w:val")) if trouve is not None else None


class Numerotation:
    """Suit les listes du document ; `marque` se demande pour chaque paragraphe, dans l'ordre."""

    def __init__(self, document: Any) -> None:
        self.niveaux: dict[str, dict[int, tuple[str, str, int]]] = {}
        self.liste_de: dict[str, str] = {}
        self.comptes: dict[str, dict[int, int]] = {}
        self.styles: dict[str, tuple[str | None, str | None, str | None]] = {}
        try:
            racine = document.part.numbering_part.element
        except (KeyError, NotImplementedError, AttributeError):
            return
        abstraites = {}
        for liste in racine.iterchildren(qn("w:abstractNum")):
            abstraites[liste.get(qn("w:abstractNumId"))] = {
                int(n.get(qn("w:ilvl"))): (_valeur(n, "w:numFmt") or "decimal", _valeur(n, "w:lvlText") or "", int(_valeur(n, "w:start") or 1))
                for n in liste.iterchildren(qn("w:lvl"))}
        for liste in racine.iterchildren(qn("w:num")):
            numero, abstraite = liste.get(qn("w:numId")), _valeur(liste, "w:abstractNumId") or ""
            niveaux = dict(abstraites.get(abstraite, {}))
            repris = False
            for reprise in liste.iterchildren(qn("w:lvlOverride")):
                rang, depart = int(reprise.get(qn("w:ilvl"))), _valeur(reprise, "w:startOverride")
                if depart is not None and rang in niveaux:
                    niveaux[rang] = (*niveaux[rang][:2], int(depart))
                    repris = True
            self.niveaux[numero] = niveaux
            # Deux listes d'un même modèle se suivent, sauf si la seconde reprend son compte.
            self.liste_de[numero] = f"{abstraite}/{numero}" if repris else abstraite
        for style in document.styles.element.iterchildren(qn("w:style")):
            liste = style.find(f"{qn('w:pPr')}/{qn('w:numPr')}")
            self.styles[style.get(qn("w:styleId"))] = (_valeur(liste, "w:numId"), _valeur(liste, "w:ilvl"), _valeur(style, "w:basedOn"))

    def _place(self, paragraphe: Any) -> tuple[str | None, int]:
        proprietes = paragraphe.find(qn("w:pPr"))
        liste = proprietes.find(qn("w:numPr")) if proprietes is not None else None
        numero, rang = _valeur(liste, "w:numId"), _valeur(liste, "w:ilvl")
        style = _valeur(proprietes, "w:pStyle")
        vus: set[str] = set()
        while style in self.styles and style not in vus and (numero is None or rang is None):
            vus.add(style)
            du_style, rang_du_style, parent = self.styles[style]
            if numero is None:
                numero = du_style
            if rang is None:
                rang = rang_du_style
            style = parent
        return numero, int(rang or 0)

    def marque(self, paragraphe: Any) -> str:
        """« Article 2 », « 2.3 », « b) » ; vide pour une puce ou un paragraphe sans numéro."""
        if not self.niveaux:
            return ""
        numero, rang = self._place(paragraphe)
        niveaux = self.niveaux.get(numero or "", {})
        if numero in (None, "0") or rang not in niveaux:
            return ""
        comptes = self.comptes.setdefault(self.liste_de[numero or ""], {})
        comptes[rang] = comptes.get(rang, niveaux[rang][2] - 1) + 1
        for plus_bas in [r for r in comptes if r > rang]:
            del comptes[plus_bas]
        genre, texte, _ = niveaux[rang]
        if genre not in _FORMES:
            return ""

        def ecrire(trouve: re.Match[str]) -> str:
            r = int(trouve[1]) - 1
            forme = _FORMES.get(niveaux.get(r, ("decimal", "", 1))[0], str)
            return str(forme(comptes.setdefault(r, niveaux.get(r, ("", "", 1))[2])))

        return re.sub(r"%(\d)", ecrire, texte).strip()

    def motifs(self, paragraphes: list[Any]) -> list[tuple[str, re.Pattern[str]]]:
        """La forme de chaque numéro du document : un article ajouté par le modèle porte le sien."""
        formes: dict[str, re.Pattern[str]] = {}
        for paragraphe in paragraphes:
            numero, rang = self._place(paragraphe)
            niveaux = self.niveaux.get(numero or "", {})
            if rang not in niveaux or niveaux[rang][0] not in _FORMES or not re.search(r"%\d", niveaux[rang][1]):
                continue
            morceaux = re.split(r"%(\d)", niveaux[rang][1].strip())
            motif = "".join(_MOTIFS.get(niveaux.get(int(x) - 1, ("decimal",))[0], r"\d{1,3}") if r % 2 else re.sub(r"(?:\\?\s)+", r"\\s*", re.escape(x))
                            for r, x in enumerate(morceaux))
            formes.setdefault(f"{numero}/{rang}", re.compile(rf"^\s*{motif}(?:\s*[.):—–-])?(?:\s+(?=\S)|$)", re.IGNORECASE if len(motif) > 12 else 0))
        return sorted(formes.items(), key=lambda x: -len(x[1].pattern))

    def forme(self, paragraphe: Any) -> str:
        numero, rang = self._place(paragraphe)
        return f"{numero}/{rang}"
