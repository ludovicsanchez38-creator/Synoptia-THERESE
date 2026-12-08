"""0.91, quatrième vague (Karim, Mistral, 08/12, N1) : le PowerPoint demandé
sortait en Word sans le dire. L'appel de generate_document était malformé
(clés `, `, `_ai_provenance`, `_provenance_documents`, `content` : ni format
ni title, journal du banc à 01:12:38) ; la carte n'avait pas de ligne Format et
le Word par défaut est parti. Un tel appel est rendu au modèle, sans carte.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

# --- N1 : un appel de generate_document sans format ne part pas en Word -----

def test_refus_d_un_appel_sans_format():
    from app.services.tool_confirmations import refus_de_document

    # Arguments réels de Karim (Mistral, 01:12:38) : ni format ni title, une clé « , ».
    refus = refus_de_document({", ": "", "content": "# Diapositive 1 — Titre et contexte", "_ai_provenance": "x"})
    assert refus is not None and "format" in refus and "pptx" in refus
    assert refus_de_document({"format": "pptx", "title": "T", "content": "x", "_provenance_documents": "y"}) is None
    assert refus_de_document({"format": "odt", "content": "x"}) is not None
    assert refus_de_document({"format": "docx", "content": "  "}) is not None


def _outil(nom):
    return {"type": "function", "function": {"name": nom}}


@pytest.mark.asyncio
async def test_n1_aucune_carte_et_le_modele_refait_son_appel(monkeypatch):
    from app.routers import chat
    from app.services.providers.base import StreamEvent, ToolCall

    cartes: list[dict] = []
    monkeypatch.setattr(chat, "register_pending", lambda nom, args, *a, **k: cartes.append(dict(args)) or "c-n1")
    resultats: list = []

    class _FauxLLM:
        config = SimpleNamespace(provider=SimpleNamespace(value="mistral"), model="faux")

        async def continue_with_tool_results(self, context, assistant_content, tool_calls, tool_results, *a, **k):
            resultats.extend(tool_results)
            yield StreamEvent(type="text", content="Je refais l'appel.")
            yield StreamEvent(type="done", stop_reason="end_turn")

    appel = ToolCall(id="t1", name="generate_document", arguments={
        ", ": "", "content": "# Diapositive 1 — Titre et contexte\n\n- a",
    })
    evenements = [
        e async for e in chat._execute_tools_and_continue(
            _FauxLLM(), None, SimpleNamespace(messages=[], system_prompt="", config_effective=None), "", [appel],
            [_outil("generate_document")], "conv-n1", remaining_iterations=2,
        )
    ]
    assert cartes == []
    assert not any("confirmation_required" in e for e in evenements)
    assert resultats and resultats[0].is_error and "Refais" in resultats[0].result


@pytest.mark.asyncio
async def test_n1_un_appel_bien_forme_a_sa_carte(monkeypatch):
    from app.routers import chat
    from app.services.providers.base import StreamEvent, ToolCall

    cartes: list[dict] = []
    monkeypatch.setattr(chat, "register_pending", lambda nom, args, *a, **k: cartes.append(dict(args)) or "c-n1")

    class _FauxLLM:
        config = SimpleNamespace(provider=SimpleNamespace(value="mistral"), model="faux")

        async def continue_with_tool_results(self, *a, **k):
            yield StreamEvent(type="done", stop_reason="end_turn")

    appel = ToolCall(id="t1", name="generate_document", arguments={
        "format": "pptx", "title": "Décarbonation", "content": "## Contexte\n- a",
    })
    evenements = [
        e async for e in chat._execute_tools_and_continue(
            _FauxLLM(), None, SimpleNamespace(messages=[], system_prompt="", config_effective=None), "", [appel],
            [_outil("generate_document")], "conv-n1b", remaining_iterations=2,
        )
    ]
    assert len(cartes) == 1 and cartes[0]["format"] == "pptx"
    assert any("confirmation_required" in e for e in evenements)
