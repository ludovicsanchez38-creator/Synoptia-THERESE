"""US-002 - Confirmation humaine avant les outils sensibles.

Un outil qui n'est pas une lecture classée ne s'exécute pas tout seul :
l'action est mise en attente ici, puis exécutée seulement après validation
explicite via /api/chat/confirm-tool.

Passe 4 (30/08) : le portillon était une liste de deux noms. Tout le reste
partait. La décision suit désormais la classe d'effet (`classe_de`).

Le stockage est volontairement en mémoire (durée de vie d'une confirmation =
quelques secondes/minutes). Une confirmation perdue à un redémarrage est sans
conséquence : l'action n'a tout simplement pas eu lieu (fail-safe).
"""
import csv
import json
import re
import unicodedata
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from copy import deepcopy
from typing import Any

from app.services.contexte_execution import LECTURE_SEULE, classe_de
from app.services.demande_comprise import CHAMPS_DU_DOCUMENT

AUTORISER_DOSSIER = "autoriser_dossier_local"
CREER_DOSSIER = "creer_dossier_local"
# 0.91 (point 17 quinquies) : le dossier du volet devient le dossier de travail.
OUVRIR_DOSSIER = "ouvrir_dossier_volet"
OUTILS_DOSSIER_LOCAL = frozenset({AUTORISER_DOSSIER, CREER_DOSSIER, OUVRIR_DOSSIER})


# confirmation_id -> (tool_name, arguments, conversation_id)
_pending: dict[str, tuple[str, dict[str, Any], str | None]] = {}

# 0.90.2 (décision de Ludo du 08/12) : une nouvelle demande retire les cartes
# plus anciennes. Un « tour » est un message envoyé par la personne dans un
# fil ; chaque carte garde le tour qui l'a fait naître.
# conversation_id -> numéro du dernier tour ouvert dans ce fil
_tour_du_fil: dict[str, int] = {}
# confirmation_id -> tour de naissance de la carte
_tour_des_cartes: dict[str, int] = {}
# confirmation_id -> fil, pour les cartes retirées par une demande plus récente
_retirees: dict[str, str | None] = {}
_RETIREES_GARDEES = 500

#: Ce que l’écran et le moteur disent d’une carte retirée (jumeau exact de
#: CARTE_REMPLACEE dans src/frontend/src/stores/toolConfirmationStore.ts :
#: l’écran reconnaît le refus à ce texte).
CARTE_REMPLACEE = (
    "Cette demande a été remplacée par ta demande plus récente. "
    "Rien n’a été fait ; confirme la nouvelle carte."
)


def nouveau_tour(conversation_id: str | None) -> int:
    """Ouvre un tour dans ce fil : la personne vient d'envoyer un message.

    Ne retire rien à lui seul : une question posée pendant qu'une carte
    attend la laisse confirmable. Le retrait n'a lieu qu'à la naissance d'une
    carte d'un tour plus récent (`register_pending`)."""
    if conversation_id is None:
        return 0
    _tour_du_fil[conversation_id] = _tour_du_fil.get(conversation_id, 0) + 1
    return _tour_du_fil[conversation_id]


def tour_du_fil(conversation_id: str | None) -> int:
    """Le dernier tour ouvert dans ce fil (0.92, accord de tâche : un nouveau
    message de la personne le fait avancer et met fin à l'accord)."""
    if conversation_id is None:
        return 0
    return _tour_du_fil.get(conversation_id, 0)


# Tour imposé aux cartes nées pendant l'exécution d'un accord (tâche après le
# contact, reprise après recherche) : elles continuent le tour de la carte
# confirmée, même si la personne a posé une question entre-temps.
_tour_herite: ContextVar[int | None] = ContextVar("tour_herite", default=None)


@contextmanager
def heriter_du_tour(tour: int | None) -> Iterator[None]:
    """Les cartes enregistrées dans ce bloc naissent au tour donné."""
    jeton = _tour_herite.set(tour)
    try:
        yield
    finally:
        _tour_herite.reset(jeton)


def tour_de_l_accord() -> int | None:
    """Pendant l'exécution d'une carte confirmée : le tour qui l'a fait naître."""
    return _tour_herite.get()


def tour_de_la_carte(confirmation_id: str) -> int | None:
    """Tour de naissance d'une carte encore en attente (None si inconnue)."""
    if confirmation_id not in _pending:
        return None
    return _tour_des_cartes.get(confirmation_id, 0)


def carte_retiree(confirmation_id: str, *, fil: str | None = None) -> bool:
    """Vrai si la carte a été retirée par une demande plus récente de ce fil."""
    return confirmation_id in _retirees and _retirees[confirmation_id] == fil


def _retirer(confirmation_id: str) -> None:
    action = _pending.pop(confirmation_id, None)
    _tour_des_cartes.pop(confirmation_id, None)
    if action is None:
        return
    _retirees[confirmation_id] = action[2]
    while len(_retirees) > _RETIREES_GARDEES:
        del _retirees[next(iter(_retirees))]


