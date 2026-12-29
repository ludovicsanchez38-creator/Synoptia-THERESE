"""Lire un mot comme il s'entend : « konbien », « rouje », « tonelier » (0.93, Plateau, passe 9).

Un dirigeant pressé écrit avec des fautes, et la dictée en ajoute. Le modèle les lit sans peine ; le moteur, qui cherche des mots
entiers, passait à côté. Rien ici ne décide de ce que veut la personne : on rapproche un mot d'un autre qui sonne pareil."""

from __future__ import annotations

import copy
import re
from collections.abc import Iterable
from difflib import SequenceMatcher
from typing import Any

from app.services.memory_cards import normaliser

#: L'ordre des règles compte : un groupe de lettres passe avant ses lettres.
_SONS = (
    (r"eaux?|aux?", "o"), (r"ph", "f"), (r"ch", "C"), (r"qu|q|ck", "k"), (r"c(?=[eiy])", "s"), (r"c", "k"), (r"gu(?=[eiy])", "G"), (r"g(?=[eiy])", "j"),
    (r"m(?=[bp])", "n"), (r"(?:ai|ei)n(?![aeiouyn])", "in"), (r"h", ""), (r"y", "i"), (r"xs|ks", "x"), (r"ai|ei", "e"), (r"(?:er|ez|et|es|ee|ees)$", "e"), (r"(\w)\1+", r"\1"), (r"[stdxpz]+$", ""), (r"e$", ""),
)


def cle_sonore(mot: str) -> str:
    """Comment ce mot s'entend, à peu près : « tonnelier », « tonelier » et « tonellié » ont la même clé."""
    lu = normaliser(mot)
    for motif, son in _SONS:
        lu = re.sub(motif, son, lu)
    return lu


def bien_ecrit(texte: str, vocabulaire: Iterable[str]) -> str:
    """Le même texte, où un mot de même son qu'un mot du vocabulaire en prend l'orthographe : « konbien de comande » -> « combien de commande »."""
    sons = {cle_sonore(mot): mot for mot in vocabulaire}
    connus = set(sons.values())
    return re.sub(r"[^\W\d_]{2,}", lambda m: m[0] if normaliser(m[0]) in connus else sons.get(cle_sonore(m[0]), m[0]), texte)


def entendu(motif: re.Pattern[str], texte: str, vocabulaire: Iterable[str]) -> re.Match[str] | None:
    """`motif`, dans le texte tel qu'il est écrit, puis tel qu'il s'entend. Pour proposer un outil ou une consigne, jamais pour agir."""
    return motif.search(texte) or motif.search(bien_ecrit(texte, vocabulaire))


#: « é » tout seul, « jé », « lé », « dé », « ké » : une seule lettre et un é. Le français n'écrit ainsi que « né », « dé » et « thé ».
_AU_SON_RE = re.compile(r"(?<![\w'’-])(?:é|[cdfjklmsv]é|k(?:e|i|el|an|oi|on|onb\w+)|koi|sa fé)(?![\w'’-])", re.IGNORECASE)

NOTE_AU_SON = """
## Ce message est écrit au son
Avant d'agir, relis-le à voix haute et récris-le pour toi en français correct, mot par mot, sans en laisser un de côté.
- Devant un nom, « lé », « dé », « mé », « sé » sont des pluriels (les, des, mes, ses ou ces). Conserve le pluriel dans ta lecture et applique la demande à toutes les lignes concernées, y compris celles déjà présentes. Selon la phrase, « sé » peut aussi vouloir dire « c'est » et « mé » vouloir dire « mets ».
- « é » vaut et, est ou ai. « on » vaut on ou ont. « a » vaut a ou à. Une liaison se colle au mot comme dans « dé zami » (des amis).
- Un mot que tu ne reconnais pas a la bonne prononciation et la mauvaise orthographe : cherche tous les mots qui sonnent pareil (« kour » : cour, cours, court) et garde celui qui va avec la phrase et le métier de la personne, même s'il est rare. C'est presque toujours un mot courant ou un mot du métier, pas le nom de quelqu'un. Vérifie-le en le prononçant : les mêmes sons, dans le même ordre (« ch » reste « ch », « oi » diffère de « io », « on » et « om » peuvent finir un mot de même son). Un mot qui sonne autrement est faux.
- Dans le mail, le rappel ou le document, écris le mot juste, et n'en remplace aucun par autre chose.
- Encore un doute ? Agis avec la lecture la plus probable et dis-la en une phrase."""


