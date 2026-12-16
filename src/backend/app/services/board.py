"""
THÉRÈSE v2 - Board de Décision - Service

Service pour la délibération multi-conseillers.
Persistance SQLite pour les décisions.
"""

import asyncio
import json
import logging
import os
from collections.abc import Awaitable, Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, AsyncGenerator
from urllib.parse import urlsplit
from uuid import uuid4

from app.config import settings
from app.models.board import (
    ADVISOR_CONFIG,
    AdvisorOpinion,
    AdvisorRole,
    BoardDecision,
    BoardDeliberationChunk,
    BoardMode,
    BoardRequest,
    BoardSynthesis,
    FournisseurDuBoard,
    FournisseursDuBoard,
    ModeleDuBoard,
)
from app.models.entities import BoardDecisionDB, Preference
from app.models.schemas_escalation import PlafondsDebat, PlafondsParMode
from app.services import token_tracker
from app.services.circuit_breaker import get_circuit_breaker
from app.services.envoi_fournisseur import SuiviGeneration
from app.services.llm import (
    LLMProvider,
    get_llm_service,
    get_llm_service_for_provider,
    load_therese_md,
)
from app.services.llm import Message as LLMMessage
from app.services.memory_card_context import destination_cloud
from app.services.modeles_catalogue import (
    frontier,
    libelle_modele,
    max_tokens_recommande,
    modeles_ordonnes,
)
from app.services.ollama_capabilites import est_modele_ollama_cloud
from app.services.providers.base import CacheAnthropic
from app.services.user_profile import get_cached_profile
from app.services.web_search import RechercheWebRefusee, get_web_search_service
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select

from .error_handler import ErreurPourEcran

logger = logging.getLogger(__name__)

_REFUS_OLLAMA_DISTANT = (
    "Le mode Souverain nécessite un serveur Ollama sur cet ordinateur. "
    "Vérifie l’adresse du serveur dans Paramètres."
)

_RECHERCHE_WEB_COUPEE = (
    "[Recherche web coupée par l'utilisateur : aucune source externe "
    "n'a été consultée. Paramètres > Services pour la réactiver.]"
)
_RECHERCHE_WEB_INDISPONIBLE = "La recherche web est indisponible."
_RESULTATS_WEB_NON_PARTAGES = "Impossible de transmettre les résultats web aux conseillers."


def _fournisseur_board_indisponible(fournisseur: str) -> ErreurPourEcran:
    return ErreurPourEcran(
        f"Le fournisseur {fournisseur} du Board est temporairement indisponible. "
        "Réessaie plus tard ou choisis explicitement un autre conseiller."
    )


@contextmanager
def _autoriser_requete_board(fournisseur: str) -> Iterator[None]:
    if fournisseur == LLMProvider.OLLAMA.value:
        yield
        return
    with get_circuit_breaker().autoriser_requete(fournisseur) as autorisee:
        if not autorisee:
            raise _fournisseur_board_indisponible(fournisseur)
        yield


# ============================================================
# Sonde de dérive du catalogue (lot A2, 0.48)
#
# Le frontier de chaque fournisseur est un choix ÉDITORIAL relevé en doc ;
# la sonde vérifie seulement qu'il existe ENCORE dans la liste /models du
# fournisseur. Dérive = frontier ABSENT de la liste. Endpoint indisponible
# = PAS une dérive (drapeau inchangé, re-tentative le lendemain). JAMAIS
# de bascule de modèle : l'information remonte, la décision reste
# éditoriale. État au niveau MODULE : BoardService est recréé à chaque
# requête (patron des registres 0.47).
# ============================================================

#: fournisseur -> None (non sondé) | False (frontier vérifié) | True (absent)
_etat_catalogue: dict[str, bool | None] = {}
#: 0.91 (point 17 quindecies) : fournisseur -> identifiants de sa liste /models
#: au dernier sondage réussi, pour vérifier chaque modèle choisi, pas
#: seulement la tête de liste.
_ids_sondes: dict[str, set[str]] = {}
_date_derniere_sonde: str | None = None
_verrou_sonde = asyncio.Lock()

def contenu_exploitable(texte: str | None) -> bool:
    """Un avis doit porter du SENS, pas seulement des caractères.

    Revue Soso passe 2 (finding 3) : « ... », « --- » ou « ?! » survivent à
    `strip()` et passaient donc pour un avis valide, synthétisé et sauvegardé.
    On exige au moins un caractère alphanumérique.
    """
    return any(caractere.isalnum() for caractere in (texte or ""))


#: Plancher de sortie d'un conseiller cloud à effort max : le raisonnement
#: décompte du plafond, 4096 pouvait rendre un avis vide (panel 0.48).
PLANCHER_MAX_TOKENS_CONSEILLER = 16000

#: fournisseur -> (URL /models, mode d'authentification)
_SONDES: dict[str, tuple[str, str]] = {
    "openai": ("https://api.openai.com/v1/models", "bearer"),
    "grok": ("https://api.x.ai/v1/models", "bearer"),
    "mistral": ("https://api.mistral.ai/v1/models", "bearer"),
    "anthropic": ("https://api.anthropic.com/v1/models", "x-api-key"),
    # B-019 : la clé Gemini part dans l'en-tête documenté par Google, plus
    # dans la chaîne de requête (l'ancien mode s'appelait « query-key »).
    "gemini": (
        "https://generativelanguage.googleapis.com/v1beta/models",
        "x-goog-api-key",
    ),
}

#: 0.91 (point 17 quindecies) : les listes PUBLIQUES, lues par la sonde de
#: dérive seule, sans clé. Hors de `_SONDES`, que `verification_cle` partage :
#: une liste publique répond 200 à n'importe qui et ne prouve rien sur une
#: clé (la clé Synthetic doit rester « non_verifiable »).
_LISTES_PUBLIQUES: dict[str, str] = {
    # L'exemple de Ludo, même liste que le sélecteur du chat ; ses modèles
    # tournent, un modèle choisi au Board puis retiré doit s'annoncer.
    "synthetic": "https://api.synthetic.new/openai/v1/models",
}


def _cle_configuree(fournisseur: str) -> str | None:
    import os

    from app.services.llm import _get_api_key_from_db
    from app.services.modeles_catalogue import CATALOGUE

    try:
        cle = _get_api_key_from_db(fournisseur)
        if cle:
            return str(cle)
    except Exception:  # noqa: BLE001 - la sonde ne casse jamais le Board
        pass
    for var in CATALOGUE[fournisseur].env_vars:
        cle = os.getenv(var)
        if cle:
            return cle
    return None


def _ids_de_la_reponse(fournisseur: str, corps: dict[str, Any]) -> set[str]:
    if fournisseur == "gemini":
        # {"models": [{"name": "models/gemini-..."}]} - comparer le nom court
        return {
            str(m.get("name", "")).removeprefix("models/")
            for m in corps.get("models", [])
        }
    return {str(m.get("id", "")) for m in corps.get("data", [])}


async def _sonder_un(fournisseur: str, cle: str, client: Any) -> None:
    if fournisseur in _LISTES_PUBLIQUES:
        url, mode = _LISTES_PUBLIQUES[fournisseur], "public"
    else:
        url, mode = _SONDES[fournisseur]
    try:
        # Panel 0.48 : les endpoints paginent (Anthropic limit défaut 20,
        # Gemini pageSize défaut 50) - sans page large, un frontier présent
        # mais hors première page serait déclaré en dérive à tort.
        if mode == "public":
            # Liste publique : la clé ne part pas.
            reponse = await client.get(url, timeout=5.0)
        elif mode == "bearer":
            reponse = await client.get(
                url, headers={"Authorization": f"Bearer {cle}"}, timeout=5.0
            )
        elif mode == "x-api-key":
            reponse = await client.get(
                url,
                headers={"x-api-key": cle, "anthropic-version": "2023-06-01"},
                params={"limit": 1000},
                timeout=5.0,
            )
        else:  # x-goog-api-key (Gemini)
            reponse = await client.get(
                url,
                headers={"x-goog-api-key": cle},
                params={"pageSize": 1000},
                timeout=5.0,
            )
        reponse.raise_for_status()
        ids = _ids_de_la_reponse(fournisseur, reponse.json())
    except Exception as e:  # noqa: BLE001 - indisponible = PAS une dérive
        logger.info("Sonde catalogue %s indisponible : %s", fournisseur, e)
        return
    _ids_sondes[fournisseur] = ids
    modele = frontier(fournisseur)
    if not modele:
        return
    if not _verifiable(fournisseur, modele, ids):
        # Rien à conclure : ni dérive, ni présence vérifiée.
        _etat_catalogue.pop(fournisseur, None)
        return
    _etat_catalogue[fournisseur] = modele not in ids
    if _etat_catalogue[fournisseur]:
        logger.warning(
            "Dérive catalogue : %s n'expose plus %s", fournisseur, modele
        )


