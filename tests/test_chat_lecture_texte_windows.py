"""Le chat conserve les unités et les libellés des documents Windows joints."""

import json
from unittest.mock import AsyncMock

import httpx
import pytest
from app.routers import chat
from app.services import indexation
from app.services.consentements import enregistrer_accord
from app.services.file_parser import extract_text
from app.services.llm import LLMConfig, LLMProvider, LLMService
from app.services.providers.openai import OpenAIProvider

from tests.test_t4_5_pieces_anciennes import texte_sse

REPONSE = "Le bouquet d’hiver coûte 12,50 € frais inclus."


@pytest.mark.parametrize(
    ("extension", "encodage", "contenu", "ligne_attendue"),
    [
        (
            "csv",
            "cp1252",
            'Article,Prix,Note\r\nBouquet d’hiver,"12,50 €",Frais inclus\r\n',
            "Bouquet d’hiver | 12,50 € | Frais inclus",
        ),
        (
            "txt",
            "cp1252",
            "Bouquet d’hiver : 12,50 € – frais inclus.\r\n",
            "Bouquet d’hiver : 12,50 € – frais inclus.",
        ),
        (
            "tsv",
            "utf-16-le",
            "\ufeffArticle\tPrix\tNote\r\nBouquet d’hiver\t12,50 €\tFrais inclus\r\n",
            "Bouquet d’hiver | 12,50 € | Frais inclus",
        ),
        (
            "txt",
            "utf-16-be",
            "\ufeffBouquet d’hiver : 12,50 € – frais inclus.\r\n",
            "Bouquet d’hiver : 12,50 € – frais inclus.",
        ),
    ],
    ids=["csv", "texte", "unicode-tableau", "unicode-note"],
)
async def test_le_chat_conserve_la_devise_du_fichier_windows_joint(
    client, monkeypatch, tmp_path, extension, encodage, contenu, ligne_attendue,
):
    enregistrer_accord("llm", "openai", True, "3", [])
    enregistrer_accord("documents", "openai", True, "3", [])
    monkeypatch.setattr(indexation, "index_payload", AsyncMock())
    fichier = tmp_path / f"tarifs-fleuriste.{extension}"
    fichier.write_bytes(contenu.encode(encodage))
    contextes = []

    async def transport(requete):
        messages = json.loads(requete.content)["messages"]
        contexte = "\n".join(message["content"] for message in messages)
        contextes.append(contexte)
        texte = REPONSE if ligne_attendue in contexte else "La devise est illisible."
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, text=texte_sse(texte))

    async with httpx.AsyncClient(transport=httpx.MockTransport(transport)) as http:
        service = LLMService(LLMConfig(LLMProvider.OPENAI, "gpt-4o", api_key="factice"))
        service._provider = OpenAIProvider(service.config, http)
        monkeypatch.setattr(chat, "get_llm_service", lambda: service)
        reponse = await client.post("/api/chat/send", json={
            "message": "Quel est le prix du bouquet d’hiver dans le fichier joint, avec sa devise ?",
            "file_paths": [str(fichier)],
            "stream": False,
            "include_memory": False,
            "disable_tools": True,
        })

    assert reponse.status_code == 200
    assert len(contextes) == 1
    assert ligne_attendue in contextes[0]
    assert reponse.json()["content"] == REPONSE


def test_le_repli_latin_1_reste_disponible(tmp_path):
    fichier = tmp_path / "tarifs-archives.txt"
    # 0x81 appartient à Latin-1 et n'a pas d'équivalent en Windows-1252.
    texte = "Café : 4 francs\x81\n"
    fichier.write_bytes(texte.encode("latin-1"))

    assert extract_text(fichier) == texte
