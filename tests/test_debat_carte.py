"""Contrôle du destinataire et de la carte locale, avant toute génération."""

from types import SimpleNamespace
from unittest.mock import AsyncMock

from app.services import board, llm
from app.services.consentements import historique

DEMANDE = {"question": "Faut-il ouvrir le samedi ?"}
LOCAL = {
    **DEMANDE,
    "mode": "sovereign",
    "ollama_models": dict.fromkeys(
        ["synthesis", "analyst", "strategist", "devil", "pragmatic", "visionary"], "qwen3:8b"
    ),
}
URL = "/api/board/debats"


def test_controle_des_plafonds_partage(client):
    assert callable(board.verifier_plafonds_board)
    assert callable(board.BoardService.compter_appel)
    assert board.plafonds_debat(local=True).duree_s == 900
    assert board.plafonds_debat(local=False).plafond_usd == 3


def test_preparer_sans_interroger_ni_accorder(client, monkeypatch):
    transport = AsyncMock(side_effect=AssertionError("Aucun appel à la préparation"))
    monkeypatch.setattr("app.services.http_client.get_http_client", transport)
    monkeypatch.setattr(
        llm, "_get_api_key_from_db", lambda nom: "factice" if nom == "openai" else None
    )
    monkeypatch.setattr(llm, "_cle_depuis_environnement", lambda nom: None)
    principal = llm.LLMService(
        llm.LLMConfig(llm.LLMProvider.OPENAI, "gpt-6-sol", api_key="factice")
    )
    monkeypatch.setattr(board, "get_llm_service", lambda: principal)
    r = client.post(URL + "/preparer", json=DEMANDE)
    assert r.status_code == 200
    carte = r.json()
    assert carte["appels_max"] == 25 and len(carte["participants"]) == 6
    assert carte["participants"][0]["modele"] == "gpt-6-sol"
    assert carte["categories"][-2:] == ["avis des autres conseillers", "interventions du dirigeant"]
    assert carte["recherche_web"]
    corps = dict(demande=DEMANDE, empreinte=carte["empreinte"], categories=carte["categories"])
    assert (
        client.post(URL, json={**corps, "categories": carte["categories"][:4]}).status_code == 409
    )
    principal.config.model = "gpt-6.2-sol"
    assert client.post(URL, json=corps).status_code == 409
    assert not historique()
    transport.assert_not_awaited()


def test_mode_local_rejette_ollama_cloud_et_serveur_distant(client, monkeypatch):
    from app.config import settings

    r = client.post(URL + "/preparer", json=LOCAL)
    assert r.status_code == 200
    assert r.json()["appels_max"] == 11 and r.json()["categories"] == []
    assert r.json()["recherche_web"] is False
    for place in ("synthesis", "devil"):
        choix = {**LOCAL["ollama_models"], place: "qwen3:cloud"}
        r = client.post(URL + "/preparer", json={**LOCAL, "ollama_models": choix})
        assert r.status_code == 400
        assert "Ollama Cloud" in r.json()["message"]
    monkeypatch.setattr(settings, "ollama_base_url", "https://example.invalid")
    assert client.post(URL + "/preparer", json=LOCAL).status_code == 400
    assert not historique()


def test_abonnement_chatgpt_refuse_meme_pour_l_animation(client, monkeypatch):
    principal = SimpleNamespace(
        config=SimpleNamespace(provider=SimpleNamespace(value="chatgpt"), model="essai")
    )
    monkeypatch.setattr(board, "get_llm_service", lambda: principal)
    r = client.post(URL + "/preparer", json=DEMANDE)
    assert r.status_code == 400
    assert "ChatGPT" in r.json()["message"]
    assert not historique()
