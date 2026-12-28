"""
THÉRÈSE v2 - LLM Provider Base Module

Shared types and ABC for all LLM providers.
Sprint 2 - PERF-2.1: Extracted from monolithic llm.py
"""

import json
import logging
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, AsyncGenerator, Literal

import httpx

from .motif_de_fin import (
    normalize_finish_reason as normalize_finish_reason,  # noqa: F401 - réexport pour les fournisseurs
)

logger = logging.getLogger(__name__)


class LLMProvider(str, Enum):
    """Supported LLM providers."""

    ANTHROPIC = "anthropic"
    MISTRAL = "mistral"
    OLLAMA = "ollama"
    OPENAI = "openai"
    GEMINI = "gemini"
    GROK = "grok"
    OPENROUTER = "openrouter"
    PERPLEXITY = "perplexity"
    DEEPSEEK = "deepseek"
    INFOMANIAK = "infomaniak"
    # Ajoutés le 24/08/2026. Tous compatibles OpenAI, confirmé en documentation
    # officielle : ils héritent donc de la boucle d'outils sans la réécrire.
    GLM = "glm"
    KIMI = "kimi"
    QWEN = "qwen"
    MINIMAX = "minimax"
    SYNTHETIC = "synthetic"


class Abonnement(str, Enum):
    """Les modèles du forfait dépendent du compte et restent hors du catalogue du Board."""

    CHATGPT = "chatgpt"


Fournisseur = LLMProvider | Abonnement


def adresse_fournisseur_valide(adresse: str) -> bool:
    """Une adresse de fournisseur exploitable, pas juste un préfixe plausible.

    Revue dette 0.43.4 (deux passes) : startswith("http://") laissait passer
    « http:// » tout seul, un hôte avec espace et « https://javascript:… » ;
    puis la validation ne vivait que dans la route POST /llm alors que le
    démarrage et les agents relisent la préférence par un autre chemin. D'où
    ce module neutre : tout lecteur ou écrivain d'adresse applique LA même
    règle. urlsplit + hostname + port tranchent ; le moindre blanc disqualifie.
    """
    from urllib.parse import urlsplit

    if any(c.isspace() for c in adresse):
        return False
    try:
        morceaux = urlsplit(adresse)
        if morceaux.scheme not in ("http", "https"):
            return False
        if not morceaux.hostname:
            return False
        morceaux.port  # noqa: B018 - lève ValueError sur un port imparsable
    except ValueError:
        return False
    return True


#: Défaut de sortie choisi par THÉRÈSE. Ce n'est pas un plafond fournisseur.
LIMITE_SORTIE_PRODUIT = 4096


def plafond_sortie_a_envoyer(modele: str, max_tokens: int) -> int | None:
    """Valeur à écrire dans la requête, ou None pour omettre le paramètre.

    On omet quand le fournisseur ne chiffre pas de plafond, que son API
    accepte l'absence du paramètre, et que la valeur est encore le défaut
    produit. Un plafond choisi explicitement part tout de même.
    """
    from app.services.modeles_catalogue import (
        limite_sortie_fournisseur,
        omettre_plafond_par_defaut,
    )

    if omettre_plafond_par_defaut(modele) and max_tokens == LIMITE_SORTIE_PRODUIT:
        return None
    publie = limite_sortie_fournisseur(modele)
    if isinstance(publie, int) and max_tokens > publie:
        return publie
    return max_tokens


