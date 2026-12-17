"""0.92, seconde vague de personas (défaut N-01) : la relecture d'un devis
joint remplacée par « Je n'ai trouvé aucune facture ni aucun devis pour
cette recherche. »

Constat (DeepSeek, Kimi) : la personne joint un devis et demande une
relecture. Le modèle cherche d'abord si ce devis existe déjà dans la
facturation ; la recherche revient vide, et la réponse se clôt sur la phrase
de recherche vide sans relancer le modèle. La pièce jointe n'étant pas un
résultat d'outil, elle ne comptait pas comme une source.

La garde d'origine reste entière sans document joint : une recherche vide ne
devient pas un contenu inventé (tests/test_c20_b1799_recherche_vide.py).

Données inventées.
"""
import json
from unittest.mock import AsyncMock

import pytest
from app.routers import chat
from app.services.context import ContextWindow
from app.services.providers.base import Message as LLMMessage
from app.services.providers.base import StreamEvent, ToolCall

DEVIS = ("[Fichiers joints: devis-fictif.pdf]\nRelis ce devis avant que je l'envoie.\n\n"
         "Devis D-900 : 2 jours x 1 100 EUR = 2 200 EUR ; frais 340 EUR ; total HT 2 450 EUR.")
VIDE = "Aucune facture ni devis local ne correspond à « D-900 »."


class ModeleQuiRelit:
    config = None

    def __init__(self):
        self.continuations = 0
        self.resultats = []
        self.outils = []

    async def continue_with_tool_results(self, context, assistant_content, tool_calls, tool_results, tools,
                                         *args, **kwargs):
        self.continuations += 1
        self.resultats.append([r.result for r in tool_results])
        self.outils.append([(o.get("function") or {}).get("name") for o in (tools or [])])
        yield StreamEvent(type="text", content="Le total HT est faux : 2 200 + 340 = 2 540 EUR, pas 2 450.")
        yield StreamEvent(type="done", stop_reason="end_turn")


async def _relire(monkeypatch, *, joint: bool):
    modele = ModeleQuiRelit()
    monkeypatch.setattr(chat, "_perimetre_de_conversation", AsyncMock(return_value=("global", None)))
    monkeypatch.setattr(chat, "execute_workspace_tool", AsyncMock(return_value=VIDE))
    monkeypatch.setattr(chat, "execute_memory_tool", AsyncMock(return_value=VIDE))
    contexte = ContextWindow(messages=[LLMMessage(role="user", content=DEVIS if joint else "Relis le devis D-900.",
                                                  contient_documents=joint)])
    contexte.contient_documents = joint
    appel = ToolCall(id="recherche", name="search_invoices", arguments={"query": "D-900"})
    outils = [{"type": "function", "function": {"name": "search_invoices"}},
              {"type": "function", "function": {"name": "generate_document"}}]
    evenements = [json.loads(bloc.removeprefix("data: ")) async for bloc in
                  chat._execute_tools_and_continue(
                      modele, None, contexte, "", [appel], outils, "c-test", 3, session=object(),
                  )]
    return modele, " ".join(e.get("content") or "" for e in evenements if e["type"] == "text")


@pytest.mark.asyncio
async def test_un_devis_joint_est_relu_malgre_une_recherche_vide(monkeypatch):
    modele, texte = await _relire(monkeypatch, joint=True)
    assert modele.continuations == 1
    assert "2 540" in texte
    assert "Je n'ai trouvé aucune facture ni aucun devis" not in texte
    # Le modèle apprend que la recherche est vide et que la source est la pièce jointe.
    assert VIDE in modele.resultats[0][0] and "document joint" in modele.resultats[0][0]
    # Il ne peut pas relancer la même recherche vide dans cette réponse.
    assert "search_invoices" not in modele.outils[0]


@pytest.mark.asyncio
async def test_sans_document_joint_la_recherche_vide_clot_toujours(monkeypatch):
    modele, texte = await _relire(monkeypatch, joint=False)
    assert modele.continuations == 0
    assert "Je n'ai trouvé aucune facture ni aucun devis pour cette recherche." in texte


@pytest.mark.asyncio
async def test_une_origine_seulement_incertaine_ne_compte_pas_comme_document(monkeypatch):
    modele = ModeleQuiRelit()
    monkeypatch.setattr(chat, "_perimetre_de_conversation", AsyncMock(return_value=("global", None)))
    monkeypatch.setattr(chat, "execute_workspace_tool", AsyncMock(return_value=VIDE))
    contexte = ContextWindow(messages=[LLMMessage(role="user", content="Relis le devis D-900.",
                                                  contient_documents=True)])
    contexte.contient_documents = True
    contexte.documents_averes = False
    appel = ToolCall(id="recherche", name="search_invoices", arguments={"query": "D-900"})
    evenements = [json.loads(bloc.removeprefix("data: ")) async for bloc in chat._execute_tools_and_continue(
        modele, None, contexte, "", [appel], [{"type": "function", "function": {"name": "search_invoices"}}],
        "c-test", 3, session=object())]
    assert modele.continuations == 0
    assert any("aucune facture" in (e.get("content") or "") for e in evenements if e["type"] == "text")
