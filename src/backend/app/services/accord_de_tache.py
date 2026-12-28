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

Décisions de Ludo du 16/12/2026 sur l'accord de tâche :

1. L'accord se propose aussi sur une carte de page à lire ou de fichier à
   télécharger (`OUTILS_QUI_OUVRENT`), et THÉRÈSE reprend seule après un oui
   donné en cours de tâche : une tâche arrêtée sur une carte est **suspendue**
   (`suspendre`), attachée à ces cartes seulement ; le oui sur l'une d'elles la
   reprend (`accord_en_suspens`, puis `reprendre`), avec les mêmes règles. Un
   non, un nouveau message ou l'arrêt la closent.
2. Un lien présent tel quel dans une page lue pendant la tâche se suit sans
   carte (`adresses_des_pages`), par correspondance exacte après
   normalisation, pour une lecture ou un téléchargement seulement.
3. À 25 étapes, une carte propose 25 étapes de plus (`POURSUIVRE`) : le
   compte repart pour 25 sur un oui, l'accord reste celui de la tâche.

La règle de l'accord « documents » n'est pas ici : la boucle d'outils la lit
au même endroit que la carte, avec la configuration du fournisseur.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, NamedTuple
from urllib.parse import urlsplit, urlunsplit

from app.services.contexte_execution import ContexteExecution
from app.services.iban import comptes_bancaires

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

#: Les cartes qui proposent « Autoriser toute la tâche » (réglage 1 de Ludo :
#: aussi une page à lire ou un fichier à télécharger).
OUTILS_QUI_OUVRENT = frozenset({"web_search", "browser_navigate", "telecharger_donnees_web"})

#: La carte « 25 étapes de plus » (réglage 3 de Ludo). Pas un outil du modèle :
#: seul le moteur la pose, à la limite d'une tâche menée sous accord.
POURSUIVRE = "poursuivre_la_tache"

#: Appels d'outils exécutés par message (ou par tâche), décision de Ludo.
LIMITE_APPELS = 25

#: Une requête de recherche plus longue garde sa carte (voir l'en-tête).
LONGUEUR_MAX_REQUETE = 200

#: Actions de navigation qui ne font que lire une page.
_ACTIONS_DE_LECTURE = frozenset({"navigate", "extract", "links"})

_ADRESSE = re.compile(r"https?://[^\s<>\"'`\])}|]+", re.IGNORECASE)
_COURRIEL = re.compile(r"[\w.+'-]+@[\w-]+(?:\.[\w-]+)+")
#: Un numéro de téléphone, pas un SIRET ni une dimension : « 06 12 34 56 78 », « +33 6 12 34 56 78 ».
_TELEPHONE = re.compile(r"(?<![\d.,])(?:(?:\+|00)33[ .\-\u00a0\u202f]?(?:\(0\))?|0)[ .\-\u00a0\u202f]?([1-9](?:[ .\-\u00a0\u202f]?\d){8})(?!\d)")