@dataclass
class LLMConfig:
    """LLM configuration."""

    provider: Fournisseur
    model: str
    max_tokens: int = LIMITE_SORTIE_PRODUIT
    temperature: float = 0.7
    context_window: int = 0  # 0 : résoudre depuis le catalogue du modèle
    api_key: str | None = None
    base_url: str | None = None
    # Effort de raisonnement (chantier 10/07/2026) : None = Auto (rien
    # d'envoye, defaut serveur). Valeurs normalisees low/medium/high/max.
    effort: str | None = None
    # 0.48 : la valeur REELLEMENT emise, resolue par le catalogue a la
    # CONSTRUCTION (resoudre_effort est ainsi appele par tout chemin de
    # creation - helper, config par defaut, POST /config/llm, replis -
    # sans qu'aucun site ne puisse l'oublier). Les providers emettent ce
    # champ dans leur syntaxe, sans table locale.
    effort_resolu: str | None = None
    ollama_show_lu: bool = False
    compte_chatgpt: str | None = None

    def __post_init__(self) -> None:
        # Import local : modeles_catalogue importe LLMProvider d'ici -
        # l'import module-niveau serait un cycle.
        from app.services.modeles_catalogue import (
            fenetre_de_contexte,
            max_tokens_recommande,
            resoudre_effort,
        )

        if self.provider == Abonnement.CHATGPT:
            self.context_window = self.context_window or fenetre_de_contexte("openai", self.model)
            self.effort_resolu = None
            return
        if self.context_window == 0:
            self.context_window = fenetre_de_contexte(self.provider.value, self.model)

        self.effort_resolu = resoudre_effort(
            self.model, self.effort, self.provider.value
        )
        # B-1582 : chez Opus 5.5, le plafond de sortie couvre la réflexion ET
        # le texte ; 4096 coupait la réponse après une longue réflexion. Le
        # défaut suit la recommandation du catalogue ; un plafond explicite
        # (autre que le défaut) l'emporte.
        recommande = max_tokens_recommande(self.model)
        if self.max_tokens == LIMITE_SORTIE_PRODUIT and recommande and recommande > self.max_tokens:
            self.max_tokens = recommande


@dataclass
class ImageJointe:
    """Une image transmise AU MODÈLE, jamais indexée comme du texte.

    Incident du 31/08/2026 : déposer une capture d'écran dans le chat
    répondait « Type de fichier non autorisé pour l'indexation ». L'image
    partait dans la chaîne d'extraction de texte, qui ne sait rien en faire.
    Une image n'est pas un document à lire, c'est un contenu à montrer.
    """

    media_type: str
    donnees_base64: str

    def uri_donnees(self) -> str:
        """Forme attendue par les API de style OpenAI."""
        return f"data:{self.media_type};base64,{self.donnees_base64}"


@dataclass
class Message:
    """Chat message."""

    role: Literal["user", "assistant", "system"]
    content: str
    #: Images portées par ce message. Vide dans l'immense majorité des cas :
    #: le format texte simple est conservé tant qu'il n'y en a pas, pour ne
    #: rien changer aux échanges existants.
    images: list[ImageJointe] = field(default_factory=list)
    # Métadonnée locale, jamais sérialisée dans le payload fournisseur.
    contient_documents: bool = False


def arguments_relus(arguments: dict[str, Any] | None) -> dict[str, Any]:
    """Ce que le modèle a écrit, sans les clés du moteur. Relisant « _ai_provenance » dans son propre appel, Mistral annonçait à la personne des
    « instructions injectées » (0.93, Plateau, passe 11)."""
    return {cle: valeur for cle, valeur in (arguments or {}).items() if not cle.startswith("_")}


@dataclass
class ToolCall:
    """A tool call from the LLM."""
    id: str
    name: str
    arguments: dict[str, Any]
    #: Gemini 3 : signature de raisonnement reçue AVEC l'appel, à renvoyer
    #: telle quelle au tour suivant. « You must pass back thought signatures
    #: during function calling, otherwise you will get a validation error
    #: (4xx) » — sans elle, tout usage d'outil casse au second tour. Seul le
    #: premier appel d'une étape en porte une ; None pour tous les autres
    #: fournisseurs et pour Gemini 2.x.
    signature_raisonnement: str | None = None
    arguments_invalides: bool = False

    @property
    def arguments_relus(self) -> dict[str, Any]:
        return arguments_relus(self.arguments)

    @classmethod
    def depuis_arguments_json(cls, id: str, nom: str, brut: Any) -> "ToolCall":
        arguments = lire_arguments_outil(brut)
        return cls(id=id, name=nom, arguments=arguments or {}, arguments_invalides=arguments is None)