async def sonder_catalogue(client: Any = None) -> None:
    """Sonde les fournisseurs à clé configurée - au plus une fois par jour.

    Sondes PARALLÈLES, timeout global 6 s : jamais cinq timeouts en série
    avant le premier chunk d'une délibération.
    """
    global _date_derniere_sonde
    from datetime import datetime
    from zoneinfo import ZoneInfo

    aujourd_hui = datetime.now(ZoneInfo("Europe/Paris")).date().isoformat()
    async with _verrou_sonde:
        if _date_derniere_sonde == aujourd_hui:
            return
        cibles = {
            nom: cle
            for nom in (*_SONDES, *_LISTES_PUBLIQUES)
            if (cle := _cle_configuree(nom))
        }
        # La date se pose même sans cible : re-tentative demain, pas en boucle.
        _date_derniere_sonde = aujourd_hui
        if not cibles:
            return
        if client is None:
            from app.services.http_client import get_http_client

            client = await get_http_client()
        try:
            async with asyncio.timeout(6.0):
                await asyncio.gather(
                    *(
                        _sonder_un(nom, cle, client)
                        for nom, cle in cibles.items()
                    ),
                    return_exceptions=True,
                )
        except TimeoutError:
            logger.info("Sonde catalogue : timeout global (6 s)")


def derives_connues() -> dict[str, bool]:
    """Les fournisseurs dont le frontier est ABSENT de leur liste."""
    return {nom: True for nom, etat in _etat_catalogue.items() if etat is True}


def _verifiable(fournisseur: str, modele: str, ids: set[str]) -> bool:
    """Un modèle se vérifie-t-il dans cette liste ?

    0.91 : les alias ``syn:`` de Synthetic ne sont pas prouvés présents dans
    sa liste publique (rien dans le dépôt ne le montre). Si la liste ne porte
    aucun alias, leur absence ne dit rien : sinon la sonde annoncerait chaque
    jour une fausse dérive de la tête de liste.
    """
    if fournisseur == "synthetic" and modele.startswith("syn:"):
        return any(i.startswith("syn:") for i in ids)
    return True


def derives_des_modeles(choisis: dict[str, list[str]]) -> dict[str, list[str]]:
    """Les modèles choisis ABSENTS de la liste de leur fournisseur.

    0.91 (point 17 quindecies) : la sonde vaut par modèle, plus seulement par
    fournisseur. Un fournisseur non sondé (pas de sonde, endpoint indisponible)
    n'est jamais déclaré en dérive. La tête de liste absente est déjà annoncée
    par fournisseur (``derives_connues``) : elle n'est pas répétée ici. Jamais
    de bascule : l'information remonte.
    """
    derives: dict[str, list[str]] = {}
    for fournisseur, modeles in choisis.items():
        ids = _ids_sondes.get(fournisseur)
        if ids is None:
            continue
        tete = frontier(fournisseur)
        absents = [
            m for m in dict.fromkeys(modeles)
            if m and m != tete and _verifiable(fournisseur, m, ids) and m not in ids
        ]
        if absents:
            derives[fournisseur] = absents
    return derives


def etat_catalogue(fournisseur: str | None) -> bool | None:
    """None = non sondé, False = vérifié présent, True = absent (dérive)."""
    if not fournisseur:
        return None
    return _etat_catalogue.get(fournisseur)


# ============================================================
# 0.90, lot B : le Board choisit ses fournisseurs parmi les clés saisies
#
# Promesse de l'annonce du 05/12 : le Board marche dès une seule clé. Chaque
# conseiller garde son fournisseur historique s'il a sa clé ; sinon il prend
# un fournisseur disponible, réparti pour étaler la charge. Le choix de
# l'écran passe dans la requête. JAMAIS de bascule silencieuse : un
# fournisseur demandé sans clé au moment de lancer est une erreur qui le
# nomme. Seule la présence d'une clé est lue, jamais sa valeur.
# ============================================================

#: Fournisseurs historiques des cinq conseillers, dans l'ordre des rôles.
_FOURNISSEURS_HISTORIQUES = ("anthropic", "openai", "grok", "mistral", "gemini")

#: Les noms lisibles, pour les messages d'erreur (même table que l'interface).
_LIBELLES = {
    "anthropic": "Anthropic", "openai": "OpenAI", "gemini": "Google Gemini",
    "mistral": "Mistral", "grok": "xAI", "openrouter": "OpenRouter",
    "perplexity": "Perplexity", "deepseek": "DeepSeek", "infomaniak": "Infomaniak",
    "glm": "Zhipu GLM", "kimi": "Moonshot Kimi", "qwen": "Alibaba Qwen",
    "minimax": "MiniMax", "synthetic": "Synthetic",
}

AUCUNE_CLE_POUR_LE_BOARD = (
    "Aucune clé d’IA n’est saisie : le Board en mode Cloud en demande au moins une. "
    "Ajoute-la dans Paramètres > Service d’IA, ou passe en mode Souverain."
)


def libelle_du_fournisseur(fournisseur: str) -> str:
    return _LIBELLES.get(fournisseur, fournisseur)


def fournisseurs_du_board() -> list[str]:
    """Les fournisseurs cloud que le Board sait interroger, historiques d'abord."""
    from app.services.modeles_catalogue import CATALOGUE

    autres = [
        nom for nom, fiche in CATALOGUE.items()
        if nom != LLMProvider.OLLAMA.value and fiche.env_vars and nom not in _FOURNISSEURS_HISTORIQUES
    ]
    return [*_FOURNISSEURS_HISTORIQUES, *autres]


def fournisseurs_avec_cle() -> list[str]:
    """Les fournisseurs cloud dont une clé est saisie (même règle que le chat, B-200)."""
    from app.services.llm import _cle_depuis_environnement, _get_api_key_from_db

    disponibles: list[str] = []
    for nom in fournisseurs_du_board():
        try:
            presente = bool(_get_api_key_from_db(nom) or _cle_depuis_environnement(nom))
        except Exception:  # noqa: BLE001 - une lecture ratée n'est pas une clé
            presente = False
        if presente:
            disponibles.append(nom)
    return disponibles


def choix_par_defaut(
    disponibles: list[str],
    conseillers: list[AdvisorRole] | None = None,
    principal: str | None = None,
) -> dict[AdvisorRole, str | None]:
    """Le fournisseur proposé à chaque conseiller.

    0.91 (testeurs du 06/12) : le service principal pour les cinq quand sa
    clé est saisie. Le tourniquet envoyait deux conseillers chez un service
    que la personne n'avait jamais choisi ; l'écran Décision change toujours
    un conseiller à la main.

    Sans clé pour le service principal (0.90, lot B) : son fournisseur
    historique s'il a sa clé ; sinon les fournisseurs disponibles, en
    tourniquet, en commençant par ceux qu'aucun conseiller n'occupe déjà
    (étaler la charge, garder des regards différents).
    """
    roles = conseillers or list(AdvisorRole)
    if principal and principal in disponibles:
        return {role: principal for role in roles}
    choix: dict[AdvisorRole, str | None] = {}
    sans_le_sien: list[AdvisorRole] = []
    for role in roles:
        historique = str(ADVISOR_CONFIG[role].get("preferred_provider") or "")
        if historique in disponibles:
            choix[role] = historique
        else:
            sans_le_sien.append(role)
    if not disponibles:
        return {role: None for role in roles}
    occupes = {f for f in choix.values() if f}
    ordre = [f for f in disponibles if f not in occupes] + [f for f in disponibles if f in occupes]
    for i, role in enumerate(sans_le_sien):
        choix[role] = ordre[i % len(ordre)]
    return {role: choix[role] for role in roles}


