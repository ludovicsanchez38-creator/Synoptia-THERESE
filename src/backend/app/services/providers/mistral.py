"""
THÉRÈSE v2 - Mistral Provider

Mistral API streaming implementation.
Sprint 2 - PERF-2.1: Extracted from monolithic llm.py

API Mistral = compatible OpenAI : meme protocole de streaming des tool_calls
(arguments envoyes en chunks, accumules par index) et meme boucle de
continuation (message assistant avec tool_calls + messages role=tool, puis
re-stream). Cette implementation est alignee sur openai.py.
"""

import asyncio
import json
import logging
from contextlib import asynccontextmanager
from typing import Any, AsyncGenerator, AsyncIterator

import httpx
from app.services.error_handler import ErreurPourEcran

from .base import (
    BaseProvider,
    StreamEvent,
    ToolCall,
    ToolResult,
    ToolTurn,
    message_erreur_http,
    normalize_finish_reason,
    plafond_sortie_a_envoyer,
)

logger = logging.getLogger(__name__)

MISTRAL_API_URL = "https://api.mistral.ai/v1/chat/completions"


def normaliser_content(content: "str | list[Any] | None") -> str:
    """Normalise le content Mistral pour l'AFFICHAGE (0.48).

    En mode reasoning, l'API rend une LISTE de chunks (thinking + text) au
    lieu d'une string - et delta.content change de forme en cours de flux.
    Seuls les chunks `text` sont affichés ; le thinking n'apparaît jamais
    (le brut complet, lui, voyage séparément pour le rejeu multi-tours).
    """
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    morceaux: list[str] = []
    for chunk in content:
        if isinstance(chunk, dict) and chunk.get("type") == "text":
            morceaux.append(chunk.get("text") or "")
    return "".join(morceaux)


#: Une panne passagère du service, avant le premier mot : 503 trois fois en une minute, puis plus rien (0.93, Plateau, passe 11).
_PANNES_PASSAGERES = (500, 502, 503, 504)
_ATTENTES = (1.0, 3.0)


def _code_de_la_panne(event: dict[str, Any]) -> int:
    """Le code HTTP que porte une erreur rendue dans le flux ; 502 quand elle n'en dit pas."""
    detail = event.get("error") if isinstance(event.get("error"), dict) else event
    for cle in ("status", "status_code", "raw_status_code", "code"):
        brut = str((detail or {}).get(cle) or "")
        if brut.isdigit() and 400 <= int(brut) < 600:
            return int(brut)
    return 502