def _sans_adresse_ni_piece(message: str) -> str:
    return re.sub(r"\S+@\S+|\[Fichiers joints:[^\]]*\]", " ", message)


def _indice_de_couleur(message: str) -> str:
    """Avant même le choix d'un outil, proposer les homophones de la palette.

    Ne jamais corriger le texte à la place du modèle : « verre » peut très
    bien désigner la matière. Seuls des noms du catalogue entrent dans la note.
    """
    from .style_document import COULEURS

    texte = _sans_adresse_ni_piece(message)
    mots = {normaliser(m) for m in re.findall(r"\b[^\W\d_]{3,30}\b", texte)}
    sons = {cle_sonore(m) for m in mots if m not in COULEURS}
    if not sons:
        return ""
    proches = [c for c in COULEURS if " " not in c and c not in mots and cle_sonore(c) in sons]
    if not proches:
        return ""
    return ("\nSur le document, vérifie aussi cette lecture possible à l’oreille : "
            + ", ".join(proches[:4]) + ". Si la personne veut voir le résultat, propose la retouche avec generate_document. "
            "Ne change rien si elle parle d’autre chose.")


def note_de_lecture(messages: Iterable[str], *, document: bool = False) -> str:
    """La dictée reste utile au tour suivant. La couleur possible ne vaut que pour la demande en cours."""
    suite = iter(messages)
    dernier = next(suite, "") or ""
    if _AU_SON_RE.search(dernier):
        return NOTE_AU_SON + (_indice_de_couleur(dernier) if document else "")
    return NOTE_AU_SON if any(_AU_SON_RE.search(m or "") for m in suite) else ""


# --- La lecture, contrôlée au son -----------------------------------------------------------------------------------------------------
# « Demande si ya dé goché » : prié de relire, le modèle répondait encore « des gâteaux » une fois sur deux. Il écrit donc sa lecture dans un champ, et le
# moteur vérifie que chaque mot de la personne y a un mot de même son. Sinon l'appel lui revient, une fois, avec le mot en cause.

CLE_LECTURE = "lecture"
MARQUE_LECTURE = "LECTURE À REVOIR"
_OUTILS_LUS = frozenset({"send_email", "programmer", "create_task", "generate_document"})
_CHAMP_LECTURE = {"type": "string", "description": "Son dernier message récrit en entier, mot pour mot, en français correct. À remplir en premier : le reste s'en sert."}


def avec_la_lecture(outils: list[dict[str, Any]], message: str) -> list[dict[str, Any]]:
    """Les outils qui écrivent demandent d'abord la lecture, pour ce message seulement."""
    if not note_de_lecture([message]):
        return outils
    rendus = []
    for outil in outils:
        fonction = outil.get("function") or {}
        if fonction.get("name") in _OUTILS_LUS:
            parametres = copy.deepcopy(fonction.get("parameters") or {})
            parametres["properties"] = {CLE_LECTURE: _CHAMP_LECTURE, **(parametres.get("properties") or {})}
            parametres["required"] = [CLE_LECTURE, *(parametres.get("required") or [])]
            outil = {**outil, "function": {**fonction, "parameters": parametres}}
        rendus.append(outil)
    return rendus


def _syllabes(mot: str) -> str:
    return re.sub(r"(?<=[aeiouyéèêàâîôûù])(?=(?:ch|ph|gn|qu|[bcdfgjklmnpqrstvwxz])[aeiouyéèêàâîôûù])", "-", mot.casefold())


def _son_de_lecture(mot: str) -> str:
    """« oi » se prononce d'un bloc. Le m de « noms » marque une nasale
    finale, celui qui ouvre « montants » se prononce. La clé des noms
    du carnet et celle qui conseille les outils restent inchangées.
    """
    return re.sub(r"(?<=[aeiouy])m$", "n", cle_sonore(mot).replace("oi", "wa"))


