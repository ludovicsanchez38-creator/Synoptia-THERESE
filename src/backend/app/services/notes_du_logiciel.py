"""Notes internes du logiciel recopiées par le modèle (0.91, lot ecran6).

Le moteur glisse dans ce que relit le modèle des notes entre crochets :
« [Trace du logiciel : …] » (`routers/chat.py`, TRACE_TOUR_DE_CARTE et
TRACES_DE_RETRAIT) et « [Note du logiciel : …] » (lot ecran5,
`providers/base.py`). Persona Bruno, vague 6 : Mistral en a imité une et l'a
écrite dans sa réponse, affichée telle quelle.

Le filtre de notes les retire du texte montré à la personne et enregistré,
en flux comme sur un texte entier. Il garde les autres textes entre crochets.
Une note non fermée s'arrête au premier saut de paragraphe.

0.92 (défauts du 14/12, point 4) : Kimi a écrit une trace imitée SANS
crochet, en tête de sa réponse (« Trace du logiciel, pas une réponse rédigée :
… »), et elle s'est affichée. Une ligne qui commence par l'une de ces deux
marques, suivie d'une ponctuation, est retirée jusqu'à sa fin de ligne. Une
phrase ordinaire (« La trace du logiciel montre… ») reste.
"""

from __future__ import annotations

import re

#: Débuts de note, en minuscules. Le crochet ouvrant en fait partie.
_EMPLACEMENT = ("[où l'utilisateur retrouve ce fichier :", "[où l’utilisateur retrouve ce fichier :")
_CONTENU_RELU = ("[contenu transmis pour cette version :", "[contenu que tu as transmis pour créer ce fichier, tel quel :")
DEBUTS_DE_NOTE = ("[trace du logiciel", "[note du logiciel", *_EMPLACEMENT, *_CONTENU_RELU)

#: Au-delà, une note sans crochet fermant ni saut de paragraphe est close là.
LONGUEUR_MAX_NOTE = 1200

#: Marques d'une note écrite sans crochet, en début de ligne (minuscules).
MARQUES_EN_DEBUT_DE_LIGNE = ("trace du logiciel", "note du logiciel")
#: Mise en forme tolérée avant la marque (citation, gras, titre, guillemets).
_DECOR_AVANT = " \t>*_#«“\""
#: Mise en forme tolérée entre la marque et sa ponctuation.
_DECOR_APRES = " \t*_»”\""
#: Ponctuation qui fait de la marque une note : « Trace du logiciel : … ».
_PONCTUATION_DE_NOTE = ",:;(-–"


class FiltreNotesDuLogiciel:
    """Filtre de flux : `pousser` chaque morceau, `vider` à la fin du texte."""

    def __init__(self) -> None:
        self._emplacement = False
        self.recu_repris = False
        self._remettre_a_zero()

    def _remettre_a_zero(self) -> None:
        self._attente = ""
        self._dans_note = False
        self._dans_ligne_de_note = False
        self._profondeur = 0
        self._longueur_note = 0
        self._sauter_blancs = False
        self._debut_de_ligne = True

    def pousser(self, morceau: str) -> str:
        self._attente += morceau
        sortie: list[str] = []
        while self._attente:
            if self._dans_note:
                if not self._consommer_note():
                    break
                continue
            if self._dans_ligne_de_note:
                if not self._consommer_ligne_de_note():
                    break
                continue
            if self._sauter_blancs:
                reste = self._attente.lstrip(" \t\n")
                if not reste:
                    self._attente = ""
                    break
                if "\n" in self._attente[:len(self._attente) - len(reste)]:
                    self._debut_de_ligne = True
                self._attente = reste
                self._sauter_blancs = False
            if self._debut_de_ligne:
                verdict = self._ligne_de_note()
                if verdict is None:
                    break  # Début de ligne encore ambigu : on attend la suite.
                self._debut_de_ligne = False
                if verdict:
                    self._dans_ligne_de_note = True
                    self._longueur_note = 0
                    continue
            idx_crochet = self._attente.find("[")
            idx_ligne = self._attente.find("\n")
            if idx_ligne >= 0 and (idx_crochet < 0 or idx_ligne < idx_crochet):
                sortie.append(self._attente[:idx_ligne + 1])
                self._attente = self._attente[idx_ligne + 1:]
                self._debut_de_ligne = True
                continue
            idx = idx_crochet
            if idx < 0:
                sortie.append(self._attente)
                self._attente = ""
                break
            sortie.append(self._attente[:idx])
            reste = self._attente[idx:]
            bas = reste.lower()
            debut = next((d for d in DEBUTS_DE_NOTE if bas.startswith(d)), None)
            if debut is not None:
                if debut in _EMPLACEMENT:
                    self._emplacement = True
                elif self._emplacement and debut in _CONTENU_RELU:
                    # La paire appartient au reçu de fichier que le modèle relit.
                    self.recu_repris = True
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

    def _ligne_de_note(self) -> bool | None:
        """La ligne en attente commence-t-elle par une note sans crochet ?

        True : oui, l'attente est avancée jusqu'à la ponctuation comprise.
        False : non. None : impossible à dire avant le morceau suivant.
        """
        texte = self._attente
        i = 0
        while i < len(texte) and texte[i] in _DECOR_AVANT:
            i += 1
        if i == len(texte):
            return None
        bas = texte[i:].lower()
        for marque in MARQUES_EN_DEBUT_DE_LIGNE:
            if len(bas) < len(marque):
                if marque.startswith(bas):
                    return None
                continue
            if not bas.startswith(marque):
                continue
            j = len(marque)
            while j < len(bas) and bas[j] in _DECOR_APRES:
                j += 1
            if j == len(bas):
                return None
            if bas[j] in _PONCTUATION_DE_NOTE:
                self._attente = texte[i + j + 1:]
                return True
            return False
        return False

    def _consommer_ligne_de_note(self) -> bool:
        """Avance jusqu'à la fin de la ligne de note ; False s'il faut attendre."""
        texte = self._attente
        fin = texte.find("\n")
        if fin < 0 and self._longueur_note + len(texte) < LONGUEUR_MAX_NOTE:
            self._longueur_note += len(texte)
            self._attente = ""
            return False
        if fin < 0:
            fin = max(0, LONGUEUR_MAX_NOTE - self._longueur_note)
        self._dans_ligne_de_note = False
        self._longueur_note = 0
        self._attente = texte[fin:]
        # Les blancs qui suivent (saut de paragraphe compris) partent avec la note.
        self._sauter_blancs = True
        return True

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
        reste = "" if self._dans_note or self._dans_ligne_de_note else self._attente
        if self._sauter_blancs:
            reste = reste.lstrip(" \t\n")
        self._remettre_a_zero()
        return reste