def resoudre_les_fournisseurs(
    demandes: dict[str, str] | None,
    conseillers: list[AdvisorRole],
    disponibles: list[str],
    principal: str | None = None,
) -> dict[AdvisorRole, str]:
    """Le fournisseur qui recevra la question, conseiller par conseiller.

    Lève une ErreurPourEcran qui NOMME le fournisseur et le conseiller quand
    le choix n'a pas de clé : jamais de remplacement silencieux.
    """
    if not disponibles:
        raise ErreurPourEcran(AUCUNE_CLE_POUR_LE_BOARD)
    connus = set(fournisseurs_du_board())
    defauts = choix_par_defaut(disponibles, conseillers, principal)
    resolus: dict[AdvisorRole, str] = {}
    sans_cle: dict[str, list[str]] = {}
    for role in conseillers:
        nom_du_conseiller = ADVISOR_CONFIG[role]["name"]
        demande = (demandes or {}).get(role.value)
        if demande is None:
            resolus[role] = defauts[role] or disponibles[0]
            continue
        if demande not in connus:
            raise ErreurPourEcran(
                f"{nom_du_conseiller} : « {demande} » n’est pas un fournisseur que le Board sait "
                "interroger en mode Cloud. Choisis-en un autre sur l’écran Décision."
            )
        if demande not in disponibles:
            sans_cle.setdefault(demande, []).append(nom_du_conseiller)
            continue
        resolus[role] = demande
    if sans_cle:
        # Tous les manques d'un coup, chacun avec ses conseillers : corriger
        # l'écran une fois, pas une erreur par relance.
        manques = [
            f"{libelle_du_fournisseur(f)} ({', '.join(noms)})" for f, noms in sans_cle.items()
        ]
        debut = (
            f"La clé {manques[0]} n’est plus saisie"
            if len(manques) == 1
            else f"Les clés {', '.join(manques[:-1])} et {manques[-1]} ne sont plus saisies"
        )
        raise ErreurPourEcran(
            f"{debut}. Choisis un autre fournisseur sur l’écran Décision, ou ajoute la clé dans "
            "Paramètres > Service d’IA. Le Board n’a interrogé personne."
        )
    return resolus


async def modeles_du_board(fournisseur: str) -> list[str]:
    """Les modèles qu'un conseiller peut recevoir chez ce fournisseur.

    0.91 (réponse de Ludo du 07/12, carte val-2026-12-07-14) : chez Synthetic,
    la liste en ligne, lue comme le sélecteur du chat (même fonction), avec
    repli sur le catalogue. Ailleurs, le catalogue. THERESE_SONDE_CATALOGUE=off
    coupe la lecture en ligne, comme la sonde (les tests le posent).
    """
    if fournisseur == "synthetic" and os.environ.get("THERESE_SONDE_CATALOGUE", "on") != "off":
        from app.services import http_client
        from app.services.providers.synthetic import modeles_synthetic_en_ligne

        try:
            client = await http_client.get_http_client()
        except Exception:  # noqa: BLE001 - sans client, le catalogue
            catalogue: list[str] = modeles_ordonnes(fournisseur)
            return catalogue
        en_ligne: list[str] = await modeles_synthetic_en_ligne(client)
        return en_ligne
    ordonnes: list[str] = modeles_ordonnes(fournisseur)
    return ordonnes


def resoudre_les_modeles(
    demandes: dict[str, str] | None,
    fournisseurs: dict[AdvisorRole, str],
    listes: dict[str, list[str]] | None = None,
) -> dict[AdvisorRole, str | None]:
    """Le modèle que recevra chaque conseiller chez son fournisseur.

    0.91 (point 17 quindecies, Ludo le 07/12) : plusieurs modèles chez un même
    fournisseur, par exemple cinq modèles ouverts chez Synthetic. Sans
    demande, la tête de liste du catalogue, comme avant (requêtes des écrans
    précédents, choix gardés des testeurs). Un modèle que le fournisseur ne
    propose pas arrête le Board AVANT tout appel, en nommant le conseiller,
    le modèle et le fournisseur : jamais de remplacement silencieux.
    ``listes`` : les listes lues en ligne (Synthetic), en plus du catalogue.
    """
    resolus: dict[AdvisorRole, str | None] = {}
    refus: list[str] = []
    for role, fournisseur in fournisseurs.items():
        demande = (demandes or {}).get(role.value)
        if not demande:
            resolus[role] = frontier(fournisseur)
            continue
        proposes = (listes or {}).get(fournisseur) or modeles_ordonnes(fournisseur)
        if demande not in proposes and demande not in modeles_ordonnes(fournisseur):
            refus.append(
                f"{ADVISOR_CONFIG[role]['name']} : « {libelle_modele(demande)} » "
                f"({demande}) n’est pas proposé par {libelle_du_fournisseur(fournisseur)}"
            )
            continue
        resolus[role] = demande
    if refus:
        raise ErreurPourEcran(
            f"{' ; '.join(refus)}. Choisis un autre modèle sur l’écran Décision. "
            "Le Board n’a interrogé personne."
        )
    return resolus


def _verifier_la_synthese(principal: str, disponibles: list[str]) -> None:
    """La synthèse passe par le service d'IA principal : sans sa clé, elle
    échouerait APRÈS les cinq avis payés. On le dit avant tout appel."""
    if principal == LLMProvider.OLLAMA.value or principal in disponibles:
        return
    raise ErreurPourEcran(
        f"La synthèse du Board passe par ton service d’IA principal, "
        f"{libelle_du_fournisseur(principal)}, dont la clé n’est pas saisie. "
        "Choisis un service principal dans Paramètres > Service d’IA. "
        "Le Board n’a interrogé personne."
    )


_JOURS_FR = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")
_MOIS_FR = (
    "janvier", "février", "mars", "avril", "mai", "juin",
    "juillet", "août", "septembre", "octobre", "novembre", "décembre",
)


def _maintenant_du_poste() -> datetime:
    """L'heure du poste avec son décalage, comme la date du chat (B-1528)."""
    return datetime.now().astimezone()


def _consigne_du_conseiller(consigne: str, user_context: str) -> str:
    """La consigne d'un conseiller, avec la date du jour puis le profil.

    0.91 (testeurs du 06/12) : sans date, des conseillers proposaient des
    échéances déjà passées. Seule la synthèse la recevait (prepare_context
    sans consigne propre) ; elle n'est donc pas ajoutée une seconde fois là.
    """
    maintenant = _maintenant_du_poste()
    date_du_jour = (
        f"{_JOURS_FR[maintenant.weekday()]} {maintenant.day} "
        f"{_MOIS_FR[maintenant.month - 1]} {maintenant.year}"
    )
    bloc_date = (
        f"## Date du jour\nNous sommes le {date_du_jour} "
        f"(date ISO : {maintenant.date().isoformat()}, heure du poste). Les dates "
        "relatives partent de ce jour ; une échéance, un calendrier ou une "
        "prévision que tu proposes commence aujourd'hui ou plus tard, jamais avant."
    )
    morceaux = [consigne, bloc_date]
    if user_context:
        morceaux.append(user_context)
    return "\n\n".join(morceaux)


def _service_principal() -> str | None:
    try:
        return str(get_llm_service().config.provider.value)
    except Exception:  # noqa: BLE001 - l'écran s'en passe
        return None


def verifier_service_board(demande: BoardRequest, principal: str | None = None) -> None:
    """R7. Même en local, seul le dirigeant peut changer de service principal."""
    if principal is None:
        principal = _service_principal()
    if principal == "chatgpt" or "chatgpt" in (demande.fournisseurs or {}).values():
        raise ErreurPourEcran(
            "L’abonnement ChatGPT est réservé au chat, choisis un service avec clé "
            "ou Ollama comme service principal pour utiliser le Board."
        )


