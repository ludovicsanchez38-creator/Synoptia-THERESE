"""Le chat lit les zones de texte groupées d’une présentation jointe."""

import json
from pathlib import Path
from unittest.mock import AsyncMock

import httpx
import pytest
from app.routers import chat
from app.services import indexation
from app.services.consentements import enregistrer_accord
from app.services.llm import LLMConfig, LLMProvider, LLMService
from app.services.providers.openai import OpenAIProvider
from pptx import Presentation
from pptx.util import Inches

from tests.test_t4_5_pieces_anciennes import texte_sse

QUESTION = "Quelle est la date de livraison indiquée dans la présentation jointe ?"
REPONSE = "La livraison est prévue le 16 décembre."
TITRE = "Préparation du marché"
LIBELLE = "Livraison des sapins"
DATE = "16 décembre"
PIED = "Équipe logistique"
TEXTE_DIAPO = f"{TITRE}\n{LIBELLE}\n{DATE}\n{PIED}"


def creer_presentation_groupee(chemin: Path, *, imbrique: bool) -> None:
    presentation = Presentation()
    diapo = presentation.slides.add_slide(presentation.slide_layouts[6])
    diapo.shapes.add_textbox(Inches(1), Inches(1), Inches(6), Inches(0.5)).text = TITRE

    groupe = diapo.shapes.add_group_shape()
    groupe.shapes.add_textbox(Inches(1), Inches(2), Inches(6), Inches(0.5)).text = LIBELLE
    formes = groupe.shapes.add_group_shape().shapes if imbrique else groupe.shapes
    formes.add_textbox(Inches(1), Inches(3), Inches(6), Inches(0.5)).text = DATE

    diapo.shapes.add_textbox(Inches(1), Inches(4), Inches(6), Inches(0.5)).text = PIED
    presentation.save(chemin)


@pytest.mark.parametrize("imbrique", [False, True], ids=["groupe", "groupe-imbrique"])
async def test_le_chat_lit_le_texte_groupe_du_powerpoint_joint(client, monkeypatch, tmp_path, imbrique):
    enregistrer_accord("llm", "openai", True, "3", [])
    enregistrer_accord("documents", "openai", True, "3", [])
    monkeypatch.setattr(indexation, "index_payload", AsyncMock())
    presentation = tmp_path / "livraison-marche.pptx"
    creer_presentation_groupee(presentation, imbrique=imbrique)
    original = presentation.read_bytes()
    demandes = []

    async def transport(requete):
        messages = json.loads(requete.content)["messages"]
        contexte = "\n".join(message["content"] for message in messages)
        demandes.append(contexte)
        texte = REPONSE if TEXTE_DIAPO in contexte else "La date ne figure pas dans le texte lu."
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, text=texte_sse(texte))

    async with httpx.AsyncClient(transport=httpx.MockTransport(transport)) as http:
        service = LLMService(LLMConfig(LLMProvider.OPENAI, "gpt-4o", api_key="factice"))
        service._provider = OpenAIProvider(service.config, http)
        monkeypatch.setattr(chat, "get_llm_service", lambda: service)
        reponse = await client.post("/api/chat/send", json={
            "message": QUESTION,
            "file_paths": [str(presentation)],
            "stream": False,
            "include_memory": False,
            "disable_tools": True,
        })

    assert reponse.status_code == 200
    assert len(demandes) == 1
    assert TEXTE_DIAPO in demandes[0]
    assert reponse.json()["content"] == REPONSE
    assert presentation.read_bytes() == original
