"""Motif de fin d'un flux, ramené au vocabulaire OpenAI (0.91).

Portion reprise telle quelle d'Hermes Agent (Nous Research, clone public
a9994c5665, ``agent/message_sanitization.py`` lignes 326 à 349), sous licence
MIT. THÉRÈSE est sous AGPL ; l'avis MIT ci-dessous couvre cette portion.

    MIT License

    Copyright (c) 2025 Nous Research

    Permission is hereby granted, free of charge, to any person obtaining a copy
    of this software and associated documentation files (the "Software"), to deal
    in the Software without restriction, including without limitation the rights
    to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
    copies of the Software, and to permit persons to whom the Software is
    furnished to do so, subject to the following conditions:

    The above copyright notice and this permission notice shall be included in all
    copies or substantial portions of the Software.

    THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
    IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
    FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
    AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
    LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
    OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
    SOFTWARE.

Pourquoi : chez OpenAI et ses héritiers (Synthetic compris), DeepSeek,
Infomaniak et Mistral, ``finish_reason == "length"`` était lu comme une fin
normale ; les réponses coupées à 4 096 jetons s'arrêtaient sans le dire
(campagne des testeurs du 06/12/2026).
"""

from typing import Any

# --- Début de la portion reprise d'Hermes Agent (MIT, voir l'avis ci-dessus) ---

# finish_reason wire normalization. Some OpenAI-compatible gateways fronting
# Gemini backends emit the native uppercase reasons (STOP, MAX_TOKENS); every
# downstream comparison uses the lowercase OpenAI literals, so an uppercase
# reason silently skips stop handling and length recovery. Single owner —
# call at wire intake (transport normalize_response, stream chunk capture),
# never re-fold at comparison sites.
_FINISH_REASON_ALIASES = {
    "max_tokens": "length",  # Gemini-native / Anthropic-style cap reason
    "end": "stop",  # some gateways' clean-completion spelling
    "function_call": "tool_calls",  # OpenAI legacy pre-tools spelling
}


def normalize_finish_reason(raw: Any) -> Any:
    """Fold a wire ``finish_reason`` to the lowercase OpenAI contract value.

    Non-string and empty values pass through unchanged (callers keep their
    ``or "stop"`` defaults and the Poolside int-reason path); contract values
    are returned byte-identical.
    """
    if not isinstance(raw, str) or not raw:
        return raw
    lowered = raw.lower()
    return _FINISH_REASON_ALIASES.get(lowered, lowered)

# --- Fin de la portion reprise d'Hermes Agent ---
