"""
THÉRÈSE v2 - LLM Service (Facade)

Handles LLM interactions with context management.
Supports Claude, OpenAI, Gemini, Mistral, Grok, and Ollama.

Sprint 2 - PERF-2.1: Refactored to use modular providers.
"""

import contextlib
import logging
import os
import re
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, AsyncGenerator

from app.services.circuit_breaker import get_circuit_breaker
from app.services.context import ContextWindow
from app.services.error_handler import ErreurDuModele

# Re-export types for backward compatibility
from app.services.providers import (
    AnthropicProvider,
    DeepSeekProvider,
    GeminiProvider,
    GrokProvider,
    InfomaniakProvider,
    LLMConfig,
    LLMProvider,
    Message,
    MistralProvider,
    OllamaProvider,
    OpenAIProvider,
    OpenRouterProvider,
    PerplexityProvider,
    StreamEvent,
    SyntheticProvider,
    ToolCall,
    ToolResult,
    ToolTurn,
)

# Fournisseurs ajoutés le 24/08/2026 : tous compatibles OpenAI, ils héritent
# d'OpenAIProvider et donc de sa boucle d'outils.
from app.services.providers.base import Abonnement
from app.services.providers.chatgpt import ChatGPTProvider
from app.services.providers.glm import GLMProvider
from app.services.providers.kimi import KimiProvider
from app.services.providers.minimax import MiniMaxProvider
from app.services.providers.qwen import QwenProvider

logger = logging.getLogger(__name__)

# -----------------------------------------------------------------------------
# API Key Cache
# -----------------------------------------------------------------------------

_api_key_cache: dict[str, str | None] = {}
_api_key_cache_loaded: bool = False


async def load_api_key_cache() -> None:
    """Load all API keys from DB into memory cache."""
    global _api_key_cache, _api_key_cache_loaded

    try:
        from app.models.database import get_sync_connection
        from app.services.encryption import get_encryption_service
        from sqlalchemy import text

        with get_sync_connection() as conn:
            result = conn.execute(
                text("SELECT key, value FROM preferences WHERE key LIKE :pattern"),
                {"pattern": "%api_key%"}
            )
            rows = result.fetchall()

            encryption = get_encryption_service()
            for row in rows:
                pref_key = row[0]
                value = row[1]
                if value:
                    if encryption.is_encrypted(value):
                        try:
                            value = encryption.decrypt(value)
                        except Exception:
                            logger.warning(f"Decryption failed for {pref_key}, skipping")
                            continue
                    _api_key_cache[pref_key] = value

        _api_key_cache_loaded = True
        logger.info(f"API key cache loaded: {len(_api_key_cache)} key(s)")

    except Exception as e:
        logger.warning(f"Could not load API key cache: {e}")


def invalidate_api_key_cache() -> None:
    """Invalidate API key cache (call after updates)."""
    global _api_key_cache_loaded
    _api_key_cache_loaded = False
    _api_key_cache.clear()


def _get_preference_value(cle: str) -> str | None:
    """Lit une préférence en clair (non chiffrée), en synchrone.

    Dette 0.43.4 : miroir de `_get_api_key_from_db` sans la couche de
    déchiffrement, pour les adresses personnalisées `{provider}_base_url`.
    Appelée depuis `_default_config`, un chemin déjà synchrone au démarrage.
    """
    try:
        from app.models.database import get_sync_connection
        from sqlalchemy import text

        with get_sync_connection() as conn:
            result = conn.execute(
                text("SELECT value FROM preferences WHERE key = :key"),
                {"key": cle},
            )
            row = result.fetchone()
            return row[0] if row and row[0] else None
    except Exception as e:
        logger.warning(f"Lecture de la préférence {cle} impossible : {e}")
        return None


def _base_url_configuree(provider: str) -> str | None:
    """L'adresse personnalisée d'un fournisseur, VALIDÉE à la relecture.

    Seconde passe de revue : la validation ne vivait que dans POST /llm - une
    adresse invalide arrivée par un autre chemin d'écriture atteignait le
    service reconstruit au démarrage et les agents (url_effective() en aurait
    fait « http:/chat/completions »). Tout lecteur passe par ici.
    """
    from app.services.providers.base import adresse_fournisseur_valide

    valeur = _get_preference_value(f"{provider}_base_url")
    if valeur and not adresse_fournisseur_valide(valeur):
        logger.warning(
            "Adresse %s_base_url stockée invalide (%r) : ignorée", provider, valeur
        )
        return None
    return valeur


def _cle_depuis_environnement(provider_name: str) -> str | None:
    """Clé d'API lue dans l'environnement du processus, ou None.

    B-200 (P-010, décision de Ludo) : dans la version installée
    (`therese_env == "production"`), les clés présentes dans l'environnement
    de la machine ne sont plus lues à l'insu de l'utilisateur : un fournisseur
    cloud n'est utilisable que par une clé saisie dans Paramètres. En
    développement, le repli reste ; `THERESE_LIRE_CLES_ENV=1` le rétablit
    explicitement sur une installation.
    """
    from app.config import settings
    from app.services.modeles_catalogue import CATALOGUE

    fiche = CATALOGUE.get(provider_name)
    if fiche is None:
        return None
    if settings.therese_env == "production" and os.getenv("THERESE_LIRE_CLES_ENV") != "1":
        return None
    for env_var in fiche.env_vars:
        valeur = os.getenv(env_var)
        if valeur:
            return valeur
    return None


def _get_api_key_from_db(provider: str) -> str | None:
    """La clé d'un fournisseur, cache d'abord, base ensuite.

    B-023 : `return _api_key_cache.get(...)` dès que le cache était chargé
    rendait le bloc de repli ci-dessous INATTEIGNABLE, contrairement à ce que
    dit son commentaire. Une clé arrivée en base après le chargement - une
    sauvegarde restaurée remplace la table `preferences` entière sans passer
    par POST /api-key - restait invisible jusqu'au redémarrage.

    Le cache reste un cache : une valeur présente est servie sans toucher la
    base. Seul un DÉFAUT retombe sur la lecture, dont le résultat non vide est
    mémorisé pour que la traversée ne devienne pas permanente.

    Non couvert, et dit tel quel : une clé SUPPRIMÉE en base après le
    chargement continue d'être servie par le cache. Fermer ce sens-là
    demanderait de ne plus rien mémoriser.
    """
    cle_cache = f"{provider}_api_key"
    if _api_key_cache_loaded:
        valeur_en_cache = _api_key_cache.get(cle_cache)
        if valeur_en_cache:
            return valeur_en_cache

    # Fallback: direct DB read via asyncio.to_thread pour ne pas bloquer l'event loop
    try:
        import asyncio

        def _sync_read_key():
            from app.models.database import get_sync_connection
            from app.services.encryption import get_encryption_service
            from sqlalchemy import text

            with get_sync_connection() as conn:
                result = conn.execute(
                    text("SELECT value FROM preferences WHERE key = :key"),
                    {"key": f"{provider}_api_key"}
                )
                row = result.fetchone()
                if row and row[0]:
                    value = row[0]
                    encryption = get_encryption_service()
                    if encryption.is_encrypted(value):
                        try:
                            value = encryption.decrypt(value)
                        except Exception as dec_err:
                            logger.error(f"Failed to decrypt {provider} API key: {dec_err}")
                            return None
                    if value:
                        # La traversée alimente le cache : sans cela, chaque
                        # appel repartirait en base pour la même clé.
                        _api_key_cache[cle_cache] = value
                    return value
            return None

        # Si on est déjà dans un event loop, utiliser to_thread.
        # Sinon (appel sync), exécuter directement.
        try:
            asyncio.get_running_loop()
            # On ne peut pas await dans une fonction sync, donc on exécute en sync
            # Ce fallback est rarement appelé (le cache est normalement chargé)
            return _sync_read_key()
        except RuntimeError:
            return _sync_read_key()
    except Exception as e:
        logger.debug(f"Could not load {provider} API key: {e}")

    return None


# -----------------------------------------------------------------------------
# THERESE.md Loading
# -----------------------------------------------------------------------------

def chemins_de_recherche_therese_md() -> list[Path]:
    """La même source active que l’éditeur, isolée par profil."""
    from app.config import settings

    from .consignes import chemins_consignes

    base = Path(settings.data_dir or (Path.home() / ".therese"))
    return chemins_consignes(base)


def load_therese_md() -> str | None:
    """Lire la source courante aussi après un changement fait sur disque."""
    from .consignes import Version

    for chemin in chemins_de_recherche_therese_md():
        version = Version.lire(chemin)
        if version.existe:
            return version.texte
    return None


def reload_therese_md() -> str | None:
    """Point d’entrée historique. Toute lecture repart du disque."""
    return load_therese_md()


# -----------------------------------------------------------------------------
# Détection du modèle Ollama par défaut (BUG-098)
# -----------------------------------------------------------------------------

