"""Contrôler les dates d’une annonce sur les événements du tour, avant de la montrer."""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date
from html import unescape

from .civil_time import _JOURS, _MOIS
from .contexte_execution import DatesAgenda
from .memory_cards import normaliser
from .tarifs import _en_lettres

_MOIS_LUS = {normaliser(forme): n for n, mois in enumerate(_MOIS, 1) for forme in (mois, mois[:4], mois[:3])}
# « juin » et « juillet » ont les trois mêmes premières lettres.
_MOIS_LUS.pop("jui")
_SEMAINE = "|".join(_JOURS)
_JOURS_ECRITS = {_en_lettres(n): n for n in range(2, 32)}
_JOURS_ECRITS["premier"] = 1
_EN_LETTRES = "|".join(sorted(_JOURS_ECRITS, key=len, reverse=True)).replace(" ", "[- ]")
_QUANTIEME = rf"(?:\d{{1,2}}(?:er)?|{_EN_LETTRES})"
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


def _jour(valeur: str) -> int:
    if valeur[0].isdigit():
        return int(valeur.removesuffix("er"))
    return _JOURS_ECRITS[valeur.replace("-", " ")]


def _date_courte(lu: re.Match[str], mois: int) -> bool:
    """Distinguer les jours sans année des prix, fractions et heures."""
    if not 1 <= mois <= 12:
        return False
    if lu["sep"] == "-":
        # Ni « 9-12 h » ni « 09:00-12:00 ».
        return not re.match(r"\s*(?:h\b|:\d)", lu.string[lu.end():])
    if lu["sep"] == "/" and (len(lu["j"]) == 2 or len(lu["m"]) == 2):
        return True
    # « Le 8/2 » ou « lundi 08.02 » ont un repère de date.
    # Les mêmes séparateurs seuls peuvent donner « 1/2 journée » ou « 12.05 € ».
    return bool(lu["jour1"] or lu["debut"] or re.search(r"\b(?:le|du|au)\s+$", lu.string[:lu.start()]))


def _dates(texte: str) -> Iterator[_Mention]:
    texte = normaliser(texte).replace("*", "")
    for lu in _DATE.finditer(texte):
        if lu["court"]:
            yield _Mention(_jour(lu["court"]), None, None, lu["jour1"])
            continue
        an = lu["iso"] or lu["an"] or lu["a"]
        annee = int(an) + (2000 if len(an) == 2 else 0) if an else None
        mois = _MOIS_LUS[lu["mois"]] if lu["mois"] else int(lu["m"] or lu["mois_iso"])
        if lu["j"] and not an and not _date_courte(lu, mois):
            continue
        if lu["debut"]:
            yield _Mention(_jour(lu["debut"]), mois, annee, lu["jour1"])
        jour = _jour(lu["jj"] or lu["j"] or lu["j_iso"])
        yield _Mention(jour, mois, annee, lu["jour2"] if lu["debut"] else lu["jour1"])


def dates_ecrites(texte: str, bornes: set[date]) -> set[date]:
    """Résoudre une mention sans année près de l’événement. Ne pas deviner un mois."""
    if not isinstance(texte, str) or not bornes:
        return set()
    jours: set[date] = set()
    for mention in _dates(texte):
        if not mention.mois:
            continue
        annee = min(bornes).year
        annees = [mention.annee] if mention.annee else [annee - 1, annee, annee + 1]
        candidats = []
        for an in annees:
            try:
                candidats.append(date(an, mention.mois, mention.jour))
            except ValueError:
                continue
        if candidats:
            jour = min(candidats, key=lambda j: min(abs(j - borne) for borne in bornes))
            if not mention.semaine or mention.semaine == _JOURS[jour.weekday()]:
                jours.add(jour)
    return jours


def _source(jour: date) -> _Mention:
    return _Mention(jour.day, jour.month, jour.year, _JOURS[jour.weekday()])


def sans_source(texte: str, jours: DatesAgenda | set[date] | None, demande: str, *, html: bool = False) -> bool:
    """La fin des congés n’est pas une preuve du jour de reprise."""
    if html:
        texte = unescape(re.sub(r"<[^>]*>", "", texte))
    annonces = list(_dates(texte))
    bornes = jours.bornes if isinstance(jours, DatesAgenda) else jours or set()
    sources = [_source(j) for j in bornes]
    if isinstance(jours, DatesAgenda):
        # Si le mail situe déjà l’événement, le titre d’un autre rendez-vous
        # ne peut pas lui attribuer une date supplémentaire.
        cites = {j for j in bornes if any(m.correspond(_source(j)) for m in annonces)}
        sources.extend(_source(j) for j, origine in jours.ecrites.items() if not cites or cites & origine)
    sources.extend(_dates(demande))
    return any(not any(mention.correspond(source) for source in sources) for mention in annonces)


REPRENDRE = (
    "Une date du mail ne figure ni dans les événements lus ni dans la demande. "
    "Reprends tout de suite send_email avec les seules dates vérifiées. "
    "Ne déduis aucune date de réouverture de la fin des congés, même dans ta réponse."
)