ARGUMENTS_OUTIL_INVALIDES = (
    "Les arguments ne forment pas un objet JSON valide. L’outil n’a pas été exécuté. "
    "Corrige les arguments avant de refaire cet appel."
)


def lire_arguments_outil(brut: Any) -> dict[str, Any] | None:
    """Un objet JSON utilisable, ou None si le fournisseur a mal formé l’appel."""
    try:
        valeur = brut if isinstance(brut, dict) else json.loads(brut)
        if isinstance(valeur, dict):
            # json.loads accepte NaN et Infinity par défaut. Ils ne peuvent
            # figurer dans le JSON d'une requête d'outil.
            json.dumps(valeur, allow_nan=False)
            return valeur
    except (TypeError, ValueError, RecursionError):
        pass
    return None


@dataclass
class ToolResult:
    """Result of a tool execution to send back to the LLM."""
    tool_call_id: str
    result: Any
    is_error: bool = False


@dataclass
class ToolTurn:
    """Un tour d'outils complet (texte assistant + appels + résultats).

    Les continuations multi-tours doivent REJOUER les tours précédents dans
    le contexte envoyé au modèle, sinon il re-demande les mêmes outils en
    boucle puis invente une explication d'échec (bug lcjp 11/06/2026).
    """
    assistant_content: str
    # 0.48 (Mistral reasoning) : le content BRUT du tour (liste de chunks,
    # thinking compris) quand le fournisseur l'exige au rejeu. None pour
    # tous les autres providers.
    tool_calls: list[ToolCall]
    tool_results: list[ToolResult]
    assistant_content_brut: Any | None = None


@dataclass(frozen=True)
class CacheAnthropic:
    """Jetons en cache déjà inclus dans le total d'entrée."""

    ecrits_5m: int
    ecrits_1h: int
    lus: int

    @classmethod
    def depuis_usage(cls, usage: dict[str, int]) -> "CacheAnthropic | None":
        ecrits_5m = usage.get("cache_ecrits_5m", 0)
        ecrits_1h = usage.get("cache_ecrits_1h", 0)
        lus = usage.get("cache_lus", 0)
        if ecrits_5m or ecrits_1h or lus:
            return cls(ecrits_5m, ecrits_1h, lus)
        return None


@dataclass
class StreamEvent:
    """An event from the LLM stream."""
    # Tour 11 : « notice » = avis système, jamais concaténé au texte de la
    # réponse (ni document, ni mail, ni post généré). Les appelants qui ne
    # lisent que « text » l'ignorent ; le chat l'affiche à part.
    type: Literal["text", "tool_call", "done", "error", "notice"]
    content: str | None = None
    tool_call: ToolCall | None = None
    stop_reason: str | None = None
    # Usage réel du provider (event type="done"), quand disponible. None si le
    # provider ne l'a pas encore fourni : l'appelant retombe alors sur
    # l'estimation ~2 tokens/mot (cf chat.py/board.py).
    input_tokens: int | None = None
    output_tokens: int | None = None
    # 0.48 (Mistral reasoning) : le content brut du tour, posé sur
    # l'évènement tool_call quand le tour était en chunks - transporté
    # par chat.py jusqu'au ToolTurn du rejeu.
    assistant_content_brut: Any | None = None
    cache_anthropic: CacheAnthropic | None = None
    # Refus explicite du fournisseur : délai avant de proposer une relance.
    retry_after_seconds: int | None = None

    def renseigner_usage(self, usage: dict[str, int]) -> None:
        if self.input_tokens is not None:
            usage["input_tokens"] = self.input_tokens
        if self.output_tokens is not None:
            usage["output_tokens"] = self.output_tokens
        if self.cache_anthropic is not None:
            usage["cache_ecrits_5m"] = self.cache_anthropic.ecrits_5m
            usage["cache_ecrits_1h"] = self.cache_anthropic.ecrits_1h
            usage["cache_lus"] = self.cache_anthropic.lus