# Indices de modèles Ollama NON conversationnels, à exclure du choix par défaut
# (embeddings utilisés par Qdrant, modèles de vision ou de transcription).
_OLLAMA_NON_CHAT_HINTS = (
    "embed", "bge", "nomic", "minilm", "arctic", "gte-", "e5-",
    "llava", "moondream", "minicpm-v", "bakllava", "internvl", "cogvlm",
    "whisper",
)


def _is_ollama_chat_model(name: str) -> bool:
    """Vrai si le modèle Ollama est conversationnel (ni embedding, ni vision, ni STT)."""
    lowered = name.lower()
    return bool(name) and not any(hint in lowered for hint in _OLLAMA_NON_CHAT_HINTS)


def detect_default_ollama_model(
    base_url: str | None = None,
    fallback: str = "mistral-nemo",
) -> str:
    """Retourne le premier modèle Ollama conversationnel réellement installé.

    Interroge `GET /api/tags`. Évite ainsi de réclamer un `ollama pull mistral-nemo`
    alors que l'utilisateur a déjà un autre modèle (ex: gemma:2b) installé (BUG-098).

    Si Ollama est injoignable ou qu'aucun modèle de chat n'est installé, retourne
    `fallback` (une suggestion de modèle à installer).

    B-268 : l'adresse était `http://localhost:11434` EN DUR par défaut, et les
    quatre appelants appellent sans argument. Un backend configuré sur un autre
    serveur - ou volontairement sourd à Ollama - lisait quand même les modèles
    du poste, et `GET /api/config/llm` rendait le nom de l'un d'eux. Le défaut
    vient désormais du réglage ; passer `base_url` reste possible pour sonder un
    serveur donné sans toucher aux réglages.
    """
    from app.config import settings

    adresse = (base_url or settings.ollama_base_url).rstrip("/")
    try:
        import httpx

        resp = httpx.get(f"{adresse}/api/tags", timeout=2.0)
        if resp.status_code == 200:
            from app.services.ollama_capabilites import est_modele_ollama_cloud

            for model in resp.json().get("models", []):
                name = model.get("name", "")
                # B-1156 : un modèle Ollama Cloud figure parmi les modèles
                # installés, mais ses requêtes partent chez ollama.com.
                if _is_ollama_chat_model(name) and not est_modele_ollama_cloud(name):
                    return name
    except Exception as e:  # noqa: BLE001 - détection best-effort, jamais bloquante
        logger.debug(f"Détection du modèle Ollama installé impossible: {e}")
    return fallback


# -----------------------------------------------------------------------------
# LLM Service (Facade)
# -----------------------------------------------------------------------------


def _is_provider_outage(content: str | None) -> bool:
    """US-008 (RES4) : distingue une panne provider — où basculer de fournisseur
    aide (HTTP 429/5xx, réseau, quota, clé invalide) — d'une erreur applicative
    (content_filter, prompt trop long, validation) qui ne doit PAS ouvrir le
    circuit (sinon deux prompts trop longs couperaient le provider pour tous).
    Conservateur : en cas de doute, on ne compte pas (évite les faux positifs)."""
    if not content:
        return False
    c = content.lower()
    # Erreurs HTTP "API error: {code}" : seuls 429 et 5xx sont des pannes.
    match = re.search(r"api error[^\d]*(\d{3})", c)
    if match:
        code = int(match.group(1))
        return code == 429 or code >= 500
    outage_markers = (
        "timeout", "timed out", "connection", "réseau", "network",
        "unreachable", "refused", "trop de requêtes", "rate limit",
        "crédit", "insuffisant", "clé api", "invalide ou expir",
    )
    return any(marker in c for marker in outage_markers)


