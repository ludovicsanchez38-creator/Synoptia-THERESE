"""Les dates d’une annonce à toute la clientèle : d’où viennent-elles ?

L’agenda lu, les mots de la personne et le calendrier les expliquent : « lundi » dit un mardi vaut « lundi 4 janvier 2027 ».
Celle que rien n’explique revient une fois au modèle, puis se lit sur la carte. Elle n’empêche pas d’écrire.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import date, timedelta
from html import unescape

from .civil_time import _JOURS, _MOIS
from .contexte_execution import DatesAgenda
from .memory_cards import normaliser
from .oreille import bien_ecrit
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
    rf"|(?P<court>(?(jour1){_QUANTIEME}|(?!)))(?!\s*(?:h|heures?)\b))(?!\w)"
)


@dataclass(frozen=True)
class _Mention:
    jour: int
    mois: int | None
    annee: int | None
    semaine: str | None

    def designe(self, jour: date) -> bool:
        """« Vendredi 15 janvier 2027 » précise « le 15 janvier », le calendrier le prouve. « Jeudi 15 janvier » non."""
        return (self.jour == jour.day and self.mois in (None, jour.month) and self.annee in (None, jour.year)
                and self.semaine in (None, _JOURS[jour.weekday()]))

    def en_clair(self) -> str:
        quantieme = "1er" if self.jour == 1 else str(self.jour)
        return " ".join(filter(None, (self.semaine, quantieme, _MOIS[self.mois - 1] if self.mois else None, str(self.annee) if self.annee else None)))


def _jour(valeur: str) -> int:
    if valeur[0].isdigit():
        return int(valeur.removesuffix("er"))
    return _JOURS_ECRITS[valeur.replace("-", " ")]


def _date_en_chiffres(lu: re.Match[str]) -> bool:
    """« Le 8/2 », « 04/01 », « du 11-01-2027 ». Ni « 8-12 ans », ni « 2-3 semaines », ni « 24/7 », ni « 06.12.34.56.78 »."""
    avant, apres = lu.string[:lu.start("j")], lu.string[lu.end():]
    if not (1 <= int(lu["m"]) <= 12 and 1 <= int(lu["j"]) <= 31):
        return False
    # « 18/01-31/01 » : le tiret relie deux dates.
    suivi = re.match(r"[./-]?\d|\s*(?:h\b|:\d)", apres) and not re.match(r"-\d\d/\d\d\b", apres)
    if suivi or (re.search(r"\d\s?[./-]$", avant) and not re.search(r"\b\d\d/\d\d-$", avant)):
        return False  # Un numéro de téléphone, des horaires.
    # Deux chiffres de chaque côté d'une barre s'écrivent pour une date. Sinon il faut un repère : « 1/2 », « 8-12 » disent aussi un prix, un âge, une cote.
    entier = re.fullmatch(r"\d\d/\d\d", lu.string[lu.start("j"):lu.end("m")])
    return bool(entier or lu["a"] or lu["jour1"] or lu["debut"] or re.search(r"\b(?:le|du|au)\s+$", avant))


def _dates(texte: str) -> Iterator[_Mention]:
    texte = normaliser(texte).replace("*", "")
    # Les traits d'union d'un quantième écrit en lettres ne séparent pas deux dates.
    texte = re.sub(rf"\b(?:{_EN_LETTRES})\b", lambda m: m[0].replace("-", " "), texte)
    for lu in _DATE.finditer(texte):
        if lu["court"]:
            yield _Mention(_jour(lu["court"]), None, None, lu["jour1"])
            continue
        an = lu["iso"] or lu["an"] or lu["a"]
        annee = int(an) + (2000 if len(an) == 2 else 0) if an else None
        mois = _MOIS_LUS[lu["mois"]] if lu["mois"] else int(lu["m"] or lu["mois_iso"])
        if lu["j"] and not _date_en_chiffres(lu):
            continue
        jour = _jour(lu["jj"] or lu["j"] or lu["j_iso"])
        if lu["debut"]:
            debut = _jour(lu["debut"])
            # « Du 24 au 2 janvier » commence en décembre.
            recul = debut > jour
            yield _Mention(debut, (mois - 1 or 12) if recul else mois, annee - 1 if recul and annee and mois == 1 else annee, lu["jour1"])
        yield _Mention(jour, mois, annee, lu["jour2"] if lu["debut"] else lu["jour1"])


def periode_dite(demande: str, premier: date, dernier: date) -> bool:
    """Les deux bornes de « du 8 au 12 mars », sans autre date concurrente."""
    texte = " ".join(normaliser(demande).split())
    if not re.search(rf"\bdu (?:(?:{_SEMAINE}) )?0?{premier.day}(?:er)?\b[^,;!?]{{0,26}} au (?:(?:{_SEMAINE}) )?0?{dernier.day}(?:er)?\b", texte):
        return False
    mentions = list(_dates(texte))
    return len(mentions) == 2 and mentions[0].designe(premier) and mentions[1].designe(dernier)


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


def _jours_nommes(texte: str, lundi: int, semaines: Iterable[int]) -> set[int]:
    """« Lundi » est le premier qui vient, ou celui de cette semaine. Une semaine de plus se dit : « en huit », « d'après », « dans
    deux semaines ». Sans quoi « on rouvre lundi » annonçait à toute la clientèle le lundi suivant, sans un mot sur la carte.
    En jours depuis aujourd'hui ; `lundi`, celui de cette semaine."""
    vus: set[int] = set()
    for lu in re.finditer(rf"(?P<avant>\b(?:tous les|toutes les|chaque|les|premier|deuxieme|second|troisieme|dernier|\de(?:r|me)?) )?\b(?P<nom>{_SEMAINE})(?P<s>s?)\b"
                          r"(?P<apres> (?:en (?:huit|quinze)|prochain|suivant|d.apres))?", texte):
        rang = _JOURS.index(lu["nom"])
        ici = lundi + rang
        premier = ici if ici > 0 else ici + 7
        # « De lundi à vendredi » : le vendredi qui suit ce lundi, même si un autre vient avant.
        jours = {ici, premier} | {min(j for j in range(vu + 1, vu + 8) if (j - rang - lundi) % 7 == 0) for vu in vus}
        jours |= {ici + 7 * n for n in semaines}
        apres = (lu["apres"] or "").strip()
        if apres and (apres != "prochain" or premier < lundi + 7):
            jours |= {premier + 7} | ({premier + 14} if apres.endswith("quinze") else set())
        if lu["avant"] or lu["s"]:
            # « Le premier lundi de mars » se dit parfois un an d'avance.
            jours |= set(range(premier, premier + (371 if re.match(r"premier|deuxieme|second|troisieme|dernier|\d", lu["avant"] or "") else 63), 7))
        vus |= jours
    return vus


