"""Une feuille de graphique ne bloque pas la lecture des cellules du classeur."""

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
from openpyxl import Workbook
from openpyxl.chart import BarChart, Reference

from tests.test_t4_5_pieces_anciennes import texte_sse

QUESTION = "Combien coûte la location du stand dans le classeur joint ?"
LIGNE_ATTENDUE = "Location du stand | 285"
REPONSE = "La location du stand coûte 285 € d’après le classeur."


def creer_budget(chemin: Path) -> None:
    classeur = Workbook()
    previsions = classeur.active
    previsions.title = "Prévisions"
    previsions.append(["Poste", "Budget en euros"])
    previsions.append(["Location du stand", 300])

    graphique = BarChart()
    graphique.add_data(Reference(previsions, min_col=2, min_row=1, max_row=2), titles_from_data=True)
    graphique.set_categories(Reference(previsions, min_col=1, min_row=2, max_row=2))
    classeur.create_chartsheet("Graphique du budget").add_chart(graphique)

    tarifs = classeur.create_sheet("Tarifs confirmés")
    tarifs.append(["Poste", "Prix en euros"])
    tarifs.append(["Location du stand", 285])
    classeur.save(chemin)


def test_une_feuille_de_graphique_ne_masque_aucune_feuille_de_cellules(tmp_path):
    fichier = tmp_path / "budget.xlsx"
    creer_budget(fichier)

    texte = extract_text(fichier)

    assert texte is not None
    assert texte.splitlines() == [
        "## Feuille : Prévisions", "", "Poste | Budget en euros", "Location du stand | 300",
        "## Feuille : Tarifs confirmés", "", "Poste | Prix en euros", LIGNE_ATTENDUE,
    ]


async def test_le_chat_lit_le_prix_confirme_dans_le_classeur_joint(client, monkeypatch, tmp_path):
    enregistrer_accord("llm", "openai", True, "3", [])
    enregistrer_accord("documents", "openai", True, "3", [])
    monkeypatch.setattr(indexation, "index_payload", AsyncMock())
    fichier = tmp_path / "budget.xlsx"
    creer_budget(fichier)
    original = fichier.read_bytes()
    demandes = []

    async def transport(requete):
        messages = json.loads(requete.content)["messages"]
        contexte = "\n".join(message["content"] for message in messages)
        demandes.append(contexte)
        texte = REPONSE if LIGNE_ATTENDUE in contexte else "Le prix confirmé est introuvable."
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
    assert LIGNE_ATTENDUE in demandes[0]
    assert reponse.json()["content"] == REPONSE
    assert fichier.read_bytes() == original