NOMS_FOURNISSEURS: dict[LLMProvider, str] = {
    LLMProvider.ANTHROPIC: "Anthropic",
    LLMProvider.MISTRAL: "Mistral",
    LLMProvider.OLLAMA: "Ollama",
    LLMProvider.OPENAI: "OpenAI",
    LLMProvider.GEMINI: "Gemini",
    LLMProvider.GROK: "Grok",
    LLMProvider.OPENROUTER: "OpenRouter",
    LLMProvider.PERPLEXITY: "Perplexity",
    LLMProvider.DEEPSEEK: "DeepSeek",
    LLMProvider.INFOMANIAK: "Infomaniak",
    LLMProvider.GLM: "GLM",
    LLMProvider.KIMI: "Kimi",
    LLMProvider.QWEN: "Qwen",
    LLMProvider.MINIMAX: "MiniMax",
    LLMProvider.SYNTHETIC: "Synthetic",
}


def nom_fournisseur(provider: Fournisseur | None) -> str:
    """Le nom du fournisseur tel qu'on l'écrit à l'utilisateur.

    Dérivé de la CONFIGURATION, jamais de la classe : Grok, GLM, Kimi, Qwen et
    MiniMax héritent d'OpenAIProvider, et un message codé en dur y annoncerait
    « OpenAI » à qui a saisi une clé xAI.
    """
    if provider is None:
        return "le service d'IA"
    if isinstance(provider, Abonnement):
        return "ChatGPT"
    return NOMS_FOURNISSEURS.get(provider, provider.value)


def message_erreur_http(provider: Fournisseur | None, status_code: int) -> str:
    """B-203/B-215 : traduit un code HTTP d'échec en phrase pour l'écran.

    Reprend mot pour mot la forme déjà tenue par `gemini._message_erreur_http`
    et `openrouter._erreur_openrouter`, pour que les six fournisseurs qui
    passaient par `raise_for_status()` cessent d'être les seuls à rendre le
    code nu (« API error: 401 »).

    Deux contraintes opposées, toutes deux obligatoires :

    - le CORPS de la réponse ne traverse jamais cette fonction : il peut
      porter un chemin local ou un fragment de clé (frontière 0.48) ;
    - la CLASSE de l'erreur doit rester lisible par `_is_provider_outage`
      (llm.py) : « API error: {code} » est la forme que son expression
      régulière relit pour compter une panne, d'où sa conservation stricte
      sur les 5xx.
    """
    nom = nom_fournisseur(provider)
    if status_code == 401:
        return f"Clé API {nom} invalide ou expirée. Vérifie tes paramètres."
    if status_code == 403:
        return (
            f"Ton accès à ce modèle {nom} est restreint. "
            "Vérifie tes droits ou choisis un autre modèle."
        )
    if status_code == 404:
        return (
            "Le modèle demandé est introuvable chez le fournisseur. "
            "Choisis-en un autre dans les Paramètres."
        )
    if status_code == 429:
        return "Trop de requêtes envoyées. Attends quelques instants avant de réessayer."
    if status_code >= 500:
        return f"API error: {status_code}"
    return f"Requête refusée par le service d'IA ({status_code})."