def retirer_notes_du_logiciel(texte: str) -> str:
    """Version texte entier du filtre."""
    if not texte or ("[" not in texte and "logiciel" not in texte.lower()):
        return texte
    filtre = FiltreNotesDuLogiciel()
    return filtre.pousser(texte) + filtre.vider()


_ANNONCE_LIEN_CLASSEUR = re.compile(
    r"^[ \t]*(?:\*\*)?(?:voici )?(?:le )?lien de téléchargement du "
    r"(?:classeur|fichier Excel)\b[^:\n]*:[ \t]*(?:\*\*)?[ \t]*$", re.IGNORECASE,
)
# Les routes de livraison ont un identifiant de fichier. Les URL de source
# et les liens officiels d’aide restent dans la réponse.
_URL_LIVRAISON = (
    r"(?:https?://[^/\s<>()\[\]]+)?/(?:documents|api/skills)/download/"
    r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}(?:[?#][^\s<>()]*)?"
)
_LIEN_LIVRAISON = re.compile(
    rf"\[[^\]\n]+\]\(<?{_URL_LIVRAISON}>?\)|<{_URL_LIVRAISON}>|(?<![\w/]){_URL_LIVRAISON}",
    re.IGNORECASE,
)


def _retirer_lien_de_classeur(ligne: str) -> str:
    if _ANNONCE_LIEN_CLASSEUR.fullmatch(ligne.rstrip("\r\n")):
        return ""
    nettoyee = _LIEN_LIVRAISON.sub("", ligne)
    return nettoyee if nettoyee.strip() or nettoyee == ligne else ""


class FiltreTexteDuClasseur(FiltreNotesDuLogiciel):
    """Le reçu logiciel fournit le lien de livraison après la création du classeur."""

    def __init__(self) -> None:
        super().__init__()
        self._ligne = ""

    def pousser(self, morceau: str) -> str:
        *lignes, self._ligne = (self._ligne + super().pousser(morceau)).split("\n")
        return "".join(_retirer_lien_de_classeur(ligne + "\n") for ligne in lignes)

    def vider(self) -> str:
        ligne = self._ligne + super().vider()
        self._ligne = ""
        return _retirer_lien_de_classeur(ligne)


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


_FIN_DE_PARAGRAPHE = re.compile(r"\n[ \t]*\n\s*")


class FiltreRediteDeJonction:
    """0.92 (défauts du 14/12, point 5) : la redite au retour d'un outil, en flux.

    Le modèle écrit un paragraphe, appelle un outil, puis rouvre sa suite par
    le même paragraphe (« Ta validation est bien notée… » deux fois, à
    l'identique). Le filet `sans_paragraphe_redit` ne couvrait que la reprise
    après recherche, rédigée d'un bloc ; dans le flux du chat, le texte part à
    l'écran au fil de l'eau.

    Le filtre reçoit le texte déjà montré avant l'outil et retient le début de
    la suite tant qu'il peut encore être son dernier paragraphe (même forme,
    à la typographie près). Dès qu'il s'en écarte, tout repart tel quel ; s'il
    lui est identique, ce premier paragraphe et son saut sont retirés. Seule
    la première redite à la jonction est visée, comme dans le filet.
    """

    def __init__(self, deja_montre: str) -> None:
        paragraphes = [p for p in _FIN_DE_PARAGRAPHE.split(deja_montre or "") if _forme(p)]
        self._cible = _forme(paragraphes[-1]) if paragraphes else ""
        self._attente = ""
        self._actif = bool(self._cible)

    def pousser(self, morceau: str) -> str:
        if not self._actif:
            return morceau
        self._attente += morceau
        texte = self._attente
        corps = texte.lstrip()
        fin = _FIN_DE_PARAGRAPHE.search(corps)
        if fin is not None:
            self._actif = False
            self._attente = ""
            return corps[fin.end():] if _forme(corps[:fin.start()]) == self._cible else texte
        forme = _forme(corps)
        if forme and not self._cible.startswith(forme):
            self._actif = False
            self._attente = ""
            return texte
        return ""

    def vider(self) -> str:
        """Fin de la suite : rend ce qui était retenu, sauf une redite complète."""
        texte = self._attente if self._actif else ""
        self._attente = ""
        self._actif = False
        return "" if _forme(texte) == self._cible else texte
