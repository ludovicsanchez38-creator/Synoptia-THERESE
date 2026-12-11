"""Le fichier joint au chat conserve les colonnes d'un export de tableur."""

import json
from unittest.mock import AsyncMock

import httpx
import pytest
from app.models.database import get_sync_session
from app.models.entities import Preference
from app.routers import chat
from app.services import indexation
from app.services.consentements import enregistrer_accord
from app.services.llm import LLMConfig, LLMProvider, LLMService
from app.services.providers.openai import OpenAIProvider

from tests.test_t4_5_pieces_anciennes import texte_sse


@pytest.mark.parametrize(
    ("extension", "contenu", "entete"),
    [
        ("csv", 'Article;Prix\n"Roses, lot de 24";12,50\n', "Article | Prix"),
        (
            "csv",
            '\ufeff"Article, lot";Prix\r\n"Roses, lot de 24";12,50\r\n',
            "Article, lot | Prix",
        ),
        ("tsv", "Article\tPrix\nRoses, lot de 24\t12,50\n", "Article | Prix"),
        ("csv", 'Article;Prix\n"Roses, lot de 24";12,50\nTulipes\n', "Article | Prix"),
        (
            "csv",
            '"Article; lot",Prix\n"Roses, lot de 24","12,50"\n',
            "Article; lot | Prix",
        ),
        (
            "csv",
            'Article,Prix,"Note; lot; origine"\n"Roses, lot de 24","12,50",France\n',
            "Article | Prix | Note; lot; origine",
        ),
    ],
    ids=[
        "excel-francais", "excel-avec-bom", "tabulations", "csv-cellule-manquante",
        "csv-a-virgules", "csv-en-tete-entre-guillemets",
    ],
)
async def test_lire_le_prix_dans_un_tableur_joint(
    client, monkeypatch, tmp_path, extension, contenu, entete,
):
    enregistrer_accord("llm", "openai", True, "3", [])
    enregistrer_accord("documents", "openai", True, "3", [])
    with get_sync_session() as session:
        session.merge(Preference(key="auto_extract_entities", value="false"))
        session.commit()
    monkeypatch.setattr(indexation, "index_payload", AsyncMock())
    fichier = tmp_path / f"tarifs-fleuriste.{extension}"
    fichier.write_bytes(contenu.encode("utf-8"))
    envois = []

    async def transport(requete):
        texte = "\n".join(message["content"] for message in json.loads(requete.content)["messages"])
        envois.append(texte)
        prix_lisible = entete in texte and "Roses, lot de 24 | 12,50" in texte
        reponse = "Le lot de roses coûte 12,50 €." if prix_lisible else "Les colonnes ne sont pas lisibles."
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, text=texte_sse(reponse))

    async with httpx.AsyncClient(transport=httpx.MockTransport(transport)) as http:
        service = LLMService(LLMConfig(LLMProvider.OPENAI, "gpt-4o", api_key="factice"))
        service._provider = OpenAIProvider(service.config, http)
        monkeypatch.setattr(chat, "get_llm_service", lambda: service)
        reponse = await client.post("/api/chat/send", json={
            "message": "Combien coûte le lot de roses dans le fichier joint ?",
            "file_paths": [str(fichier)],
            "stream": False,
            "include_memory": False,
            "disable_tools": True,
        })

    assert reponse.status_code == 200
    assert len(envois) == 1
    assert entete in envois[0]
    assert "Roses, lot de 24 | 12,50" in envois[0]
    assert reponse.json()["content"] == "Le lot de roses coûte 12,50 €."