async def fournisseurs_pour_l_ecran() -> FournisseursDuBoard:
    disponibles = fournisseurs_avec_cle()
    principal = _service_principal()
    modele_principal = None
    tarif_principal = None
    synthese_locale = None
    if principal:
        try:
            config = get_llm_service().config
            if config.provider.value == principal:
                modele_principal = config.model
                if modele_principal:
                    synthese_locale = _ollama_local(config)
                    tarif_principal = synthese_locale or token_tracker.get_token_tracker().tarif_connu(
                        modele_principal
                    )
        except Exception:
            logger.debug("Le modèle de synthèse n’a pas pu être lu.")
    offres = []
    for fournisseur in disponibles:
        modele = frontier(fournisseur)
        offres.append(FournisseurDuBoard(
            fournisseur=fournisseur,
            modele=modele,
            tarif_connu=tarif_connu_board(fournisseur, modele) if modele else None,
            modeles=[
                ModeleDuBoard(
                    id=m, nom=libelle_modele(m), tarif_connu=tarif_connu_board(fournisseur, m),
                )
                for m in await modeles_du_board(fournisseur)
            ],
        ))
    return FournisseursDuBoard(
        synthese=principal,
        synthese_modele=modele_principal,
        synthese_tarif_connu=tarif_principal,
        synthese_locale=synthese_locale,
        disponibles=offres,
        par_defaut={
            role.value: f for role, f in choix_par_defaut(disponibles, principal=principal).items()
        },
        historiques={
            role.value: str(ADVISOR_CONFIG[role].get("preferred_provider") or "")
            for role in AdvisorRole
        },
    )


def validate_advisor_providers() -> bool:
    """
    Vérifie que les 5 conseillers utilisent des providers distincts.

    Returns:
        True si 5 providers distincts, False sinon
    """
    providers_used = set()
    for _role, config in ADVISOR_CONFIG.items():
        provider = config.get("preferred_provider")
        if provider in providers_used:
            logger.warning(f"Provider {provider} utilisé par plusieurs conseillers!")
            return False
        providers_used.add(provider)

    if len(providers_used) != 5:
        logger.warning(f"Seulement {len(providers_used)} providers distincts au lieu de 5")
        return False

    logger.info(f"Validation OK: 5 providers distincts ({', '.join(providers_used)})")
    return True


def _get_user_context() -> str:
    """
    Récupère le contexte utilisateur (profil + THERESE.md).

    Returns:
        Texte de contexte à injecter dans le system prompt des conseillers
    """
    context_parts = []

    # Profil utilisateur
    profile = get_cached_profile()
    if profile and profile.name:
        # format_brief : on omet l'identite legale (SIRET/TVA/NDA), inutile aux
        # conseillers et bruyante dans une deliberation strategique.
        context_parts.append(f"## Utilisateur\n{profile.format_brief()}")

    # THERESE.md
    therese_md = load_therese_md()
    if therese_md:
        # Limiter à 8000 chars pour ne pas surcharger le contexte des conseillers
        content = therese_md[:8000]
        if len(therese_md) > 8000:
            content += "\n\n[... Consignes tronquées ...]"
        context_parts.append(f"## Consignes de Thérèse\n{content}")

    if context_parts:
        return "\n\n".join(context_parts)
    return ""



def _refus_modele_cloud(modele: str) -> str:
    """B-1156 : message du mode souverain face à un modèle Ollama Cloud."""
    return (
        f"Mode souverain : « {modele} » est un modèle Ollama Cloud, traité en ligne "
        "par ollama.com. Choisis un modèle installé sur ton ordinateur."
    )


class PlafondBoardAtteint(ErreurPourEcran):
    """Le débat se clôt pour plafond, même si seul un conseiller est bloqué."""


def plafonds_debat(*, local: bool) -> PlafondsDebat:
    """Relire le choix enregistré avant le débat, même au premier lancement."""
    from app.models.database import get_sync_session

    try:
        with get_sync_session() as session:
            valeur = session.exec(
                select(Preference.value).where(Preference.key == "plafonds_debat")
            ).one_or_none()
        modes = PlafondsParMode.depuis_preference(valeur)
    except Exception as erreur:
        # Des préférences illisibles ne valent pas accord pour dépenser 3 $.
        raise ErreurPourEcran(
            "Impossible de lire les plafonds du débat. Vérifie-les dans Paramètres."
        ) from erreur
    if local:
        return PlafondsDebat(**modes.local.model_dump())
    return modes.cloud


def _ollama_local(config: Any) -> bool:
    """Le service principal peut aussi être un serveur distant ou Ollama Cloud."""
    return config.provider.value == LLMProvider.OLLAMA.value and destination_cloud(config) is None


def _verifier_service_souverain(config: Any) -> None:
    """Vérifier le service réellement obtenu pour chaque avis et pour la synthèse."""
    if est_modele_ollama_cloud(config.model or ""):
        raise ErreurPourEcran(_refus_modele_cloud(config.model))
    if not _ollama_local(config):
        raise ErreurPourEcran(_REFUS_OLLAMA_DISTANT)


def tarif_connu_board(fournisseur: str, modele: str) -> bool:
    """Ollama est sans coût, même si le nom du modèle figure dans la grille."""
    if fournisseur == LLMProvider.OLLAMA.value:
        return True
    return bool(token_tracker.get_token_tracker().tarif_connu(modele))


def _jetons_estimes(texte: str) -> int:
    return len(texte.split()) * 2


def verifier_plafonds_board(
    llm_service: Any, input_text: str, *, message: str | None = None,
) -> None:
    """À appeler sous le sémaphore, juste avant chaque envoi, reprises comprises.

    Comme le chat, on projette le coût de tout le prompt. Seule la question
    compte pour la limite de taille d'un message, sans le fil des conseillers.
    """
    config = llm_service.config
    verdict = token_tracker.get_token_tracker().check_limits(
        _jetons_estimes(input_text),
        model=config.model,
        local=_ollama_local(config),
        taille_message=_jetons_estimes(message) if message is not None else None,
        board=True,
    )
    _exiger_plafonds_board(verdict)


def _exiger_plafonds_board(verdict: dict[str, Any]) -> None:
    if not verdict["allowed"]:
        raise PlafondBoardAtteint(" ".join(verdict["errors"]))


def verifier_budget_cloud() -> None:
    """Contrôler le cumul Cloud sans imputer de coût à la prochaine étape."""
    _exiger_plafonds_board(token_tracker.get_token_tracker().check_limits(0, board=True))


def _mesure_board(
    llm_service: Any, entree: str, sortie: str, usage: dict[str, int],
) -> dict[str, Any]:
    """Sans mesure du prix, conserver le nombre de jetons et la destination."""
    fournisseur = llm_service.config.provider.value
    local = _ollama_local(llm_service.config)
    return {
        "provider": fournisseur,
        "local": local,
        "model": llm_service.config.model,
        "input_tokens": usage.get("input_tokens", _jetons_estimes(entree)),
        "output_tokens": usage.get("output_tokens", _jetons_estimes(sortie)),
        "cost_eur": 0.0 if local else None,
        "tarif_connu": local,
    }


@dataclass
class _ReponseAvis:
    """Réponse en cours de lecture et relevé du fournisseur, s’il arrive."""

    texte: str = ""
    jetons: dict[str, int] = field(default_factory=dict)
    mesure: dict[str, Any] = field(default_factory=dict)