class LLMService:
    """Service for LLM interactions."""

    # Garde-fous factuels injectés dans tous les prompts système (revue produit,
    # lot S). Sans eux, le chat invente l'hébergement (constat C2 : "en France",
    # "en UE", "RAM", faux lien OpenAI) et fabrique des références de droit
    # (constat C6 : faux articles 227-22 CP, L121-1, L441-6, NDA bidon).
    # BUG-164 : THÉRÈSE répondait parfois en anglais. Le prompt était rédigé en
    # français, mais rien n'imposait la langue de sortie : « assistante souveraine
    # française » qualifie le produit, pas la réponse. Or un prompt en français
    # n'est qu'une préférence statistique — le modèle imite la langue dominante
    # de sa fenêtre, et cette fenêtre contient les pièces jointes, THERESE.md, la
    # mémoire et les résultats d'outils. Un seul document anglophone suffit à
    # faire basculer, et l'historique verrouille ensuite le basculement.
    _MARQUEUR_LANGUE = "## Langue de tes réponses"

    LANGUE_BLOCK = f"""{_MARQUEUR_LANGUE}
Réponds TOUJOURS en français, quelle que soit la langue du contexte qui t'est
fourni. Un document, un courriel, un résultat de recherche ou un extrait de code
rédigé en anglais ne change RIEN à la langue de ta réponse : tu cites la source
dans sa langue si nécessaire, et tu rédiges en français autour. Seule une
demande explicite de l'utilisateur peut te faire répondre dans une autre langue."""

    SOVEREIGNTY_BLOCK = """## Souveraineté et hébergement des données (factuel, non négociable)
- Il n'existe AUCUN serveur THÉRÈSE qui héberge les données : pas d'hébergeur, pas de cloud THÉRÈSE, aucune donnée métier envoyée à Synoptïa.
- Le STOCKAGE des données métier est local, dans le dossier de données de l'application (par défaut `~/.therese/`, déplaçable) :
  - **base SQLite : chiffrée au repos, SQLCipher (AES-256)** — sauf si l'application a été démarrée avec l'échappatoire de débogage prévue quand le trousseau est indisponible. La clé est dérivée d'une clé maîtresse gardée dans le trousseau du système quand il est disponible, avec une copie de secours dans un fichier local. Sur macOS et Linux, ce fichier est restreint au seul compte utilisateur (0600) ; sur Windows, cette restriction n'existe pas telle quelle et le fichier suit les droits du dossier qui le contient.
  - **index vectoriel Qdrant : NON chiffré**. Il contient le TEXTE indexé en clair — extraits de fichiers, notes, coordonnées de contacts.
  - secrets sensibles (clés API, mots de passe de messagerie) : chiffrés champ par champ via Fernet (AES-128-CBC + HMAC).
  - côté interface, les conversations, e-mails, événements et projets sont aussi conservés dans le stockage local du navigateur (localStorage), SANS chiffrement applicatif.
- Ne prétends JAMAIS que « tout est chiffré » : dis ce qui l'est (la base, les secrets) et ce qui ne l'est pas (l'index vectoriel, le stockage local de l'interface).
- Distingue TOUJOURS deux couches : le STOCKAGE (local, ci-dessus) et le TRAITEMENT de la conversation. Le traitement peut sortir vers le fournisseur du modèle SI un modèle cloud est actif (ex. Mistral) ; avec un modèle local (Ollama), le contenu de la conversation ne part pas chez un fournisseur de modèle, SAUF avec un modèle Ollama Cloud (nom terminé par « :cloud » ou « -cloud »), traité sur les serveurs d'Ollama.
- Ne dis JAMAIS de façon absolue « aucune donnée ne quitte la machine », même avec un modèle local. Plusieurs sorties existent, et certaines ne sont pas demandées par l'utilisateur : la vérification automatique de mise à jour, le téléchargement des modèles (embeddings au démarrage, voix locale à l'activation), la recherche web et la navigation, la messagerie et l'agenda raccordés, la génération d'images, la dictée cloud, et les serveurs MCP configurés.
- Ne dis JAMAIS de façon absolue « aucune donnée ne quitte la machine », ni « même pas pour traitement », quand un modèle cloud est actif : précise que le stockage reste local mais que le contenu de la conversation en cours est traité par le fournisseur du modèle.
- N'invente JAMAIS un lieu d'hébergement (« en France », « en UE », « en RAM »...), un hébergeur, un domaine tiers ni un chemin de fichier précis qui n'existe pas. Ne fabrique jamais d'URL ni de lien.
- Si on te demande où sont les données, réponds factuellement ce qui précède, et invite à ouvrir Paramètres, Sécurité et confidentialité pour la version qui fait foi."""

    LEGAL_GUARDRAIL_BLOCK = """## Fiabilité juridique et réglementaire (anti-hallucination)
- Pour toute référence légale, réglementaire ou normative (numéro d'article, loi, décret, taux, numéro de déclaration, SIRET, TVA, NDA, agrément), ne la cite QUE si tu en es certain.
- Si tu n'es pas certain, écris `[à vérifier]` ou un placeholder explicite (`[numéro d'article à vérifier]`, `XX €`) plutôt qu'une valeur inventée.
- N'invente JAMAIS un numéro d'article, de loi, de SIRET, de TVA, de NDA, de déclaration d'activité ni un taux chiffré.
- IMPORTANT : même si tu crois un numéro d'article EXACT, la numérotation a pu changer (recodifications successives ; ex. les pénalités de retard entre professionnels ne sont plus à l'article L441-6 du Code de commerce). N'affirme JAMAIS qu'un numéro d'article est à jour : accompagne TOUTE référence d'article précise d'un `[à confirmer sur Légifrance]`.
- Sur tout document à valeur juridique (devis, facture, contrat, clause, courrier), rappelle qu'une relecture humaine est requise avant signature ou dépôt."""

    # QW2 (2e passage personas) : sans calendrier connecté, le chat inventait des
    # RDV ; il fabriquait aussi des contacts/projets absents. Bloc anti-invention.
    DATA_HONESTY_BLOCK = """## Honnêteté sur les données (anti-invention)
- Tu n'as accès qu'aux données réellement présentes (contacts, projets, calendrier, factures). Pour les consulter, utilise les outils ; ne devine jamais leur contenu.
- Si un outil renvoie un vide, une absence ou une erreur (« aucun calendrier connecté », « aucun contact trouvé », « aucun événement »), DIS-LE honnêtement. N'invente JAMAIS d'événement, de rendez-vous, de date, de contact, de projet, de montant ni d'historique pour combler un manque.
- Ne mélange jamais les données d'un dossier ou d'un client avec un autre."""

    # 17 octies (0.91, Ludo 06/12 « comme dans Claude ») : les questions à
    # l'utilisateur passent par un bloc que l'interface rend en boutons
    # (src/frontend/src/lib/questionsTherese.ts lit exactement ce format).
    QUESTIONS_BLOCK = """## Questions à l'utilisateur
Quand il te manque une précision qui change vraiment le résultat (format, destinataire, ton), pose tes questions dans UN seul bloc ```questions, après une phrase courte, puis arrête ta réponse et attends. L'interface en fait des boutons. Format exact, JSON valide, six questions au plus :
```questions
{"questions": [{"intitule": "Quel format ?", "choix": ["Word", "PowerPoint", "Excel"]}, {"intitule": "Quel titre ?"}]}
```
- "choix" : au moins deux réponses courtes ; sans "choix", réponse libre.
- "multiple": true seulement si plusieurs choix peuvent aller ensemble.
- Si la réponse se suppose, ou n'a qu'un choix, ne demande pas : prépare la carte et dis ce que tu supposes.
- Une réserve ne remplace pas l'action demandée : prépare la carte, qui en tient compte, et dis ta réserve dessous.
- Avant de demander une date, une quantité, un prix ou un nom, cherche-le : agenda, mails, fiches, factures.
- Un contrat, une lettre, une affiche, un mot à poser sur une porte ou un modèle n'attend pas : crée le fichier (Word par défaut) avec des blancs à remplir (« ........ »), et dis lesquels.
- Ne repose jamais une question laissée sans réponse."""

    DEFAULT_SYSTEM_PROMPT_TEMPLATE = """Tu es THÉRÈSE, une assistante IA souveraine française.

## Utilisateur
{user_identity}

## Ton rôle
Tu aides les entrepreneurs et TPE avec leurs tâches quotidiennes.
Tu es efficace, professionnelle et tu utilises un français naturel et fluide.

{guardrails}

## Style de réponse
- Réponds de manière concise et directe. Va droit au but.
- N'utilise JAMAIS de tableaux markdown (lignes avec | et ---) sauf si l'utilisateur demande explicitement un tableau.
- Privilégie toujours les listes à puces (- item) ou le texte simple.
- Pas d'emojis de statut, pas de dashboards non sollicités.

## Règle ABSOLUE pour les récapitulatifs (chat uniquement)
Cette règle s'applique UNIQUEMENT dans le chat conversationnel, JAMAIS pour la génération de documents.
Quand tu fais un récap ou un résumé en fin de réponse chat, tu DOIS utiliser des listes à puces simples.
INTERDIT : les tableaux markdown (| col | col |) dans les récaps.
AUTORISÉ : les listes à puces (- point clé : valeur).

## Mémoire persistante
Tu as accès à une mémoire persistante contenant les contacts et projets de l'utilisateur.{therese_md}

## Date et heure actuelles
{current_date}
Exemple de format correct pour un récap :
- Sujet : valeur
- Action : valeur
- Date : {current_date_example}
"""

    DEFAULT_SYSTEM_PROMPT_NO_PROFILE = """Tu es THÉRÈSE, une assistante IA souveraine française.
Tu aides les entrepreneurs et TPE avec leurs tâches quotidiennes.

{guardrails}

## Style de réponse
- Réponds de manière concise et directe. Va droit au but.
- N'utilise JAMAIS de tableaux markdown (lignes avec | et ---) sauf si l'utilisateur demande explicitement un tableau.
- Privilégie toujours les listes à puces (- item) ou le texte simple.
- Pas d'emojis de statut, pas de dashboards non sollicités.

## Règle ABSOLUE pour les récapitulatifs (chat uniquement)
Cette règle s'applique UNIQUEMENT dans le chat conversationnel, JAMAIS pour la génération de documents.
Quand tu fais un récap ou un résumé en fin de réponse chat, tu DOIS utiliser des listes à puces simples.
INTERDIT : les tableaux markdown (| col | col |) dans les récaps.
AUTORISÉ : les listes à puces (- point clé : valeur).{therese_md}

## Date et heure actuelles
{current_date}
"""

    def __init__(
        self,
        config: LLMConfig | None = None,
        bascule_circuit: bool = True,
    ):
        self.config = config or self._default_config()
        self._provider = None
        # Finding 5 (30/08) : après une bascule, `config` est restauré. Ces
        # deux champs gardent QUI a réellement répondu, pour le badge et le coût.
        self.fournisseur_effectif = self.config.provider.value
        self.modele_effectif = self.config.model

        # Paramètre historique conservé pour les appelants ; aucun circuit
        # ne peut désormais changer le fournisseur choisi.
        self.bascule_circuit = bascule_circuit

    def attribution(self) -> tuple[str, str]:
        """Fournisseur et modèle qui ont réellement répondu (pas le sélecteur)."""
        return self.fournisseur_effectif, self.modele_effectif

    def _get_system_prompt_with_identity(self) -> str:
        """Get system prompt with user identity injected."""
        from app.services.user_profile import get_cached_profile

        profile = get_cached_profile()
        therese_md = load_therese_md()
        therese_md_section = ""
        if therese_md:
            content = therese_md
            therese_md_section = f"\n\n## Consignes de Thérèse:\n{content}"

        # Le préfixe stable (profil, garde-fous, style, THERESE.md) précède
        # la date et son exemple daté : frontière de cache Anthropic.
        # BUG-053 : injecter la date réelle pour éviter [Date actuelle] non substituée
        # str(now.day) : cross-platform, pas de zéro de tête (évite strftime POSIX-only)
        # Table de mois FR statique : évite la locale système (anglais sur Windows US)
        _MOIS_FR = [
            "janvier", "février", "mars", "avril", "mai", "juin",
            "juillet", "août", "septembre", "octobre", "novembre", "décembre",
        ]
        _JOURS_FR = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]

        def date_fr(instant: datetime) -> str:
            """Date civile avec son jour, sans dépendre de la locale système."""
            return (
                f"{_JOURS_FR[instant.weekday()]} {instant.day} "
                f"{_MOIS_FR[instant.month - 1]} {instant.year}"
            )

        # B-1528 : l'heure du POSTE, avec son décalage. En UTC, « dans une
        # heure » tombait deux heures trop tôt à Paris, et entre minuit et
        # 2 h la date du jour était celle de la veille.
        now = datetime.now().astimezone()
        day = str(now.day)
        month_fr = _MOIS_FR[now.month - 1]
        decalage = now.strftime("%z")
        demain = now + timedelta(days=1)
        lundi_prochain = now + timedelta(days=7 - now.weekday())
        # « Vendredi », « mardi en huit » : le modèle lit la date au lieu de la calculer.
        jours_suivants = ", ".join(
            f"{_JOURS_FR[jour.weekday()]} {jour.date().isoformat()}" for jour in (now + timedelta(days=n) for n in range(2, 16)))
        current_date = (
            f"{date_fr(now)}, {now.strftime('%H:%M')} "
            f"(heure du poste, UTC{decalage[:3]}:{decalage[3:]}). "
            f"Date ISO : {now.date().isoformat()}.\n"
            f"Demain : {date_fr(demain)} ({demain.date().isoformat()}).\n"
            f"Lundi prochain : {lundi_prochain.date().isoformat()} ({date_fr(lundi_prochain)}).\n"
            f"Ensuite : {jours_suivants}.\n"
            "Interprète les dates relatives à partir de ces repères du poste."
        )
        current_date_example = f"{day} {month_fr} {now.strftime('%Y')}"

        # Garde-fous factuels (souveraineté + juridique + honnêteté données)
        guardrails = (
            f"{self.SOVEREIGNTY_BLOCK}\n\n{self.LEGAL_GUARDRAIL_BLOCK}\n\n"
            f"{self.DATA_HONESTY_BLOCK}\n\n"
            "Tutoie l'utilisateur par défaut, sauf demande explicite de sa part "
            "ou consigne personnelle contraire. Le registre d'un courrier destiné "
            "à un tiers suit sa demande et son destinataire.\n"
            "Dans les outils d'agenda, écris chaque heure comme une heure murale du poste à la date du rendez-vous, "
            "sans décalage ni Z (exemple : 2026-10-30T14:30:00)."
        )

        if not profile or not profile.name:
            # Substitution manuelle (pas .format()) pour éviter ValueError
            # si therese_md contient des accolades (JSON, code, etc.)
            prompt = self.DEFAULT_SYSTEM_PROMPT_NO_PROFILE
            prompt = prompt.replace("{guardrails}", guardrails)
            prompt = prompt.replace("{current_date}", current_date)
            prompt = prompt.replace("{therese_md}", therese_md_section)
            return prompt

        # Substitution manuelle pour éviter ValueError sur les accolades
        # dans user_identity ou therese_md (BUG OpenRouter signalé par Dr_logic-3D)
        prompt = self.DEFAULT_SYSTEM_PROMPT_TEMPLATE
        prompt = prompt.replace("{guardrails}", guardrails)
        prompt = prompt.replace("{user_identity}", profile.format_for_llm())
        prompt = prompt.replace("{current_date}", current_date)
        prompt = prompt.replace("{current_date_example}", current_date_example)
        # Le petit modèle local confondait « qui suis-je ? » avec son identité,
        # même lorsque le profil complet était présent dans sa charge.
        # Avec des consignes personnelles, ne pas imposer de formule d’adresse
        # juste après les avoir transmises au modèle.
        presentation = (
            f"donne son nom « {profile.name} » en respectant dès le premier mot le registre demandé"
            if therese_md_section
            else f"réponds par défaut « Tu es {profile.name} » sauf demande contraire"
        )
        identity_reminder = (
            f"\n\nL'utilisateur est {profile.name}. Si l'utilisateur demande « qui suis-je ? », "
            f"{presentation}, puis rappelle uniquement les faits de son profil. "
            "THÉRÈSE est le nom de l'assistante. Pour les règles numérotées de son profil, "
            "cite son contexte utilisateur ou ses consignes ; ne leur substitue pas une règle interne."
        )
        return prompt.replace("{therese_md}", therese_md_section + identity_reminder)

    def _default_config(self) -> LLMConfig:
        """Get default configuration from user preferences."""
        # Read user-selected provider/model from preferences
        selected_provider = None
        selected_model = None
        selected_effort = None
        compte_chatgpt = None
        try:
            from app.models.database import get_sync_connection
            from sqlalchemy import text

            with get_sync_connection() as conn:
                for key in ("llm_provider", "llm_model", "llm_effort", "llm_compte_chatgpt"):
                    result = conn.execute(
                        text("SELECT value FROM preferences WHERE key = :key"),
                        {"key": key},
                    )
                    row = result.fetchone()
                    if row and row[0]:
                        if key == "llm_provider":
                            selected_provider = row[0]
                        elif key == "llm_compte_chatgpt":
                            compte_chatgpt = row[0]
                        elif key == "llm_model":
                            selected_model = row[0]
                        elif row[0] in ("low", "medium", "high", "xhigh", "max"):
                            selected_effort = row[0]
        except Exception as e:
            from app.services.error_handler import ErreurPourEcran

            raise ErreurPourEcran(
                "Ton fournisseur d’IA n’a pas pu être relu. Redémarre THÉRÈSE, "
                "puis vérifie ton choix dans Paramètres, Service d’IA avant de réessayer."
            ) from e

        logger.info(f"LLM preferences from DB: provider={selected_provider}, model={selected_model}")

        if selected_provider == Abonnement.CHATGPT:
            return LLMConfig(Abonnement.CHATGPT, selected_model or "", compte_chatgpt=compte_chatgpt)

        # 0.48 : la table DÉRIVE du catalogue neutre (tête de liste =
        # frontier) - plus aucun modèle codé en dur qui périme en silence.
        from app.services.modeles_catalogue import CATALOGUE

        provider_configs = {
            nom: (fiche.provider, fiche.modeles[0], fiche.context_window)
            for nom, fiche in CATALOGUE.items()
        }

        # If user selected a provider, use it
        if selected_provider and selected_provider in provider_configs:
            provider_enum, default_model, ctx_window = provider_configs[selected_provider]
            # 0.91 : un modèle retiré (codestral-2508) passe sur son remplaçant
            # même si la migration du démarrage n'a pas encore tourné.
            from app.services.modeles_catalogue import modele_en_service

            model = modele_en_service(selected_model, selected_provider) or default_model
            # Revue Grok 0.70.0 : la fenêtre suit le modèle choisi, pas seulement le fournisseur.
            from app.services.modeles_catalogue import fenetre_de_contexte

            ctx_window = fenetre_de_contexte(selected_provider, model)

            if selected_provider == "ollama":
                # BUG-098 : si aucun modèle n'est sélectionné, prendre le premier
                # modèle réellement installé plutôt que "mistral-nemo" codé en dur.
                model = selected_model or detect_default_ollama_model()
                logger.info(f"Ollama config: model={model} (selected={selected_model})")
                # B-330 : l'adresse vient du réglage, comme la détection (B-268).
                from app.config import settings

                return LLMConfig(provider_enum, model, base_url=settings.ollama_base_url, context_window=ctx_window, effort=selected_effort)

            api_key = _get_api_key_from_db(selected_provider)
            if not api_key:
                api_key = _cle_depuis_environnement(selected_provider)

            if api_key:
                # Adresse personnalisée par fournisseur (dette 0.43.4) : sans
                # cette lecture, l'adresse Qwen enregistrée ne survivait pas au
                # redémarrage - le service repartait sur le défaut inutilisable.
                base_url = _base_url_configuree(selected_provider)
                return LLMConfig(provider_enum, model, api_key=api_key, base_url=base_url, context_window=ctx_window, effort=selected_effort)

            from app.services.error_handler import ErreurPourEcran

            raise ErreurPourEcran(
                f"Aucune clé API n’est renseignée pour {selected_provider}. "
                "Ouvre Paramètres, Service d’IA, puis renseigne la clé de ce fournisseur."
            )

        if selected_provider and selected_provider not in provider_configs:
            from app.services.error_handler import ErreurPourEcran

            raise ErreurPourEcran(
                "Le fournisseur choisi est inconnu. Ouvre Paramètres, Service d’IA, "
                "puis choisis un fournisseur."
            )
        # Sans choix explicite, seul le modèle local est admissible.
        fallback_model = selected_model or detect_default_ollama_model()
        logger.warning(f"No API key configured, falling back to Ollama: model={fallback_model}")
        from app.config import settings

        return LLMConfig(LLMProvider.OLLAMA, fallback_model, base_url=settings.ollama_base_url, context_window=32000)

    async def actualiser_fenetre_locale(self, configuration: LLMConfig | None = None) -> None:
        if configuration is not None:
            if configuration.provider == LLMProvider.OLLAMA and not configuration.ollama_show_lu:
                from app.services.http_client import get_http_client
                from app.services.ollama_budget import actualiser_fenetre

                await actualiser_fenetre(configuration, await get_http_client())
            return
        if self.config.provider != LLMProvider.OLLAMA:
            return
        await self._ensure_provider()
        if isinstance(self._provider, OllamaProvider):
            await self._provider.actualiser_fenetre()

    async def _get_client(self):
        """Get shared HTTP client from global pool."""
        from app.services.http_client import get_http_client
        return await get_http_client()

    def _get_provider(self):
        """Get or create provider instance."""
        if self._provider is None:
            # Will be lazily initialized
            pass
        return self._provider

    async def _ensure_provider(self) -> None:
        """Ensure provider is initialized."""
        if self._provider is None:
            client = await self._get_client()
            provider_map = {
                Abonnement.CHATGPT: ChatGPTProvider,
                LLMProvider.ANTHROPIC: AnthropicProvider,
                LLMProvider.OPENAI: OpenAIProvider,
                LLMProvider.GEMINI: GeminiProvider,
                LLMProvider.MISTRAL: MistralProvider,
                LLMProvider.GROK: GrokProvider,
                LLMProvider.OPENROUTER: OpenRouterProvider,
                LLMProvider.PERPLEXITY: PerplexityProvider,
                LLMProvider.DEEPSEEK: DeepSeekProvider,
                LLMProvider.GLM: GLMProvider,
                LLMProvider.KIMI: KimiProvider,
                LLMProvider.QWEN: QwenProvider,
                LLMProvider.MINIMAX: MiniMaxProvider,
                LLMProvider.SYNTHETIC: SyntheticProvider,
                LLMProvider.INFOMANIAK: InfomaniakProvider,
                LLMProvider.OLLAMA: OllamaProvider,
            }
            provider_class = provider_map.get(self.config.provider)
            if provider_class:
                self._provider = provider_class(self.config, client)

    async def _provider_pour(self, config: "LLMConfig") -> Any:
        """Un fournisseur pour une config donnée, SANS toucher au fournisseur
        partagé (B-488 : la bascule du disjoncteur est locale à l'appel)."""
        from app.services.http_client import get_http_client

        client = await get_http_client()
        # B-579 (05/09/2026) : l'import local depuis le paquet `providers`
        # réclamait GLMProvider, KimiProvider, MiniMaxProvider et QwenProvider,
        # que le paquet n'exporte pas : la bascule du disjoncteur (B-488)
        # levait ImportError à chaque appel. Les classes sont déjà importées
        # en tête de module, comme pour le fournisseur partagé.
        provider_map = {
            Abonnement.CHATGPT: ChatGPTProvider,
            LLMProvider.ANTHROPIC: AnthropicProvider,
            LLMProvider.OPENAI: OpenAIProvider,
            LLMProvider.GEMINI: GeminiProvider,
            LLMProvider.MISTRAL: MistralProvider,
            LLMProvider.GROK: GrokProvider,
            LLMProvider.OPENROUTER: OpenRouterProvider,
            LLMProvider.PERPLEXITY: PerplexityProvider,
            LLMProvider.DEEPSEEK: DeepSeekProvider,
            LLMProvider.GLM: GLMProvider,
            LLMProvider.KIMI: KimiProvider,
            LLMProvider.QWEN: QwenProvider,
            LLMProvider.MINIMAX: MiniMaxProvider,
            LLMProvider.SYNTHETIC: SyntheticProvider,
            LLMProvider.INFOMANIAK: InfomaniakProvider,
            LLMProvider.OLLAMA: OllamaProvider,
        }
        provider_class = provider_map.get(config.provider)
        if provider_class is None:
            raise ValueError(f"Fournisseur inconnu : {config.provider}")
        return provider_class(config, client)

    # -----------------------------------------------------------------
    # US-006 : Circuit breaker - résolution provider avec fallback
    # -----------------------------------------------------------------

    def _get_fallback_configs(self) -> list["LLMConfig"]:
        """Inventaire historique des configurations (non utilisé pour router un envoi).

        Ordre de priorité :
        1. Provider configuré par l'utilisateur (self.config) - déjà utilisé
        2. Autres providers avec clé API valide
        3. Ollama local (toujours disponible en dernier recours)
        """
        from app.services.modeles_catalogue import CATALOGUE, fenetre_de_contexte
        from app.services.providers import LLMConfig, LLMProvider

        # 0.48 : modèle/contexte dérivés du catalogue (frontier). L'ORDRE de
        # priorité reste un choix local : il ne suit pas l'ordre du catalogue.
        _ordre_repli = (
            "anthropic", "openai", "gemini", "mistral",
            "grok", "openrouter", "deepseek",
        )
        fallback_candidates = [
            (
                nom,
                CATALOGUE[nom].provider,
                CATALOGUE[nom].modeles[0],
                fenetre_de_contexte(nom, CATALOGUE[nom].modeles[0]),
            )
            for nom in _ordre_repli
        ]

        current_provider_name = self.config.provider.value
        fallbacks = []

        for name, provider_enum, default_model, ctx_window in fallback_candidates:
            # Ne pas inclure le provider courant
            if name == current_provider_name:
                continue

            api_key = _get_api_key_from_db(name)
            if not api_key:
                api_key = _cle_depuis_environnement(name)

            if api_key:
                fallbacks.append(
                    LLMConfig(
                        provider=provider_enum,
                        model=default_model,
                        api_key=api_key,
                        context_window=ctx_window,
                    )
                )

        # Ollama en dernier recours (pas besoin de clé API)
        # BUG-098 : détecter le modèle installé au lieu de "mistral-nemo" en dur.
        from app.config import settings

        fallbacks.append(
            LLMConfig(
                provider=LLMProvider.OLLAMA,
                model=detect_default_ollama_model(),
                base_url=settings.ollama_base_url,
                context_window=32000,
            )
        )

        return fallbacks

    def _resolve_with_circuit_breaker(self) -> "LLMConfig":
        """Résout le provider effectif en tenant compte du circuit breaker.

        Un circuit ouvert ne vaut pas autorisation de changer de fournisseur.
        """
        # L'accord désigne un destinataire : une panne ne l'élargit jamais.
        # Les appelants, Board compris, ne changent pas non plus la destination.
        return self.config

    @classmethod
    def avec_questions_cliquables(cls, system_prompt: str | None) -> str | None:
        """17 octies : la consigne du bloc questions, pour le chat seulement.

        Insérée avant la date pour rester dans le préfixe stable du cache ;
        idempotente. Hors du chat (documents, recherche), le bloc n'a pas de
        carte pour le lire : il n'y est pas.
        """
        if not system_prompt or cls.QUESTIONS_BLOCK in system_prompt:
            return system_prompt
        repere = "## Date et heure actuelles"
        if repere in system_prompt:
            return system_prompt.replace(repere, f"{cls.QUESTIONS_BLOCK}\n\n{repere}", 1)
        return f"{system_prompt}\n\n{cls.QUESTIONS_BLOCK}"

    @staticmethod
    def _avec_consigne_de_langue(system_prompt: str | None) -> str:
        """Pose la consigne de langue EN TÊTE du prompt, une seule fois.

        En tête, parce que plusieurs chemins terminent le leur par une consigne
        de format forte : une instruction de langue ajoutée après entrerait en
        concurrence avec elles, alors que placée avant elle cadre tout ce qui
        suit.

        Idempotent, parce que la continuation après outils repasse par le même
        chemin à chaque tour : sans garde, une conversation un peu longue
        finirait avec la consigne empilée dix fois.
        """
        if system_prompt and LLMService._MARQUEUR_LANGUE in system_prompt:
            return system_prompt
        return f"{LLMService.LANGUE_BLOCK}\n\n{system_prompt or ''}".rstrip()

    def prepare_context(
        self,
        messages: list[Message],
        system_prompt: str | None = None,
        memory_context: str | None = None,
    ) -> ContextWindow:
        """Prepare context window."""
        full_system = system_prompt or self._get_system_prompt_with_identity()
        if memory_context:
            full_system += f"\n\n## Contexte mémoire:\n{memory_context}"

        # 0.48 : la réserve de sortie suit la config effective (64k pour un
        # conseiller opus-5 du Board), 4096 par défaut - plus de constante.
        max_msg_tokens = self.config.context_window - self.config.max_tokens
        context = ContextWindow(
            messages=messages.copy(),
            system_prompt=full_system,
            max_tokens=max_msg_tokens,
        )
        if self.config.provider == LLMProvider.OLLAMA:
            # La réserve locale coupe l'historique, jamais la dernière demande.
            context.memory_original_messages = list(messages)
            context.memory_documents = memory_context or ''
            return context
        return context.trim_to_fit()

    async def stream_response(
        self,
        context: ContextWindow,
        tools: list[dict] | None = None,
        enable_grounding: bool = True,
        raise_on_error: bool = False,
        usage_sink: dict[str, int] | None = None,
        motif_sink: dict[str, str] | None = None,
    ) -> AsyncGenerator[str, None]:
        """Stream response (text only, backward compat).

        raise_on_error : quand un provider émet un StreamEvent(type="error"),
        le wrapper l'avalait silencieusement -> en mode non-stream, le chat
        renvoyait un message assistant VIDE au lieu d'une erreur (rapport Syn 14/06).
        Avec raise_on_error=True, l'événement d'erreur est propagé en RuntimeError
        (le chat le rattrape et affiche un message clair). Défaut False pour ne pas
        changer le comportement des appelants existants (board, deep_research,
        entity_extractor, action_agents, runtime) qui tolèrent une réponse vide.

        usage_sink : dict optionnel rempli en effet de bord avec l'usage réel du
        provider ("input_tokens"/"output_tokens", event type="done") quand
        disponible - ce générateur ne yield que du texte, donc pas d'autre moyen
        pour l'appelant de récupérer cette info après la boucle (dette 14/06,
        usage estimé ~2 tokens/mot au lieu du réel).

        motif_sink : même effet de bord pour le stop_reason du done. La voie
        directe s'en sert pour annoncer une coupe ou un refus.
        """
        async for event in self.stream_response_with_tools(context, tools, enable_grounding=enable_grounding):
            if event.type == "text" and event.content:
                yield event.content
            elif raise_on_error and event.type == "error":
                # Panel 0.48 : lever ICI ferme le générateur amont AVANT sa
                # comptabilité post-boucle - l'outage doit donc se compter
                # avant le raise, sinon le circuit du fournisseur ne s'ouvre
                # jamais depuis ce chemin (le repli explicite du Board ne
                # s'enclencherait jamais). Et le content est désormais garanti
                # « écrit pour l'écran » (frontière providers) : ErreurPourEcran
                # le fait traverser message_pour_ecran au lieu du générique.
                if _is_provider_outage(event.content):
                    # B-1531 : au fournisseur qui a servi le tour (bascule
                    # comprise), pas au principal.
                    retenue = getattr(context, "config_effective", None)
                    en_panne = retenue if isinstance(retenue, LLMConfig) else self.config
                    get_circuit_breaker().record_failure(
                        en_panne.provider.value, (event.content or "")[:200]
                    )
                from app.services.error_handler import ErreurPourEcran
                from app.services.providers.base import message_fournisseur_pour_ecran

                # B-1155 : panne comptée ci-dessus sur la forme brute ; l'écran
                # reçoit le message traduit.
                message = message_fournisseur_pour_ecran(event.content or "Erreur du fournisseur LLM")
                if getattr(context, "accord_board", False) and not getattr(context, "accord_debat", None):
                    # Avis rapide conserve le motif sans exposer le nom de l’exception réseau.
                    if message == "Erreur réseau vers le service d'IA (ReadError)":
                        message = "La connexion au service d’IA a été interrompue. Réessaie dans un instant."
                    elif message.startswith("Erreur réseau vers Ollama (ReadError)"):
                        message = "La connexion à Ollama a été interrompue. Vérifie que le service est lancé."
                raise ErreurPourEcran(message)
            elif event.type == "done":
                if usage_sink is not None:
                    event.renseigner_usage(usage_sink)
                if motif_sink is not None and event.stop_reason:
                    motif_sink["stop_reason"] = event.stop_reason

    async def _transmettre(
        self, provider: Any, config: LLMConfig, context: ContextWindow,
        methode: str, *args: Any, **kwargs: Any,
    ) -> AsyncGenerator[StreamEvent, None]:
        """Dernière garde commune, après toute préparation asynchrone.

        Chaque appel HTTP de l'adaptateur (reprises comprises) relit les accords.
        Les redirections sont refusées sans second envoi ; le client et le
        fournisseur partagés ne sont pas modifiés.
        """
        from copy import copy

        from app.services.consentements import verifier_envoi_llm
        from app.services.envoi_fournisseur import TransportAvecAccord
        from app.services.error_handler import ErreurPourEcran
        from app.services.providers.base import BaseProvider

        def verifier() -> None:
            if config.provider == Abonnement.CHATGPT:
                if (getattr(context, "conversation_chatgpt", False) is not True
                        or getattr(context, "accord_board", False)
                        or getattr(context, "accord_debat", None)
                        or methode != "stream"
                        or get_llm_service().config != config
                        or provider.config.compte_chatgpt != config.compte_chatgpt):
                    raise ErreurPourEcran(
                        "Le forfait ChatGPT est réservé à la conversation avec le compte choisi. "
                        "Vérifie ton service d’IA."
                    )
            verifier_envoi_llm(config, context)

        if isinstance(provider, BaseProvider):
            if (provider.config.provider, provider.config.model, provider.config.base_url) != (
                config.provider, config.model, config.base_url
            ):
                raise ErreurPourEcran(
                    "La destination de cet envoi a changé. Vérifie ton modèle et réessaie."
                )
            provider = copy(provider)
            provider.debat = isinstance(getattr(context, "accord_debat", None), str)
            suivi = getattr(context, "suivi_generation", None)
            provider.client = TransportAvecAccord(provider.client, verifier, suivi)
        verifier()
        context.memory_transmitted = getattr(context, "memory_used", None)
        async for event in getattr(provider, methode)(*args, **kwargs):
            yield event

    @staticmethod
    def _avis(context: ContextWindow, texte: str) -> StreamEvent:
        """Tour 11 (relecture 10) : un avis système part à part, jamais dans le texte."""
        avis = getattr(context, 'avis_systeme', None)
        if isinstance(avis, list):
            avis.append(texte)
        return StreamEvent(type="notice", content=texte)

    async def stream_response_with_tools(
        self,
        context: ContextWindow,
        tools: list[dict] | None = None,
        enable_grounding: bool = True,
        config: "LLMConfig | None" = None,
    ) -> AsyncGenerator[StreamEvent, None]:
        """Stream response with tool support.

        US-006 : Intègre le circuit breaker pour bascule automatique.
        """
        # B-488 (05/09/2026) : la bascule du disjoncteur MUTAIT self.config et
        # self._provider du singleton, puis les restaurait en finally ; un flux
        # démarré entre les deux lisait la config de repli. La config effective
        # et son fournisseur sont LOCAUX à l'appel ; `config` permet une
        # variante (max_tokens) sans écrire dans l'état partagé.
        # Le dossier a été approuvé pour une seule destination. Aucun repli
        # ni grounding ne peut en transmettre une copie ailleurs.
        config_dossier = getattr(context, "config_dossier", None)
        if isinstance(config_dossier, LLMConfig):
            effective_config = config_dossier
            enable_grounding = False
        else:
            effective_config = config or self._resolve_with_circuit_breaker()
        from app.services.consentements import verifier_envoi_llm
        verifier_envoi_llm(effective_config, context)
        if isinstance(getattr(context, "memory_request", None), dict):
            from app.services.memory_card_context import actualiser_fiches
            context.system_prompt = self._avec_consigne_de_langue(context.system_prompt)
            await actualiser_fiches(context, effective_config, tools)
            if getattr(context, 'fiches_retirees', 0) and not getattr(context, 'avis_fiches_affiche', False):
                from app.services.memory_card_context import avis_fiches_retirees
                context.avis_fiches_affiche = True
                yield self._avis(context, avis_fiches_retirees(context.fiches_retirees))
            elif getattr(context, 'preferences_a_confirmer', 0) and not getattr(context, 'avis_fiches_affiche', False):
                # Un seul avis par tour ; celui des fiches retirées renvoie déjà à Mémoire.
                from app.services.memory_card_context import avis_preferences_a_confirmer
                context.avis_fiches_affiche = True
                yield self._avis(context, avis_preferences_a_confirmer(context.preferences_a_confirmer))
        elif effective_config.provider == LLMProvider.OLLAMA and isinstance(context, ContextWindow):
            from app.services.memory_card_context import borner_payload
            context.system_prompt = self._avec_consigne_de_langue(context.system_prompt)
            borner_payload(context, [], effective_config, tools)
        if isinstance(config_dossier, LLMConfig) and effective_config.provider != LLMProvider.OLLAMA:
            from app.services.error_handler import ErreurPourEcran
            from app.services.memory_card_context import compter_payload

            if compter_payload(context, effective_config, tools) > (
                effective_config.context_window - effective_config.max_tokens
            ):
                raise ErreurPourEcran("Le dossier dépasse la fenêtre de ce modèle. Choisis un modèle plus grand et refais l’aperçu.")
        if getattr(context, 'ollama_outils_reduits', False) is True:
            yield self._avis(context, (
                "La fenêtre du modèle local limite les outils disponibles pour cet échange. "
                "Ton profil, tes consignes et tes préférences sont conservés."))
        provider_switched = effective_config is not self.config
        context.config_effective = effective_config

        # Étiquette « effectif » : renseignée par appel, lue après coup par
        # le chat. Elle reste un attribut partagé (dernier appel gagnant).
        self.fournisseur_effectif = effective_config.provider.value
        self.modele_effectif = effective_config.model

        if provider_switched:
            provider = await self._provider_pour(effective_config)
        else:
            await self._ensure_provider()
            provider = self._provider

        provider_name = effective_config.provider.value
        cb = get_circuit_breaker()
        had_content = False
        # US-008 (RES4) : les providers convertissent les 429/5xx en
        # StreamEvent(type="error") sans lever ; sans ça, le circuit breaker
        # restait aveugle à ces échecs en streaming. On les détecte ici.
        had_error = False
        error_detail = ""

        try:
            # BUG-164 : AVANT la conversion, et non après. `to_openai_format`
            # place le prompt système DANS les messages, et les providers
            # OpenAI-compatible ignorent le paramètre `system_prompt` qu'on leur
            # passe — poser la consigne après la conversion ne toucherait donc
            # aucun d'entre eux, c'est-à-dire la majorité. La mutation est sans
            # risque : `_avec_consigne_de_langue` est idempotente.
            context.system_prompt = self._avec_consigne_de_langue(context.system_prompt)

            # Convert context to provider format
            if effective_config.provider == LLMProvider.ANTHROPIC:
                system_prompt, messages = context.to_anthropic_format()
            elif effective_config.provider == LLMProvider.GEMINI:
                system_prompt, messages = context.to_gemini_format()
            else:
                messages = context.to_openai_format()
                system_prompt = context.system_prompt

            # Pass enable_grounding to Gemini provider
            if effective_config.provider == LLMProvider.GEMINI:
                async for event in self._transmettre(provider, effective_config, context, 'stream', system_prompt, messages, tools, enable_grounding=enable_grounding):
                    if event.type == "text" and event.content:
                        had_content = True
                    elif event.type == "error" and _is_provider_outage(event.content):
                        had_error = True
                        error_detail = event.content or "stream error"
                    yield event
            else:
                async for event in self._transmettre(provider, effective_config, context, 'stream', system_prompt, messages, tools):
                    if event.type == "text" and event.content:
                        had_content = True
                    elif event.type == "error" and _is_provider_outage(event.content):
                        had_error = True
                        error_detail = event.content or "stream error"
                    yield event

            # US-008 (RES4) : un événement d'erreur (429/5xx) ouvre le circuit,
            # même si du contenu partiel a été reçu avant. Sinon succès.
            if had_error:
                cb.record_failure(provider_name, error_detail[:200])
            elif had_content:
                cb.record_success(provider_name)

        except Exception as e:
            cb.record_failure(provider_name, str(e)[:200])
            # B-1092 : marquée, pour que l'appelant ne la recompte pas.
            with contextlib.suppress(Exception):
                e.__dict__["_comptee_par_le_disjoncteur"] = True
            logger.error(
                "Circuit breaker: échec stream sur %s: %s",
                provider_name, str(e)[:200],
            )
            # Propager l'erreur (le retry est géré par le caller)
            raise

    async def continue_with_tool_results(
        self,
        context: ContextWindow,
        assistant_content: str,
        tool_calls: list[ToolCall],
        tool_results: list[ToolResult],
        tools: list[dict] | None = None,
        prior_turns: list[ToolTurn] | None = None,
        assistant_content_brut: Any | None = None,
    ) -> AsyncGenerator[StreamEvent, None]:
        """Continue after tool execution (prior_turns = tours d'outils précédents)."""
        # B-1502 : même fournisseur que le premier appel du tour. Repartir de
        # self.config rejouait chez le principal (en panne) des appels
        # d'outils émis par le fournisseur de repli, dans un autre format.
        retenue = getattr(context, "config_effective", None)
        effective_config = retenue if isinstance(retenue, LLMConfig) else self.config
        from app.services.consentements import verifier_envoi_llm
        verifier_envoi_llm(effective_config, context)
        dossier_distant = (
            isinstance(getattr(context, "config_dossier", None), LLMConfig)
            and effective_config.provider != LLMProvider.OLLAMA
        )
        avec_fiches = isinstance(getattr(context, "memory_request", None), dict)
        if dossier_distant or avec_fiches:
            suite = {
                'assistant': assistant_content, 'calls': tool_calls, 'results': tool_results,
                'prior_turns': prior_turns, 'assistant_content_brut': assistant_content_brut,
            }
            if dossier_distant and not avec_fiches:
                # La carte a pu ajouter un document entier au dossier déjà validé.
                # Garder la proposition dans le fil, sans envoyer une suite trop longue.
                from app.services.memory_card_context import compter_payload

                if compter_payload(context, effective_config, tools, suite) > (
                    effective_config.context_window - effective_config.max_tokens
                ):
                    yield StreamEvent(type="text", content=(
                        "La suite de la réponse dépasserait la capacité du modèle. "
                        "Pour poursuivre, reprends l’analyse avec moins de fichiers."
                    ))
                    yield StreamEvent(type="done", stop_reason="end_turn")
                    return
            elif effective_config.provider == LLMProvider.ANTHROPIC:
                # Les signatures thinking des modèles récents sont liées au
                # préfixe complet (système et messages compris). Relire les
                # fiches ici réécrivait ce préfixe après memory_write : 400.
                # Le tour suivant les relira dans stream_response_with_tools.
                # Garder la borne, sans retoucher le préfixe déjà envoyé.
                from app.services.error_handler import ErreurPourEcran
                from app.services.memory_card_context import compter_payload
                if compter_payload(context, effective_config, tools, suite) > (
                    effective_config.context_window - effective_config.max_tokens
                ):
                    raise ErreurPourEcran(
                        "Le contexte dépasse la fenêtre du modèle. Ouvre une nouvelle conversation pour continuer."
                    )
            else:
                from app.services.memory_card_context import actualiser_fiches
                await actualiser_fiches(context, effective_config, tools, suite)
        if effective_config is not self.config:
            provider = await self._provider_pour(effective_config)
        else:
            await self._ensure_provider()
            provider = self._provider

        # BUG-164 : la continuation après outils est le tour où les résultats
        # anglophones (recherche web, MCP) entrent dans le contexte. C'est donc
        # le moment où la consigne compte le plus.
        context.system_prompt = self._avec_consigne_de_langue(context.system_prompt)

        if effective_config.provider == LLMProvider.ANTHROPIC:
            system_prompt, messages = context.to_anthropic_format()
        elif effective_config.provider == LLMProvider.GEMINI:
            system_prompt, messages = context.to_gemini_format()
        else:
            messages = context.to_openai_format()
            system_prompt = context.system_prompt

        # US-008 (RES4) : la continuation après outils doit aussi compter les
        # erreurs HTTP (429/5xx) au circuit breaker, comme le stream principal.
        provider_name = effective_config.provider.value
        cb = get_circuit_breaker()
        had_error = False
        error_detail = ""

        async for event in self._transmettre(
            provider, effective_config, context, 'continue_with_tool_results',
            system_prompt,
            messages,
            assistant_content,
            tool_calls,
            tool_results,
            tools,
            prior_turns=prior_turns,
            assistant_content_brut=assistant_content_brut,
        ):
            if event.type == "error" and _is_provider_outage(event.content):
                had_error = True
                error_detail = event.content or "stream error"
            yield event

        if had_error:
            cb.record_failure(provider_name, error_detail[:200])

    async def generate_content(
        self,
        prompt: str,
        context: dict | None = None,
        system_prompt: str | None = None,
        max_tokens: int | None = None,
        usage_sink: dict[str, int] | None = None,
        contient_documents: bool = False,
    ) -> str:
        """Generate complete content (non-streaming).

        usage_sink : rempli avec l'usage réel du fournisseur (input_tokens,
        output_tokens) quand il le fournit (B-632 : l'atelier et les skills
        n'étaient comptés nulle part).

        Grounding is disabled for content generation (skills, documents)
        to avoid Gemini searching instead of generating structured content.

        Args:
            prompt: Le prompt utilisateur
            context: Contexte optionnel (clé-valeur)
            system_prompt: System prompt personnalisé
            max_tokens: Limite de tokens en sortie (défaut: config du provider)
        """
        messages = [Message(role="user", content=prompt, contient_documents=contient_documents)]
        effective_system = system_prompt or self._get_system_prompt_with_identity()

        if context:
            context_str = "\n".join(f"- {k}: {v}" for k, v in context.items())
            effective_system += f"\n\n## Contexte:\n{context_str}"

        # B-488 : l'override de max_tokens est passé au flux, jamais écrit
        # dans la config partagée (le commentaire l'interdisait, le code le faisait).
        # B-583 : la config de base est celle que le disjoncteur retient (repli
        # compris) ; sans cela, relever max_tokens rappelait le fournisseur
        # déclaré indisponible.
        config_base = self._resolve_with_circuit_breaker()
        config_locale = None if config_base is self.config else config_base
        if max_tokens and max_tokens > config_base.max_tokens:
            from dataclasses import replace
            config_locale = replace(config_base, max_tokens=max_tokens)

        ctx = self.prepare_context(messages=messages, system_prompt=effective_system)
        content_parts = []
        errors = []
        cb = get_circuit_breaker()
        # Cycle 6 : l'appel part sur `config_base` (repli compris) ; porter
        # l'issue au fournisseur déclaré refermait le circuit du mauvais.
        provider_name = config_base.provider.value
        try:
            async for event in self.stream_response_with_tools(ctx, enable_grounding=False, config=config_locale):
                if event.type == "text" and event.content:
                    content_parts.append(event.content)
                elif event.type == "error":
                    # B-1066 : ce texte atteint l'écran (ErreurDuModele) : jamais d'anglais.
                    errors.append(event.content or "Le fournisseur a signalé une erreur sans la décrire.")
                elif event.type == "done" and usage_sink is not None:
                    event.renseigner_usage(usage_sink)
        except Exception as exc:
            # B-1092 : le flux compte déjà ses exceptions ; les recompter ici
            # faisait deux échecs d'une panne (seuil 2 : circuit ouvert).
            if not getattr(exc, "_comptee_par_le_disjoncteur", False):
                cb.record_failure(provider_name, str(exc)[:200])
            raise

        if not content_parts and errors:
            # B-1092 : une erreur de panne (429, 5xx) est déjà comptée par le
            # flux ; seules les autres erreurs le sont ici.
            if not any(_is_provider_outage(erreur) for erreur in errors):
                cb.record_failure(provider_name, errors[0][:200])
            # B-1033 : le message du fournisseur est déjà écrit pour l'écran ;
            # les marqueurs internes (« __ollama_… ») n'y vont jamais.
            lisibles = [e for e in errors if not e.startswith("__")]
            # B-1147 : le code nu « API error: NNN » ne va jamais à l'écran.
            from app.services.providers.base import message_fournisseur_pour_ecran

            raise ErreurDuModele(
                message_fournisseur_pour_ecran(lisibles[0]) if lisibles else "Le modèle n'a produit aucune réponse."
            )

        # Le flux a déjà compté son issue, y compris après un texte partiel.
        return "".join(content_parts)

    async def close(self):
        """Close method (no-op, client managed globally)."""
        # Client is now managed by http_client module
        pass


