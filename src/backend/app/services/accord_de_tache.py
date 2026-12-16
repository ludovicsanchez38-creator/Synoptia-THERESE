"""0.92 : l'accord de tâche (décision de Ludo du 16/12, carte val-2026-12-16-10).

« Un accord au début pour toute la tâche (recherches, lectures web, création
du fichier), puis THÉRÈSE va au bout sans autre carte ; ce qui sort chez un
tiers garde sa carte. » Et : « 25, avec le compte affiché et un bouton
d'arrêt » pour la limite d'appels d'outils par message.

Ce que ce module garantit, et comment :

- **L'accord ne naît que d'un geste de la personne.** `ouvrir` n'est appelé
  que par la route de confirmation d'une carte (`/confirm-tool`, drapeau
  `accord_tache`), sur une carte dont l'outil figure dans `OUTILS_QUI_OUVRENT`.
  Aucun outil, aucun texte du modèle, aucun résultat lu ne l'appelle. La boucle
  d'outils ne le cherche pas dans un registre : elle le reçoit en paramètre,
  du seul chemin lancé par cette confirmation.
- **Il couvre une liste fermée** (`OUTILS_COUVERTS`), comparée au nom exact :
  un outil de connecteur (`serveur__outil`) n'y entre jamais. Tout le reste
  (courriel, agenda, contacts, facturation, connecteurs) garde sa carte.
- **Une adresse lue sans carte a une provenance établie par le moteur** :
  écrite par la personne dans sa demande, ou rendue par une recherche web
  faite pendant cette tâche. Une adresse construite par le modèle (par exemple
  `https://site-tiers/?d=<texte du fil>`, soufflée par une page hostile) n'est
  dans aucune des deux listes : elle garde sa carte, qui montre l'adresse.
- **Une requête de recherche longue, ou qui contient une adresse sans
  provenance établie, garde sa carte** : la requête part chez le moteur de
  recherche, un tiers ; ces deux bornes empêchent d'y faire passer un passage
  du fil. Une adresse écrite par la personne ou trouvée pendant la tâche peut
  y figurer telle quelle (un modèle cherche souvent la page qu'il vient de
  trouver).
- **Il vaut pour la tâche en cours** : en mémoire seulement, clos à la fin de
  la tâche, à l'arrêt, et invalide dès que la personne envoie un nouveau
  message dans le fil (nouveau tour).

La règle de l'accord « documents » n'est pas ici : la boucle d'outils la lit
au même endroit que la carte, avec la configuration du fournisseur.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, NamedTuple
from urllib.parse import urlsplit, urlunsplit

from app.services.contexte_execution import ContexteExecution

RECHERCHE = "recherche"
LECTURE_D_ADRESSE = "lecture_d_adresse"
CREATION_LOCALE = "creation_locale"


class OutilCouvert(NamedTuple):
    genre: str
    singulier: str
    pluriel: str


#: Les seuls outils que l'accord de tâche exécute sans carte. Liste fermée,
#: noms exacts. Aucun n'écrit ni n'envoie chez un tiers.
OUTILS_COUVERTS: dict[str, OutilCouvert] = {
    "web_search": OutilCouvert(RECHERCHE, "recherche sur le web", "recherches sur le web"),
    "browser_navigate": OutilCouvert(LECTURE_D_ADRESSE, "page web lue", "pages web lues"),
    "generate_document": OutilCouvert(CREATION_LOCALE, "fichier créé", "fichiers créés"),
    # 0.92 (choix 3 de Ludo du 16/12) : adresses publiques et taille bornées par
    # l'outil lui-même (services/telechargement_web.py), provenance ici.
    "telecharger_donnees_web": OutilCouvert(LECTURE_D_ADRESSE, "téléchargement de données",
                                            "téléchargements de données"),
}

#: Les cartes qui proposent « Autoriser toute la tâche ». La suite de la tâche
#: part de la reprise après recherche, qui n'existe que pour la recherche web.
OUTILS_QUI_OUVRENT = frozenset({"web_search"})

#: Appels d'outils exécutés par message (ou par tâche), décision de Ludo.
LIMITE_APPELS = 25

#: Une requête de recherche plus longue garde sa carte (voir l'en-tête).
LONGUEUR_MAX_REQUETE = 200

#: Actions de navigation qui ne font que lire une page.
_ACTIONS_DE_LECTURE = frozenset({"navigate", "extract", "links"})

_ADRESSE = re.compile(r"https?://[^\s<>\"'`\])}|]+", re.IGNORECASE)


def normaliser_adresse(adresse: Any) -> str | None:
    """Forme comparable d'une adresse http(s), sans fragment ; None sinon."""
    if not isinstance(adresse, str):
        return None
    brute = adresse.strip().rstrip(".,;:!?»”")
    try:
        morceaux = urlsplit(brute)
    except ValueError:
        return None
    if morceaux.scheme.lower() not in ("http", "https") or not morceaux.netloc:
        return None
    chemin = morceaux.path or "/"
    return urlunsplit((morceaux.scheme.lower(), morceaux.netloc.lower(), chemin, morceaux.query, ""))