class BaseProvider(ABC):
    """Abstract base class for LLM providers."""

    # D6 et R2. Seul le débat compte et décide de toute seconde tentative.
    # Ce drapeau est posé sur la copie propre à l’envoi.
    debat = False

    def __init__(self, config: LLMConfig, client: httpx.AsyncClient):
        self.config = config
        self.client = client

    # L’appel donne directement le flux à parcourir avec async for.
    # Les implémentations sont des générateurs asynchrones.
    @abstractmethod
    def stream(
        self,
        system_prompt: str | None,
        messages: list[dict],
        tools: list[dict] | None = None,
    ) -> AsyncGenerator[StreamEvent, None]:
        """
        Stream response from the LLM.

        Args:
            system_prompt: System prompt
            messages: Messages in provider-native format
            tools: Optional tools definitions

        Yields:
            StreamEvent objects
        """
        pass

    @abstractmethod
    def continue_with_tool_results(
        self,
        system_prompt: str | None,
        messages: list[dict],
        assistant_content: str,
        tool_calls: list[ToolCall],
        tool_results: list[ToolResult],
        tools: list[dict] | None = None,
        prior_turns: list[ToolTurn] | None = None,
        assistant_content_brut: Any | None = None,
    ) -> AsyncGenerator[StreamEvent, None]:
        """
        Continue streaming after tool execution.

        Args:
            system_prompt: System prompt
            messages: Messages before tool calls
            assistant_content: Text generated before tool calls
            tool_calls: The tool calls that were made
            tool_results: Results of those tool calls
            tools: Tools to make available
            prior_turns: Tours d'outils PRÉCÉDENTS de la même réponse, à
                rejouer dans l'ordre avant le tour courant (multi-tours)

        Yields:
            StreamEvent objects
        """
        pass

    @staticmethod
    def _append_openai_tool_turn(
        messages: list[dict[str, Any]],
        assistant_content: str,
        tool_calls: list[ToolCall],
        tool_results: list[ToolResult],
        assistant_content_brut: Any | None = None,
    ) -> None:
        """Ajoute un tour d'outils au format OpenAI-compatible (in place).

        Un message assistant portant les tool_calls (arguments en chaîne
        JSON), puis un message role="tool" par résultat (tool_call_id).
        Partagé par OpenAI/Grok/Mistral/DeepSeek/Infomaniak/OpenRouter/
        Perplexity.
        """
        assistant = {
            "role": "assistant",
            # BUG-108 (lcjp, 12/06/2026) : Mistral rejette en 400 un message
            # assistant ayant à la fois un content NON vide ET des tool_calls
            # (le modèle écrivait du texte avant l'appel d'outil → 400 → résultat
            # read_emails perdu → boucle « Max tool iterations »). Un message
            # porteur de tool_calls ne transporte donc jamais de texte : on force
            # `None` (valeur canonique OpenAI/litellm pour un message tool-call,
            # déjà envoyée par l'ancien code quand le texte était vide, donc
            # éprouvée côté Mistral). Le texte pré-appel reste affiché/streamé à
            # l'utilisateur. Couvre aussi OpenRouter/Infomaniak routant vers Mistral.
            #
            # 0.48 : EXCEPTION documentée - en mode reasoning, Mistral rend le
            # content en LISTE de chunks et sa doc exige de rejouer le message
            # assistant COMPLET en multi-tours. Seule une LISTE se rejoue ;
            # une string reste None (BUG-108 préservé).
            "content": (
                assistant_content_brut
                if isinstance(assistant_content_brut, list)
                and assistant_content_brut
                else None
            ),
            "tool_calls": [
                {
                    "id": tc.id,
                    "type": "function",
                    "function": {
                        "name": tc.name,
                        "arguments": "{}" if getattr(tc, "arguments_invalides", False) else json.dumps(arguments_relus(tc.arguments)),
                    },
                }
                for tc in tool_calls
            ],
        }
        if isinstance(assistant_content_brut, dict):
            # Champs hors du texte visible, capturés par les fournisseurs
            # qui exigent leur rejeu pendant la boucle d'outils.
            for champ in ("reasoning_content", "encrypted_content"):
                if isinstance(valeur := assistant_content_brut.get(champ), str):
                    assistant[champ] = valeur
                    assistant["content"] = assistant_content or None
        messages.append(assistant)
        # 0.91 (lot écran5, Karim, Hélène, Camille) : le texte écrit avant
        # l'appel ne repart pas dans le message à tool_calls (BUG-108). La
        # suite ne savait donc pas qu'il était déjà affiché et le redisait
        # (« Je te prépare le classeur… » puis « Voilà ce que je prépare
        # pour toi »), ou laissait « Voici le contenu envoyé à l'outil : »
        # sans suite. Il lui est rendu, après les résultats, comme un fait.
        note = BaseProvider._note_deja_affiche(assistant_content) if assistant["content"] is None else None
        for position, tr in enumerate(tool_results):
            result_content = tr.result
            if isinstance(result_content, dict):
                result_content = json.dumps(result_content)
            elif not isinstance(result_content, str):
                result_content = str(result_content)
            if note and position == len(tool_results) - 1:
                result_content = f"{result_content}\n\n{note}"
            messages.append({
                "role": "tool",
                "tool_call_id": tr.tool_call_id,
                "content": result_content,
            })

    #: Borne du texte d'avant l'appel rendu à la suite (caractères).
    LIMITE_DEJA_AFFICHE = 1500

    @staticmethod
    def _note_deja_affiche(assistant_content: Any) -> str | None:
        """La note qui dit à la suite ce que l'utilisateur lit déjà, ou None."""
        texte = assistant_content.strip() if isinstance(assistant_content, str) else ""
        if not texte:
            return None
        if len(texte) > BaseProvider.LIMITE_DEJA_AFFICHE:
            texte = texte[:BaseProvider.LIMITE_DEJA_AFFICHE].rstrip() + "…"
        return (
            "[Note du logiciel : avant cet appel, tu as déjà écrit à l'utilisateur ce texte, "
            f"qu'il a sous les yeux : « {texte} ». Ne le redis pas et ne l'annonce pas une "
            "seconde fois : poursuis à partir de là, en ajoutant seulement ce qui manque.]"
        )

    def _parse_sse_line(self, line: str) -> dict | None:
        """Parse an SSE data line to JSON."""
        if line.startswith("data: "):
            data = line[6:]
            if data.strip() == "[DONE]":
                return None
            try:
                return json.loads(data)
            except json.JSONDecodeError:
                return None
        return None


