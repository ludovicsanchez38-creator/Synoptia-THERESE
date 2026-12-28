"""
THÉRÈSE v2 - Ollama Provider

Local Ollama API streaming implementation.
Sprint 2 - PERF-2.1: Extracted from monolithic llm.py
BUG-040: Messages d'erreur lisibles (connexion, modèle introuvable, timeout)
"""

import json
import logging
from typing import Any, AsyncGenerator

import httpx
from app.services.error_handler import ErreurPourEcran
from app.services.ollama_budget import estimer_jetons, fenetre_ollama
from app.services.ollama_capabilites import gere_les_outils

from .base import (
    BaseProvider,
    LignesDuFlux,
    StreamEvent,
    ToolCall,
    ToolResult,
    ToolTurn,
    arguments_relus,
    normalize_finish_reason,
)

logger = logging.getLogger(__name__)

# Modèles déjà signalés à l'écran, connus du catalogue ou refusés par Ollama.
# Le cache évite de répéter l'avis et de retenter les outils après un refus.
_MODELS_WITHOUT_TOOLS: set[str] = set()

# Sentinelle interne : « ce modèle ne supporte pas les tools, rejouer sans »
_TOOLS_UNSUPPORTED = StreamEvent(type="error", content="__ollama_tools_unsupported__")

# Chantier effort 10/07/2026 : modeles qui refusent le parametre think
# (non-thinking). Meme pattern de degradation gracieuse que les tools,
# mais silencieux (l'effort est une optimisation, pas une capacite).
_MODELS_WITHOUT_THINK: set[str] = set()
_THINK_UNSUPPORTED = StreamEvent(type="error", content="__ollama_think_unsupported__")


