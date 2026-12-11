"""Les cellules fusionnées gardent les montants sous leur en-tête."""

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

from tests.test_t4_5_pieces_anciennes import texte_sse

QUESTION = "Quel est le solde de la location du stand dans le devis joint ?"
REPONSE = "Le solde de la location du stand est de 285 € d’après le devis."
LIGNES_ATTENDUES = (
    "Prestation\tAcompte\tSolde",
    "Location du stand\t\t285 €",
    "Livraison\t10 €\t45 €",
    "\t15 €\t35 €",
)


def creer_devis(chemin: Path) -> None:
    document = Document()
    document.add_paragraph("Devis du marché")
    tableau = document.add_table(rows=4, cols=3)
    for cellule, titre in zip(tableau.rows[0].cells, ("Prestation", "Acompte", "Solde"), strict=True):
        cellule.text = titre

    tableau.cell(1, 0).merge(tableau.cell(1, 1)).text = "Location du stand"
    tableau.cell(1, 2).text = "285 €"
    tableau.cell(2, 0).merge(tableau.cell(3, 0)).text = "Livraison"
    tableau.cell(2, 1).text = "10 €"
    tableau.cell(2, 2).text = "45 €"
    tableau.cell(3, 1).text = "15 €"
    tableau.cell(3, 2).text = "35 €"
    document.save(chemin)


def test_les_fusions_gardent_les_montants_dans_leur_colonne(tmp_path):
    fichier = tmp_path / "devis-stand.docx"
    creer_devis(fichier)

    texte = extract_text(fichier)

    assert texte is not None
    assert texte.split("\n\n") == ["Devis du marché", *LIGNES_ATTENDUES]


async def test_le_chat_lit_le_solde_sous_la_bonne_colonne_du_devis(client, monkeypatch, tmp_path):
    enregistrer_accord("llm", "openai", True, "3", [])
    enregistrer_accord("documents", "openai", True, "3", [])
    monkeypatch.setattr(indexation, "index_payload", AsyncMock())
    fichier = tmp_path / "devis-stand.docx"
    creer_devis(fichier)
    original = fichier.read_bytes()
    demandes = []

    async def transport(requete):
        messages = json.loads(requete.content)["messages"]
        contexte = "\n".join(message["content"] for message in messages)
        demandes.append(contexte)
        texte = REPONSE if all(ligne in contexte for ligne in LIGNES_ATTENDUES) else "Le solde est introuvable."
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
    assert all(ligne in demandes[0] for ligne in LIGNES_ATTENDUES)
    assert reponse.json()["content"] == REPONSE
    assert fichier.read_bytes() == original