def _base_tool_name(tool_name: str) -> str:
    """Nom d'outil sans le préfixe serveur MCP.

    Les outils exposés via un serveur MCP sont nommés '{server_id}__{tool}'
    (cf. mcp_service.get_tools_for_llm). On isole le nom réel de l'outil pour
    que le gate de confirmation s'applique quelle que soit sa provenance.
    """
    return tool_name.split("__", 1)[1] if "__" in tool_name else tool_name


def requires_confirmation(tool_name: str) -> bool:
    """True si l'outil ne doit jamais s'exécuter sans validation utilisateur.

    Passe 4 (frontière de confiance, 30/08) : le portillon comptait deux
    noms (`send_email`, `create_calendar_event`). Tout le reste s'exécutait :
    `web_search` chez Brave avec le contexte, `browser_navigate` vers
    l'API locale, `create_contact`, et n'importe quel preset MCP (Slack,
    WhatsApp, Stripe, filesystem). `classe_de()` savait déjà qu'un outil
    inconnu est une mutation externe ; on s'en sert enfin.

    Fail-closed : seule la lecture classée passe sans carte. Un nom que
    le registre ne connaît pas (MCP y compris un préfixe collé sur un
    nom de lecture native) est traité comme sortant. On ne dépouille
    PAS le préfixe MCP avant de classer : `filesystem__read_file` n'est
    pas l'outil local `read_file`.
    """
    return tool_name != "upsert_memory_card" and bool(classe_de(tool_name) != LECTURE_SEULE)


def bloc_outils_sous_confirmation(tool_names: list[str]) -> str:
    """Ce que le modèle doit savoir des outils qu'il ne peut pas déclencher seul.

    B-224 : le portillon fonctionne, l'action est mise en file et rien ne
    s'exécute — mais AUCUN texte du prompt ne l'apprenait au modèle. Il
    appelait `generate_document`, se croyait exaucé, écrivait au passé composé
    et fabriquait un lien de téléchargement mort. La carte de confirmation
    contredisait alors la phrase juste au-dessus d'elle.

    Le bloc est DÉRIVÉ du classement (`requires_confirmation`) et de la liste
    d'outils réellement transmise au modèle : un tour sans outil sensible
    n'annonce rien, et un outil retiré de la liste disparaît de l'annonce.
    Une promesse qui survit au retrait de l'outil est ce qui produit la
    seconde carte (cf. tests/test_chat_capacites_annoncees.py).

    Il maintient l'ordre d'APPELER l'outil : dire seulement « ça ne s'exécute
    pas » ferait rédiger le document en clair dans le chat, ce que BUG-130 a
    déjà coûté.
    """
    sensibles = sorted({nom for nom in tool_names if nom and requires_confirmation(nom)})
    if not sensibles:
        return ""
    return (
        "\n## Actions soumises a la validation de l'utilisateur\n"
        "Ces outils ne s'executent PAS au moment ou tu les appelles : "
        f"{', '.join(sensibles)}.\n"
        "L'application met l'action en attente et affiche une carte que "
        "l'utilisateur doit valider lui-meme.\n"
        "Appelle-les normalement quand c'est pertinent - c'est ainsi que la "
        "carte apparait, et ne redige jamais a la place de l'outil.\n"
        "Mais tant que la validation n'a pas eu lieu, tu n'as RIEN fait : "
        "annonce au futur ce que tu vas faire et demande la validation. "
        "N'ecris jamais que c'est fait, envoye ou cree, et ne fabrique aucun "
        "lien ni aucun nom de fichier telechargeable.\n"
    )


class ArgumentsConfirmes(dict[str, Any]):
    """Enveloppe interne ; les arguments MCP originaux restent séparés."""

    def __init__(self, arguments: dict[str, Any], publics: dict[str, Any]):
        super().__init__(deepcopy(arguments))
        self.publics = deepcopy(publics)


