"""Le chat lit le montant du devis avec le suivi des modifications activé."""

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

QUESTION = "Quel montant TTC est indiqué pour la prestation dans le devis Word joint ?"
REPONSE = "Le montant du devis est de 390,00 € TTC."
ECHEC = "Le montant n’est pas lisible dans le texte du devis."
LIGNE = "Montant TTC : 390,00 € (validé)"


def creer_devis(chemin: Path) -> None:
    document = Document()
    document.add_paragraph("Devis de prestation")
    cellule = document.add_table(rows=1, cols=1).cell(0, 0)
    paragraphe = cellule.paragraphs[0]
    paragraphe.add_run("Montant TTC : ")
    paragraphe._p.append(parse_xml(
        f'<w:del {nsdecls("w")} w:id="1" w:author="Auteur fictif">'
        '<w:r><w:delText>360,00 €</w:delText></w:r></w:del>'
    ))
    paragraphe._p.append(parse_xml(
        f'<w:ins {nsdecls("w")} w:id="2" w:author="Auteur fictif">'
        '<w:r><w:t xml:space="preserve">390,00 </w:t></w:r><w:r><w:t>€</w:t></w:r></w:ins>'
    ))
    paragraphe.add_run(" (validé)")
    document.save(chemin)


def test_le_word_joint_garde_le_montant_insere_a_sa_place(tmp_path):
    fichier = tmp_path / "devis.docx"
    creer_devis(fichier)

    assert extract_text(fichier) == f"Devis de prestation\n\n{LIGNE}"


async def test_le_chat_lit_le_montant_corrige_du_devis_word_joint(client, monkeypatch, tmp_path):
    enregistrer_accord("llm", "openai", True, "3", [])
    enregistrer_accord("documents", "openai", True, "3", [])
    monkeypatch.setattr(indexation, "index_payload", AsyncMock())
    fichier = tmp_path / "devis.docx"
    creer_devis(fichier)
    original = fichier.read_bytes()
    demandes = []

    async def transport(requete):
        messages = json.loads(requete.content)["messages"]
        contexte = "\n".join(message["content"] for message in messages)
        demandes.append(contexte)
        texte = REPONSE if LIGNE in contexte and "360,00 €" not in contexte else ECHEC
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
    assert "360,00 €" not in demandes[0]
    assert reponse.json()["content"] == REPONSE
    assert fichier.read_bytes() == original