class BoardService:
    """Service pour les délibérations du board."""

    _providers_validated: bool = False

    def __init__(self, session: AsyncSession | None = None):
        self._session = session
        self._web_search = get_web_search_service()  # B-1484 : moteur choisi
        # Revue jalon (F3) : persistance en vol, attendue par la route avant
        # tout verdict cancelled/done.
        self._persistance_en_cours: "asyncio.Task[None] | None" = None
        self._last_web_sources: list[dict[str, str]] = []
        self._last_synthesis_usage: dict[str, str | int | float | bool | None] = {}
        self.releves_avis: dict[str, dict[str, Any]] = {}
        # Validation unique au premier usage
        if not BoardService._providers_validated:
            validate_advisor_providers()
            BoardService._providers_validated = True

    async def _search_web_for_context(self, question: str) -> str:
        """
        Effectue une recherche web pour enrichir le contexte des conseillers.

        Args:
            question: La question stratégique posée

        Returns:
            Contexte web, chaîne vide si la recherche est sans résultat,
            ou motif d'absence de contexte.
        """
        try:
            self._last_web_sources = []
            logger.info(f"Recherche web pour le Board: {question[:50]}...")
            response = await self._web_search.search(question, max_results=5)

            if response.indisponible:
                return _RECHERCHE_WEB_INDISPONIBLE
            if not response.results:
                logger.info("Aucun résultat de recherche web")
                return ""

            # Format results for injection
            results_text = "## Recherche Web (informations actualisées)\n\n"
            sources = []
            for i, result in enumerate(response.results, 1):
                sources.append({
                    "title": result.title,
                    "url": result.url,
                    "snippet": result.snippet,
                })
                results_text += f"**{i}. {result.title}**\n"
                results_text += f"{result.snippet}\n"
                results_text += f"Source: {result.url}\n\n"

            logger.info(f"Recherche web: {len(response.results)} résultats trouvés")
            # Finding 1 (30/08) : ce chemin ne passait pas par
            # format_results_for_llm. Descendre le web dans le message
            # utilisateur n'avait rien fermé : le snippet restait nu.
            from app.services.prompt_security import get_prompt_security

            try:
                contexte = get_prompt_security().sanitize_for_context(
                    results_text, source="web"
                )
            except Exception:
                logger.warning(
                    "Enveloppe web du Board impossible, fragment non injecté"
                )
                return _RESULTATS_WEB_NON_PARTAGES
            if not contexte or not contexte.strip():
                return _RESULTATS_WEB_NON_PARTAGES
            # Ne citer dans la décision que les sources transmises aux conseillers.
            self._last_web_sources = sources
            return str(contexte)

        except RechercheWebRefusee as refus:
            # Campagne dix personas : sans cette branche, un refus tomberait
            # dans l'except générique ci-dessous et deviendrait une chaîne vide,
            # que le Board présente comme « aucun résultat ». L'utilisateur
            # croirait que le web n'a rien trouvé, alors qu'il l'a coupé.
            logger.info(f"Recherche web refusée pour le Board : {refus}")
            return _RECHERCHE_WEB_COUPEE
        except Exception as e:
            logger.warning(f"Échec recherche web pour Board: {e}")
            return _RECHERCHE_WEB_INDISPONIBLE

    def _track_usage(
        self,
        llm_service: Any,
        input_text: str,
        output_text: str,
        usage_sink: dict[str, int] | None = None,
    ) -> dict[str, Any]:
        """BUG-027. Un seul enregistrement par appel, même sans texte en sortie."""
        usage = usage_sink or {}
        mesure = _mesure_board(llm_service, input_text, output_text, usage)
        try:
            record = token_tracker.get_token_tracker().record_usage(
                conversation_id="board",
                model=mesure["model"],
                provider=mesure["provider"],
                input_tokens=mesure["input_tokens"],
                output_tokens=mesure["output_tokens"],
                cache_anthropic=CacheAnthropic.depuis_usage(usage),
                local=mesure["local"],
            )
            mesure["cost_eur"] = record.cost_eur
            mesure["tarif_connu"] = record.cost_eur is not None
        except Exception:
            logger.warning("Le compteur du Board n’a pas enregistré cet appel.")
        return mesure

    def compter_appel(
        self,
        llm_service: Any,
        input_text: str,
        output_text: str,
        usage_sink: dict[str, int] | None = None,
    ) -> dict[str, Any]:
        """D5. Une panne du relevé ne fait ni perdre l'avis ni inventer un prix."""
        mesure = None
        try:
            compteur = token_tracker.get_token_tracker()
            # Ce relevé est synchrone. Contrôler l'identité, pas la taille
            # de l'historique borné, pour ne jamais imputer deux fois un appel.
            avant = compteur.dernier_releve_board
            try:
                mesure = self._track_usage(llm_service, input_text, output_text, usage_sink)
            except Exception:
                logger.warning("Le coût de cet appel du Board n’a pas pu être établi.")
            if not mesure:
                mesure = _mesure_board(llm_service, input_text, output_text, usage_sink or {})
            if compteur.dernier_releve_board is avant:
                compteur.conserver_jetons_board(
                    mesure["provider"], mesure["model"], mesure["input_tokens"],
                    mesure["output_tokens"], local=mesure["local"],
                )
        except Exception:
            logger.warning("Les jetons de cet appel du Board n’ont pas pu être comptés.")
        return mesure or _mesure_board(llm_service, input_text, output_text, usage_sink or {})

    @contextmanager
    def _appel_avis(
        self, service: Any, entree: str, contexte: Any, place: str,
    ) -> Iterator[_ReponseAvis]:
        """Compter avant de libérer la place, y compris si le flux est coupé."""
        reponse = _ReponseAvis()
        contexte.suivi_generation = suivi = SuiviGeneration()
        termine = False
        try:
            yield reponse
            termine = True
        finally:
            # Sans premier mot ni jetons, distinguer un envoi interrompu
            # d'une tentative bloquée avant la remise de la question.
            if suivi.partie or termine or reponse.texte or reponse.jetons:
                reponse.mesure = self.compter_appel(
                    service, entree, reponse.texte, reponse.jetons,
                )
                self.releves_avis[place] = reponse.mesure

    async def deliberate(
        self,
        request: BoardRequest,
        decision_id: str | None = None,
        annulation_demandee: Callable[[], Awaitable[bool]] | None = None,
    ) -> AsyncGenerator[BoardDeliberationChunk, None]:
        """
        Lance une délibération du board en streaming.

        Mode cloud : providers multiples en parallèle + recherche web.
        Mode souverain : Ollama séquentiel, pas de recherche web.

        Yields chunks pour chaque conseiller puis la synthèse.
        """
        is_sovereign = request.mode == BoardMode.SOVEREIGN
        if is_sovereign:
            # La détection du modèle par défaut interroge déjà le serveur.
            if urlsplit(settings.ollama_base_url).hostname not in ("localhost", "127.0.0.1", "::1"):
                raise ErreurPourEcran(_REFUS_OLLAMA_DISTANT)
        else:
            from app.services.consentements import exiger_accord
            exiger_accord('llm', 'board')
        # Le mode souverain vérifie aussi le choix du service principal,
        # puis interroge exclusivement Ollama.
        default_llm = None if is_sovereign else get_llm_service()
        verifier_service_board(request, default_llm.config.provider.value if default_llm else None)
        advisors = request.advisors or list(AdvisorRole)
        #: fournisseur -> modèles choisis, pour la sonde de dérive par modèle
        modeles_choisis: dict[str, list[str]] = {}

        if not is_sovereign:
            # PRE-LOAD all LLM services BEFORE parallel execution (avoid SQLite concurrency issues)
            if default_llm is None:
                raise ErreurPourEcran("Aucun service LLM cloud disponible.")
            advisor_services: dict[AdvisorRole, tuple] = {}
            # 0.90, lot B : le fournisseur de chaque conseiller vient du choix
            # de l'écran (ou du défaut), parmi les clés saisies. Une clé
            # absente arrête AVANT tout appel, en nommant le fournisseur.
            disponibles = fournisseurs_avec_cle()
            fournisseurs_resolus = resoudre_les_fournisseurs(
                request.fournisseurs, advisors, disponibles,
                principal=default_llm.config.provider.value,
            )
            # D5. Si le budget est déjà épuisé, ne pas même interroger le
            # catalogue en ligne ou lancer la recherche web. Le prompt complet
            # sera vérifié séparément au départ de chaque appel.
            verifier_budget_cloud()
            # La liste en ligne n'est lue que pour un modèle hors catalogue.
            listes_en_ligne: dict[str, list[str]] = {}
            for role_demande, fournisseur_demande in fournisseurs_resolus.items():
                modele_demande = (request.modeles or {}).get(role_demande.value)
                if (
                    modele_demande
                    and modele_demande not in modeles_ordonnes(fournisseur_demande)
                    and fournisseur_demande not in listes_en_ligne
                ):
                    listes_en_ligne[fournisseur_demande] = await modeles_du_board(fournisseur_demande)
                    verifier_budget_cloud()
            modeles_resolus = resoudre_les_modeles(
                request.modeles, fournisseurs_resolus, listes_en_ligne,
            )
            for role in advisors:
                config = ADVISOR_CONFIG[role]
                preferred_provider = fournisseurs_resolus[role]
                advisor_llm = None
                actual_provider = default_llm.config.provider.value
                if preferred_provider:
                    # Aucun autre destinataire ne remplace le conseiller choisi.
                    if not get_circuit_breaker().is_available(preferred_provider):
                        raise _fournisseur_board_indisponible(preferred_provider)
                    else:
                        # 0.48 : chaque conseiller cloud reçoit l'effort max
                        # et le max_tokens recommandé - quelles que soient les
                        # préférences. 0.91 (17 quindecies) : le modèle est
                        # celui choisi sur l'écran, la tête de liste sinon.
                        modele_frontier = modeles_resolus[role]
                        if modele_frontier:
                            modeles_choisis.setdefault(preferred_provider, []).append(modele_frontier)
                        # Panel 0.48 : à effort MAX, les tokens de
                        # raisonnement décomptent du plafond de sortie
                        # (OpenAI max_completion_tokens, Gemini thoughts) -
                        # le défaut 4096 pouvait rendre un avis vide sans
                        # erreur. Plancher Board explicite quand le
                        # catalogue n'a pas de recommandation sourcée.
                        recommande = (
                            max_tokens_recommande(modele_frontier)
                            if modele_frontier else None
                        )
                        advisor_llm = get_llm_service_for_provider(
                            preferred_provider,
                            model_override=modele_frontier,
                            effort_override="max",
                            max_tokens_override=(
                                recommande
                                if recommande is not None
                                else PLANCHER_MAX_TOKENS_CONSEILLER
                            ),
                            bascule_circuit=False,
                        )
                    if advisor_llm:
                        actual_provider = preferred_provider
                        logger.info(f"Advisor {config['name']} using {preferred_provider}")
                    else:
                        raise ErreurPourEcran(
                            f"Le fournisseur {preferred_provider} du Board est indisponible. "
                            "Vérifie sa clé dans Paramètres > Service d’IA, puis réessaie."
                        )
                llm_service = advisor_llm or default_llm
                advisor_services[role] = (llm_service, actual_provider)
            # Après les conseillers (leur refus nomme leur fournisseur d'abord),
            # avant tout appel : la synthèse a besoin de la clé du principal.
            _verifier_la_synthese(default_llm.config.provider.value, disponibles)


        # A2 (0.48) : la sonde de dérive du catalogue - au plus une fois par
        # jour, fournisseurs à clé configurée seulement. Une dérive connue
        # s'annonce en tête ; JAMAIS de bascule de modèle. Panel 0.48 : en
        # mode SOUVERAIN, aucune requête cloud - la sonde ne sert qu'aux
        # overrides frontier, qui ne s'appliquent qu'en cloud.
        if not is_sovereign and os.environ.get("THERESE_SONDE_CATALOGUE", "on") != "off":
            await sonder_catalogue()
        derives = derives_connues()
        derives_choisis = derives_des_modeles(modeles_choisis)
        if derives or derives_choisis:
            statut: dict[str, Any] = {"providers": derives}
            if derives_choisis:
                statut["modeles"] = derives_choisis
            yield BoardDeliberationChunk(
                type="catalogue_status",
                content=json.dumps(statut),
            )

        # --- Recherche web (cloud uniquement) ---
        web_search_results = ""
        if not is_sovereign:
            # Un autre appel a pu se terminer pendant la sonde du catalogue.
            verifier_budget_cloud()
            yield BoardDeliberationChunk(
                type="web_search_start",
                content="Recherche d'informations actualisées...",
            )
            web_search_results = await self._search_web_for_context(request.question)
            if web_search_results == _RECHERCHE_WEB_COUPEE:
                annonce_web = "Recherche web coupée. Tu peux la réactiver dans Paramètres > Services."
            elif web_search_results in (_RECHERCHE_WEB_INDISPONIBLE, _RESULTATS_WEB_NON_PARTAGES):
                annonce_web = web_search_results
                web_search_results = ""
            elif web_search_results:
                annonce_web = f"{len(web_search_results)} caractères de contexte web"
            else:
                annonce_web = "La recherche web n’a donné aucun résultat."
            yield BoardDeliberationChunk(
                type="web_search_done",
                content=annonce_web,
            )

        # --- Contexte commun ---
        context_msg = f"Question stratégique : {request.question}"
        if request.context:
            context_msg += f"\n\nContexte fourni : {request.context}"
        if web_search_results:
            context_msg += f"\n\n{web_search_results}"

        user_context = _get_user_context()
        opinions: list[AdvisorOpinion] = []

        if is_sovereign:
            # --- MODE SOUVERAIN : séquentiel via Ollama ---
            logger.info("Board en mode souverain (Ollama séquentiel)")

            # B-1156 : un modèle Ollama Cloud est traité en ligne par
            # ollama.com. Demandé explicitement (conseiller ou synthèse), il
            # est refusé AVANT qu'un conseiller ne parte ; choisi dans le
            # chat, il cède la place au premier modèle local installé.
            for modele_demande in (request.ollama_models or {}).values():
                if modele_demande and est_modele_ollama_cloud(modele_demande):
                    raise ErreurPourEcran(_refus_modele_cloud(modele_demande))

            # Déterminer le modèle Ollama par défaut (celui sélectionné par l'utilisateur).
            # BUG-098 : ne plus coder "mistral-nemo:12b" en dur. Si l'utilisateur n'a
            # pas choisi de modèle, détecter le 1er modèle conversationnel installé
            # (en excluant les modèles d'embedding utilisés par Qdrant).
            default_ollama_model = None
            try:
                user_llm = get_llm_service()
                if (
                    user_llm
                    and user_llm.config.provider == LLMProvider.OLLAMA
                    and not est_modele_ollama_cloud(user_llm.config.model or "")
                ):
                    default_ollama_model = user_llm.config.model
            except Exception as e:
                logger.debug("LLM service non disponible pour Board: %s", e)
            if not default_ollama_model:
                from app.services.llm import detect_default_ollama_model
                default_ollama_model = detect_default_ollama_model()

            for role in advisors:
                config = ADVISOR_CONFIG[role]
                ollama_model = (request.ollama_models or {}).get(role.value, default_ollama_model)

                # Obtenir le service Ollama avec le modèle choisi
                ollama_llm = get_llm_service_for_provider("ollama", model_override=ollama_model)
                if not ollama_llm:
                    ollama_llm = get_llm_service_for_provider("ollama")
                if not ollama_llm:
                    raise ErreurPourEcran(
                        "Mode souverain indisponible : aucun service Ollama local utilisable."
                    )
                _verifier_service_souverain(ollama_llm.config)
                llm_service = ollama_llm
                actual_provider = f"ollama:{ollama_llm.config.model}"

                yield BoardDeliberationChunk(
                    type="advisor_start",
                    role=role,
                    name=config["name"],
                    emoji=config["emoji"],
                    provider=actual_provider,
                )

                advisor_system = _consigne_du_conseiller(config["system_prompt"], user_context)

                messages = [LLMMessage(role="user", content=context_msg)]
                context = llm_service.prepare_context(messages, system_prompt=advisor_system)
                context.accord_board = True

                entree = advisor_system + "\n" + context_msg
                verifier_plafonds_board(llm_service, entree, message=request.question)
                try:
                    with self._appel_avis(llm_service, entree, context, role.value) as reponse:
                        async for chunk in llm_service.stream_response(
                            context, usage_sink=reponse.jetons, raise_on_error=True,
                        ):
                            reponse.texte += chunk
                            yield BoardDeliberationChunk(
                                type="advisor_chunk",
                                role=role,
                                name=config["name"],
                                emoji=config["emoji"],
                                provider=actual_provider,
                                content=chunk,
                            )
                except ErreurPourEcran as e:
                    logger.error(f"Sovereign advisor {config['name']} : {e}")
                    raise ErreurPourEcran(f"{config['name']} : {e}") from e
                except Exception as e:
                    logger.error(f"Sovereign advisor {config['name']} error: {e}")
                    raise ErreurPourEcran(
                        f"Le conseiller {config['name']} n'a pas pu répondre via Ollama."
                    ) from e

                full_content, usage = reponse.texte, reponse.mesure
                # Revue Soso S2-1 : même garde qu'en cloud - un flux sans texte
                # n'est pas un avis (le modèle local peut terminer à vide).
                if not contenu_exploitable(full_content):
                    raise ErreurPourEcran(
                        f"Le conseiller {config['name']} n'a rien répondu."
                    )

                opinions.append(AdvisorOpinion(
                    role=role,
                    name=config["name"],
                    emoji=config["emoji"],
                    content=full_content,
                    **usage,
                ))

                yield BoardDeliberationChunk(
                    type="advisor_done",
                    role=role,
                    name=config["name"],
                    emoji=config["emoji"],
                    provider=actual_provider,
                    content=full_content,
                    cost_eur=usage["cost_eur"],
                    tarif_connu=usage["tarif_connu"],
                )

        else:
            # --- MODE CLOUD : parallèle multi-providers ---
            chunk_queue: asyncio.Queue[BoardDeliberationChunk | None] = asyncio.Queue()
            opinions_dict: dict[AdvisorRole, AdvisorOpinion] = {}

            # Anti-429 (vérif Syn) : en mono-provider, les 5 conseillers retombent
            # sur le même fournisseur. Lancer 5 appels d'un coup sur une seule clé
            # déclenche un rate-limit (429) et des avis vides. On limite donc la
            # concurrence PAR fournisseur (≤2) : aucune limite en multi-provider
            # (chaque clé a peu d'avis), mais plus de burst sur une clé unique.
            provider_semaphores: dict[str, asyncio.Semaphore] = {
                prov: asyncio.Semaphore(2)
                for _, prov in advisor_services.values()
            }

            refus_plafond: PlafondBoardAtteint | None = None

            async def process_advisor(role: AdvisorRole) -> None:
                """Un avis sous sémaphore, relevé avant de libérer la place."""
                nonlocal refus_plafond
                config = ADVISOR_CONFIG[role]
                llm_service, actual_provider = advisor_services[role]

                await chunk_queue.put(BoardDeliberationChunk(
                    type="advisor_start",
                    role=role,
                    name=config["name"],
                    emoji=config["emoji"],
                    provider=actual_provider,
                    model=getattr(llm_service.config, "model", None) or None,
                ))

                advisor_system = _consigne_du_conseiller(config["system_prompt"], user_context)

                messages = [LLMMessage(role="user", content=context_msg)]
                context = llm_service.prepare_context(messages, system_prompt=advisor_system)
                context.accord_board = True

                entree = advisor_system + "\n" + context_msg
                try:
                    # Sémaphore par fournisseur : au plus 2 appels simultanés sur
                    # une même clé (anti-429). advisor_start a déjà été émis, donc
                    # l'UI montre tous les conseillers « en réflexion » pendant
                    # que les appels s'étalent.
                    async with provider_semaphores[actual_provider]:
                        if refus_plafond is not None:
                            return
                        verifier_plafonds_board(llm_service, entree, message=request.question)
                        with (
                            _autoriser_requete_board(actual_provider),
                            self._appel_avis(llm_service, entree, context, role.value) as reponse,
                        ):
                            async for chunk in llm_service.stream_response(
                                context, usage_sink=reponse.jetons, raise_on_error=True,
                            ):
                                reponse.texte += chunk
                                await chunk_queue.put(BoardDeliberationChunk(
                                    type="advisor_chunk",
                                    role=role,
                                    name=config["name"],
                                    emoji=config["emoji"],
                                    provider=actual_provider,
                                    content=chunk,
                                ))
                        full_content, usage = reponse.texte, reponse.mesure
                except PlafondBoardAtteint as refus:
                    refus_plafond = refus
                    return
                except ErreurPourEcran as e:
                    # Passe 6 (F2) : ce message est DÉJÀ écrit pour l'écran
                    # (frontière posée à la source des providers) - le
                    # remplacer par un générique privait l'utilisateur de la
                    # cause et de l'action corrective.
                    logger.error(f"Opinion {config['name']} : {e}")
                    raise ErreurPourEcran(f"{config['name']} : {e}") from e
                except Exception as e:
                    logger.error(f"Error getting opinion from {config['name']}: {e}")
                    raise ErreurPourEcran(
                        f"Le conseiller {config['name']} n'a pas pu terminer son avis."
                    ) from e

                opinions_dict[role] = AdvisorOpinion(
                    role=role,
                    name=config["name"],
                    emoji=config["emoji"],
                    content=full_content,
                    **usage,
                )

                # Revue Soso S2-1 : raise_on_error ne couvre que les
                # évènements error. Un flux qui se termine SANS texte (budget
                # de sortie consommé, [DONE] immédiat) donnait un avis VIDE
                # validé, synthétisé et sauvegardé.
                if not contenu_exploitable(full_content):
                    raise ErreurPourEcran(
                        f"Le conseiller {config['name']} n'a rien répondu."
                    )

                await chunk_queue.put(BoardDeliberationChunk(
                    type="advisor_done",
                    role=role,
                    name=config["name"],
                    emoji=config["emoji"],
                    provider=actual_provider,
                    content=full_content,
                    cost_eur=usage["cost_eur"],
                    tarif_connu=usage["tarif_connu"],
                ))

            tasks = [asyncio.create_task(process_advisor(role)) for role in advisors]

            task_results: list[object] = []

            async def monitor_tasks():
                try:
                    task_results.extend(await asyncio.gather(*tasks, return_exceptions=True))
                finally:
                    await chunk_queue.put(None)

            monitor = asyncio.create_task(monitor_tasks())

            try:
                while True:
                    chunk = await chunk_queue.get()
                    if chunk is None:
                        break
                    yield chunk

                await monitor
            finally:
                # La fermeture du flux HTTP doit réellement interrompre les
                # appels encore en cours. On attend leur annulation avant de
                # quitter afin d'interdire synthèse et persistance tardives.
                for task in tasks:
                    if not task.done():
                        task.cancel()
                if not monitor.done():
                    monitor.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
                await asyncio.gather(monitor, return_exceptions=True)

            if refus_plafond is not None:
                raise refus_plafond
            advisor_errors = [
                result for result in task_results
                if isinstance(result, BaseException)
            ]
            if advisor_errors:
                from app.services.error_handler import message_pour_ecran

                # Revue 0.48 p2 (F2) : le message PRÉCIS du conseiller
                # (« Le conseiller X n'a pas pu terminer son avis ») survit -
                # le générique seul privait l'utilisateur de la cause.
                raise ErreurPourEcran(
                    "La délibération est incomplète : "
                    + message_pour_ecran(advisor_errors[0])
                ) from advisor_errors[0]
            opinions = [opinions_dict[role] for role in advisors if role in opinions_dict]

        # --- Synthèse ---
        if default_llm is not None and _ollama_local(default_llm.config):
            # Les avis Cloud ont pu épuiser le budget. La synthèse locale
            # ne le vérifierait pas, puisqu’elle est gratuite.
            verifier_budget_cloud()
        yield BoardDeliberationChunk(type="synthesis_start", content="")

        # En mode souverain, utiliser Ollama pour la synthèse aussi
        synthesis_llm = default_llm
        if is_sovereign:
            synth_model = (request.ollama_models or {}).get("synthesis", default_ollama_model)
            ollama_synth = get_llm_service_for_provider("ollama", model_override=synth_model)
            if not ollama_synth:
                raise ErreurPourEcran(
                    "Mode souverain indisponible : la synthèse Ollama locale ne peut pas démarrer."
                )
            _verifier_service_souverain(ollama_synth.config)
            synthesis_llm = ollama_synth

        synthesis = await self._generate_synthesis(request.question, opinions, synthesis_llm)

        # --- Persistance SQLite ---
        # 0.47 : le decision_id est PRÉALLOUÉ par la route (entity_id du
        # traitement posé dès la création) ; il ne naît ici qu'en repli.
        decision_id = decision_id or str(uuid4())
        logger.info(f"Saving board decision {decision_id} (mode={request.mode.value}) to SQLite...")
        if not self._session:
            raise ErreurPourEcran("La décision ne peut pas être sauvegardée sans session locale.")

        # Fence (0.47) : une demande d'arrêt posée AVANT le commit gagne -
        # aucune décision à moitié voulue ne se sauve. Après le commit, done
        # gagne : le shield laisse la persistance déjà lancée aboutir même
        # si la tâche porteuse est annulée pendant.
        if annulation_demandee is not None and await annulation_demandee():
            raise asyncio.CancelledError(
                "Arrêt demandé avant le commit de la décision"
            )
        # Revue jalon (F3) : la tâche de persistance est EXPOSÉE - la route
        # doit pouvoir l'attendre avant de décider cancelled/done, sinon un
        # commit lent aboutit APRÈS le verdict et la décision existe avec un
        # traitement qui la nie.
        persistance = asyncio.create_task(
            self._persister_decision(decision_id, request, opinions, synthesis)
        )
        self._persistance_en_cours = persistance
        await asyncio.shield(persistance)

        yield BoardDeliberationChunk(
            type="synthesis_chunk",
            content=json.dumps(synthesis.model_dump(), ensure_ascii=False),
            provider=self._last_synthesis_usage.get("provider"),
            model=self._last_synthesis_usage.get("model"),
            local=self._last_synthesis_usage.get("local"),
            cost_eur=self._last_synthesis_usage.get("cost_eur"),
            tarif_connu=self._last_synthesis_usage.get("tarif_connu"),
        )

        yield BoardDeliberationChunk(
            type="done",
            content=decision_id,
        )

    async def _persister_decision(
        self,
        decision_id: str,
        request: BoardRequest,
        opinions: list[AdvisorOpinion],
        synthesis: BoardSynthesis,
    ) -> None:
        """Le commit de la décision.

        Passe 2 de revue (P2-4) : session NEUVE, possédée par CE geste. La
        session de la route appartient à son `async with` - une déconnexion
        du client la ferme pendant que la persistance détachée tourne
        encore. Même patron que le message partiel du chat.
        """
        from app.models.database import get_session_context

        async with get_session_context() as session:
            await self._commettre_decision(
                session, decision_id, request, opinions, synthesis
            )

    async def _commettre_decision(
        self,
        session: AsyncSession,
        decision_id: str,
        request: BoardRequest,
        opinions: list[AdvisorOpinion],
        synthesis: BoardSynthesis,
    ) -> None:
        try:
            db_decision = BoardDecisionDB(
                id=decision_id,
                question=request.question,
                context=request.context,
                opinions=json.dumps([op.model_dump(mode="json") for op in opinions], ensure_ascii=False),
                synthesis=json.dumps(synthesis.model_dump(mode="json"), ensure_ascii=False),
                confidence=synthesis.confidence,
                recommendation=synthesis.recommendation,
                mode=request.mode.value,
                web_sources=json.dumps(self._last_web_sources, ensure_ascii=False),
                synthesis_usage=json.dumps(self._last_synthesis_usage, ensure_ascii=False),
            )
            session.add(db_decision)
            await session.commit()
        except Exception as e:
            logger.error(f"Failed to save board decision: {e}", exc_info=True)
            try:
                await session.rollback()
            except Exception as rollback_error:
                logger.debug("Rollback apres erreur save: %s", rollback_error)
            raise ErreurPourEcran("La décision n'a pas pu être sauvegardée localement.") from e
        # Passe 3 de revue (P3-7) : le commit a RÉUSSI - la vérification
        # est une ceinture, sa panne ne requalifie pas un commit abouti.
        # Seule une relecture qui aboutit ET ne trouve rien est un échec.
        try:
            from sqlmodel import select as _select

            relu = await session.execute(
                _select(BoardDecisionDB).where(BoardDecisionDB.id == decision_id)
            )
            introuvable = relu.scalars().first() is None
        except Exception:
            logger.warning(
                "Vérification post-commit impossible pour %s : le commit a "
                "abouti, la décision est réputée sauvegardée", decision_id,
                exc_info=True,
            )
            return
        if introuvable:
            raise ErreurPourEcran("La décision sauvegardée est introuvable.")
        logger.info(f"Board decision saved: {decision_id}")

    async def _generate_synthesis(
        self,
        question: str,
        opinions: list[AdvisorOpinion],
        llm_service,
    ) -> BoardSynthesis:
        """Génère une synthèse à partir des avis des conseillers."""

        # Build synthesis prompt
        opinions_text = "\n\n".join([
            f"**{op.emoji} {op.name}:**\n{op.content}"
            for op in opinions
        ])

        synthesis_prompt = f"""Analyse les avis des conseillers et génère une synthèse structurée.

QUESTION STRATÉGIQUE :
{question}

AVIS DES CONSEILLERS :
{opinions_text}

GÉNÈRE UNE SYNTHÈSE AU FORMAT JSON :
{{
  "consensus_points": ["Point 1 sur lequel tous s'accordent", "Point 2..."],
  "divergence_points": ["Point de désaccord 1", "Point de désaccord 2..."],
  "recommendation": "La recommandation finale claire et actionnable",
  "confidence": "high|medium|low",
  "next_steps": ["Étape 1 à faire", "Étape 2...", "Étape 3..."]
}}

RÈGLES :
- consensus_points : 2-4 points maximum
- divergence_points : 1-3 points si pertinent
- recommendation : 1-2 phrases claires
- confidence : "high" si consensus fort, "medium" si quelques divergences, "low" si beaucoup de désaccords
- next_steps : 3-5 étapes concrètes

Réponds UNIQUEMENT avec le JSON, sans texte avant ou après."""

        messages = [
            LLMMessage(role="user", content=synthesis_prompt),
        ]

        context = llm_service.prepare_context(messages)
        context.accord_board = True

        # Generate synthesis
        entree = (getattr(context, "system_prompt", None) or "") + "\n" + synthesis_prompt
        verifier_plafonds_board(llm_service, entree, message=question)
        with (
            _autoriser_requete_board(llm_service.config.provider.value),
            self._appel_avis(llm_service, entree, context, "synthesis") as reponse,
        ):
            async for chunk in llm_service.stream_response(
                context, usage_sink=reponse.jetons, raise_on_error=True,
            ):
                reponse.texte += chunk
        full_response = reponse.texte
        self._last_synthesis_usage = reponse.mesure

        # Parse JSON response
        try:
            # Clean up response (remove markdown code blocks if present)
            cleaned = full_response.strip()
            if cleaned.startswith("```json"):
                cleaned = cleaned[7:]
            if cleaned.startswith("```"):
                cleaned = cleaned[3:]
            if cleaned.endswith("```"):
                cleaned = cleaned[:-3]
            cleaned = cleaned.strip()

            data = json.loads(cleaned)
            return BoardSynthesis(**data)
        except Exception as e:
            logger.error(f"Failed to parse synthesis JSON: {e}")
            logger.error(f"Raw response: {full_response}")
            raise ErreurPourEcran("La synthèse du Board est invalide et ne sera pas sauvegardée.") from e

    async def get_decision(self, decision_id: str) -> BoardDecision | None:
        """Récupère une décision par son ID depuis SQLite."""
        if not self._session:
            return None

        result = await self._session.execute(
            select(BoardDecisionDB).where(BoardDecisionDB.id == decision_id)
        )
        db_decision = result.scalar_one_or_none()
        if not db_decision:
            return None

        return self._db_to_model(db_decision)

    async def list_decisions(self, limit: int = 50) -> list[BoardDecision]:
        """Liste les dernières décisions depuis SQLite."""
        if not self._session:
            return []

        result = await self._session.execute(
            select(BoardDecisionDB)
            .order_by(BoardDecisionDB.created_at.desc())
            .limit(limit)
        )
        db_decisions = result.scalars().all()
        return [self._db_to_model(d) for d in db_decisions]

    async def delete_decision(self, decision_id: str) -> bool:
        """Supprime une décision de SQLite."""
        if not self._session:
            return False

        result = await self._session.execute(
            select(BoardDecisionDB).where(BoardDecisionDB.id == decision_id)
        )
        db_decision = result.scalar_one_or_none()
        if not db_decision:
            return False

        await self._session.delete(db_decision)
        await self._session.commit()
        return True

    def _db_to_model(self, db: BoardDecisionDB) -> BoardDecision:
        """Convertit un BoardDecisionDB en BoardDecision."""
        opinions_data = json.loads(db.opinions)
        synthesis_data = json.loads(db.synthesis)

        from app.services.debat.fil import DecisionAvecFil

        return DecisionAvecFil(
            fil_debat=getattr(db, "fil_debat", None),
            id=db.id,
            question=db.question,
            context=db.context,
            opinions=[AdvisorOpinion(**op) for op in opinions_data],
            synthesis=BoardSynthesis(**synthesis_data),
            mode=getattr(db, "mode", "cloud"),
            web_sources=json.loads(getattr(db, "web_sources", "[]") or "[]"),
            synthesis_usage=json.loads(getattr(db, "synthesis_usage", "{}") or "{}"),
            created_at=db.created_at,
        )