def register_pending(
    tool_name: str, arguments: dict[str, Any], conversation_id: str | None = None,
    *, public_arguments: dict[str, Any] | None = None,
    tache_apres_contact: dict[str, Any] | None = None,
    tour: int | None = None,
) -> str:
    """Enregistre une action en attente et renvoie son identifiant.

    `conversation_id` voyage avec l'action : c'est le CHEMIN d'Ines. Elle a
    confirme la creation de « Seance Martin » depuis le dossier Martin ; sans
    cette information, l'evenement se creait sans dossier et reapparaissait
    chez Ruiz. Cloisonner le flux sans cloisonner la confirmation ne couvrirait
    pas le cas qui a produit le constat.

    `tour` : tour de naissance imposé. Sinon, celui de `heriter_du_tour`
    (cartes nées d'un accord), sinon le tour ouvert dans le fil.
    """
    confirmation_id = uuid.uuid4().hex
    if tour is None:
        tour = _tour_herite.get()
    if tour is None:
        tour = _tour_du_fil.get(conversation_id, 0) if conversation_id is not None else 0
    if conversation_id is not None:
        # 0.91 (lot dossier2, personas Bruno et Hélène) : une carte de dossier
        # restée sans réponse ne se confirme plus par mégarde quand une
        # nouvelle demande de dossier arrive dans le même fil. Elle est
        # remplacée ; son accord ancien rendrait « introuvable ».
        # 0.90.2 (décision de Ludo du 08/12) : généralisé. Toute carte née à
        # un tour plus ancien du même fil est retirée quand une nouvelle carte
        # naît : après avoir corrigé un destinataire, l'ancienne carte
        # enverrait encore à la mauvaise personne. Les cartes du même tour
        # restent toutes confirmables (contact puis tâche, Odoo).
        dossier = tool_name in OUTILS_DOSSIER_LOCAL
        for ancien in [cle for cle, (outil, _, fil) in _pending.items()
                       if fil == conversation_id
                       and ((dossier and outil in OUTILS_DOSSIER_LOCAL)
                            or _tour_des_cartes.get(cle, 0) < tour)]:
            _retirer(ancien)
    _tour_des_cartes[confirmation_id] = tour
    copie = (ArgumentsConfirmes(arguments, public_arguments)
             if public_arguments is not None else deepcopy(arguments))
    if tool_name == "create_contact":
        copie.pop("_tache_apres_contact", None)
        if tache_apres_contact is not None:
            copie["_tache_apres_contact"] = deepcopy(tache_apres_contact)
    _pending[confirmation_id] = (tool_name, copie, conversation_id)
    return confirmation_id


#: 0.92 (décision du 17/12) : marque d'une carte de fichier née au même
#: tour que des recherches, des pages ou des téléchargements, donc préparée
#: sans leurs données. La carte reste affichée ; le fichier est refait après.
FICHIER_AVANT_LES_DONNEES = "_fichier_avant_les_donnees"


def _fichier_avant_les_donnees(nom: str, arguments: Any) -> bool:
    lire = getattr(arguments, "get", None)
    return nom == "generate_document" and callable(lire) and lire(FICHIER_AVANT_LES_DONNEES) is True


def fichiers_a_refaire(conversation_id: str | None) -> list[str]:
    """Les cartes de fichier de ce fil préparées avant leurs données."""
    return [ident for ident, (nom, arguments, fil) in _pending.items()
            if fil == conversation_id and _fichier_avant_les_donnees(nom, arguments)]


def en_attente_sauf_fichiers_a_refaire(conversation_id: str | None) -> list[dict[str, Any]]:
    """Comme `en_attente_du_fil`, sans les cartes de fichier à refaire : leur
    outil reste offert, pour refaire le fichier avec les données obtenues."""
    return [{"tool_name": nom} for nom, arguments, fil in _pending.values()
            if fil == conversation_id and not _fichier_avant_les_donnees(nom, arguments)]


def en_attente_du_fil(conversation_id: str | None) -> list[dict[str, Any]]:
    """Outils dont une action attend encore l'accord dans ce fil (0.91).

    Même forme que les `pending_confirmations` envoyées par l'interface :
    la reprise après recherche n'a pas de requête de chat, elle lit donc la
    file du serveur pour ne pas reproposer une action déjà en carte.
    """
    return [{"tool_name": nom} for nom, _, fil in _pending.values() if fil == conversation_id]


def rattacher_la_tache_au_contact(conversation_id: str | None, tache: dict[str, Any]) -> bool:
    """0.93 : une tâche liée arrivée après la carte du contact rejoint cette carte.

    Vrai si une seule carte de contact, encore sans tâche, attend dans le fil :
    la tâche sera proposée après le oui sur le contact, comme au même tour.
    """
    contacts = [arguments for nom, arguments, fil in _pending.values()
                if fil == conversation_id and nom == "create_contact"]
    if len(contacts) != 1 or contacts[0].get("_tache_apres_contact"):
        return False
    contacts[0]["_tache_apres_contact"] = deepcopy(tache)
    return True


def joindre_a_la_fiche_en_attente(conversation_id: str | None, cle: str, suite: dict[str, Any]) -> bool:
    """0.93 : une action née pour un contact encore en carte attend avec elle.

    Vrai si une seule carte de contact attend dans le fil et n'a pas déjà
    cette suite."""
    contacts = [arguments for nom, arguments, fil in _pending.values() if fil == conversation_id and nom == "create_contact"]
    if len(contacts) != 1 or contacts[0].get(cle):
        return False
    contacts[0][cle] = deepcopy(suite)
    return True


def tache_deja_en_attente(conversation_id: str | None, arguments: dict[str, Any]) -> bool:
    """Même titre et même échéance qu'une tâche déjà en carte (ou déjà liée au contact)."""
    def identite(tache: Any) -> tuple[str, str] | None:
        if not isinstance(tache, dict):
            return None
        return (" ".join(str(tache.get("title") or "").split()).casefold(), str(tache.get("due_date") or "")[:16])

    voulue = identite(arguments)
    for nom, en_attente, fil in _pending.values():
        if fil != conversation_id:
            continue
        connue = en_attente if nom == "create_task" else en_attente.get("_tache_apres_contact")
        if identite(connue) == voulue:
            return True
    return False


