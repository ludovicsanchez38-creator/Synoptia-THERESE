"""Geste 6 de Lite, sans projet et sans fichier indexé."""

import json
from unittest.mock import AsyncMock

import pytest
from app.routers import chat
from app.services import llm
from app.services.providers.base import LLMConfig, LLMProvider, StreamEvent

DEMANDE = "Dis-moi quels fichiers tu peux lire dans ce dossier. Ne modifie rien."


@pytest.mark.asyncio
@pytest.mark.parametrize("dans_le_dossier_de_travail", [True, False])
async def test_le_geste_6_inventorie_le_dossier_autorise_sans_modifier_les_sources(
    client, monkeypatch, tmp_path, dans_le_dossier_de_travail,
):
    travail = tmp_path / "Dossier de test"
    travail.mkdir()
    dossier_du_volet = (travail if dans_le_dossier_de_travail else tmp_path / "Autre dossier").resolve()
    dossier_du_volet.mkdir(exist_ok=True)
    fichiers = {"fournitures.md": "Besoins du stand.", "marche-de-noel.md": "Plan du marché."}
    for nom, texte in fichiers.items():
        (dossier_du_volet / nom).write_text(texte, encoding="utf-8")
    (dossier_du_volet / ".cache.md").touch()
    (dossier_du_volet / "credentials.json").touch()
    dossier_choisi = await client.post("/api/config/working-directory", json={"path": str(travail)})
    assert dossier_choisi.status_code == 200
    service = llm.LLMService(LLMConfig(LLMProvider.OLLAMA, "gemma4:4b", base_url="http://127.0.0.1:9"))
    monkeypatch.setattr(llm, "_llm_service", service)
    monkeypatch.setattr(service, "actualiser_fenetre_locale", AsyncMock())
    appels = []

    async def rapport_vide(*args, **kwargs):
        appels.append(True)
        yield StreamEvent(type="text", content="Je n’ai trouvé aucun fichier pour cette recherche.")
        yield StreamEvent(type="done", stop_reason="end_turn")

    monkeypatch.setattr(service, "stream_response_with_tools", rapport_vide)
    reponse = await client.post("/api/chat/send", json={
        "message": DEMANDE, "repertoire_ouvert": str(dossier_du_volet),
        "stream": True, "include_memory": False,
    })
    assert reponse.status_code == 200
    texte = "".join(
        evenement["content"] for ligne in reponse.text.splitlines() if ligne.startswith("data: ")
        if (evenement := json.loads(ligne[6:]))["type"] == "text"
    )
    if dans_le_dossier_de_travail:
        assert all(nom in texte for nom in fichiers)
        assert "contenu" in texte
    else:
        assert "hors de ton dossier de travail" in texte
        assert all(nom not in texte for nom in fichiers)
    assert not appels
    assert "credentials.json" not in texte and ".cache.md" not in texte
    assert all((dossier_du_volet / nom).read_text(encoding="utf-8") == contenu for nom, contenu in fichiers.items())