def _dits(demande: str, aujourd_hui: date) -> Iterator[date]:
    """Les jours que désignent les mots de la personne, écrits en entier ou non."""
    for mention in _dates(demande):
        # Une année, pas deux : « le 15 janvier » dit en décembre ne désigne pas celui de l’année d’après.
        proches = (aujourd_hui + timedelta(days=n) for n in range(-30, 335))
        yield from (j for j in proches if mention.designe(j)) if mention.annee is None else (
            [jour] if (jour := _jour_exact(mention)) else [])
    texte = " ".join(normaliser(demande).replace("-", " ").split())
    texte = bien_ecrit(texte, ("demain",))

    def dans(*jours: int) -> Iterator[date]:
        return (aujourd_hui + timedelta(days=n) for n in jours)

    lundi = -aujourd_hui.weekday()
    for motif, jours in (
        (r"aujourd.?hui|ce (?:matin|soir|midi)|cet apres midi", (0,)), (r"(?<!apres )demain(?! en huit)", (1,)), (r"apres demain", (2,)),
        (r"demain en huit", (8,)),
        (r"cette semaine", range(lundi, lundi + 7)), (r"semaine prochaine", range(lundi + 7, lundi + 14)),
        (r"week ?end", (lundi + 5, lundi + 6, lundi + 12, lundi + 13)), (r"fin de semaine", (*range(lundi + 3, lundi + 7), *range(lundi + 10, lundi + 14))),
    ):
        if re.search(rf"\b(?:{motif})\b", texte):
            yield from dans(*jours)
    delais = [(int(nombre) if nombre.isdigit() else {"un": 1, "une": 1}.get(nombre) or _JOURS_ECRITS[nombre], unite) for nombre, unite in
              re.findall(r"\bdans (\d{1,3}|une?|deux|trois|quatre|huit|dix|quinze) (jour|semaine)s?\b", texte)]
    yield from dans(*_jours_nommes(texte, lundi, [combien for combien, unite in delais if unite == "semaine"]))
    yield from dans(*(combien * (7 if unite == "semaine" else 1) for combien, unite in delais))
    # « Dans huit jours » est dans une semaine, « dans quinze jours » dans deux, le même jour.
    yield from dans(*(combien - 1 for combien, unite in delais if unite == "jour" and combien in (8, 15)))
    suivi = "|".join(_MOIS_LUS)
    # « Les 5, 12 et 19 janvier » : toute la liste porte le mois du dernier.
    for liste, mois in re.findall(rf"\b((?:\d{{1,2}}(?:er)? ?(?:,|et|puis|ou) ?(?:le |les )?)+)\d{{1,2}}(?:er)? ({suivi})\b", texte):
        for numero in re.findall(r"\d{1,2}", liste):
            yield from (j for j in dans(*range(-30, 335)) if (j.day, j.month) == (int(numero), _MOIS_LUS[mois]))
    # « Je ferme le 15 », sans mois : le prochain 15.
    # Dans « du 8 au 17 avril », le 8 a déjà reçu le mois du 17.
    texte = _DATE.sub(lambda m: "#" if m["debut"] and m["mois"] else m[0], texte)
    for quantieme in re.findall(rf"\b(?:le|du|au) (premier|\d{{1,2}})(?:er)?\b(?! ?(?:h\b|heures?|euros?|€|%|ans|[./-]?\d|(?:{suivi})\b))", texte):
        numero = _jour(quantieme)
        yield from [j for j in dans(*range(0, 62)) if j.day == numero][:1]


