"""Une note de fin d’un Word joint accompagne le renvoi qu’elle précise."""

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
from docx.opc.constants import CONTENT_TYPE, RELATIONSHIP_TYPE
from docx.opc.packuri import PackURI
from docx.opc.part import Part
from docx.oxml import OxmlElement
from docx.oxml.ns import nsdecls, qn

from tests.test_t4_5_pieces_anciennes import texte_sse

QUESTION = "Quelle est la date limite de retour indiquée dans le contrat joint ?"
REPONSE = "La date limite de retour est le 18 décembre."
ECHEC = "La date limite de retour ne figure pas dans le texte lu."
LIGNE = "[Note de fin] La date limite de retour est le 18 décembre."


def creer_contrat(chemin: Path) -> None:
    document = Document()
    paragraphe = document.add_paragraph("Retour du contrat signé")
    for type_note, relation, contenu, texte in (
        ("endnote", RELATIONSHIP_TYPE.ENDNOTES, CONTENT_TYPE.WML_ENDNOTES, REPONSE),
        ("footnote", RELATIONSHIP_TYPE.FOOTNOTES, CONTENT_TYPE.WML_FOOTNOTES, "Signature électronique acceptée."),
    ):
        renvoi = OxmlElement(f"w:{type_note}Reference")
        renvoi.set(qn("w:id"), "3")
        paragraphe.add_run()._r.append(renvoi)
        notes = f'''<w:{type_note}s {nsdecls("w")}>
          <w:{type_note} w:type="separator" w:id="-1"><w:p><w:r><w:separator/></w:r></w:p></w:{type_note}>
          <w:{type_note} w:id="3"><w:p><w:r><w:{type_note}Ref/></w:r><w:r><w:t>{texte}</w:t></w:r></w:p></w:{type_note}>
          <w:{type_note} w:id="8"><w:p><w:r><w:t>Ancienne date : 10 décembre.</w:t></w:r></w:p></w:{type_note}>
        </w:{type_note}s>'''
        partie = Part(PackURI(f"/word/{type_note}s.xml"), contenu, notes.encode("utf-8"))
        document.part.relate_to(partie, relation)
    document.add_paragraph("Modalités de livraison")
    document.save(chemin)


def test_la_note_de_fin_suit_le_renvoi_et_garde_son_identifiant_propre(tmp_path):
    fichier = tmp_path / "contrat.docx"
    creer_contrat(fichier)

    texte = extract_text(fichier)

    assert texte is not None
    assert texte.split("\n\n") == [
        "Retour du contrat signé",
        LIGNE,
        "[Note de bas de page] Signature électronique acceptée.",
        "Modalités de livraison",
    ]


async def test_le_chat_lit_la_date_limite_dans_la_note_de_fin_du_contrat(client, monkeypatch, tmp_path):
    enregistrer_accord("llm", "openai", True, "3", [])
    enregistrer_accord("documents", "openai", True, "3", [])
    monkeypatch.setattr(indexation, "index_payload", AsyncMock())
    fichier = tmp_path / "contrat.docx"
    creer_contrat(fichier)
    original = fichier.read_bytes()
    demandes = []

    async def transport(requete):
        messages = json.loads(requete.content)["messages"]
        contexte = "\n".join(message["content"] for message in messages)
        demandes.append(contexte)
        texte = REPONSE if LIGNE in contexte else ECHEC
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
    assert reponse.json()["content"] == REPONSE
    assert demandes[0].count(LIGNE) == 1
    assert "Ancienne date" not in demandes[0]
    assert fichier.read_bytes() == original
