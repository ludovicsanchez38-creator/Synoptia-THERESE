"""Une page de notes sans zone de texte laisse la présentation lisible."""

import json
from pathlib import Path
from unittest.mock import AsyncMock

import httpx
from app.routers import chat
from app.services import indexation
from app.services.consentements import enregistrer_accord
from app.services.file_parser import extract_text
from app.services.llm import LLMConfig, LLMProvider, LLMService
from app.services.providers.openai import OpenAIProvider
from pptx import Presentation

from tests.test_t4_5_pieces_anciennes import texte_sse

TITRE = "Préparation de la livraison"
DATE = "Livraison le 23 janvier à 9 h."
NOTE = "Confirmer l’accès au quai la veille."
QUESTION = "Quand la livraison est-elle prévue dans la présentation jointe ?"
REPONSE = "La présentation indique le 23 janvier à 9 h."
ECHEC = "La date n’apparaît pas dans le texte lu."


def creer_presentation_sans_zone_de_notes(chemin: Path) -> None:
    presentation = Presentation()
    couverture = presentation.slides.add_slide(presentation.slide_layouts[5])
    couverture.shapes.title.text = TITRE
    emplacement = couverture.notes_slide.notes_placeholder.element
    emplacement.getparent().remove(emplacement)

    details = presentation.slides.add_slide(presentation.slide_layouts[5])
    details.shapes.title.text = DATE
    details.notes_slide.notes_text_frame.text = NOTE
    presentation.save(chemin)


def test_une_page_de_notes_sans_zone_de_texte_ne_masque_aucune_diapositive(tmp_path):
    fichier = tmp_path / "livraison.pptx"
    creer_presentation_sans_zone_de_notes(fichier)

    texte = extract_text(fichier)

    assert texte is not None
    assert texte.splitlines() == [
        "--- Diapositive 1 ---", TITRE, "", "--- Diapositive 2 ---", DATE, f"[Notes] {NOTE}",
    ]


async def test_le_chat_lit_la_date_malgre_la_zone_de_notes_absente(client, monkeypatch, tmp_path):
    enregistrer_accord("llm", "openai", True, "3", [])
    enregistrer_accord("documents", "openai", True, "3", [])
    monkeypatch.setattr(indexation, "index_payload", AsyncMock())
    fichier = tmp_path / "livraison.pptx"
    creer_presentation_sans_zone_de_notes(fichier)
    original = fichier.read_bytes()
    demandes = []

    async def transport(requete):
        messages = json.loads(requete.content)["messages"]
        contexte = "\n".join(message["content"] for message in messages)
        demandes.append(contexte)
        texte = REPONSE if DATE in contexte else ECHEC
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, text=texte_sse(texte))

    async with httpx.AsyncClient(transport=httpx.MockTransport(transport)) as http:
        service = LLMService(LLMConfig(LLMProvider.OPENAI, "gpt-4o", api_key="factice"))
        service._provider = OpenAIProvider(service.config, http)
        monkeypatch.setattr(chat, "get_llm_service", lambda: service)
        reponse = await client.post("/api/chat/send", json={
            "message": QUESTION,
            "file_paths": [str(fichier)],
            "stream": False,
            "include_memory": False,
            "disable_tools": True,
        })

    assert reponse.status_code == 200
    assert len(demandes) == 1
    assert DATE in demandes[0] and NOTE in demandes[0]
    assert reponse.json()["content"] == REPONSE
    assert fichier.read_bytes() == original
