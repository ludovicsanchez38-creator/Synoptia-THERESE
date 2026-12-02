"""Contrat MCP d'Hermes pour les choix de réglages et ses refus non sensibles."""

import json
import os

import httpx
import pytest
from app.services import mcp_therese_server as mcp


def lire_resultat(resultat):
    return json.loads(resultat["result"]["content"][0]["text"])


@pytest.mark.asyncio
async def test_mcp_reglages_dedie_ne_garde_que_les_champs_publics(monkeypatch, caplog):
    sentinelle = "valeur-fictive-confidentielle-passe-18"
    jeton = "x" * 43
    monkeypatch.setattr(mcp, "THERESE_API_URL", "http://127.0.0.1:18400")
    monkeypatch.setattr(mcp, "FICHIER_JETON_REGLAGES", "chemin-fictif")
    monkeypatch.setattr(mcp, "_jeton_reglages", lambda: jeton)
    monkeypatch.delattr(os, "O_NONBLOCK", raising=False)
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


@pytest.mark.asyncio
async def test_le_relais_reglages_refuse_de_demarrer_sans_lecture_privee_unix(monkeypatch, caplog):
    monkeypatch.setattr(mcp, "FICHIER_JETON_REGLAGES", "chemin-fictif")
    monkeypatch.delattr(os, "O_NONBLOCK", raising=False)

    def lecture_inattendue():
        pytest.fail("Le relais doit refuser avant d’ouvrir son entrée standard.")

    monkeypatch.setattr(mcp.asyncio, "StreamReader", lecture_inattendue)
    with pytest.raises(SystemExit) as refus:
        await mcp.run_stdio_server()

    assert refus.value.code == 1
    assert "Unix" in caplog.text
    assert "chemin-fictif" not in caplog.text


@pytest.mark.skipif(os.name != "posix", reason="Lecture privée du jeton réservée à Unix")
@pytest.mark.parametrize("mode, mauvais_proprietaire, attendu", [
    (0o600, False, True),
    (0o640, False, False),
    (0o604, False, False),
    (0o600, True, False),
])
def test_le_relais_lit_seulement_un_jeton_prive_du_bon_proprietaire(
    tmp_path, monkeypatch, mode, mauvais_proprietaire, attendu,
):
    jeton = "x" * 43
    fichier = tmp_path / "jeton-mcp-test"
    fichier.touch(mode=0o600)
    fichier.write_text(jeton + "\n", encoding="ascii")
    fichier.chmod(mode)
    monkeypatch.setattr(mcp, "FICHIER_JETON_REGLAGES", str(fichier))
    if mauvais_proprietaire:
        autre_uid = fichier.stat().st_uid + 1
        monkeypatch.setattr(os, "getuid", lambda: autre_uid)

    assert mcp._jeton_reglages() == (jeton if attendu else "")


@pytest.mark.skipif(os.name != "posix", reason="Lecture privée du jeton réservée à Unix")
def test_le_relais_refuse_les_liens_symboliques_et_les_tubes(tmp_path, monkeypatch):
    fichier = tmp_path / "jeton-mcp-test"
    fichier.touch(mode=0o600)
    fichier.write_text("x" * 43 + "\n", encoding="ascii")
    lien = tmp_path / "lien"
    lien.symlink_to(fichier)
    monkeypatch.setattr(mcp, "FICHIER_JETON_REGLAGES", str(lien))
    with pytest.raises(OSError):
        mcp._jeton_reglages()

    tube = tmp_path / "tube"
    os.mkfifo(tube, mode=0o600)
    monkeypatch.setattr(mcp, "FICHIER_JETON_REGLAGES", str(tube))
    assert mcp._jeton_reglages() == ""