_LIBELLES_DES_LIEUX = {"bureau": "Bureau", "documents": "Documents"}


def arguments_de_page_pour_l_ecran(arguments: dict[str, Any]) -> dict[str, Any] | None:
    """Affiche la destination validée sans transmettre les données de vérification du projet."""
    page = arguments.get("_page_projet")
    if not isinstance(page, dict) or not isinstance(chemin := page.get("chemin"), str):
        return None
    return {
        "path": arguments["path"],
        "content": arguments["content"],
        "_chemin_page_projet": chemin,
    }


def _arguments_de_la_carte(nom: str, arguments: dict[str, Any]) -> dict[str, Any]:
    """Ce que la carte montrait, sans les clés internes du moteur."""
    sous = {"sous_dossiers": arguments["sous_dossiers"]} if arguments.get("sous_dossiers") else {}
    if nom == AUTORISER_DOSSIER:
        return {**sous, "libelle": _LIBELLES_DES_LIEUX.get(str(arguments.get("lieu")), "Documents"), "nom": arguments.get("nom")}
    if nom == CREER_DOSSIER:
        from pathlib import Path

        return {**sous, "chemin": str(Path(str(arguments["racine"])) / str(arguments["nom"])), "nom": arguments["nom"]}
    if nom == OUVRIR_DOSSIER:
        return {cle: arguments[cle] for cle in ("chemin", "nom", "sous_dossiers") if cle in arguments}
    if (page := arguments_de_page_pour_l_ecran(arguments)) is not None:
        return page
    publics = getattr(arguments, "publics", None)
    source = publics if isinstance(publics, dict) else arguments
    # `_contact_ecran` (lot phrases) : le nom du client que la carte en direct
    # montre déjà ; sans lui, la carte reprise disait « un contact de ton carnet ».
    carte = {cle: deepcopy(valeur) for cle, valeur in source.items()
             if not cle.startswith("_") or cle in ("_confirmation_destination", "_contact_ecran", "_champs_a_valider", "_documents_d_origine")}
    if isinstance(publics, dict) and (declares := champs_du_connecteur(publics)):
        carte["_champs_connecteur"] = declares
    if nom == "modifier_ou_annuler" and (source.get("_cible") or {}).get("quoi") == "paiement":
        if choix := source["_valeurs"].get("choix"):
            carte["_choix_versement"] = [{"id": cle, **option["vue"]} for cle, option in choix.items()]
    if nom == "modifier_ou_annuler" and "_choix_serie" in source:
        carte["_choix_serie"] = deepcopy(source["_choix_serie"])
    if nom == "create_calendar_event" and "_provenance_documents" in source:
        carte["_provenance_documents"] = source["_provenance_documents"]
    if nom == "send_email":
        from .mail_aux_clients import ECRAN, PRIVE, CopieCachee

        if isinstance(cci := arguments.get(PRIVE), CopieCachee):
            carte[ECRAN] = cci.ecran()
    if nom == "send_email" and "_piece_ecran" in arguments:
        carte["_piece_ecran"] = deepcopy(arguments["_piece_ecran"])
    # Lot odoo4 : la phrase de la carte d'Odoo, posée par le moteur à côté des arguments publics.
    if isinstance(arguments.get("_resume_ecran"), str):
        carte["_resume_ecran"] = arguments["_resume_ecran"]
    # L'aperçu du classeur garde les cellules du fichier au retour dans le fil.
    if isinstance(arguments.get("_apercu_ecran"), str):
        carte["_apercu_ecran"] = arguments["_apercu_ecran"]
    if isinstance(arguments.get("_apercu_classeur"), dict):
        carte["_apercu_classeur"] = deepcopy(arguments["_apercu_classeur"])
    # 0.93 : ce qui change dans le fichier de la personne, sans son chemin.
    if isinstance(arguments.get("_retouche_ecran"), dict):
        carte["_retouche_ecran"] = deepcopy(arguments["_retouche_ecran"])
    # 0.94 : une adresse, un compte ou un lien que la personne n'a pas donné (`venu_d_ailleurs`).
    if isinstance(arguments.get("_a_verifier"), list):
        carte["_a_verifier"] = list(arguments["_a_verifier"])
    if isinstance(carte.get("recherches"), list):
        carte["recherches"] = [
            {cle: valeur for cle, valeur in recherche.items() if not str(cle).startswith("_")}
            if isinstance(recherche, dict) else recherche
            for recherche in carte["recherches"]
        ]
    return carte


def cartes_du_fil(conversation_id: str | None) -> list[dict[str, Any]]:
    """0.91 (lot cartes, persona Camille) : les cartes qui attendent encore une
    réponse dans ce fil, pour que l'écran les retrouve au retour dans la
    conversation (rechargement, changement de fil pendant une longue reprise).
    Une carte consommée, remplacée ou perdue au redémarrage n'y est plus."""
    if not conversation_id:
        return []
    return [
        {"confirmation_id": ident, "tool_name": nom, "arguments": _arguments_de_la_carte(nom, arguments)}
        | proposition_d_accord_de_tache(nom)
        for ident, (nom, arguments, fil) in _pending.items() if fil == conversation_id
    ]