def adresses_du_texte(texte: Any) -> set[str]:
    """Les adresses http(s) écrites dans un texte, normalisées."""
    if not isinstance(texte, str):
        return set()
    return {a for brute in _ADRESSE.findall(texte) if (a := normaliser_adresse(brute))}


@dataclass
class CompteDesOutils:
    """Appels d'outils réellement exécutés dans un message ou une tâche."""

    faits: int = 0
    maximum: int = LIMITE_APPELS

    def atteint(self) -> bool:
        return self.faits >= self.maximum

    def compter(self) -> None:
        self.faits += 1

    def pour_l_ecran(self) -> dict[str, int]:
        return {"faits": self.faits, "maximum": self.maximum}


def libelle_du_compte(compte: CompteDesOutils) -> str:
    etapes = "étape faite" if compte.faits == 1 else "étapes faites"
    return f"{compte.faits} {etapes} sur {compte.maximum} au plus"


def deja_fait(resultats: list[tuple[str, str, bool]]) -> str:
    """« Déjà fait : 3 recherches sur le web, 1 fichier créé. » ou « rien ».

    `resultats` : les (outil, résultat, erreur) des outils réellement exécutés.
    """
    comptes: dict[str, int] = {}
    for nom, _, erreur in resultats:
        if erreur:
            continue
        comptes[nom] = comptes.get(nom, 0) + 1
    morceaux: list[str] = []
    autres = 0
    for nom, nombre in comptes.items():
        couvert = OUTILS_COUVERTS.get(nom)
        if couvert is None:
            autres += nombre
        else:
            morceaux.append(f"{nombre} {couvert.singulier if nombre == 1 else couvert.pluriel}")
    if autres:
        morceaux.append(f"{autres} {'autre étape' if autres == 1 else 'autres étapes'}")
    return ("Déjà fait : " + ", ".join(morceaux) + ".") if morceaux else "Rien n’a encore été fait."