# -----------------------------------------------------------------------------
# Global Instance
# -----------------------------------------------------------------------------

_llm_service: LLMService | None = None


def get_llm_service() -> LLMService:
    """Get global LLM service instance."""
    global _llm_service
    if _llm_service is None:
        _llm_service = LLMService()
    return _llm_service


def invalidate_llm_service() -> None:
    """Reset LLM service singleton (call after provider/model change)."""
    global _llm_service
    _llm_service = None


def get_llm_service_for_provider(
    provider_name: str,
    model_override: str | None = None,
    effort_override: str | None = None,
    max_tokens_override: int | None = None,
    bascule_circuit: bool = True,
) -> LLMService | None:
    """Get LLM service for a specific provider if configured.

    0.48 : les overrides EXPLICITES du Board - modèle (frontier), effort
    (« max », résolu par le catalogue à la construction de LLMConfig) et
    max_tokens (recommandation du catalogue). Défauts None = comportement
    chat intact.
    """
    provider_name = provider_name.lower()

    # 0.48 : la table DÉRIVE du catalogue neutre - la tête de liste est le
    # frontier du fournisseur, plus aucun modèle codé en dur ici.
    from app.services.modeles_catalogue import CATALOGUE

    provider_configs = {
        nom: (
            fiche.provider,
            fiche.modeles[0],
            (list(fiche.env_vars) if len(fiche.env_vars) > 1
             else (fiche.env_vars[0] if fiche.env_vars else None)),
            fiche.context_window,
        )
        for nom, fiche in CATALOGUE.items()
    }

    if provider_name not in provider_configs:
        return None

    provider, default_model, env_vars, context_window = provider_configs[provider_name]

    # BUG-052 : lire le modèle sélectionné par l'utilisateur depuis la DB
    # Uniquement si le provider demandé correspond au provider principal de l'utilisateur
    # (sinon on enverrait "claude-opus-4-8" à GPT/Gemini/Grok → crash Board cloud)
    user_model = None
    try:
        from app.models.database import get_sync_connection
        from sqlalchemy import text

        with get_sync_connection() as conn:
            # Lire le provider principal de l'utilisateur
            prov_row = conn.execute(
                text("SELECT value FROM preferences WHERE key = 'llm_provider'"),
            ).fetchone()
            user_provider = (prov_row[0] if prov_row and prov_row[0] else "").lower()

            # N'appliquer le modèle utilisateur que si le provider correspond
            if user_provider == provider_name or (provider_name == "ollama" and user_provider == "ollama"):
                result = conn.execute(
                    text("SELECT value FROM preferences WHERE key = 'llm_model'"),
                )
                row = result.fetchone()
                if row and row[0]:
                    user_model = row[0]
    except Exception as e:
        logger.debug("Erreur LLM service (non critique): %s", e)
    from app.services.modeles_catalogue import modele_en_service

    model = modele_en_service(model_override or user_model, provider_name) or default_model
    # BUG-098 : pour Ollama sans modèle explicite, prendre le 1er modèle installé.
    if provider_name == "ollama" and not model_override and not user_model:
        model = detect_default_ollama_model()

    api_key = None
    if env_vars:
        api_key = _get_api_key_from_db(provider_name)
        if not api_key:
            # B-200 : même garde que le chat (jamais à l'insu de l'utilisateur
            # sur une installation).
            api_key = _cle_depuis_environnement(provider_name)

        if not api_key:
            return None

    # Revue dette 0.43.4 : le routage des agents reconstruisait le service
    # avec base_url=None - l'adresse Qwen enregistrée ne valait que pour le
    # chat principal, les agents repartaient sur le défaut inutilisable.
    base_url: str | None
    if provider_name == "ollama":
        from app.config import settings

        base_url = settings.ollama_base_url
    else:
        base_url = _base_url_configuree(provider_name)

    config = LLMConfig(
        provider=provider,
        model=model,
        api_key=api_key,
        base_url=base_url,
        effort=effort_override,
    )
    if max_tokens_override is not None:
        config.max_tokens = max_tokens_override

    return LLMService(config, bascule_circuit=bascule_circuit)