def proposition_d_accord_de_tache(nom: str) -> dict[str, bool]:
    """0.92 : la carte propose « Autoriser toute la tâche » (champ lu par l'écran)."""
    from app.services.accord_de_tache import OUTILS_QUI_OUVRENT

    return {"accord_tache_possible": True} if nom in OUTILS_QUI_OUVRENT else {}


def cartes_soeurs(conversation_id: str | None, tour: int | None) -> list[tuple[str, str, dict[str, Any]]]:
    """Les cartes encore en attente nées au même tour de ce fil (0.92, défaut D-01).

    Rend (identifiant, outil, arguments) ; rien n'est consommé ici."""
    if conversation_id is None or tour is None:
        return []
    return [(ident, nom, arguments) for ident, (nom, arguments, fil) in _pending.items()
            if fil == conversation_id and _tour_des_cartes.get(ident, 0) == tour]


def plusieurs_adresses_visibles(confirmation_id: str, *, fil: str | None) -> bool:
    """Lire À et Cc sur la carte en attente, sans consommer le choix ni exposer la copie cachée."""
    action = _pending.get(confirmation_id)
    if action is None or action[2] != fil or _base_tool_name(action[0]) != "send_email":
        return False
    adresses: set[str] = set()
    for champ in ("to", "cc"):
        valeur = action[1].get(champ)
        for ligne in valeur if isinstance(valeur, (list, tuple)) else [valeur]:
            if isinstance(ligne, str):
                adresses.update(a.strip() for a in re.split("[,;]", ligne) if a.strip())
    return len(adresses) > 1


def arguments_en_attente(confirmation_id: str, *, fil: str | None) -> dict[str, Any] | None:
    """Ce que porte une carte, sans la consommer. Même contrôle du fil."""
    action = _pending.get(confirmation_id)
    return action[1] if action is not None and action[2] == fil else None


def pop_pending(
    confirmation_id: str, *, fil: str | None = None,
) -> tuple[str, dict[str, Any], str | None] | None:
    """Consomme une carte si le fil correspond. Sinon, elle reste en attente."""
    action = _pending.get(confirmation_id)
    if action is None or fil != action[2]:
        return None
    if fil is None and action[0] in OUTILS_DOSSIER_LOCAL:
        return None
    _tour_des_cartes.pop(confirmation_id, None)
    return _pending.pop(confirmation_id, None)


def remettre_en_attente(confirmation_id: str, action: tuple[str, dict[str, Any], str | None], tour: int | None) -> None:
    """La carte consommée dont rien n'a commencé (accord impossible à noter) redevient confirmable, au même tour."""
    _pending[confirmation_id] = action
    _tour_des_cartes[confirmation_id] = tour or 0


# ---------------------------------------------------------------------------
# D1 : une même action ne doit produire qu'une carte de confirmation.
#
# Le garde BUG-121 (`sensitive_pending` côté boucle d'outils) ne couvre que la
# récursion. Un modèle qui répète send_email DANS un même tour empilait une
# carte par appel pour un unique envoi. On identifie donc l'action elle-même.
#
# Deux principes non négociables, dans cet ordre :
#   1. FAIL-OPEN — une empreinte incalculable renvoie None, donc la carte est
#      émise. Deux cartes de trop restent sûres ; une carte manquante serait un
#      envoi non confirmé.
#   2. Jamais fusionner deux envois distincts : l'empreinte porte sur tout ce
#      qui fait l'identité du message (destinataires, copie, objet, corps), pas
#      sur le seul nom d'outil.
# ---------------------------------------------------------------------------

# Alias observés pour un même champ : BUG-121 a vu le modèle halluciner
# `content` là où l'outil attend `body`. Ce n'est pas un second e-mail.
_ALIAS_CORPS = ("body", "content", "text", "message")


def _normaliser_adresses(valeur: Any) -> str | None:
    """Adresses en forme canonique, ou None si la valeur n'est pas exploitable."""
    if isinstance(valeur, str):
        brutes = [valeur]
    elif isinstance(valeur, (list, tuple)):
        brutes = [v for v in valeur if isinstance(v, str)]
        if len(brutes) != len(list(valeur)):
            return None
    elif valeur is None:
        return ""
    else:
        return None
    adresses = sorted({a.strip().lower() for a in brutes if a.strip()})
    return ",".join(adresses)


