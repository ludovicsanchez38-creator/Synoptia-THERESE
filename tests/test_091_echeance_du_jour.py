"""Comparer la demande, le tableau correct du double, la carte puis le fichier livré."""
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from app.routers import chat
from app.services import llm
from app.services.providers.base import LLMConfig, LLMProvider, StreamEvent, ToolCall
from app.services.skills import registry
from app.services.skills.xlsx_generator import XlsxSkill
from openpyxl import load_workbook

from tests.test_t4_7_rfc import evenements


@pytest.mark.parametrize("origine", ["à compter d’aujourd’hui", "à partir de la date du jour", "à compter de ce jour"])
async def test_date_du_jour_demandee(client, monkeypatch, tmp_path, origine):
    demande = ("Crée un classeur Excel de facturation. Mission A le 2 décembre 2026 pour 950 € HT, "
               f"mission B le 4 décembre pour 1 900 € HT. TVA 20 %, TTC et échéance à 30 jours {origine} "
               "avec formules. Pour les deux échéances utilise la formule =TODAY()+30.")
    tableau = """| Mission | Date de facture | Montant HT | TVA (20 %) | TTC | Échéance |
|---|---|---|---|---|---|
| Mission A | 02/12/2026 | 950 | =C2*20% | =C2+D2 | =TODAY()+30 |
| Mission B | 04/12/2026 | 1900 | =C3*20% | =C3+D3 | =TODAY()+30 |"""
    monkeypatch.setattr(registry, "settings", SimpleNamespace(data_dir=tmp_path))
    registre = registry.SkillsRegistry()
    registre.register(XlsxSkill(registre.output_dir))
    monkeypatch.setattr(registry, "_registry", registre)
    double = llm.LLMService(LLMConfig(LLMProvider.SYNTHETIC, "syn:small:text"))

    async def reponse(contexte, outils):
        assert contexte.messages[-1].content == demande
        yield StreamEvent(type="tool_call", tool_call=ToolCall(
            id="classeur", name="generate_document", arguments={
                "format": "xlsx", "title": "Facturation décembre 2026", "content": tableau,
            },
        ))
        yield StreamEvent(type="done", stop_reason="tool_calls")

    async def suite(*args, **kwargs):
        yield StreamEvent(type="done", stop_reason="end_turn")

    monkeypatch.setattr(chat, "get_llm_service", lambda: double)
    monkeypatch.setattr(chat, "_get_memory_context", AsyncMock(return_value=""))
    monkeypatch.setattr(double, "stream_response_with_tools", reponse)
    monkeypatch.setattr(double, "continue_with_tool_results", suite)
    fil = (await client.post("/api/chat/conversations", json={"title": "Suivi fictif"})).json()
    flux = await client.post("/api/chat/send", json={
        "conversation_id": fil["id"], "message": demande, "include_memory": False,
    })
    carte, = [e["confirmation"] for e in evenements(flux) if e["type"] == "confirmation_required"]
    assert not list(registre.output_dir.glob("*.xlsx"))
    lignes = carte["arguments"]["_apercu_classeur"]["feuilles"][0]["lignes"]
    avant = [lignes[2][5], lignes[3][5]]
    accord = await client.post("/api/chat/confirm-tool", json={
        "confirmation_id": carte["confirmation_id"], "conversation_id": fil["id"], "approved": True,
    })
    assert accord.status_code == 200 and accord.json()["status"] == "executed"
    document, = accord.json()["skill_files"]
    livre = load_workbook(registre.output_dir / document["file_name"])
    apres = [livre.active["F4"].value, livre.active["F5"].value]
    livre.close()
    assert avant == apres == ["=TODAY()+30"] * 2, (avant, apres)