class FluxInterrompu(httpx.RemoteProtocolError):
    """Le flux s'est fermé après du texte sans annoncer sa fin : la réponse n'est pas entière."""


#: Du texte affichable, et l'annonce d'une fin, dans une ligne de flux (OpenAI et héritiers, Anthropic, Gemini, Ollama).
_DU_TEXTE = re.compile(r'"(?:content|text)"\s*:\s*"[^"]')
_LA_FIN = re.compile(r'\[DONE\]|"(?:finish_reason|finishReason|stop_reason|done_reason)"\s*:\s*"|"type"\s*:\s*"message_stop"|"done"\s*:\s*true')
#: Les pannes qu'Anthropic nomme sans les numéroter, dans un flux ouvert en 200.
_CODES_NOMMES = {
    "overloaded_error": 529, "api_error": 500, "timeout_error": 504, "rate_limit_error": 429, "billing_error": 402,
    "authentication_error": 401, "permission_error": 403, "not_found_error": 404, "invalid_request_error": 400, "request_too_large": 413,
}


def code_de_la_panne(event: dict[str, Any]) -> int:
    """Le code HTTP que porte une erreur rendue dans le flux ; 502 quand elle n'en dit pas."""
    detail = event.get("error") if isinstance(event.get("error"), dict) else event
    for cle in ("status", "status_code", "raw_status_code", "code"):
        brut = str((detail or {}).get(cle) or "")
        if brut.isdigit() and 400 <= int(brut) < 600:
            return int(brut)
    return _CODES_NOMMES.get(str((detail or {}).get("type") or ""), 502)


class LignesDuFlux:
    """Les lignes d'une réponse en flux, avec les deux pannes qui passaient pour une réponse entière.

    Un service surchargé en cours de route le dit dans le flux, puis ferme ; une passerelle ferme parfois sans rien dire. Le texte déjà
    écrit s'affichait alors comme complet : « voici tes impayés : Martin, Vidal », coupé avant le troisième (relecture des pannes, 28/12/2026).
    Les deux deviennent les erreurs que chaque fournisseur sait déjà rendre."""

    def __init__(self, reponse: Any, *, surveiller: bool = True, pannes: bool = True) -> None:
        self._lignes = aiter(reponse.aiter_lines())
        self._surveiller, self._pannes = surveiller, pannes
        self._du_texte = self._fini = False

    def __aiter__(self) -> "LignesDuFlux":
        return self

    async def __anext__(self) -> str:
        try:
            ligne: str = await anext(self._lignes)
        except StopAsyncIteration:
            if self._surveiller and self._du_texte and not self._fini:
                raise FluxInterrompu("flux fermé sans annoncer sa fin") from None
            raise
        if self._surveiller and isinstance(ligne, str):
            if self._pannes and '"error"' in ligne:
                self._lever_la_panne(ligne)
            self._du_texte = self._du_texte or _DU_TEXTE.search(ligne) is not None
            self._fini = self._fini or _LA_FIN.search(ligne) is not None
        return ligne

    @staticmethod
    def _lever_la_panne(ligne: str) -> None:
        try:
            event = json.loads(ligne.removeprefix("data:"))
        except ValueError:
            return
        if not isinstance(event, dict) or event.get("choices") or not (event.get("type") == "error" or event.get("error")):
            return
        code = code_de_la_panne(event)
        raise httpx.HTTPStatusError(
            f"panne annoncée dans le flux ({code})", request=httpx.Request("POST", "https://service"), response=httpx.Response(code, text=json.dumps(event)))