class MistralProvider(BaseProvider):
    """Mistral API provider."""

    @asynccontextmanager
    async def _flux(self, corps: dict[str, Any]) -> AsyncIterator[Any]:
        """Le flux ouvert. Dans la conversation, une panne passagère se rejoue deux fois : rien n'a encore été écrit ni compté. La troisième se dit.
        Un conseiller du Board a déjà son remplaçant."""
        for attente in (*(_ATTENTES if corps.get("tools") else ()), None):
            async with self.client.stream(
                "POST",
                MISTRAL_API_URL,
                headers={
                    "Authorization": f"Bearer {self.config.api_key}",
                    "Content-Type": "application/json",
                },
                json=corps,
            ) as response:
                if attente is None or getattr(response, "status_code", 200) not in _PANNES_PASSAGERES:
                    yield response
                    return
            logger.warning("Mistral : service indisponible, nouvel essai dans %.0f s", attente)
            await asyncio.sleep(attente)

    def _build_request_body(
        self,
        messages: list[dict],
        tools: list[dict] | None = None,
    ) -> dict:
        # Import local : le catalogue importe providers.base (cycle).
        from app.services.modeles_catalogue import temperature_refusee

        request_body: dict = {
            "model": self.config.model,
            "messages": messages,
            "stream": True,
            # Usage réel (dette 14/06/2026) : sans ce flag, le chunk usage final
            # n'est pas envoyé du tout par l'API en streaming.
            "stream_options": {"include_usage": True},
        }
        # Mistral 5 (17/12/2026) : l'API refuse 0.7 avec « temperature is
        # controlled by reasoning_effort for this model; omit it or use 1.0. »
        if not temperature_refusee(self.config.model):
            request_body["temperature"] = self.config.temperature
        plafond = plafond_sortie_a_envoyer(self.config.model, self.config.max_tokens)
        if plafond is not None:
            request_body["max_tokens"] = plafond
        if tools:
            request_body["tools"] = tools
            request_body["tool_choice"] = "auto"
        # 0.48 : effort RESOLU par le catalogue (page Reasoning Mistral :
        # seuls high/none documentes pour medium-3-5 ; les autres modeles
        # ne recoivent rien).
        if self.config.effort_resolu:
            request_body["reasoning_effort"] = self.config.effort_resolu
        return request_body

    async def stream(
        self,
        system_prompt: str | None,
        messages: list[dict],
        tools: list[dict] | None = None,
    ) -> AsyncGenerator[StreamEvent, None]:
        """Stream from Mistral API avec support des outils.

        Les tool_calls sont streames par fragments (id/nom dans un chunk,
        arguments en plusieurs morceaux) : on les accumule par index puis on
        les emet completement a la fin (finish_reason == "tool_calls"), avec un
        StreamEvent done stop_reason="tool_calls" pour que l'orchestrateur
        execute les outils PUIS rappelle continue_with_tool_results. Sans ca,
        Mistral renvoyait une reponse vide des qu'un outil etait sollicite
        (CRM, generation Word, synthese board).
        """
        request_body = self._build_request_body(messages, tools)
        done_emitted = False
        # Usage réel (dette 14/06/2026) : le chunk usage (stream_options.
        # include_usage) arrive APRÈS le chunk finish_reason, choices vide - on
        # mémorise stop_reason SANS break pour laisser la boucle l'atteindre.
        pending_stop_reason: str | None = None
        input_tokens: int | None = None
        output_tokens: int | None = None

        try:
            async with self._flux(request_body) as response:
                response.raise_for_status()

                # tool_calls en cours de construction, indexes par position
                tool_calls: dict[int, dict] = {}

                brut_du_tour: list[Any] = []
                tour_en_chunks = recu = False
                async for line in response.aiter_lines():
                    if not line.startswith("data: "):
                        continue
                    data = line[6:]
                    if data.strip() == "[DONE]":
                        if not done_emitted:
                            yield StreamEvent(
                                type="done",
                                stop_reason=pending_stop_reason or "end_turn",
                                input_tokens=input_tokens,
                                output_tokens=output_tokens,
                            )
                            done_emitted = True
                        break
                    try:
                        event = json.loads(data)
                    except json.JSONDecodeError:
                        continue

                    if usage := event.get("usage"):
                        input_tokens = usage.get("prompt_tokens", input_tokens)
                        output_tokens = usage.get("completion_tokens", output_tokens)

                    if event.get("object") == "error" or event.get("error"):
                        # 0.93 : une panne rendue dans un flux ouvert en 200 passait inaperçue, et l'écran
                        # accusait le modèle de n'avoir rien écrit. Le texte du service reste au journal.
                        code = _code_de_la_panne(event)
                        logger.error("Mistral : erreur dans le flux (%s)", code)
                        yield StreamEvent(type="error", content=message_erreur_http(self.config.provider, code))
                        return

                    choices = event.get("choices", [])
                    if not choices:
                        continue
                    recu = True
                    delta = choices[0].get("delta", {})
                    finish_reason = normalize_finish_reason(choices[0].get("finish_reason"))

                    # Texte - delta.content peut être une LISTE de chunks
                    # (mode reasoning) ou une string, et changer de forme en
                    # cours de flux (0.48).
                    if content := delta.get("content"):
                        if isinstance(content, list):
                            tour_en_chunks = True
                            brut_du_tour.extend(content)
                            texte = normaliser_content(content)
                        else:
                            brut_du_tour.append(
                                {"type": "text", "text": content}
                            )
                            texte = content
                        if texte:
                            yield StreamEvent(type="text", content=texte)

                    # Fragments de tool_calls (accumulation par index)
                    if tool_call_deltas := delta.get("tool_calls"):
                        for tc_delta in tool_call_deltas:
                            idx = tc_delta.get("index", 0)
                            if idx not in tool_calls:
                                tool_calls[idx] = {"id": tc_delta.get("id", ""), "name": "", "arguments": ""}
                            if tc_delta.get("id"):
                                tool_calls[idx]["id"] = tc_delta["id"]
                            if func := tc_delta.get("function"):
                                if name := func.get("name"):
                                    tool_calls[idx]["name"] = name
                                if args := func.get("arguments"):
                                    tool_calls[idx]["arguments"] += args

                    # Fin de tour : mémoriser seulement, ne PAS émettre "done" ni
                    # break ici - il faut laisser la boucle atteindre le chunk
                    # usage (ou [DONE]) pour ne pas perdre l'usage réel.
                    # 0.91 : la coupe au plafond de sortie se dit (elle devenait
                    # end_turn) et un appel d'outil coupé ne part pas : ses
                    # arguments incomplets devenaient {}.
                    if finish_reason == "length" and not pending_stop_reason:
                        pending_stop_reason = "length"
                    elif finish_reason == "tool_calls" or (finish_reason and tool_calls):
                        if not pending_stop_reason:
                            for tc in tool_calls.values():
                                yield StreamEvent(
                                    type="tool_call",
                                    tool_call=ToolCall.depuis_arguments_json(
                                        tc["id"], tc["name"], tc["arguments"],
                                    ),
                                    # 0.48 : le brut du tour voyage avec le
                                    # tool_call (rejeu multi-tours reasoning)
                                    assistant_content_brut=(
                                        list(brut_du_tour)
                                        if tour_en_chunks else None
                                    ),
                                )
                        pending_stop_reason = "tool_calls"
                    elif finish_reason:
                        pending_stop_reason = pending_stop_reason or "end_turn"

            # Filet : si le flux se termine sans jamais voir [DONE] (coupure
            # après finish_reason, ou pas de finish_reason explicite du tout).
            if not done_emitted and not recu:
                # Un flux ouvert puis fermé sans un mot, ni même sa fin annoncée : la connexion, pas le modèle.
                logger.error("Mistral : flux fermé avant le premier morceau")
                yield StreamEvent(type="error", content="Erreur réseau vers le service d'IA (flux interrompu)")
            elif not done_emitted:
                yield StreamEvent(
                    type="done",
                    stop_reason=pending_stop_reason or "end_turn",
                    input_tokens=input_tokens,
                    output_tokens=output_tokens,
                )

        except httpx.HTTPStatusError as e:
            logger.error(f"Mistral API error: {e.response.status_code}")
            yield StreamEvent(
                type="error",
                content=message_erreur_http(
                    self.config.provider, e.response.status_code
                ),
            )
        except ErreurPourEcran:
            raise
        except Exception as e:
            logger.error(f"Mistral streaming error: {e}")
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
        assistant_content_brut: "list[Any] | None" = None,
    ) -> AsyncGenerator[StreamEvent, None]:
        """Renvoie les resultats d'outils a Mistral et re-stream la reponse finale.

        Format OpenAI-compatible : un message assistant portant les tool_calls,
        puis un message role="tool" par resultat (tool_call_id + content).
        0.48 : en mode reasoning, le content BRUT du tour (liste de chunks)
        est rejoue tel quel - la doc Mistral exige le message complet.
        """
        messages = list(messages)  # copie
        # Multi-tours (bug lcjp 11/06/2026) : rejouer les tours précédents
        # avant le tour courant, sinon le modèle re-demande le même outil.
        for turn in prior_turns or []:
            self._append_openai_tool_turn(
                messages, turn.assistant_content, turn.tool_calls,
                turn.tool_results,
                assistant_content_brut=turn.assistant_content_brut,
            )
        self._append_openai_tool_turn(
            messages, assistant_content, tool_calls, tool_results,
            assistant_content_brut=assistant_content_brut,
        )

        async for event in self.stream(system_prompt, messages, tools):
            yield event
