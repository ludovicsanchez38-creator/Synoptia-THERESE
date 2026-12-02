"""Contrat MCP d'Hermes pour les choix de réglages et ses refus non sensibles."""

import json

import httpx
import pytest
from app.services import mcp_therese_server as mcp


def lire_resultat(resultat):
    return json.loads(resultat["result"]["content"][0]["text"])


@pytest.mark.asyncio
async def test_mcp_reglages_dedie_ne_garde_que_les_champs_publics(monkeypatch, tmp_path, caplog):
    sentinelle = "valeur-fictive-confidentielle-passe-18"
    jeton = "x" * 43
    fichier = tmp_path / "jeton-mcp-test"
    fichier.touch(mode=0o600)
    fichier.write_text(jeton + "\n", encoding="ascii")
    monkeypatch.setattr(mcp, "THERESE_API_URL", "http://127.0.0.1:18400")
    monkeypatch.setattr(mcp, "FICHIER_JETON_REGLAGES", str(fichier), raising=False)
    appels = []

    def serveur(request):
        appels.append(str(request.url))
        assert request.headers["X-Therese-Token"] == jeton
        assert request.url.path == "/api/bot/v1/reglages"
        assert json.loads(request.content) == {"famille": "chat", "fournisseur": "anthropic", "modele": "claude-sonnet-5-5"}
        return httpx.Response(202, json={
            "etat": "accord_requis", "cle_disponible": False, "accord_cloud": False,
            "id": "ef94d5e0-fe2f-4994-91af-677a9488b1fa", "champ_brut": sentinelle,
        })

    vrai_client = httpx.AsyncClient

    def construire_client(**options):
        assert options["trust_env"] is False
        assert options["follow_redirects"] is False
        return vrai_client(transport=httpx.MockTransport(serveur), **options)

    monkeypatch.setattr(mcp.httpx, "AsyncClient", construire_client)
    liste = await mcp.handle_request({"id": 1, "method": "tools/list"})
    outils = liste["result"]["tools"]
    assert {outil["name"] for outil in outils} == {"regler_modele_chat", "regler_moteur_images"}
    assert all(outil["inputSchema"]["additionalProperties"] is False for outil in outils)
    params = {"name": "regler_modele_chat", "arguments": {"fournisseur": "anthropic", "modele": "claude-sonnet-5-5"}}
    requete = {"id": 2, "method": "tools/call", "params": params}
    resultat = await mcp.handle_request(requete)
    assert lire_resultat(resultat) == {
        "etat": "accord_requis", "cle_disponible": False, "accord_cloud": False,
        "id": "ef94d5e0-fe2f-4994-91af-677a9488b1fa",
    }
    assert len(appels) == 1

    params["arguments"]["cle"] = sentinelle
    resultat_invalide = await mcp.handle_request(requete)
    assert resultat_invalide["result"]["isError"]
    assert sentinelle not in str(resultat_invalide)
    assert mcp.decoder_requete('{"api_key":"' + sentinelle) is None
    assert sentinelle not in caplog.text
    assert len(appels) == 1

    monkeypatch.setattr(mcp, "THERESE_API_URL", "https://exemple.invalid")
    del params["arguments"]["cle"]
    assert (await mcp.handle_request(requete))["result"]["isError"]
    assert len(appels) == 1
