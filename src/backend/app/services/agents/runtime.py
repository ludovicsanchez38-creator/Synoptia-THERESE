"""
THÉRÈSE v2 - Agent Runtime

Boucle agentique : system prompt → LLM → tool calls → continue.
Réutilise LLMService pour le streaming multi-provider.
"""

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, AsyncGenerator

if TYPE_CHECKING:
    from app.services.llm import LLMService, Message

from app.services.agents.config import AgentConfig
from app.services.agents.tools import AgentToolExecutor
from app.services.error_handler import ErreurPourEcran, message_pour_ecran
from app.services.providers.base import ARGUMENTS_OUTIL_INVALIDES, lire_arguments_outil

logger = logging.getLogger(__name__)


@dataclass
class AgentEvent:
    """Événement émis par l'agent pendant l'exécution."""

    type: str  # "chunk", "tool_call", "tool_result", "done", "error"
    content: str = ""
    tool_name: str | None = None
    tool_args: dict[str, Any] | None = None
    tool_result: str | None = None


def _fournisseur_du_catalogue(model_id: str) -> str | None:
    """Fournisseur déclaré par AVAILABLE_MODELS pour cet identifiant (B-967)."""
    from app.services.agents.config import AVAILABLE_MODELS

    for modele in AVAILABLE_MODELS:
        if modele.get("id") == model_id:
            return str(modele.get("provider") or "") or None
    return None


def _est_un_modele_hugging_face_local(model_id: str) -> bool:
    """B-966 (atténuation) : « hf.co/… » est la forme Ollama des modèles tirés de
    Hugging Face ; ce n'est jamais un identifiant OpenRouter.

    Huitième revue Codex : deviner « local » d'après la ponctuation ne garantit
    rien (« qwen3.5 » sans étiquette, alias local « equipe/assistant:free »,
    presets OpenRouter « …:nitro@preset/x »). Seul ce préfixe sans ambiguïté est
    reconnu ici ; le confinement complet demande de conserver le fournisseur
    avec le modèle choisi (décision en attente, B-966).
    """
    return model_id.lower().startswith(("hf.co/", "huggingface.co/"))


def _sans_bascule_si_local(fournisseur: str) -> dict[str, bool]:
    """B-968 : un agent sur modèle local ne bascule jamais vers le cloud.

    Avec la bascule par défaut, deux échecs d'Ollama ouvraient le disjoncteur et
    le prompt de l'agent partait en silence chez un fournisseur cloud configuré.
    Comme le Board (bascule_circuit=False), l'échec d'Ollama remonte.
    """
    return {"bascule_circuit": False} if fournisseur == "ollama" else {}


# P-103 : le fournisseur voyage avec un modèle local choisi dans l'Atelier.
PREFIXE_MODELE_LOCAL = "ollama:"

# Ces outils peuvent restituer du contenu ou des noms de fichiers du dépôt.
OUTILS_DOCUMENTS = frozenset({
    "read_file", "search_codebase", "git_diff", "run_command",
    "list_directory", "git_status",
})


def _service_local(nom: str) -> "LLMService":
    """P-103 : un modèle local ne quitte jamais la machine. Ollama absent, c'est
    un échec explicite, pas un repli vers le service principal (parfois en
    ligne) ni vers un fournisseur homonyme."""
    from app.services.llm import get_llm_service_for_provider

    svc = get_llm_service_for_provider("ollama", model_override=nom, **_sans_bascule_si_local("ollama"))
    if svc is None:
        raise ErreurPourEcran(
            f"Le modèle local « {nom} » n'est pas disponible. L'agent ne bascule pas vers un "
            "service en ligne : lance Ollama, ou choisis un autre modèle dans l'Atelier."
        )
    return svc


def modele_avec_fournisseur(config: Any) -> str:
    """Un modèle hérité garde sa destination, même si son nom est ambigu."""
    if config.provider.value == "ollama":
        return f"{PREFIXE_MODELE_LOCAL}{config.model}"
    return f"{config.provider.value}::{config.model}"