def empreinte_action(tool_name: str, arguments: dict[str, Any]) -> str | None:
    """Identité d'une action sensible, ou None si elle ne peut pas être établie.

    None = fail-open : l'appelant DOIT émettre la carte. On ne devine pas
    l'identité d'un envoi dont on ne comprend pas les arguments.
    """
    if tool_name != "send_email":
        # Un connecteur MCP homonyme n'a pas le même contrat que l'outil natif.
        # Faute d'identité connue, garder une carte par appel.
        return None

    from app.services.pdf_au_mail import ECRAN, PRIVE, PdfConfirme

    piece = None
    if isinstance(pdf := arguments.get(PRIVE), PdfConfirme):
        piece = (pdf.identifiant, pdf.empreinte, pdf.emission)
        arguments = {cle: valeur for cle, valeur in arguments.items() if cle not in (PRIVE, ECRAN)}
    connus = {
        "to", "cc", "subject", "is_html", *_ALIAS_CORPS,
        "_compte_ecran", "_confirmation_destination", "_ai_provenance", "_provenance_documents",
        "prevenir_sans_reponse_le",
        # Ce que le moteur ajoute à la carte ne change pas l'envoi : le même mail redemandé reste le même.
        "a_savoir", "_crochets_repris", "_a_verifier",
    }
    if arguments.keys() - connus:
        # Une copie cachée, une pièce jointe ou tout autre champ inconnu peut
        # changer l'envoi : ne jamais fusionner quand on ne sait pas l'évaluer.
        return None

    destinataires = _normaliser_adresses(arguments.get("to"))
    if not destinataires:
        return None  # sans destinataire, aucune identité fiable : fail-open

    copies = _normaliser_adresses(arguments.get("cc"))
    if copies is None:
        return None

    objet = arguments.get("subject")
    if objet is not None and not isinstance(objet, str):
        return None

    html = arguments.get("is_html", False)
    if not isinstance(html, bool):
        return None

    corps: str | None = None
    for cle in _ALIAS_CORPS:
        valeur = arguments.get(cle)
        if isinstance(valeur, str):
            if corps is not None and corps != valeur:
                return None
            corps = valeur
        elif valeur is not None:
            return None

    provenance = arguments.get("_ai_provenance")
    if provenance is not None:
        if not isinstance(provenance, dict):
            return None
        # La date est générée à chaque appel du modèle, pas choisie pour l'envoi.
        provenance = {cle: valeur for cle, valeur in provenance.items() if cle != "date"}

    try:
        # Une structure JSON évite les collisions dues aux séparateurs dans
        # l'objet ou le corps ; ce dernier n'est pas tronqué par l'envoi.
        return json.dumps([
            tool_name, destinataires, copies, (objet or "").strip(), corps or "", html,
            arguments.get("_compte_ecran"), arguments.get("_confirmation_destination"),
            provenance, arguments.get("_provenance_documents"), piece, arguments.get("prevenir_sans_reponse_le"),
        ], sort_keys=True, ensure_ascii=False)
    except (TypeError, ValueError):
        return None


_CLES_DU_DOCUMENT = frozenset({"format", "title", "content", "style", *CHAMPS_DU_DOCUMENT})
_FORMATS_DU_DOCUMENT = frozenset({"docx", "pptx", "xlsx", "pdf"})


def _donnees_excel_a_remettre_en_tableau(contenu: str) -> bool:
    """Repérer les listes, le CSV et les tabulations que le générateur Excel ne lit pas."""
    lignes = [ligne for ligne in contenu.splitlines() if ligne.strip() and not ligne.lstrip().startswith("#")]
    if lignes and lignes[0].strip().lower() in ("```csv", "```tsv", "```"):
        lignes = lignes[1:]
    if len(lignes) < 2 or lignes[0].lstrip().startswith(("|", "```", "{", "[")):
        return False
    if any("|" in ligne for ligne in lignes):
        return False
    if all(ligne.lstrip().startswith(("- ", "* ", "+ ", "• ")) for ligne in lignes):
        return True
    for separateur in (",", "\t", ";"):
        try:
            entete, premiere_ligne = csv.reader(lignes[:2], delimiter=separateur)
        except (csv.Error, ValueError):
            continue
        if len(entete) > 1 and len(premiere_ligne) == len(entete):
            return True
    return False