def jours_dits(demande: str, aujourd_hui: date) -> set[date]:
    """Les jours que la personne a désignés. Vide quand elle n'en a dit aucun."""
    return set(_dits(demande, aujourd_hui))


def _jour_exact(mention: _Mention) -> date | None:
    try:
        jour = date(mention.annee or 1, mention.mois or 0, mention.jour)
    except ValueError:
        return None
    return jour if mention.designe(jour) else None


def a_verifier(
    texte: str, jours: DatesAgenda | set[date] | None, demandes: str | Iterable[str], *, html: bool = False, aujourd_hui: date | None = None,
) -> list[str]:
    """Les dates du mail que ni l’agenda lu, ni la personne, ni le calendrier n’expliquent.

    La fin des congés n’est pas une preuve du jour de reprise."""
    if html:
        texte = unescape(re.sub(r"<[^>]*>", "", texte))
    annonces = list(_dates(texte))
    if not annonces:
        return []
    jour_meme = aujourd_hui or date.today()
    bornes = jours.bornes if isinstance(jours, DatesAgenda) else jours or set()
    sources = {jour_meme, *bornes}  # « Manosque, le 28 décembre » : le jour où le mail s’écrit.
    if isinstance(jours, DatesAgenda):
        # Si le mail situe déjà l’événement, le titre d’un autre rendez-vous
        # ne peut pas lui attribuer une date supplémentaire.
        cites = {j for j in bornes if any(m.designe(j) for m in annonces)}
        sources.update(j for j, origine in jours.ecrites.items() if not cites or cites & origine)
    for demande in (demandes,) if isinstance(demandes, str) else demandes:
        sources.update(_dits(demande, jour_meme))
    return list(dict.fromkeys(m.en_clair() for m in annonces if not any(m.designe(j) for j in sources)))


def sans_source(texte: str, jours: DatesAgenda | set[date] | None, demandes: str | Iterable[str], *, html: bool = False) -> bool:
    return bool(a_verifier(texte, jours, demandes, html=html))


MARQUE = "DATE À VÉRIFIER"


def pour_le_modele(doutes: list[str], *, agenda_lu: bool = True) -> str:
    d_ou = ("Ni l’agenda lu ni la personne ne la donnent, aucune carte n’est encore posée. Rappelle tout de suite send_email" if agenda_lu else
            "La personne ne la donne pas et l’agenda n’a pas été lu pour ce mail, aucune carte n’est encore posée. "
            "Si elle vient de l’agenda, relis-le avec list_calendar_events. Puis rappelle send_email")
    return (f"{MARQUE} : {', '.join(doutes)}. {d_ou} : sans cette date si personne ne l’a dite, telle quelle si tu l’as bien lue. "
            "Ne déduis aucune date de réouverture de la fin des congés, même dans ta réponse.")


def pour_la_carte(doutes: list[str], *, agenda_lu: bool = True) -> str:
    """La carte ne dit que ce qui a été fait : « ni dans ton agenda » seulement s'il vient d'être lu."""
    ou = "ni dans ton agenda ni dans ta demande" if agenda_lu else "pas dans ta demande, et je n’ai pas regardé ton agenda"
    return f"À vérifier avant d’envoyer : {', '.join(doutes)}. Je ne {'les' if len(doutes) > 1 else 'la'} trouve {ou}."
