"""
THÉRÈSE v2 - Context Window Module

Manages conversation context within token limits.
Sprint 2 - PERF-2.1: Extracted from monolithic llm.py
"""

from dataclasses import dataclass, field
from typing import Any

from app.services.envoi_fournisseur import SuiviGeneration
from app.services.providers.base import LLMConfig, Message


@dataclass
class ContextWindow:
    """Manages conversation context within token limits."""

    messages: list[Message]
    system_prompt: str | None = None
    max_tokens: int = 100000  # Reserve some space for response
    # B-1502 : configuration qui a réellement servi le premier appel du tour
    # (bascule du disjoncteur comprise). Les continuations après outils la
    # reprennent, pour ne pas changer de fournisseur au milieu du tour.
    config_effective: Any = None
    config_dossier: LLMConfig | None = None
    accord_board: bool = False
    conversation_chatgpt: bool = False
    contient_documents: bool = False
    # Tour 7 : distingue un document avéré (pièce jointe, extrait indexé,
    # fichier relu, message ou fiche « documents ») d'une provenance seulement
    # incertaine. None = non calculé : toute marque compte comme avérée.
    documents_averes: bool | None = None
    # Tour 9 : fiches retirées de l'envoi faute d'accord documents (avis visible).
    fiches_retirees: int = 0
    avis_fiches_affiche: bool = False
    # Tour 10 : premier message d'une conversation, et anciennes préférences
    # non confirmées à annoncer une seule fois (leur nombre seulement).
    premier_tour_conversation: bool = False
    preferences_a_confirmer: int = 0
    # Tour 11 : avis système émis pendant le tour, conservés hors du contenu.
    avis_systeme: list[str] = field(default_factory=list)
    # Caractères du dernier message retirés pour tenir dans le budget.
    # La marque de coupe n'est pas comptée : ce n'est pas du texte d'origine.
    caracteres_retires: int = 0
    ollama_outils_reduits: bool = False
    memory_cards_enabled: bool = True
    memory_request: dict[str, Any] | None = None
    memory_documents: str = ''
    memory_base_system: str | None = None
    memory_original_messages: list[Message] | None = None
    memory_used: list[str] | None = None
    memory_transmitted: list[str] | None = None
    # Chemins déjà lus avec accord, uniquement pour le contrôle des citations de ce tour.
    references_dossier: tuple[str, ...] = ()
    suivi_generation: SuiviGeneration | None = None
    # Avant toute réduction de l'historique, sans pièce ni carte en attente.
    fil_vide: bool = False

    def estimate_tokens(self, text: str) -> int:
        """Rough token estimation (4 chars = 1 token for most languages)."""
        return len(text) // 4

    def total_tokens(self) -> int:
        """Estimate total tokens in the context."""
        total = 0
        if self.system_prompt:
            total += self.estimate_tokens(self.system_prompt)
        for msg in self.messages:
            total += self.estimate_tokens(msg.content) + 4  # role overhead
        return total

    _MARQUE_TRONCATURE = "\n[... contenu tronqué pour tenir dans la fenêtre du modèle]"

    def trim_to_fit(self) -> "ContextWindow":
        """Trim oldest messages to fit within max_tokens."""
        while self.total_tokens() > self.max_tokens and len(self.messages) > 1:
            # Always keep the system prompt and last user message
            # Remove oldest non-system messages
            self.messages.pop(0)
        # Revue 0.48 (F2, durci p2/F3) : quand il ne reste qu'UN message et
        # qu'il déborde encore (le Board met question + contexte + résultats
        # web dans un seul message), tronquer son CONTENU au budget - en
        # préservant le DÉBUT ET LA FIN (une question placée après un long
        # collage survit), la marque au point de coupe. Budget déjà épuisé
        # par le prompt système : ne PAS vider la demande - un refus propre
        # de l'API vaut mieux qu'une question disparue en silence.
        if self.messages and self.total_tokens() > self.max_tokens:
            dernier = self.messages[-1]
            hors_dernier = self.total_tokens() - self.estimate_tokens(dernier.content)
            budget_tokens = self.max_tokens - hors_dernier - self.estimate_tokens(
                self._MARQUE_TRONCATURE
            )
            budget_chars = budget_tokens * 4
            if budget_chars > 0:
                tete = budget_chars // 2
                queue = budget_chars - tete
                origine = dernier.content
                dernier.content = (
                    origine[:tete]
                    + self._MARQUE_TRONCATURE
                    + origine[-queue:]
                )
                retires = len(origine) - tete - queue
                if retires > 0:
                    self.caracteres_retires = retires
        return self

    @staticmethod
    def _a_du_fond(m: Message) -> bool:
        """Un message porte du fond s'il a du texte OU une image.

        31/08 : le filtre ne regardait que le texte. Déposer une capture sans
        rien écrire, le geste le plus naturel qui soit, faisait disparaître le
        message entier avant d'atteindre le modèle.
        """
        return bool((m.content and m.content.strip()) or m.images)

    def to_anthropic_format(self) -> tuple[str | None, list[dict]]:
        """Convert to Anthropic API format."""
        # Filter out empty messages (Anthropic rejects empty content)
        messages: list[dict[str, Any]] = []
        for m in self.messages:
            if not self._a_du_fond(m):
                continue
            if not m.images:
                messages.append({"role": m.role, "content": m.content})
                continue
            blocs: list[dict[str, Any]] = []
            if m.content and m.content.strip():
                blocs.append({"type": "text", "text": m.content})
            blocs.extend(
                {
                    "type": "image",
                    "source": {
                        "type": "base64",
                        "media_type": image.media_type,
                        "data": image.donnees_base64,
                    },
                }
                for image in m.images
            )
            messages.append({"role": m.role, "content": blocs})
        return self.system_prompt, messages

    def to_mistral_format(self) -> list[dict]:
        """Convert to Mistral API format."""
        messages: list[dict[str, Any]] = []
        if self.system_prompt:
            messages.append({"role": "system", "content": self.system_prompt})
        # Filter out empty messages
        for m in self.messages:
            if not self._a_du_fond(m):
                continue
            if not m.images:
                messages.append({"role": m.role, "content": m.content})
                continue
            blocs: list[dict[str, Any]] = []
            if m.content and m.content.strip():
                blocs.append({"type": "text", "text": m.content})
            blocs.extend(
                {"type": "image_url", "image_url": {"url": image.uri_donnees()}}
                for image in m.images
            )
            messages.append({"role": m.role, "content": blocs})
        return messages

    def to_openai_format(self) -> list[dict]:
        """Convert to OpenAI API format (same as Mistral)."""
        return self.to_mistral_format()

    def to_gemini_format(self) -> tuple[str | None, list[dict]]:
        """Convert to Google Gemini API format."""
        # Gemini uses "contents" with "parts" and separate systemInstruction
        # Filter out empty messages (Gemini rejects empty parts)
        contents: list[dict[str, Any]] = []
        for msg in self.messages:
            if not self._a_du_fond(msg):
                continue
            role = "user" if msg.role == "user" else "model"
            parts: list[dict[str, Any]] = []
            if msg.content and msg.content.strip():
                parts.append({"text": msg.content})
            parts.extend(
                {
                    "inline_data": {
                        "mime_type": image.media_type,
                        "data": image.donnees_base64,
                    }
                }
                for image in msg.images
            )
            contents.append({"role": role, "parts": parts})
        return self.system_prompt, contents