def refus_de_document(arguments: dict[str, Any], *, conversation_id: str | None = None) -> str | None:
    """Quatrième vague (Karim, Mistral, 08/12, N1) : un appel de
    `generate_document` sans `format` ni `title`, avec une clé parasite
    (« , »), passait en carte sans ligne Format et le Word par défaut sortait
    pour un PowerPoint demandé. Un appel sans format reconnu, sans contenu ou
    avec une clé inconnue est rendu au modèle, sans carte, avec une phrase
    qui lui fait refaire son appel. None : l'appel est bien formé."""
    problemes: list[str] = []
    fmt = arguments.get("format")
    if not isinstance(fmt, str) or fmt.strip().lower() not in _FORMATS_DU_DOCUMENT:
        problemes.append("« format » manque ou n'est pas docx, pptx, xlsx ou pdf")
    contenu = arguments.get("content")
    # 0.92 : un repère [[telechargement:…]] sans téléchargement de ce fil.
    from app.services.releve_facturation import refus_de_reference as refus_des_pieces
    from app.services.telechargement_web import refus_de_reference
    if refus_telechargement := refus_de_reference(contenu, conversation_id) or refus_des_pieces(contenu, conversation_id):
        problemes.append(refus_telechargement)
    if not isinstance(contenu, str) or not contenu.strip():
        problemes.append("« content » est vide")
    elif isinstance(fmt, str) and fmt.strip().lower() == "xlsx" and _donnees_excel_a_remettre_en_tableau(contenu):
        problemes.append(
            "pour Excel, « content » doit contenir un tableau Markdown, sans CSV ni tabulations ni liste à puces. "
            "Garde les données demandées, sépare les colonnes par |, place une ligne | --- | --- | "
            "après l’en-tête et commence chaque formule par ="
        )
    elif isinstance(fmt, str) and fmt.strip().lower() == "xlsx" and "=" in contenu:
        from app.services.skills.xlsx_generator import correction_de_tableau

        if conseil := correction_de_tableau(contenu):
            problemes.append("dans les formules Excel, " + conseil)
    parasites = sorted(repr(str(cle)) for cle in arguments
                       if not str(cle).startswith("_") and cle not in _CLES_DU_DOCUMENT)
    if parasites:
        problemes.append("clés inconnues : " + ", ".join(parasites))
    if not problemes:
        return None
    if problemes == [refus_telechargement]:
        return (
            "Appel refusé : aucun document n'a été créé et aucune carte n'a été montrée à "
            f"l'utilisateur ({refus_telechargement}). N'annonce aucun document ni aucune carte "
            "avant que cet appel soit accepté."
        )
    return (
        "Appel refusé : aucun document n'a été créé et aucune carte n'a été montrée à "
        "l'utilisateur (" + " ; ".join(problemes) + "). Refais maintenant l'appel de "
        "generate_document avec exactement trois arguments : format (pptx pour un "
        "PowerPoint, docx pour un Word, xlsx pour un Excel, pdf pour un PDF, celui que "
        "l'utilisateur a demandé), title et content. N'annonce aucun document ni aucune "
        "carte avant que cet appel soit accepté."
    )


#: Un titre Markdown sans son espace. « #Noël » seul reste un mot-dièse.
_TITRE_COLLE_RE = re.compile(r"(?m)^([ \t]*#{2,6})(?=[^\s#])")


def canoniser_arguments(
    tool_name: str, arguments: dict[str, Any], *, conversation_id: str | None = None,
) -> dict[str, Any]:
    """Ramène les alias d'un outil sensible sur les noms qu'il lit vraiment.

    Relevé par la relecture adversariale : `_send_email` ne lit que `body`. Un
    modèle qui écrit `content` produisait donc un e-mail au corps VIDE — et la
    déduplication aggravait le cas, puisque la carte conserve les arguments du
    premier appel reçu. Ce qui est montré à l'utilisateur doit être exactement
    ce qui partira.

    Un `body` déjà présent fait autorité : on ne l'écrase jamais.

    0.92 : pour generate_document, chaque repère [[telechargement:ADRESSE]]
    devient le tableau téléchargé dans ce fil ; la carte, l'aperçu et le
    fichier lisent les mêmes cellules.
    """
    if tool_name == "generate_document":
        from app.services import releve_facturation
        from app.services.telechargement_web import inserer_les_telechargements

        avec_donnees: dict[str, Any] = inserer_les_telechargements(arguments, conversation_id)
        if isinstance(contenu := avec_donnees.get("content"), str):
            # 0.93 : « ##Contact », sans espace, s'imprimait tel quel sur la diapositive.
            avec_donnees = {**avec_donnees, "content": releve_facturation.inserer(
                _TITRE_COLLE_RE.sub(r"\1 ", contenu), conversation_id, classeur=str(arguments.get("format")).strip().lower() == "xlsx")}
        return avec_donnees
    if _base_tool_name(tool_name) != "send_email":
        return arguments

    canonises = dict(arguments)
    if not isinstance(canonises.get("body"), str) or not canonises["body"]:
        for alias in _ALIAS_CORPS[1:]:
            valeur = canonises.get(alias)
            if isinstance(valeur, str) and valeur:
                canonises["body"] = valeur
                break
    return canonises


def champs_du_connecteur(publics: dict[str, Any]) -> dict[str, Any]:
    """Les champs déclarés du connecteur qui ressemblent à des champs internes de la carte."""
    return {cle: deepcopy(valeur) for cle, valeur in publics.items() if cle.startswith("_")}


def canoniser_pour_connecteur(
    tool_name: str, arguments: dict[str, Any], schema: Any = None
) -> dict[str, Any]:
    """Arguments publics d'un outil MCP : ceux que la carte montre et que le
    connecteur reçoit (relecture 6, réserve 7).

    Le corps recopié suit le schéma publié. Si le connecteur déclare `body`,
    l’alias utilisé quitte l’enveloppe publique quand le schéma l’ignore.
    """
    canonises = canoniser_arguments(tool_name, dict(arguments))
    proprietes = schema.get("properties") if isinstance(schema, dict) else None
    if "body" in canonises and "body" not in arguments and isinstance(proprietes, dict):
        if "body" not in proprietes:
            canonises.pop("body")
        else:
            for alias in _ALIAS_CORPS[1:]:
                if arguments.get(alias) == canonises["body"]:
                    if alias not in proprietes:
                        canonises.pop(alias)
                    break
    return deepcopy(canonises)