_CODE_HTTP_NU = re.compile(r"^\s*API error:\s*(\d{3})\s*$")
_REFUS_NU = re.compile(r"^Requête refusée par le service d'IA \((\d{3})\)\.$")
_PANNE_NUE = re.compile(r"^Erreur (réseau|interne)\b[^()]*\(([\w ]+)\)")
_INJOIGNABLE = "Le service d’IA est injoignable. Vérifie ta connexion Internet, puis réessaie."
_TROP_LENT = "Le service d’IA met trop de temps à répondre. Réessaie dans un instant ou choisis un autre modèle."
_SUITE_DU_REFUS = {
    402: "Le crédit de ton compte chez ce service d’IA est épuisé, ou son paiement a échoué. Recharge-le, ou choisis un autre modèle.",
    408: _TROP_LENT,
    413: "Ta demande est trop longue pour ce modèle. Retire une pièce jointe ou ouvre une nouvelle conversation.",
}


def _panne_en_clair(genre: str, classe: str, locale: bool) -> str:
    if genre == "interne":
        return "La réponse du service d’IA est illisible. Réessaie ; si cela recommence, choisis un autre modèle."
    if locale:
        return ("Ollama ne répond pas. Vérifie qu’il est lancé, puis réessaie." if classe.startswith("Connect")
                else "La connexion à Ollama a été interrompue. Vérifie que le service est lancé.")
    if classe == "CertificatRefuse":
        return ("La connexion sécurisée au service d’IA est refusée. Vérifie d’abord la date et l’heure de ton ordinateur ; "
                "si elles sont justes, ton antivirus ou ton réseau la bloque.")
    if classe.startswith("Connect"):
        return _INJOIGNABLE
    return _TROP_LENT if "Timeout" in classe else "La connexion au service d’IA a été interrompue. Réessaie dans un instant."


def message_fournisseur_pour_ecran(texte: str) -> str:
    """B-1147 : le code nu « API error: NNN » est gardé dans les événements pour
    que le disjoncteur (`_is_provider_outage`) compte les pannes. Il ne doit
    jamais atteindre l'écran : on le traduit au moment de lever l'erreur, une
    fois la panne comptée. La classe de l’erreur de connexion reste aussi interne,
    et un refus nu (« 402 ») dit ce qu'il y a à faire."""
    if nue := _PANNE_NUE.match(texte or ""):
        return _panne_en_clair(nue[1], nue[2], "Ollama" in texte)
    if refus := _REFUS_NU.match(texte or ""):
        return _SUITE_DU_REFUS.get(int(refus[1]), (
            f"Le service d’IA a refusé cette demande (erreur {refus[1]}). Réessaie ; si cela recommence, "
            "ouvre une nouvelle conversation ou choisis un autre modèle."))
    correspondance = _CODE_HTTP_NU.match(texte or "")
    if not correspondance:
        if texte and "(API error:" in texte:
            return re.sub(r"\s*\(API error: \d+\)\.?", ".", texte) + " Réessaie dans un moment ou choisis un autre modèle."
        return texte
    code = int(correspondance.group(1))
    if code >= 500:
        return (
            f"Le service d'IA est indisponible pour l'instant (erreur {code}). "
            "Réessaie dans un moment ou choisis un autre modèle."
        )
    return message_erreur_http(None, code)