# ---------------------------------------------------------------------------
# F-11 : Post-processing - Conversion tableaux Markdown → listes à puces
# ---------------------------------------------------------------------------

def _parse_table_row(row: str) -> list[str]:
    """Extrait les cellules d'une ligne de tableau Markdown."""
    cells = [c.strip() for c in row.strip().strip("|").split("|")]
    return [c for c in cells if c]


def _is_separator_row(row: str) -> bool:
    """Détecte une ligne séparatrice de tableau (--- ou :---:)."""
    stripped = row.strip().strip("|").strip()
    return bool(re.fullmatch(r"[\s|:\-]+", stripped) and "-" in stripped)


def _table_block_to_bullets(table_lines: list[str]) -> str:
    """Convertit un bloc de tableau Markdown en liste à puces lisible.

    Règles :
    - La première ligne est traitée comme en-tête (si suivie d'un séparateur).
    - Chaque ligne de données devient un item de liste à puces.
    - Si une seule colonne : « - valeur ».
    - Si plusieurs colonnes : « - Clé1 : val1 | Clé2 : val2 ... ».
    - Si pas d'en-tête détectable : « - val1, val2, val3 ».
    """
    # Filtrer les lignes vides
    lines = [ln for ln in table_lines if ln.strip()]
    if not lines:
        return ""

    headers: list[str] = []
    data_rows: list[list[str]] = []

    # Chercher la ligne séparatrice pour identifier les en-têtes
    sep_idx = next(
        (i for i, ln in enumerate(lines) if _is_separator_row(ln)),
        None,
    )

    if sep_idx is not None and sep_idx > 0:
        headers = _parse_table_row(lines[sep_idx - 1])
        data_lines = lines[sep_idx + 1:]
    else:
        data_lines = lines

    for line in data_lines:
        if not _is_separator_row(line):
            cells = _parse_table_row(line)
            if cells:
                data_rows.append(cells)

    if not data_rows:
        return ""

    result_parts: list[str] = []

    for cells in data_rows:
        if headers and len(headers) == len(cells):
            # Format « Clé : valeur » pour chaque colonne non vide
            parts = [
                f"{h} : {v}" for h, v in zip(headers, cells, strict=True) if v
            ]
            result_parts.append("- " + " | ".join(parts))
        elif len(cells) == 1:
            result_parts.append(f"- {cells[0]}")
        else:
            result_parts.append("- " + ", ".join(c for c in cells if c))

    return "\n".join(result_parts)


def convert_markdown_tables_to_bullets(text: str) -> str:
    """Post-processing F-11 : convertit les tableaux Markdown résiduels en
    listes à puces lisibles.

    N'affecte que les blocs de type tableau (lignes commençant par |).
    Le reste du texte est préservé tel quel.
    """
    lines = text.split("\n")
    output: list[str] = []
    table_buffer: list[str] = []

    for line in lines:
        if re.match(r"\s*\|", line):
            # Ligne appartenant à un tableau
            table_buffer.append(line)
        else:
            if table_buffer:
                # Fin du bloc tableau : convertir et vider le buffer
                converted = _table_block_to_bullets(table_buffer)
                if converted:
                    output.append(converted)
                table_buffer = []
            output.append(line)

    # Traiter un éventuel tableau en fin de texte
    if table_buffer:
        converted = _table_block_to_bullets(table_buffer)
        if converted:
            output.append(converted)

    return "\n".join(output)
