"""Notes internes du logiciel recopiées par le modèle (0.91, lot ecran6).

Le moteur glisse dans ce que relit le modèle des notes entre crochets :
« [Trace du logiciel : …] » (`routers/chat.py`, TRACE_TOUR_DE_CARTE et
TRACES_DE_RETRAIT) et « [Note du logiciel : …] » (lot ecran5,
`providers/base.py`). Persona Bruno, vague 6 : Mistral en a imité une et l'a
écrite dans sa réponse, affichée telle quelle.

Ce module les retire du texte montré à la personne et enregistré, en flux
(morceaux coupés n'importe où) comme sur un texte entier. Seules ces deux
familles sont visées : un autre texte entre crochets passe intact, et une note
non fermée s'arrête au premier saut de paragraphe, pour ne pas avaler la suite.
"""

from __future__ import annotations

import re

#: Débuts de note, en minuscules. Le crochet ouvrant en fait partie.
DEBUTS_DE_NOTE = ("[trace du logiciel", "[note du logiciel")

#: Au-delà, une note sans crochet fermant ni saut de paragraphe est close là.
LONGUEUR_MAX_NOTE = 1200


class FiltreNotesDuLogiciel:
    """Filtre de flux : `pousser` chaque morceau, `vider` à la fin du texte."""

    def __init__(self) -> None:
        self._remettre_a_zero()

    def _remettre_a_zero(self) -> None:
        self._attente = ""
        self._dans_note = False
        self._profondeur = 0
        self._longueur_note = 0
        self._sauter_blancs = False

    def pousser(self, morceau: str) -> str:
        self._attente += morceau
        sortie: list[str] = []
        while self._attente:
            if self._dans_note:
                if not self._consommer_note():
                    break
                continue
            if self._sauter_blancs:
                reste = self._attente.lstrip(" \t\n")
                if not reste:
                    self._attente = ""
                    break
                self._attente = reste
                self._sauter_blancs = False
            idx = self._attente.find("[")
            if idx < 0:
                sortie.append(self._attente)
                self._attente = ""
                break
            sortie.append(self._attente[:idx])
            reste = self._attente[idx:]
            bas = reste.lower()
            debut = next((d for d in DEBUTS_DE_NOTE if bas.startswith(d)), None)
            if debut is not None:
                self._dans_note = True
                self._profondeur = 1
                self._longueur_note = len(debut)
                self._attente = reste[len(debut):]
                continue
            if any(d.startswith(bas) for d in DEBUTS_DE_NOTE):
                # Début possible d'une note, coupé entre deux morceaux : on attend.
                self._attente = reste
                break
            sortie.append("[")
            self._attente = reste[1:]
        return "".join(sortie)

    def _consommer_note(self) -> bool:
        """Avance dans la note ; False s'il faut attendre le morceau suivant."""
        texte = self._attente
        for i, car in enumerate(texte):
            if car == "\n" and texte[i + 1:i + 2] == "\n":
                # Note non fermée : elle s'arrête au saut de paragraphe, gardé.
                self._fermer(texte[i:], sauter=False)
                return True
            if car == "[":
                self._profondeur += 1
            elif car == "]":
                self._profondeur -= 1
                if self._profondeur == 0:
                    self._fermer(texte[i + 1:], sauter=True)
                    return True
            self._longueur_note += 1
            if self._longueur_note >= LONGUEUR_MAX_NOTE:
                self._fermer(texte[i + 1:], sauter=False)
                return True
        # Un « \n » final peut ouvrir un saut de paragraphe : on le garde en attente.
        self._attente = "\n" if texte.endswith("\n") else ""
        if self._attente:
            self._longueur_note -= 1
        return False

    def _fermer(self, reste: str, *, sauter: bool) -> None:
        self._dans_note = False
        self._profondeur = 0
        self._longueur_note = 0
        self._attente = reste
        self._sauter_blancs = sauter

    def vider(self) -> str:
        """Fin du texte : rend ce qui était retenu, sauf une note restée ouverte."""
        reste = "" if self._dans_note else self._attente
        if self._sauter_blancs:
            reste = reste.lstrip(" \t\n")
        self._remettre_a_zero()
        return reste


def retirer_notes_du_logiciel(texte: str) -> str:
    """Version texte entier du filtre."""
    if not texte or "[" not in texte:
        return texte
    filtre = FiltreNotesDuLogiciel()
    return filtre.pousser(texte) + filtre.vider()


_TYPO = str.maketrans({"\u2019": "'", "\u2018": "'", "\u201c": '"', "\u201d": '"', "\u00ab": '"',
                       "\u00bb": '"', "\u00a0": " ", "\u202f": " "})


def _forme(paragraphe: str) -> str:
    return " ".join(paragraphe.translate(_TYPO).split()).casefold()


def sans_paragraphe_redit(texte: str) -> str:
    """0.91 (lot ecran6, Karim) : un paragraphe identique au précédent, à la
    typographie près (apostrophes, guillemets, espaces), n'est gardé qu'une fois.
    Seule une répétition immédiate est visée : un rappel plus loin reste."""
    if not texte or "\n\n" not in texte:
        return texte
    morceaux = re.split(r"(\n\s*\n)", texte)
    gardes: list[str] = []
    precedent = None
    for i in range(0, len(morceaux), 2):
        paragraphe = morceaux[i]
        forme = _forme(paragraphe)
        if forme and forme == precedent:
            continue
        if gardes:
            gardes.append(morceaux[i - 1])
        gardes.append(paragraphe)
        if forme:
            precedent = forme
    return "".join(gardes)