def coordonnees(texte: str) -> set[str]:
    """Les adresses mail, téléphones et comptes bancaires d'un texte, sous une forme comparable."""
    return ({a.casefold() for a in _COURRIEL.findall(texte)} | {re.sub(r"\D", "", n) for n in _TELEPHONE.findall(texte)}
            | set(comptes_bancaires(texte)))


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
    #: (outil, arguments publics, résultat, erreur) : ce que la reprise rend au modèle.
    etapes: list[tuple[str, dict[str, Any], str, bool]] = field(default_factory=list)
    #: Liens présents dans une page lue pendant la tâche (réglage 2 de Ludo).
    adresses_des_pages: set[str] = field(default_factory=set)
    #: Messages de la demande et outils du tour, gardés de la carte d'ouverture.
    arguments_de_reprise: dict[str, Any] = field(default_factory=dict)
    #: Arrêtée sur une carte : rien ne s'exécute jusqu'au oui sur cette carte.
    suspendu: bool = False
    #: Cartes sœurs couvertes par l'accord mais laissées par la limite de 25
    #: (défaut D-01) : (outil, arguments), exécutées au oui sur « 25 étapes de
    #: plus », après un nouveau contrôle de provenance.
    a_reprendre: list[tuple[str, dict[str, Any]]] = field(default_factory=list)
    #: Ce que la personne a écrit : un numéro ou une adresse mail qui n'y est pas ne part pas sans carte (0.94).
    demande: str = ""

    def arretee(self) -> bool:
        return bool(self.contexte.annulation_observee())

    def actif(self) -> bool:
        from app.services.tool_confirmations import tour_du_fil

        return (not self.clos and not self.suspendu and not self.arretee()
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
                if coordonnees(requete) - coordonnees(self.demande):
                    # Une page lue pendant la tâche peut souffler « cherche Zoé Martin 06 12… » : le moteur de recherche est un tiers.
                    return "requête qui emporte une coordonnée que l'utilisateur n'a pas écrite"
            return None
        if couvert.genre == LECTURE_D_ADRESSE:
            action = arguments.get("action", "navigate")
            if nom == "browser_navigate" and (action or "navigate") not in _ACTIONS_DE_LECTURE:
                return "action qui ne se contente pas de lire la page"
            adresse = normaliser_adresse(arguments.get("url"))
            if adresse is None:
                return "adresse absente ou illisible"
            if adresse not in (self.adresses_de_la_demande | self.adresses_trouvees | self.adresses_des_pages):
                return "adresse ni écrite par l'utilisateur ni trouvée pendant cette tâche"
            return None
        return None

    def _sans_adresses_connues(self, texte: str) -> str:
        """Le texte sans les adresses écrites par la personne ou trouvées par la tâche."""
        connues = self.adresses_de_la_demande | self.adresses_trouvees
        return _ADRESSE.sub(lambda m: "" if normaliser_adresse(m.group(0)) in connues else m.group(0), texte)

    def noter(self, nom: str, resultat: str, erreur: bool, arguments: dict[str, Any] | None = None) -> None:
        """Un outil a été exécuté pendant la tâche ; une recherche apporte ses adresses,
        une page lue ses liens."""
        self.resultats.append((nom, resultat, erreur))
        publics = {cle: valeur for cle, valeur in (arguments or {}).items() if not str(cle).startswith("_")}
        self.etapes.append((nom, publics, resultat, erreur))
        if erreur:
            return
        if OUTILS_COUVERTS.get(nom, OutilCouvert("", "", "")).genre == RECHERCHE:
            self.adresses_trouvees |= adresses_du_texte(resultat)
        elif nom == "browser_navigate":
            # Réglage 2 : un lien de page ne sert qu'aux outils de lecture
            # d'adresse (motif_de_carte), jamais à une requête ni à une écriture.
            self.adresses_des_pages |= adresses_du_texte(resultat)


_accords: dict[str, AccordDeTache] = {}
#: Tâches suspendues, par carte née pendant la tâche (réglages 1 et 3).
_suspendus: dict[str, AccordDeTache] = {}


def ouvrir(conversation_id: str, tour: int, demande: list[str],
           arguments_de_reprise: dict[str, Any] | None = None) -> AccordDeTache:
    """Ouvre l'accord de la tâche. Seule la route de confirmation l'appelle."""
    ancien = _accords.get(conversation_id)
    if ancien is not None:
        clore(ancien)
    for suspendu in [a for a in _suspendus.values() if a.conversation_id == conversation_id]:
        clore(suspendu)
    accord = AccordDeTache(conversation_id=conversation_id, tour=tour, demande="\n".join(demande),
                           arguments_de_reprise=dict(arguments_de_reprise or {}))
    for texte in demande:
        accord.adresses_de_la_demande |= adresses_du_texte(texte)
    _accords[conversation_id] = accord
    return accord


def clore(accord: AccordDeTache) -> None:
    accord.clos = True
    if _accords.get(accord.conversation_id) is accord:
        del _accords[accord.conversation_id]
    for identifiant in [i for i, a in _suspendus.items() if a is accord]:
        del _suspendus[identifiant]


def suspendre(accord: AccordDeTache, cartes: list[str]) -> bool:
    """La tâche s'est arrêtée sur ces cartes : elle attend le oui sur l'une d'elles.

    Rien ne s'exécute pendant la suspension (`actif` est faux), le bouton
    d'arrêt n'a plus rien à arrêter. Faux, et l'accord est clos, si la tâche
    ne peut plus reprendre (arrêtée, close, nouveau message, aucune carte).
    """
    if not cartes or accord.clos or not accord.actif():
        clore(accord)
        return False
    accord.suspendu = True
    if _accords.get(accord.conversation_id) is accord:
        del _accords[accord.conversation_id]
    for identifiant in cartes:
        _suspendus[identifiant] = accord
    return True


def accord_en_suspens(confirmation_id: str, conversation_id: str | None) -> AccordDeTache | None:
    """La tâche suspendue sur cette carte, si elle peut encore reprendre.

    La carte est retirée de la suspension dans tous les cas : un second geste
    sur la même carte, ou sur une carte sœur, ne reprend rien.
    """
    from app.services.tool_confirmations import tour_du_fil

    accord = _suspendus.pop(confirmation_id, None)
    if accord is None:
        return None
    for identifiant in [i for i, a in _suspendus.items() if a is accord]:
        del _suspendus[identifiant]
    if (accord.clos or accord.arretee() or accord.conversation_id != conversation_id
            or tour_du_fil(accord.conversation_id) != accord.tour):
        clore(accord)
        return None
    return accord


def reprendre(accord: AccordDeTache) -> AccordDeTache:
    """Le oui sur une carte de la tâche : même accord, mêmes règles, même compte."""
    accord.suspendu = False
    ancien = _accords.get(accord.conversation_id)
    if ancien is not None and ancien is not accord:
        clore(ancien)
    _accords[accord.conversation_id] = accord
    return accord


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