class OllamaProvider(BaseProvider):
    """Local Ollama API provider."""

    async def actualiser_fenetre(self) -> None:
        from app.services.ollama_budget import actualiser_fenetre
        await actualiser_fenetre(self.config, self.client)

    def _build_request_body(
        self,
        system_prompt: str | None,
        messages: list[dict[str, object]],
        tools: list[dict[str, object]] | None = None,
    ) -> dict[str, object]:
        """Payload /api/chat. Le system prompt part en message role=system
        (contrairement a /api/generate). Effort -> parametre think (plafonne
        a high : « max » n'est pas standardise, gpt-oss le refuse)."""
        model = self.config.model
        chat_messages: list[dict] = []
        if system_prompt:
            chat_messages.append({"role": "system", "content": system_prompt})
        chat_messages.extend(m for m in messages if m.get("role") != "system")

        # BUG-048 : transmettre num_predict + num_ctx pour les skills Office
        # (certains modèles Ollama ont des défauts trop petits : 128 tokens)
        ollama_options: dict = {
            "num_predict": self.config.max_tokens,
            # Même garde mémoire que le bornage R2, y compris sans fiche.
            "num_ctx": fenetre_ollama(self.config),
        }

        request_body: dict = {
            "model": model,
            "messages": chat_messages,
            "stream": True,
            "options": ollama_options,
        }
        # US-009 : /api/chat accepte les tools au format OpenAI (type=function)
        if tools and model not in _MODELS_WITHOUT_TOOLS:
            request_body["tools"] = tools
        if self.config.effort_resolu and model not in _MODELS_WITHOUT_THINK:
            request_body["think"] = (
                "high" if self.config.effort_resolu == "max" else self.config.effort_resolu
            )
        return request_body

    async def stream(
        self,
        system_prompt: str | None,
        messages: list[dict],
        tools: list[dict] | None = None,
    ) -> AsyncGenerator[StreamEvent, None]:
        """Répond en texte sur les modèles sans outils, avec un avis unique."""
        base_url = (self.config.base_url or "http://localhost:11434").rstrip("/")
        model = self.config.model
        request_body = self._build_request_body(system_prompt, messages, tools)
        incompatibilite_connue = "tools" in request_body and not gere_les_outils(model)
        if incompatibilite_connue:
            request_body.pop("tools")
        # Dernier garde sur la charge effectivement convertie, continuations incluses.
        # On ne laisse jamais Ollama tronquer le système de sa propre initiative.
        charge: dict[str, Any] = {'messages': request_body['messages'], 'tools': request_body.get('tools', [])}
        cout = estimer_jetons(json.dumps(charge, ensure_ascii=False, separators=(',', ':')))
        cout += 32 * (len(charge['messages']) + len(charge['tools'])) + 512
        if cout + self.config.max_tokens > fenetre_ollama(self.config):
            yield StreamEvent(type="error", content=(
                "La fenêtre du modèle local ne suffit pas pour tes consignes et cet échange. "
                "Aucun envoi tronqué n'a été fait. Réduis les pièces jointes ou choisis un modèle adapté."))
            return

        if incompatibilite_connue:
            yield self._signaler_modele_sans_outils(model)

        tools_rejected = False
        think_rejected = False
        async for event in self._stream_request(base_url, model, request_body):
            if event is _TOOLS_UNSUPPORTED:
                tools_rejected = True
                break
            if event is _THINK_UNSUPPORTED:
                think_rejected = True
                break
            yield event

        if self.debat and (think_rejected or tools_rejected):
            yield StreamEvent(type="error", content="Ce modèle local a refusé la demande du débat.")
            return

        if think_rejected:
            # Degradation SILENCIEUSE : le modele ne pense pas, on rejoue sans
            # think et on memorise (l'effort est une optimisation, pas une
            # capacite fonctionnelle - aucun message utilisateur).
            _MODELS_WITHOUT_THINK.add(model)
            request_body.pop("think", None)
            async for event in self._stream_request(base_url, model, request_body):
                if event is _TOOLS_UNSUPPORTED:
                    tools_rejected = True
                    break
                yield event

        if not tools_rejected:
            return

        # Dégradation gracieuse : prévenir (une fois) puis rejouer sans tools.
        request_body.pop("tools", None)
        yield self._signaler_modele_sans_outils(model)
        async for event in self._stream_request(base_url, model, request_body):
            if event is _TOOLS_UNSUPPORTED:
                # Sans tools dans la requête, ce signal n'a plus de sens
                yield StreamEvent(
                    type="error",
                    content=f"Erreur Ollama inattendue avec le modèle '{model}'.",
                )
                return
            yield event

    @staticmethod
    def _signaler_modele_sans_outils(model: str) -> StreamEvent:
        _MODELS_WITHOUT_TOOLS.add(model)
        return StreamEvent(
            type="text",
            content=(
                f"*(Le modèle {model} ne gère pas les outils - création de "
                "contacts, calendrier, documents. Je réponds en texte seulement ; "
                "pour les actions, installe un modèle compatible comme qwen3, "
                "llama3.1 ou mistral.)*\n\n"
            ),
        )

    async def _stream_request(
        self,
        base_url: str,
        model: str,
        request_body: dict,
    ) -> AsyncGenerator[StreamEvent, None]:
        """Une requête /api/chat streamée, avec gestion d'erreur HONNÊTE.

        Revue adversariale US-009 : raise_for_status() + e.response.json()
        était du code mort sur une réponse streaming (le body n'est jamais lu
        avant la levée -> httpx.ResponseNotRead -> l'utilisateur recevait le
        HTTP 400 brut). Pattern correct (cf. gemini.py) : tester status_code
        DANS le async with et lire le body via aread() avant de router.
        """
        try:
            async with self.client.stream(
                "POST",
                f"{base_url}/api/chat",
                json=request_body,
                # BUG-050 : pas de timeout de lecture pour les providers locaux
                # Les skills Office sur machines lentes (Pentium G620) peuvent dépasser 120s
                # L'AbortController frontend + bouton Stop gèrent déjà l'annulation utilisateur
                # connect=5s pour détecter rapidement si Ollama n'est pas démarré
                timeout=httpx.Timeout(connect=5.0, read=None, write=None, pool=5.0),
            ) as response:
                if response.status_code != 200:
                    error_body = await response.aread()
                    detail = ""
                    try:
                        detail = json.loads(error_body.decode()).get("error", "")
                    except Exception:
                        detail = error_body.decode(errors="replace")[:300]
                    status = response.status_code
                    logger.error(f"Ollama HTTP {status}: {detail}")

                    if "does not support tools" in detail.lower() and "tools" in request_body:
                        yield _TOOLS_UNSUPPORTED
                        return
                    if "does not support thinking" in detail.lower() and "think" in request_body:
                        yield _THINK_UNSUPPORTED
                        return
                    if status == 404:
                        yield StreamEvent(
                            type="error",
                            content=(
                                f"Le modèle '{model}' n'est pas installé dans Ollama. "
                                f"Lance 'ollama pull {model}' dans un terminal pour l'installer."
                            ),
                        )
                        return
                    if status == 500:
                        # BUG-052 : message spécifique si problème de mémoire
                        ram_hint = ""
                        if (
                            "out of memory" in detail.lower()
                            or "num_ctx" in detail.lower()
                            or "alloc" in detail.lower()
                        ):
                            ram_hint = (
                                " Ta machine n'a probablement pas assez de RAM pour ce modèle. "
                                "Essaie un modèle plus léger (ex: qwen3:1.7b, gemma3:1b)."
                            )
                        yield StreamEvent(
                            type="error",
                            content=(
                                f"Ollama a rencontré une erreur interne (HTTP 500).{ram_hint}"
                            ),
                        )
                        return
                    # Le corps d'Ollama porte typiquement un chemin de la
                    # machine : il reste au journal (ligne ci-dessus), l'écran
                    # ne reçoit que le statut. Les cas actionnables (modèle
                    # absent, mémoire) sont traités au-dessus et gardent leur
                    # texte utile.
                    yield StreamEvent(
                        type="error",
                        content=(
                            f"Ollama a refusé la requête (HTTP {status}). "
                            "Le détail est dans le journal de l'application."
                        ),
                    )
                    return

                has_content = False
                has_tool_calls = False
                tool_call_index = 0
                # Usage réel (dette 14/06/2026) : prompt_eval_count/eval_count
                # n'apparaissent que sur le dernier message (done=true), mais on
                # les capture à chaque ligne par simplicité (écrase avec la
                # dernière valeur trouvée).
                input_tokens: int | None = None
                output_tokens: int | None = None
                # 0.91 : done_reason « length » (num_predict atteint) devenait
                # end_turn, la coupe ne se disait pas.
                motif_de_fin: str | None = None
                async for line in LignesDuFlux(response, surveiller=not self.debat, pannes=False):
                    if line:
                        try:
                            event = json.loads(line)
                            if motif := normalize_finish_reason(event.get("done_reason")):
                                motif_de_fin = motif
                            if (pe := event.get("prompt_eval_count")) is not None:
                                input_tokens = pe
                            if (ec := event.get("eval_count")) is not None:
                                output_tokens = ec
                            # Vérifier si Ollama renvoie une erreur dans le flux
                            if error_msg := event.get("error"):
                                # Passe 7 (F2) : le détail du fournisseur reste
                                # au log, l'écran reçoit une forme sobre.
                                logger.error("Ollama (%s) erreur de flux : %s", model, error_msg)
                                yield StreamEvent(
                                    type="error",
                                    content=f"Ollama ({model}) a signalé une erreur.",
                                )
                                return
                            message = event.get("message", {})
                            # US-009 : tool_calls natifs Ollama. Les arguments
                            # arrivent déjà en objet JSON (pas une chaîne).
                            # Ollama ne fournit pas d'id -> on en synthétise un
                            # pour corréler les résultats dans la boucle d'outils.
                            for tc in message.get("tool_calls") or []:
                                func = tc.get("function", {})
                                name = func.get("name")
                                if not name:
                                    continue
                                arguments = func.get("arguments")
                                if isinstance(arguments, str):
                                    try:
                                        arguments = json.loads(arguments)
                                    except json.JSONDecodeError:
                                        arguments = {}
                                has_tool_calls = True
                                yield StreamEvent(
                                    type="tool_call",
                                    tool_call=ToolCall(
                                        id=f"ollama-call-{tool_call_index}",
                                        name=name,
                                        arguments=arguments or {},
                                    ),
                                )
                                tool_call_index += 1
                            # Extraire le contenu - accepter aussi les chaînes vides
                            # (certains modèles comme gemma3:1b envoient du contenu vide)
                            content = message.get("content")
                            if content is not None and content != "":
                                has_content = True
                                yield StreamEvent(type="text", content=content)
                        except json.JSONDecodeError:
                            continue

                if not self.debat and not has_content and not has_tool_calls:
                    logger.warning(f"Ollama ({model}): réponse vide, aucun contenu reçu")
                    yield StreamEvent(
                        type="error",
                        content=(
                            f"Ollama n'a renvoyé aucun contenu pour le modèle '{model}'. "
                            "Ollama est peut-être gelé ou surchargé - essaie de le relancer."
                        ),
                    )
                    return

            yield StreamEvent(
                type="done",
                stop_reason=(
                    "tool_calls" if has_tool_calls
                    else "length" if motif_de_fin == "length"
                    else "end_turn"
                ),
                input_tokens=input_tokens,
                output_tokens=output_tokens,
            )

        except httpx.ConnectError:
            logger.error(f"Ollama connexion impossible: {base_url}")
            yield StreamEvent(
                type="error",
                content=(
                    f"Impossible de se connecter à Ollama ({base_url}). "
                    "Vérifie qu'Ollama est lancé (ouvre un terminal et tape 'ollama serve')."
                ),
            )
        # Note : httpx.ReadTimeout ne peut pas être levé avec read=None (timeout désactivé)
        # Le catch ReadTimeout a été retiré — l'arrêt de génération se fait via AbortController
        except ErreurPourEcran:
            raise
        except Exception as e:
            logger.error(f"Ollama streaming error: {e}")
            # Panel 0.48 : jamais str(e) brut vers l'écran - même frontière
            # que les 8 providers cloud. La classe d'erreur pilote le circuit
            # breaker (« réseau » = outage), un bug local ne l'ouvre jamais.
            if isinstance(e, httpx.TransportError):
                yield StreamEvent(
                    type="error",
                    content=(
                        f"Erreur réseau vers Ollama ({type(e).__name__}). "
                        "Vérifie que le service est lancé."
                    ),
                )
            else:
                yield StreamEvent(
                    type="error",
                    content=f"Erreur interne du service d'IA ({type(e).__name__})",
                )

    async def continue_with_tool_results(
        self,
        system_prompt: str | None,
        messages: list[dict],
        assistant_content: str,
        tool_calls: list[ToolCall],
        tool_results: list[ToolResult],
        tools: list[dict] | None = None,
        prior_turns: list[ToolTurn] | None = None,
        assistant_content_brut: "list[Any] | None" = None,
    ) -> AsyncGenerator[StreamEvent, None]:
        """US-009 : continuation après exécution des outils (format Ollama).

        Format officiel /api/chat : le message assistant rejoue les tool_calls
        (arguments en objet), puis chaque résultat est un message
        {"role": "tool", "content": ..., "tool_name": <nom>} - Ollama corrèle
        par nom, pas par id (il n'en fournit pas).
        """
        messages = list(messages)
        # Multi-tours (bug lcjp 11/06/2026) : rejouer les tours précédents
        for turn in prior_turns or []:
            self._append_tool_turn(
                messages, turn.assistant_content, turn.tool_calls, turn.tool_results
            )
        self._append_tool_turn(messages, assistant_content, tool_calls, tool_results)

        async for event in self.stream(system_prompt, messages, tools):
            yield event

    @staticmethod
    def _append_tool_turn(
        messages: list[dict[str, Any]],
        assistant_content: str,
        tool_calls: list[ToolCall],
        tool_results: list[ToolResult],
    ) -> None:
        """Ajoute un tour d'outils au format Ollama (corrélation par tool_name)."""
        messages.append({
            "role": "assistant",
            "content": assistant_content or "",
            "tool_calls": [
                {"function": {"name": tc.name, "arguments": arguments_relus(tc.arguments)}}
                for tc in tool_calls
            ],
        })
        name_by_id = {tc.id: tc.name for tc in tool_calls}
        for tr in tool_results:
            result_content = tr.result
            if isinstance(result_content, dict):
                result_content = json.dumps(result_content)
            elif not isinstance(result_content, str):
                result_content = str(result_content)
            messages.append({
                "role": "tool",
                "content": result_content,
                "tool_name": name_by_id.get(tr.tool_call_id, ""),
            })