def _affirme_une_creation(texte: str) -> bool:
    """Repère une affirmation de création, sans confondre une négation explicite."""
    texte = unicodedata.normalize("NFC", texte)
    affirmation = re.compile(
        r"\b(?:créé(?:e|s|es)?|ajouté(?:e|s|es)?|enregistré(?:e|s|es)?|"
        r"cree(?:e|s|es)?|ajoute(?:e|s|es)?|enregistre(?:e|s|es)?|"
        r"(?:cr[eé]ation|enregistrement)\b.{0,80}?\b(?:r[eé]ussi(?:e|s|es)?|"
        r"effectu[eé](?:e|s|es)?|confirm[eé](?:e|s|es)?))\b",
        re.IGNORECASE,
    )
    negation = re.compile(r"\b(?:pas|non|jamais|rien|aucun(?:e)?)\b|n['’]", re.IGNORECASE)
    for proposition in re.split(r"[.,;:!?\n]|\bmais\b", texte, flags=re.IGNORECASE):
        for mention in affirmation.finditer(proposition):
            avant = proposition[:mention.start()]
            # Sans accent, « ajoute » peut être un impératif. En début de
            # proposition, ce n'est pas une preuve d'écriture accomplie.
            if mention.group().lower() in {"cree", "ajoute", "enregistre"} and not avant.strip():
                continue
            if re.search(
                r"\b(?:peut|peuvent|doit|doivent|devra|devront|devrait|devraient|"
                r"pourra|pourront|pourrait|pourraient|va|vont|sera|seront|serait|seraient)"
                r"(?:\s+\w+){0,3}\s*$", avant, re.IGNORECASE,
            ):
                continue
            if (mention.group().lower().startswith("enregistr")
                    and re.search(r"\bd[eé]j[aà]\s*$", avant, re.IGNORECASE)):
                continue
            if not negation.search(proposition[:mention.end()]):
                return True
    return False


def resultat_pour_l_ecran(nom: str, resultat: str) -> str:
    """La confirmation alimente la bulle et l'aperçu, pas le modèle."""
    try:
        donnees = json.loads(resultat)
    except (ValueError, TypeError):
        return resultat
    confirmations = {
        "create_contact": "Contact créé.",
        "create_project": "Projet créé.",
        "create_task": "Tâche créée.",
        "create_invoice": "Brouillon créé dans Devis et factures.",
    }
    if nom in confirmations:
        succes = isinstance(donnees, dict) and donnees.get("success") is True
        if isinstance(donnees, dict) and donnees.get("already_existed") is True:
            ignores = donnees.get("champs_ignores")
            if isinstance(ignores, list) and ignores and all(isinstance(c, str) for c in ignores):
                return "Cet élément existe déjà. Ces informations n'ont pas été enregistrées : " + ", ".join(ignores) + "."
            return "Cet élément existe déjà. Aucune nouvelle création n'est confirmée."
        if not succes or donnees.get("error"):
            # Conserver la cause lisible, sauf si elle annonce une création
            # que le statut ne confirme pas.
            if isinstance(donnees, dict):
                for cle in ("error", "message"):
                    message = donnees.get(cle)
                    if isinstance(message, str) and message.strip() and not _affirme_une_creation(message):
                        return message
            return "La création n'est pas confirmée. Vérifie dans l'application avant de réessayer."
    if isinstance(donnees, dict):
        message = donnees.get("message")
        if isinstance(message, str) and message.strip():
            return message
        erreur = donnees.get("error")
        if isinstance(erreur, str) and erreur.strip():
            return f"L'action n'a pas abouti : {erreur}"
        if donnees.get("success") is False:
            return "L'action n'a pas abouti. Vérifie les informations de la carte."
    if nom in confirmations:
        return confirmations[nom]

    def texte(valeur: Any) -> str:
        if isinstance(valeur, dict):
            return "; ".join(
                f"{str(cle).replace('_', ' ').capitalize()} : {texte(contenu)}"
                for cle, contenu in valeur.items() if cle != "success"
            )
        if isinstance(valeur, list):
            return "; ".join(texte(element) for element in valeur)
        if isinstance(valeur, bool):
            return "oui" if valeur else "non"
        return "non renseigné" if valeur is None else str(valeur)

    # Les résultats de lecture d'un connecteur contiennent aussi des faits :
    # les rendre lisibles plutôt que les remplacer par un simple accusé.
    rendu = texte(donnees).strip()
    return (rendu if rendu.endswith((".", "!", "?")) else rendu + ".") if rendu else "Action exécutée."
