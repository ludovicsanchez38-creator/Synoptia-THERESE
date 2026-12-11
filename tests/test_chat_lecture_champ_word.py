"""Un champ rempli dans un formulaire Word joint reste lisible dans le chat."""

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
from docx import Document
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls

from tests.test_t4_5_pieces_anciennes import texte_sse

QUESTION = "Quelle référence de commande est renseignée dans le bon d’intervention joint ?"
REPONSE = "La référence de commande est CMD-7426."
LIGNE = "Référence de commande : CMD-7426 (validée)"


def creer_bon(chemin: Path) -> None:
    document = Document()
    document.add_paragraph("Bon d’intervention")
    cellule = document.add_table(rows=1, cols=1).cell(0, 0)
    paragraphe = cellule.paragraphs[0]
    paragraphe.add_run("Référence de commande : ")
    paragraphe._p.append(parse_xml(
        f'<w:sdt {nsdecls("w")}>'
        '<w:sdtPr><w:alias w:val="Numéro de commande"/><w:id w:val="7426"/><w:text/></w:sdtPr>'
        '<w:sdtContent><w:r><w:t>CMD-7426</w:t></w:r></w:sdtContent>'
        '</w:sdt>'
    ))
    paragraphe.add_run(" (validée)")
    document.save(chemin)


def test_le_champ_word_reste_entre_le_libelle_et_la_suite(tmp_path):
    fichier = tmp_path / "bon-intervention.docx"
    creer_bon(fichier)

    assert extract_text(fichier) == f"Bon d’intervention\n\n{LIGNE}"


async def test_le_chat_lit_le_champ_rempli_du_word_joint(client, monkeypatch, tmp_path):
    enregistrer_accord("llm", "openai", True, "3", [])
    enregistrer_accord("documents", "openai", True, "3", [])
    monkeypatch.setattr(indexation, "index_payload", AsyncMock())
    fichier = tmp_path / "bon-intervention.docx"
    creer_bon(fichier)
    original = fichier.read_bytes()
    demandes = []

    async def transport(requete):
        messages = json.loads(requete.content)["messages"]
        contexte = "\n".join(message["content"] for message in messages)
        demandes.append(contexte)
        texte = REPONSE if LIGNE in contexte else "Le champ de référence paraît vide."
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
    assert LIGNE in demandes[0]
    assert reponse.json()["content"] == REPONSE
    assert fichier.read_bytes() == original
