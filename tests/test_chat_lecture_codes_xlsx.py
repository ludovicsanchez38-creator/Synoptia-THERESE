"""Le chat conserve les zéros affichés dans les codes d'un classeur joint."""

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
from openpyxl import Workbook

from tests.test_t4_5_pieces_anciennes import texte_sse

QUESTION = "Quel est le code postal indiqué pour l’agence du Centre dans le classeur joint ?"
LIGNE_ATTENDUE = "Agence du Centre | 01000"
REPONSE = "Le code postal indiqué pour l’agence du Centre est 01000."


def creer_annuaire(chemin: Path, valeur=1000, format_cellule="00000") -> None:
    classeur = Workbook()
    feuille = classeur.active
    feuille.title = "Agences"
    feuille.append(["Agence", "Code postal"])
    feuille.append(["Agence du Centre", valeur])
    feuille["B2"].number_format = format_cellule
    classeur.save(chemin)


async def test_le_chat_garde_le_zero_du_code_postal_dans_le_classeur_joint(client, monkeypatch, tmp_path):
    enregistrer_accord("llm", "openai", True, "3", [])
    enregistrer_accord("documents", "openai", True, "3", [])
    monkeypatch.setattr(indexation, "index_payload", AsyncMock())
    fichier = tmp_path / "agences.xlsx"
    creer_annuaire(fichier)
    original = fichier.read_bytes()
    demandes = []

    async def transport(requete):
        messages = json.loads(requete.content)["messages"]
        contexte = "\n".join(message["content"] for message in messages)
        demandes.append(contexte)
        texte = REPONSE if LIGNE_ATTENDUE in contexte else "Le classeur me donne le code 1000."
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


@pytest.mark.parametrize(("valeur", "format_cellule", "attendu"), [
    (7, "00", "07"),
    (0, "00000", "00000"),
    (123456, "00000", "123456"),
    (-12, "00000", "-00012"),
    (12.5, "00000", "00013"),
    (-12.5, "00000", "-00013"),
    (7, "General", "7"),
    (7, "0.00", "7"),
    ("01000", "00000", "01000"),
    (True, "00000", "True"),
    (None, "00000", ""),
])
def test_lecture_du_format_des_codes_xlsx(tmp_path, valeur, format_cellule, attendu):
    fichier = tmp_path / "agences.xlsx"
    creer_annuaire(fichier, valeur, format_cellule)

    texte = extract_text(fichier)

    assert texte is not None
    assert texte.splitlines()[-1] == f"Agence du Centre | {attendu}"
