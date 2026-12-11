"""Le chat lit les en-têtes et pieds de page visibles d’un Word joint."""

import json
from pathlib import Path
from unittest.mock import AsyncMock

import httpx
import pytest
from app.routers import chat
from app.services import indexation
from app.services.consentements import enregistrer_accord
from app.services.file_parser import extract_text
from app.services.llm import LLMConfig, LLMProvider, LLMService
from app.services.providers.openai import OpenAIProvider
from docx import Document
from docx.shared import Cm

from tests.test_t4_5_pieces_anciennes import texte_sse

QUESTION = "Quelle référence dois-je rappeler pour ce devis joint ?"
REPONSE = "La référence du devis est DEV-042."
ENTETE = "Atelier des Mimosas"
PIED = "Référence du devis : DEV-042"
INACTIF = "Ancienne référence DEV-001"


def creer_devis(chemin: Path) -> None:
    document = Document()
    document.add_paragraph("Devis de remise en état des volets")
    section = document.sections[0]
    section.header.paragraphs[0].text = ENTETE
    tableau = section.footer.add_table(rows=1, cols=1, width=Cm(12))
    tableau.cell(0, 0).text = PIED
    section.first_page_footer.paragraphs[0].text = INACTIF
    document.add_section()
    document.add_paragraph("Détail des fournitures")
    document.save(chemin)


async def test_le_chat_lit_la_reference_dans_le_pied_du_devis_joint(client, monkeypatch, tmp_path):
    enregistrer_accord("llm", "openai", True, "3", [])
    enregistrer_accord("documents", "openai", True, "3", [])
    monkeypatch.setattr(indexation, "index_payload", AsyncMock())
    fichier = tmp_path / "devis-volets.docx"
    creer_devis(fichier)
    original = fichier.read_bytes()
    demandes = []

    async def transport(requete):
        messages = json.loads(requete.content)["messages"]
        contexte = "\n".join(message["content"] for message in messages)
        demandes.append(contexte)
        texte = REPONSE if PIED in contexte else "La référence ne figure pas dans le texte lu."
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
    assert demandes[0].count(PIED) == 1
    assert demandes[0].count(ENTETE) == 1
    assert INACTIF not in demandes[0]
    assert reponse.json()["content"] == REPONSE
    assert fichier.read_bytes() == original


@pytest.mark.parametrize("pages_paires", [False, True])
def test_le_word_lit_les_variantes_configurees(tmp_path, pages_paires):
    document = Document()
    document.add_paragraph("Première section du devis")
    section = document.sections[0]
    section.first_page_footer.paragraphs[0].text = "Adresse des travaux"
    section.even_page_header.paragraphs[0].text = "Coordonnées de l’atelier"
    document.settings.odd_and_even_pages_header_footer = pages_paires
    section_suivante = document.add_section()
    section_suivante.different_first_page_header_footer = True
    document.add_paragraph("Deuxième section du devis")
    fichier = tmp_path / "devis.docx"
    document.save(fichier)

    texte = extract_text(fichier)

    assert texte is not None
    assert texte.startswith("Première section du devis\n\nDeuxième section du devis")
    assert texte.count("Adresse des travaux") == 1
    assert ("Coordonnées de l’atelier" in texte) == pages_paires