def _get_llm_for_model(model_id: str):
    """Obtient un LLMService pour un model ID spécifique.

    P-103 : « ollama:<nom> » désigne un modèle local sans rien deviner. Un modèle
    reconnu indisponible est un échec explicite, quel que soit son fournisseur.
    """
    from app.services.llm import get_llm_service_for_provider
    from app.services.modeles_catalogue import modele_en_service
    from app.services.providers.synthetic import est_identifiant_synthetic

    # 0.91 : un modèle retiré par son fournisseur passe sur son remplaçant.
    model_id = modele_en_service(model_id) or model_id

    def exiger_service(provider: str) -> "LLMService":
        service = get_llm_service_for_provider(provider, model_override=model_id)
        if service is None:
            raise ErreurPourEcran(
                f"Le fournisseur {provider} du modèle « {model_id} » est indisponible. "
                "Vérifie sa clé dans Paramètres, Service d’IA, puis réessaie."
            )
        return service

    if "::" in model_id:
        fournisseur_explicite, model_id = model_id.split("::", 1)
        if fournisseur_explicite == "ollama":
            return _service_local(model_id)
        return exiger_service(fournisseur_explicite)

    if model_id.lower().startswith(PREFIXE_MODELE_LOCAL):
        return _service_local(model_id[len(PREFIXE_MODELE_LOCAL):])

    # Mapping model ID → provider. Comparaison en minuscules : MiniMax-M3
    # porte sa casse officielle, et un préfixe sensible à la casse l'aurait
    # fait retomber en silence sur le service principal (dette 0.43.4).
    provider_map = {
        "claude-": "anthropic",
        "gpt-": "openai",
        "gemini-": "gemini",
        "grok-": "grok",
        "mistral-": "mistral",
        "glm-": "glm",
        "kimi-": "kimi",
        # Sans tiret : les identifiants cloud sont qwen3.8-max, qwen3-coder-plus.
        # Les modèles LOCAUX qwen3:32b contiennent « : » et sont routés vers
        # Ollama AVANT d'arriver ici - l'ordre des tests fait partie du contrat.
        "qwen": "qwen",
        "minimax-": "minimax",
    }

    # Le catalogue prime sur les heuristiques ; aucune destination de secours.
    fournisseur = _fournisseur_du_catalogue(model_id)
    if fournisseur is None and est_identifiant_synthetic(model_id):
        fournisseur = "synthetic"
    if fournisseur is None and _est_un_modele_hugging_face_local(model_id):
        fournisseur = "ollama"
    if fournisseur == "ollama":
        return _service_local(model_id)
    if fournisseur is not None:
        return exiger_service(fournisseur)

    # Modèles OpenRouter (contiennent "/" comme nvidia/nemotron-3-super-120b-a12b)
    if "/" in model_id:
        return exiger_service("openrouter")

    # Modèles locaux Ollama (contiennent ":" comme qwen3:32b). P-103 : Ollama
    # absent, plus de chute vers les préfixes en ligne (« qwen » cloud).
    if ":" in model_id:
        return _service_local(model_id)

    for prefix, provider in provider_map.items():
        if model_id.lower().startswith(prefix):
            return exiger_service(provider)

    raise ErreurPourEcran(
        f"Le fournisseur du modèle « {model_id} » est inconnu. "
        "Choisis un modèle avec son fournisseur dans les paramètres de l’Atelier."
    )


def _message_de_resultat_d_outil(tool_name: str, result: str) -> "Message":
    """Cycle 6 (secondes lectures) : le résultat d'un outil (page web, fichier,
    sortie de commande) est du contenu TIERS. Il rejoint le contexte du modèle
    dans l'enveloppe de source que le Board et la mémoire appliquent déjà, ses
    faux marqueurs neutralisés, au lieu d'être recollé brut en message `user`."""
    from app.services.llm import Message
    from app.services.prompt_security import get_prompt_security

    enveloppe = get_prompt_security().sanitize_for_context(str(result), source="outil")
    return Message(role="user", content=f"[Résultat de {tool_name}]\n{enveloppe}")


