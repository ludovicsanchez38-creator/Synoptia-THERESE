"""Le chat lit les renvois de bas de page d’un Word joint."""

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

DEBUT = "Garantie des volets"
NOTE = "Garantie de cinq ans sur les volets."
SUITE = "Entretien annuel"
AUTRE_NOTE = "Premier entretien offert."
QUESTION = "Combien de temps dure la garantie des volets dans le devis joint ?"
REPONSE = "Le devis prévoit une garantie de cinq ans sur les volets."
ECHEC = "La durée de la garantie n’apparaît pas dans le texte lu."


def creer_devis_avec_notes(chemin: Path) -> None:
    document = Document()
    for libelle, identifiant in ((DEBUT, 3), (SUITE, 7)):
        paragraphe = document.add_paragraph(libelle)
        renvoi = OxmlElement("w:footnoteReference")
        renvoi.set(qn("w:id"), str(identifiant))
        paragraphe.add_run()._r.append(renvoi)
    notes = f'''<w:footnotes {nsdecls("w")}>
      <w:footnote w:type="separator" w:id="-1"><w:p><w:r><w:separator/></w:r></w:p></w:footnote>
      <w:footnote w:type="continuationSeparator" w:id="0"><w:p><w:r><w:continuationSeparator/></w:r></w:p></w:footnote>
      <w:footnote w:id="3"><w:p><w:r><w:footnoteRef/></w:r><w:r><w:t>{NOTE}</w:t></w:r></w:p></w:footnote>
      <w:footnote w:id="7"><w:p><w:r><w:footnoteRef/></w:r><w:r><w:t>{AUTRE_NOTE}</w:t></w:r></w:p></w:footnote>
      <w:footnote w:id="8"><w:p><w:r><w:t>Ancienne garantie de trois ans.</w:t></w:r></w:p></w:footnote>
    </w:footnotes>'''
    partie = Part(PackURI("/word/footnotes.xml"), CONTENT_TYPE.WML_FOOTNOTES, notes.encode())
    document.part.relate_to(partie, RELATIONSHIP_TYPE.FOOTNOTES)
    document.save(chemin)


def test_les_notes_suivent_les_renvois_et_les_notes_orphelines_restent_ignorees(tmp_path):
    fichier = tmp_path / "devis-volets.docx"
    creer_devis_avec_notes(fichier)

    texte = extract_text(fichier)

    assert texte is not None
    assert NOTE in texte and AUTRE_NOTE in texte
    assert texte.index(DEBUT) < texte.index(NOTE) < texte.index(SUITE) < texte.index(AUTRE_NOTE)
    assert "Ancienne garantie" not in texte


async def test_le_chat_lit_la_duree_de_garantie_dans_la_note_du_devis(client, monkeypatch, tmp_path):
    enregistrer_accord("llm", "openai", True, "3", [])
    enregistrer_accord("documents", "openai", True, "3", [])
    monkeypatch.setattr(indexation, "index_payload", AsyncMock())
    fichier = tmp_path / "devis-volets.docx"
    creer_devis_avec_notes(fichier)
    original = fichier.read_bytes()
    demandes = []

    async def transport(requete):
        messages = json.loads(requete.content)["messages"]
        contexte = "\n".join(message["content"] for message in messages)
        demandes.append(contexte)
        texte = REPONSE if NOTE in contexte else ECHEC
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
    assert demandes[0].count(NOTE) == 1
    assert reponse.json()["content"] == REPONSE
    assert fichier.read_bytes() == original