def _sonne_comme(son: str, autre: str) -> bool:
    """« goché » n'est ni « gosses » ni « gâteaux »."""
    if SequenceMatcher(None, son, autre).ratio() < 0.6:
        return False
    a, b = re.sub(r"[aeiouy]", "", son), re.sub(r"[aeiouy]", "", autre)
    return len(a) < 2 or SequenceMatcher(None, a, b).ratio() >= 0.6


def mots_mal_lus(message: str, lecture: str) -> list[str]:
    """Les mots de la personne sans mot de même son dans la lecture. Ni nombre, ni sigle, ni mot de deux lettres."""
    lus = [c for m in re.findall(r"[^\W\d_]+", lecture) if (c := _son_de_lecture(m))]
    suites = {"".join(lus[i:i + n]) for n in (1, 2, 3) for i in range(len(lus) - n + 1)}
    if not suites:
        return []
    manquent = [perdu[0]] if (perdu := _pluriel_perdu(message, lecture)) else []
    for mot in dict.fromkeys(re.findall(r"[^\W\d_]{3,}", _sans_adresse_ni_piece(message))):
        son = _son_de_lecture(mot)
        if len(son) < 2 or not re.search(r"[aeiouy]", normaliser(mot)):
            continue  # « stp », « rdv »
        # « Lé zorère », « lémailleur » : la première lettre est peut-être une liaison ou un article collé.
        essais = [son, *([son[1:]] if son[0] in "zntld" and len(son) > 3 and re.match("[aeiouy]", son[1]) else [])]
        if suites.isdisjoint(essais) and not any(_sonne_comme(e, s) for e in essais for s in suites):
            manquent.append(mot)
    return manquent


_DETERMINANTS = {"lé": ("les", "le la l"), "dé": ("des", "du"), "mé": ("mes", "mon ma"), "sé": ("ses ou ces", "son sa ce cet cette")}


def _pluriel_perdu(message: str, lecture: str) -> tuple[str, str, str] | None:
    """Un déterminant singulier suivi du même mot, sans confondre « mé » avec le verbe « mets »."""
    groupes = re.findall(r"\b([ldms]é)\s+([^\W\d_]+)", _sans_adresse_ni_piece(message).casefold())
    if not groupes:
        return None
    lus = re.findall(r"[^\W\d_]+", lecture.casefold())
    for article, nom in groupes:
        pluriel, singuliers = _DETERMINANTS[article]
        proches = {a for a, n in zip(lus, lus[1:], strict=False) if _son_de_lecture(n) == _son_de_lecture(nom)}
        if proches.intersection(singuliers.split()) and not proches.intersection(pluriel.split()):
            return article, nom, pluriel
    return None


def lecture_a_revoir(message: str, lecture: Any) -> str | None:
    """Pour le modèle, à la place de la carte."""
    if not isinstance(lecture, str) or not (mots := mots_mal_lus(message, lecture)) or len(mots) > 4:
        return None  # Trop de mots d'écart : il a résumé, il n'a pas mal lu.
    if mots[0] in _DETERMINANTS and (perdu := _pluriel_perdu(message, lecture)):
        article, nom, pluriel = perdu
        return (f"{MARQUE_LECTURE} : relis « {article} {nom} » au pluriel ({pluriel}). Vérifie la portée du changement "
                "sur toutes les lignes concernées et rappelle l’outil avec la lecture et les champs corrigés.")
    dits = " ; ".join(f"« {m} » se dit « {_syllabes(m)} »" + (f", ou « {_syllabes(m[1:])} » après une liaison" if m[0] in "znt" and len(m) > 4 else "") for m in mots)
    return (f"{MARQUE_LECTURE} : aucun mot de ta lecture ne sonne comme {'celui-ci' if len(mots) == 1 else 'ceux-ci'} : {dits}. Aucune carte n'est posée. "
            "Cherche le mot français qui a exactement ces sons, consonnes comprises, et qui va avec sa phrase et son métier, puis rappelle l'outil corrigé, tout le reste inchangé. "
            "Si aucun ne convient, garde le plus proche et dis ton doute en une phrase.")
