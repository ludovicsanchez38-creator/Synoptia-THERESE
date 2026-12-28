"""
THÉRÈSE v2 - DeepSeek Provider

DeepSeek API streaming implementation (OpenAI-compatible).
Supporte DeepSeek-V3 (chat) et DeepSeek-R1 (raisonnement).
"""

import json
import logging
from typing import Any, AsyncGenerator

import httpx
from app.services.error_handler import ErreurPourEcran

from .base import (
    BaseProvider,
    LignesDuFlux,
    StreamEvent,
    ToolCall,
    ToolResult,
    ToolTurn,
    message_erreur_http,
    normalize_finish_reason,
    plafond_sortie_a_envoyer,
)

logger = logging.getLogger(__name__)

DEEPSEEK_API_URL = "https://api.deepseek.com/chat/completions"


class DeepSeekProvider(BaseProvider):
    """DeepSeek API provider (OpenAI-compatible, V3 + R1)."""

    def _build_request_body(
        self,
        messages: list[dict],
        tools: list[dict] | None = None,
    ) -> dict[str, Any]:
        """Build request body (OpenAI-compatible format)."""
        request_body: dict[str, Any] = {
            "model": self.config.model,
            "max_tokens": plafond_sortie_a_envoyer(self.config.model, self.config.max_tokens),
            "temperature": self.config.temperature,
            "messages": messages,
            "stream": True,
            # Usage réel (dette 14/06/2026) : sans ce flag, le chunk usage final
            # n'est pas envoyé du tout par l'API en streaming.
            "stream_options": {"include_usage": True},
        }

        # En mode réflexion, les outils exigent le raisonnement de chaque
        # ancien message assistant. Le chat ne conserve que le texte visible.
        # https://api-docs.deepseek.com/guides/thinking_mode/
        if tools and any(
            message.get("role") == "assistant"
            and (not isinstance(message.get("reasoning_content"), str) or not message["reasoning_content"])
            for message in messages
        ):
            request_body["thinking"] = {"type": "disabled"}
            request_body["messages"] = [
                {cle: valeur for cle, valeur in message.items() if cle != "reasoning_content"}
                for message in messages
            ]
        elif self.config.effort_resolu:
            request_body["reasoning_effort"] = self.config.effort_resolu
        if tools:
            request_body["tools"] = tools
            request_body["tool_choice"] = "auto"

        return request_body

    async def stream(
        self,
        system_prompt: str | None,
        messages: list[dict],
        tools: list[dict] | None = None,
    ) -> AsyncGenerator[StreamEvent, None]:
        """Stream from DeepSeek API with tool support.

        Gère le champ `reasoning_content` spécifique à DeepSeek R1
        (raisonnement interne envoyé séparément du contenu final).
        """
        request_body = self._build_request_body(messages, tools)
        if "thinking" in request_body and not any(message.get("role") == "tool" for message in messages):
            yield StreamEvent(
                type="notice",
                content="DeepSeek utilise les outils sans réflexion pour cet échange, car l’historique est incomplet.",
            )

        try:
            async with self.client.stream(
                "POST",
                DEEPSEEK_API_URL,
                headers={
                    "Authorization": f"Bearer {self.config.api_key}",
                    "Content-Type": "application/json",
                },
                json=request_body,
            ) as response:
                response.raise_for_status()

                # Track tool calls being built
                tool_calls: dict[int, dict] = {}
                raisonnement: list[str] = []
                # Usage réel (dette 14/06/2026) : le chunk usage (stream_options.
                # include_usage) arrive APRÈS le chunk finish_reason, choices vide.
                # On mémorise stop_reason et on n'émet "done" qu'à la toute fin
                # (chunk usage ou [DONE]) pour ne pas le manquer.
                pending_stop_reason: str | None = None
                input_tokens: int | None = None
                output_tokens: int | None = None
                # Garde de robustesse : si la connexion se coupe après
                # finish_reason mais avant [DONE]/le chunk usage, il faut
                # quand même émettre "done" (sinon chat.py reste bloqué en
                # attente indéfiniment de ce signal).
                done_emitted = False

                async for line in LignesDuFlux(response, surveiller=not self.debat):
                    if line.startswith("data: "):
                        data = line[6:]
                        if data.strip() == "[DONE]":
                            yield StreamEvent(
                                type="done",
                                stop_reason=pending_stop_reason or "stop",
                                input_tokens=input_tokens,
                                output_tokens=output_tokens,
                            )
                            done_emitted = True
                            break
                        try:
                            event = json.loads(data)
                            if usage := event.get("usage"):
                                input_tokens = usage.get("prompt_tokens", input_tokens)
                                output_tokens = usage.get("completion_tokens", output_tokens)
                            choices = event.get("choices", [])
                            if choices:
                                delta = choices[0].get("delta", {})
                                finish_reason = normalize_finish_reason(choices[0].get("finish_reason"))

                                # DeepSeek R1 : le reasoning_content n'est pas destiné à
                                # l'utilisateur. B-520 : un delta qui porte AUSSI du texte
                                # visible ne doit pas le perdre (l'ancien if/elif taisait
                                # la prose dès que le raisonnement était présent).
                                content = delta.get("content")
                                fragment = delta.get("reasoning_content")
                                if tools and isinstance(fragment, str):
                                    raisonnement.append(fragment)
                                if fragment and not content:
                                    yield StreamEvent(type="text", content="")
                                if content:
                                    yield StreamEvent(type="text", content=content)

                                # Handle tool calls
                                if tool_call_deltas := delta.get("tool_calls"):
                                    for tc_delta in tool_call_deltas:
                                        idx = tc_delta.get("index", 0)

                                        if idx not in tool_calls:
                                            tool_calls[idx] = {
                                                "id": tc_delta.get("id", ""),
                                                "name": "",
                                                "arguments": "",
                                            }
                                        # B-489 : l'id peut arriver dans un fragment ultérieur (Mistral le
                                        # gérait déjà) ; sans réaffectation, l'appel partait avec "".
                                        if tc_delta.get("id"):
                                            tool_calls[idx]["id"] = tc_delta["id"]

                                        if func := tc_delta.get("function"):
                                            if name := func.get("name"):
                                                tool_calls[idx]["name"] = name
                                            if args := func.get("arguments"):
                                                tool_calls[idx]["arguments"] += args

                                # Check if done
                                if finish_reason == "tool_calls":
                                    for tc in tool_calls.values():
                                        try:
                                            arguments = json.loads(tc["arguments"]) if tc["arguments"] else {}
                                        except json.JSONDecodeError:
                                            arguments = {}

                                        yield StreamEvent(
                                            type="tool_call",
                                            assistant_content_brut=(
                                                {"reasoning_content": "".join(raisonnement)} if raisonnement else None
                                            ),
                                            tool_call=ToolCall(
                                                id=tc["id"],
                                                name=tc["name"],
                                                arguments=arguments,
                                            ),
                                        )
                                    pending_stop_reason = "tool_calls"

                                elif finish_reason == "stop":
                                    pending_stop_reason = "stop"
                                # 0.91 : la coupe au plafond de sortie n'est pas une fin
                                # normale. Un appel d'outil coupé ne part pas : ses
                                # arguments sont incomplets.
                                elif finish_reason == "length":
                                    pending_stop_reason = "length"

                        except json.JSONDecodeError:
                            continue

            # Filet : le flux s'est terminé sans jamais voir [DONE] (coupure
            # après finish_reason, ou pas de finish_reason explicite du tout).
            if not done_emitted:
                yield StreamEvent(
                    type="done",
                    stop_reason=pending_stop_reason or "stop",
                    input_tokens=input_tokens,
                    output_tokens=output_tokens,
                )

        except httpx.HTTPStatusError as e:
            logger.error(f"DeepSeek API error: {e.response.status_code}")
            yield StreamEvent(
                type="error",
                content=message_erreur_http(
                    self.config.provider, e.response.status_code
                ),
            )
        except ErreurPourEcran:
            raise
        except Exception as e:
            logger.error(f"DeepSeek streaming error: {e}")
            # Revue 0.48 p2 (F1) : jamais str(e) brut dans un évènement
            # relayé à l'écran - le détail vit dans le log ci-dessus. La forme
            # dit la CLASSE d'erreur : une panne de transport ouvre le circuit
            # (_is_provider_outage matche « réseau »), un bug local jamais.
            if isinstance(e, httpx.TransportError):
                yield StreamEvent(
                    type="error",
                    content=f"Erreur réseau vers le service d'IA ({type(e).__name__})",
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
        assistant_content_brut: Any | None = None,
    ) -> AsyncGenerator[StreamEvent, None]:
        """Continue DeepSeek conversation with tool results."""
        messages = list(messages)  # copie
        # Multi-tours (bug lcjp 11/06/2026) : rejouer les tours précédents
        # avant le tour courant, sinon le modèle re-demande le même outil.
        for turn in prior_turns or []:
            self._append_openai_tool_turn(
                messages, turn.assistant_content, turn.tool_calls, turn.tool_results,
                assistant_content_brut=turn.assistant_content_brut,
            )
        self._append_openai_tool_turn(
            messages, assistant_content, tool_calls, tool_results,
            assistant_content_brut=assistant_content_brut,
        )

        async for event in self.stream(system_prompt, messages, tools):
            yield event
