"""Un nombre comme Excel le montre : code postal, téléphone, SIRET, heure, durée."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from datetime import datetime, time, timedelta
from typing import Any

from openpyxl.utils import range_boundaries

#: « 0 », « # », un texte entre guillemets, un signe échappé, un espace, un point entre guillemets.
_JETON_RE = re.compile(r'(?P<chiffres>[0#]+)|"(?P<texte>[^"]*)"|\\(?P<signe>.)|(?P<libre>[ \u00a0\u202f/-])')
_HEURE_RE = re.compile(r"^(?P<h>\d{1,4})\s?(?:[:h]|\sh\s)\s?(?P<m>[0-5]\d)(?:[:m](?P<s>[0-5]\d))?$|^(?P<seule>\d{1,3})\s?h$")


def masque_de_chiffres(valeur: Any, format_: str | None) -> str | None:
    """« 4100 » au format « 00000 » -> « 04100 » ; « 492003333 » au format « 0# ## ## ## ## » -> « 04 92 00 33 33 ».
    None quand le format est celui d'un nombre ordinaire."""
    if not format_ or isinstance(valeur, bool) or not isinstance(valeur, int | float) or float(valeur) != int(valeur):
        return None
    jetons, place = [], 0
    while place < len(format_):
        trouve = _JETON_RE.match(format_, place)
        if trouve is None:
            return None
        jetons.append((trouve["chiffres"], trouve["texte"] or trouve["signe"] or trouve["libre"] or ""))
        place = trouve.end()
    groupes = [c for c, _ in jetons if c]
    coupes = sum(bool(c) for c, _ in jetons) > 1
    if not groupes or (not coupes and not re.fullmatch(r"0{2,}", groupes[0])) or any(re.search(r"\w|€|%", x) for _, x in jetons):
        return None
    chiffres = str(abs(int(valeur)))
    minimum = sum(len(c) for c in groupes) - next((r for r, x in enumerate("".join(groupes)) if x == "0"), 0)
    chiffres = chiffres.zfill(minimum)
    ecrit: list[str] = []
    for groupe, texte in reversed(jetons):
        if not groupe:
            ecrit.append(texte if chiffres else "")
            continue
        premier = groupe is jetons[next(r for r, (c, _) in enumerate(jetons) if c)][0]
        nombre = len(chiffres) if premier else len(groupe)
        ecrit.append(chiffres[-nombre:] if nombre else "")
        chiffres = chiffres[:-nombre] if nombre else chiffres
    return ("-" if valeur < 0 else "") + "".join(reversed(ecrit)).strip()


def est_une_heure(format_: str | None) -> bool:
    lu = re.sub(r'"[^"]*"|\\.', "", format_ or "")
    return bool(re.search(r"\[?h+\]?", lu, re.IGNORECASE)) and not re.search(r"[yad]", lu, re.IGNORECASE)


def heure_affichee(valeur: Any) -> str | None:
    """« 08:00 », ou « 80:00 » pour une durée de plus d'un jour ; None si ce n'est pas une heure."""
    if isinstance(valeur, datetime) or not isinstance(valeur, time | timedelta):
        return None
    secondes = round(valeur.total_seconds()) if isinstance(valeur, timedelta) else valeur.hour * 3600 + valeur.minute * 60 + valeur.second
    signe, secondes = "-" if secondes < 0 else "", abs(secondes)
    return f"{signe}{secondes // 3600:02d}:{secondes // 60 % 60:02d}" + (f":{secondes % 60:02d}" if secondes % 60 else "")


def lire_une_heure(texte: str) -> time | timedelta | None:
    """« 8 h 30 », « 08:30:00 » -> 8 h 30 ; « 80:00 » -> une durée."""
    trouve = _HEURE_RE.match(texte.strip().casefold())
    if trouve is None:
        return None
    heures, minutes, secondes = int(trouve["h"] or trouve["seule"]), int(trouve["m"] or 0), int(trouve["s"] or 0)
    return time(heures, minutes, secondes) if heures < 24 else timedelta(hours=heures, minutes=minutes, seconds=secondes)


def en_jours(valeur: time | timedelta) -> float:
    """La fraction de jour que le tableur garde."""
    duree = valeur if isinstance(valeur, timedelta) else timedelta(hours=valeur.hour, minutes=valeur.minute, seconds=valeur.second)
    return duree / timedelta(days=1)


def cases_repetees(fusions: Iterable[str], lire: Callable[[int, int], Any]) -> dict[tuple[int, int], tuple[int, int]]:
    """« Congés », sur une case qui couvre lundi à vendredi : chacun de ces jours se lit « Congés ».

    Seulement sous un en-tête qui distingue ces colonnes (les jours, les mois). Une case élargie
    pour faire de la place, dans un formulaire, ne se répète pas. Rend, pour chaque case couverte,
    celle qui porte le texte."""
    par_ligne: dict[int, list[tuple[int, int]]] = {}
    for fusion in fusions:
        c1, l1, c2, l2 = range_boundaries(fusion)
        if l1 == l2 and 0 < c2 - c1 < 60:
            par_ligne.setdefault(l1, []).append((c1, c2))
    couvertes: dict[tuple[int, int], tuple[int, int]] = {}
    for ligne, plages in par_ligne.items():
        for a, b in plages:
            for dessus in range(ligne - 1, max(0, ligne - 60), -1):
                titres = [lire(dessus, c) for c in range(a, b + 1)]
                if all(x not in (None, "") for x in titres):
                    if len({str(x) for x in titres}) == len(titres):
                        couvertes |= {(ligne, c): (ligne, a) for c in range(a + 1, b + 1)}
                        break
    return couvertes
