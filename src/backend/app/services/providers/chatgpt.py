"""Parcours Responses du forfait ChatGPT, réservé aux messages de la conversation."""

from collections.abc import AsyncGenerator
from typing import Any

import httpx

from .. import chatgpt
from .base import BaseProvider, StreamEvent


class ChatGPTProvider(BaseProvider):
    async def stream(
        self, system_prompt: str | None, messages: list[dict[str, Any]], tools: list[dict[str, Any]] | None = None,
    ) -> AsyncGenerator[StreamEvent, None]:
        if tools or self.debat:
            raise chatgpt.ErreurChatGPT(chatgpt.OUTILS)
        entrees = []
        for message in messages:
            if message["role"] == "system":
                continue
            if message["role"] not in ("user", "assistant") or not isinstance(message["content"], str):
                raise chatgpt.ErreurChatGPT(
                    "Le forfait ChatGPT accepte ici les messages texte. Choisis un autre service pour cette pièce jointe."
                )
            entrees.append({"role": message["role"], "content": message["content"]})
        demande = {
            "model": self.config.model, "instructions": system_prompt or "", "input": entrees,
            "store": False, "stream": True,
        }
        jeton = await chatgpt.acces(self.config.compte_chatgpt or "", self.config.model)
        try:
            async with self.client.stream(
                "POST", chatgpt.API + "/responses", json=demande,
                headers={"Authorization": "Bearer " + jeton, "Accept": "text/event-stream"},
            ) as reponse:
                if reponse.status_code != 200:
                    await reponse.aread()
                    raise chatgpt.erreur(chatgpt.code_erreur(reponse), reponse.status_code)
                async for ligne in reponse.aiter_lines():
                    evenement = self._parse_sse_line(ligne)
                    if not evenement:
                        continue
                    nature = evenement.get("type")
                    if nature in ("response.output_text.delta", "response.refusal.delta"):
                        yield StreamEvent(type="text", content=evenement["delta"])
                    elif nature == "response.completed" and evenement["response"]["status"] == "completed":
                        usage = evenement["response"].get("usage") or {}
                        yield StreamEvent(type="done", stop_reason="stop",
                                          input_tokens=usage.get("input_tokens"), output_tokens=usage.get("output_tokens"))
                        return
                    elif nature in ("response.failed", "error"):
                        erreur = evenement.get("response", {}).get("error") or evenement.get("error") or evenement
                        raise chatgpt.erreur(erreur.get("code", ""))
                    elif nature == "response.incomplete":
                        break
        except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
            raise chatgpt.ErreurChatGPT(chatgpt.TEMPORAIRE) from None
        raise chatgpt.ErreurChatGPT("La réponse de ChatGPT a été interrompue. Réessaie si tu le souhaites.")

    async def continue_with_tool_results(self, *args: Any, **kwargs: Any) -> AsyncGenerator[StreamEvent, None]:
        yield StreamEvent(type="error", content=chatgpt.OUTILS)
