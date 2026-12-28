"""Contrôler les dates d’une annonce sur les événements du tour, avant de la montrer."""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date
from html import unescape

from .civil_time import _JOURS, _MOIS
from .memory_cards import normaliser

_MOIS_LUS = {normaliser(forme): n for n, mois in enumerate(_MOIS, 1) for forme in (mois, mois[:4], mois[:3])}
# « juin » et « juillet » ont les trois mêmes premières lettres.
_MOIS_LUS.pop("jui")
_SEMAINE = "|".join(_JOURS)
_QUANTIEME = r"\d{1,2}(?:er)?"
# Le premier jour peut partager le mois du second, comme dans « du 8 au 17 janvier ».
_DATE = re.compile(
    rf"(?<![\w/])(?:(?P<jour1>{_SEMAINE})\s+)?"
    rf"(?:(?P<debut>{_QUANTIEME})\s*(?:au|et|[-–])\s*(?:(?P<jour2>{_SEMAINE})\s+)?)?"
    rf"(?:(?P<iso>\d{{4}})-(?P<mois_iso>\d{{2}})-(?P<j_iso>\d{{2}})"
    rf"|(?P<jj>{_QUANTIEME})\s+(?P<mois>{'|'.join(_MOIS_LUS)})\.?(?:\s+(?P<an>\d{{4}}))?"
    r"|(?P<j>\d{1,2})(?P<sep>[./-])(?P<m>\d{1,2})(?:(?P=sep)(?P<a>\d{4}|\d{2}))?"
    rf"|(?P<court>(?(jour1){_QUANTIEME}|(?!)))(?!\s*h\b))(?!\w)"
)


@dataclass(frozen=True)
class _Mention:
    jour: int
    mois: int | None
    annee: int | None
    semaine: str | None

    def correspond(self, source: _Mention) -> bool:
        return (self.jour == source.jour and (self.mois is None or self.mois == source.mois)
                and (not self.annee or self.annee == source.annee)
                and (not self.semaine or self.semaine == source.semaine))


def _dates(texte: str) -> Iterator[_Mention]:
    texte = normaliser(texte).replace("*", "")
    for lu in _DATE.finditer(texte):
        if lu["court"]:
            yield _Mention(int(lu["court"].removesuffix("er")), None, None, lu["jour1"])
            continue
        an = lu["iso"] or lu["an"] or lu["a"]
        annee = int(an) + (2000 if len(an) == 2 else 0) if an else None
        mois = _MOIS_LUS[lu["mois"]] if lu["mois"] else int(lu["m"] or lu["mois_iso"])
        if lu["j"] and not an:
            # « 1/2 journée », « 9-17 h » et « 12.05 € » ne datent pas un message.
            if (not 1 <= mois <= 12 or lu["sep"] == "." or
                    (lu["sep"] == "/" and len(lu["j"]) == len(lu["m"]) == 1 and not lu["jour1"])):
                continue
        if lu["debut"]:
            yield _Mention(int(lu["debut"].removesuffix("er")), mois, annee, lu["jour1"])
        jour = int((lu["jj"] or lu["j"] or lu["j_iso"]).removesuffix("er"))
        yield _Mention(jour, mois, annee, lu["jour2"] if lu["debut"] else lu["jour1"])


def sans_source(texte: str, jours: set[date] | None, demande: str, *, html: bool = False) -> bool:
    """La fin des congés n’est pas une preuve du jour de reprise."""
    if html:
        texte = unescape(re.sub(r"<[^>]*>", "", texte))
    sources = [_Mention(j.day, j.month, j.year, _JOURS[j.weekday()]) for j in jours or ()]
    sources.extend(_dates(demande))
    return any(not any(mention.correspond(source) for source in sources) for mention in _dates(texte))


REPRENDRE = (
    "Une date du mail ne figure ni dans les événements lus ni dans la demande. "
    "Reprends tout de suite send_email avec les seules dates vérifiées. "
    "Ne déduis aucune date de réouverture de la fin des congés, même dans ta réponse."
)