@dataclass
class AccordDeTache:
    """L'accord donné par la personne sur une carte, pour une tâche."""

    conversation_id: str
    tour: int
    adresses_de_la_demande: set[str] = field(default_factory=set)
    adresses_trouvees: set[str] = field(default_factory=set)
    compte: CompteDesOutils = field(default_factory=CompteDesOutils)
    contexte: ContexteExecution = field(default_factory=ContexteExecution)
    clos: bool = False
    #: Fichiers créés pendant la tâche (rendus à l'écran à la fin).
    fichiers: list[dict[str, Any]] = field(default_factory=list)
    #: (outil, résultat, erreur) des outils exécutés pendant la tâche.
    resultats: list[tuple[str, str, bool]] = field(default_factory=list)

    def arretee(self) -> bool:
        return bool(self.contexte.annulation_observee())

    def actif(self) -> bool:
        from app.services.tool_confirmations import tour_du_fil

        return (not self.clos and not self.arretee()
                and tour_du_fil(self.conversation_id) == self.tour)

    def motif_de_carte(self, nom: str, arguments: dict[str, Any]) -> str | None:
        """None si l'accord couvre cet appel ; sinon pourquoi il garde sa carte."""
        if not self.actif():
            return "aucun accord de tâche en cours"
        couvert = OUTILS_COUVERTS.get(nom)
        if couvert is None:
            return "outil hors de l'accord de tâche"
        if couvert.genre == RECHERCHE:
            recherches = arguments.get("recherches")
            requetes = ([r.get("query") for r in recherches if isinstance(r, dict)]
                        if isinstance(recherches, list) else [arguments.get("query")])
            for requete in requetes:
                if not isinstance(requete, str) or not requete.strip():
                    return "requête vide"
                if len(requete) > LONGUEUR_MAX_REQUETE:
                    return "requête trop longue pour partir sans carte"
                if "://" in self._sans_adresses_connues(requete):
                    return "requête qui contient une adresse sans provenance établie"
            return None
        if couvert.genre == LECTURE_D_ADRESSE:
            action = arguments.get("action", "navigate")
            if nom == "browser_navigate" and (action or "navigate") not in _ACTIONS_DE_LECTURE:
                return "action qui ne se contente pas de lire la page"
            adresse = normaliser_adresse(arguments.get("url"))
            if adresse is None:
                return "adresse absente ou illisible"
            if adresse not in self.adresses_de_la_demande and adresse not in self.adresses_trouvees:
                return "adresse ni écrite par l'utilisateur ni trouvée par une recherche de cette tâche"
            return None
        return None

    def _sans_adresses_connues(self, texte: str) -> str:
        """Le texte sans les adresses écrites par la personne ou trouvées par la tâche."""
        connues = self.adresses_de_la_demande | self.adresses_trouvees
        return _ADRESSE.sub(lambda m: "" if normaliser_adresse(m.group(0)) in connues else m.group(0), texte)

    def noter(self, nom: str, resultat: str, erreur: bool) -> None:
        """Un outil a été exécuté pendant la tâche ; une recherche apporte ses adresses."""
        self.resultats.append((nom, resultat, erreur))
        if not erreur and OUTILS_COUVERTS.get(nom, OutilCouvert("", "", "")).genre == RECHERCHE:
            self.adresses_trouvees |= adresses_du_texte(resultat)


_accords: dict[str, AccordDeTache] = {}


def ouvrir(conversation_id: str, tour: int, demande: list[str]) -> AccordDeTache:
    """Ouvre l'accord de la tâche. Seule la route de confirmation l'appelle."""
    ancien = _accords.get(conversation_id)
    if ancien is not None:
        clore(ancien)
    accord = AccordDeTache(conversation_id=conversation_id, tour=tour)
    for texte in demande:
        accord.adresses_de_la_demande |= adresses_du_texte(texte)
    _accords[conversation_id] = accord
    return accord


def clore(accord: AccordDeTache) -> None:
    accord.clos = True
    if _accords.get(accord.conversation_id) is accord:
        del _accords[accord.conversation_id]


def accord_du_fil(conversation_id: str) -> AccordDeTache | None:
    """L'accord en cours dans ce fil, pour l'écran (compte) et l'arrêt."""
    accord = _accords.get(conversation_id)
    return accord if accord is not None and not accord.clos else None


def arreter(conversation_id: str) -> bool:
    """Le bouton d'arrêt : plus aucun outil après celui en cours. Vrai si une tâche tournait."""
    accord = accord_du_fil(conversation_id)
    if accord is None:
        return False
    accord.contexte.demander_arret()
    return True


def demande_de_la_personne(messages_differes: Any) -> list[str]:
    """Les messages écrits par la personne, sans document joint, d'une carte de recherche."""
    if not isinstance(messages_differes, list):
        return []
    return [m["content"] for m in messages_differes
            if isinstance(m, dict) and m.get("role") == "user" and isinstance(m.get("content"), str)
            and not m.get("contient_documents")]