class AgentRuntime:
    """Runtime d'exécution pour un agent."""

    def __init__(
        self,
        config: AgentConfig,
        tool_executor: AgentToolExecutor,
        tools_schema: list[dict],
        model_override: str | None = None,
    ) -> None:
        self.config = config
        self.tool_executor = tool_executor
        self.tools_schema = tools_schema
        self.model_override = model_override

    async def _execute_tool(self, name: str, args: dict[str, Any]) -> str:
        """Exécute un outil et retourne le résultat."""
        # B-964 : seul un outil du schéma remis à l'agent s'exécute. Katia reçoit
        # des outils en lecture seule sur le vrai dépôt, sans garde de branche :
        # un write_file ou run_command émis par son modèle ne doit pas passer.
        autorises = {
            (outil.get("function") or {}).get("name") or outil.get("name")
            for outil in (self.tools_schema or [])
        }
        if name not in autorises:
            logger.warning(f"Agent {self.config.id} : outil hors schéma refusé : {name}")
            return f"Outil non autorisé pour cet agent : {name}"
        executor = self.tool_executor
        try:
            if name == "web_search":
                return await executor.web_search(**args)
            elif name == "read_file":
                return await executor.read_file(**args)
            elif name == "write_file":
                return await executor.write_file(**args)
            elif name == "list_directory":
                return await executor.list_directory(**args)
            elif name == "search_codebase":
                return await executor.search_codebase(**args)
            elif name == "run_command":
                return await executor.run_command(**args)
            elif name == "git_status":
                return await executor.git_status()
            elif name == "git_diff":
                return await executor.git_diff()
            elif name == "clarify":
                return await executor.clarify(**args)
            elif name == "create_spec":
                return await executor.create_spec(**args)
            elif name == "explain_change":
                return await executor.explain_change(**args)
            else:
                return f"Outil inconnu : {name}"
        except PermissionError as e:
            return f"Permission refusée : {e}"
        except Exception as e:
            logger.error(f"Erreur outil {name}: {e}", exc_info=True)
            return f"Erreur : {e}"

    async def run(
        self,
        user_message: str,
        conversation_history: list[dict[str, str]] | None = None,
        extra_context: str = "",
    ) -> AsyncGenerator[AgentEvent, None]:
        """
        Exécute la boucle agentique en streaming.

        Yields AgentEvent pour chaque étape (chunks de texte, appels d'outils, résultats).
        """
        from app.services.llm import Message as LLMMessage

        # Obtenir le service LLM (avec le bon modèle pour cet agent)
        model_id = self.model_override or self.config.default_model
        try:
            llm_service = _get_llm_for_model(model_id)
        except ErreurPourEcran as exc:
            # P-103 : un modèle local indisponible est un échec explicite ; il
            # se dit dans le flux de l'agent au lieu de le couper (essaim) ou
            # de partir en trace au gestionnaire général (route d'un agent).
            yield AgentEvent(type="error", content=str(exc))
            return
        if not llm_service:
            yield AgentEvent(
                type="error",
                content="Aucun service LLM configuré. Vérifie ta clé API dans les paramètres.",
            )
            return

        logger.info(
            f"Agent {self.config.id} utilise le modèle {model_id} (provider: {llm_service.config.provider.value})"
        )

        # Construire le system prompt
        system_prompt = self.config.system_prompt
        if extra_context:
            system_prompt += f"\n\n## Contexte supplémentaire\n{extra_context}"

        # Construire l'historique de messages
        messages: list[LLMMessage] = []
        if conversation_history:
            for msg in conversation_history:
                messages.append(LLMMessage(role=msg["role"], content=msg["content"]))
        messages.append(LLMMessage(role="user", content=user_message))

        # L'historique et le contexte importés n'ont pas de provenance par
        # extrait : ils peuvent déjà contenir une lecture d'un tour antérieur.
        contient_documents = bool(conversation_history or extra_context)

        # Boucle agentique (max_iterations pour éviter les boucles infinies)
        for iteration in range(self.config.max_iterations):
            logger.debug(f"Agent {self.config.id} - itération {iteration + 1}")

            # Préparer le contexte
            context = llm_service.prepare_context(messages, system_prompt=system_prompt)
            context.contient_documents = contient_documents

            # Streaming de la réponse LLM
            full_content = ""
            tool_calls_raw: list[dict] = []

            try:
                # Utiliser stream_response_with_tools si des outils sont définis
                if self.tools_schema:
                    async for event in llm_service.stream_response_with_tools(
                        context, tools=self.tools_schema
                    ):
                        # StreamEvent a : type ("text"|"tool_call"|"done"|"error"),
                        # content, tool_call (ToolCall dataclass)
                        if event.type == "text" and event.content:
                            full_content += event.content
                            yield AgentEvent(type="chunk", content=event.content)
                        elif event.type == "tool_call" and event.tool_call:
                            tc = event.tool_call
                            tool_calls_raw.append(
                                {
                                    "id": tc.id,
                                    "name": tc.name,
                                    "arguments": tc.arguments,
                                    "arguments_invalides": getattr(tc, "arguments_invalides", False),
                                }
                            )
                        elif event.type == "error":
                            # Revue 0.48 (F4) : le content provider peut être
                            # un str(e) brut - le détail va aux logs.
                            logger.error(
                                "Agent %s : erreur provider : %s",
                                self.config.id, event.content,
                            )
                            # Passe 6 (F3) : depuis que la frontière est posée
                            # À LA SOURCE (les 9 providers + Ollama), ce contenu
                            # est écrit pour l'écran - le remplacer par un
                            # générique perdait l'action corrective.
                            yield AgentEvent(
                                type="error",
                                content=message_pour_ecran(
                                    ErreurPourEcran(event.content or "Erreur LLM"),
                                    ou="pendant la mission de l'agent",
                                ),
                            )
                            return
                else:
                    async for chunk in llm_service.stream_response(context):
                        full_content += chunk
                        yield AgentEvent(type="chunk", content=chunk)

            except Exception as e:
                logger.error(f"Agent {self.config.id} erreur LLM: {e}", exc_info=True)
                yield AgentEvent(
                    type="error",
                    content=message_pour_ecran(e, ou="pendant la mission de l'agent"),
                )
                return

            # Pas d'appels d'outils → fin de la boucle
            if not tool_calls_raw:
                yield AgentEvent(type="done", content=full_content)
                return

            # Ajouter la réponse de l'assistant à l'historique
            messages.append(LLMMessage(role="assistant", content=full_content))

            # Exécuter les appels d'outils
            for tc in tool_calls_raw:
                tool_name = tc.get("name", "")
                tool_args = None if tc.get("arguments_invalides") else lire_arguments_outil(tc.get("arguments"))
                if tool_args is None:
                    yield AgentEvent(type="tool_result", tool_name=tool_name, tool_result=ARGUMENTS_OUTIL_INVALIDES)
                    messages.append(_message_de_resultat_d_outil(tool_name, ARGUMENTS_OUTIL_INVALIDES))
                    continue

                yield AgentEvent(
                    type="tool_call",
                    tool_name=tool_name,
                    tool_args=tool_args,
                )

                if tool_name in OUTILS_DOCUMENTS:
                    from app.services.memory_card_context import documents_autorises

                    destination = context.config_effective or llm_service.config
                    if not documents_autorises(destination, None):
                        yield AgentEvent(
                            type="error",
                            content="Lecture de documents non autorisée pour ce service d’IA. "
                            "Donne ton accord « documents » pour ce fournisseur avant de réessayer.",
                        )
                        return
                    # Reste vrai après le résultat, même si l'accord est retiré
                    # pendant que l'interface affiche ce résultat.
                    contient_documents = True
                result = await self._execute_tool(tool_name, tool_args)

                yield AgentEvent(
                    type="tool_result",
                    tool_name=tool_name,
                    tool_result=result,
                )

                # Ajouter le résultat à l'historique pour la prochaine itération
                messages.append(_message_de_resultat_d_outil(tool_name, result))

        # Max iterations atteint
        yield AgentEvent(
            type="error",
            content=f"Nombre maximum d'itérations atteint ({self.config.max_iterations})",
        )
