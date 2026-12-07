"""Point 17 quinquies (0.91) : créer un dossier depuis le chat sur le Mac de Ludo.

Le 06/12 (0.90.1, TG 24866), après le oui donné à la carte, la bulle de
Thérèse affichait la sortie brute du connecteur Fichiers, « Allowed
directories: /Users/synoptia/Documents », sans dossier créé ni phrase
d'échec lisible. Après une action confirmée, l'utilisatrice lit une phrase
en français qui dit ce que le connecteur peut atteindre et comment créer
le dossier ailleurs, jamais la sortie de l'outil.
"""

from types import SimpleNamespace

import app.routers.chat as chat_mod
import pytest
from app.routers.mcp import FICHIERS_ARGUMENTS, FICHIERS_COMMANDE
from app.services.tool_confirmations import register_pending

DOSSIER = "/Users/synoptia/Documents"


def _service(resultat: SimpleNamespace, *, commande: str = FICHIERS_COMMANDE, arguments=None):
    serveur = SimpleNamespace(
        command=commande,
        args=list(arguments if arguments is not None else (*FICHIERS_ARGUMENTS, DOSSIER)),
    )

    class _Service:
        servers = {"fichiers": serveur}

        async def execute_tool_call(self, name, arguments):
            return resultat

    return _Service()


async def _confirmer(client, monkeypatch, service, outil: str, arguments: dict) -> dict:
    monkeypatch.setattr(chat_mod, "get_mcp_service", lambda: service)
    cid = register_pending(outil, arguments)
    reponse = await client.post("/api/chat/confirm-tool", json={"confirmation_id": cid, "approved": True})
    assert reponse.status_code == 200
    return reponse.json()


@pytest.mark.asyncio
async def test_allowed_directories_n_arrive_jamais_brut_a_l_ecran(client, monkeypatch):
    resultat = SimpleNamespace(
        success=True,
        error=None,
        result={"content": [{"type": "text", "text": f"Allowed directories:\n{DOSSIER}"}]},
    )
    donnees = await _confirmer(
        client, monkeypatch, _service(resultat), "fichiers__list_allowed_directories", {},
    )

    assert "Allowed directories" not in donnees["result"]
    assert DOSSIER in donnees["result"]
    assert "sur mon bureau" in donnees["result"]


@pytest.mark.asyncio
async def test_dossier_hors_perimetre_dit_pourquoi_en_francais(client, monkeypatch):
    texte = (
        "Access denied - path outside allowed directories: "
        f"/Users/synoptia/TEST THERESE not in {DOSSIER}"
    )
    resultat = SimpleNamespace(
        success=False,
        error=texte,
        result={"isError": True, "content": [{"type": "text", "text": texte}]},
    )
    donnees = await _confirmer(
        client, monkeypatch, _service(resultat), "fichiers__create_directory",
        {"path": "/Users/synoptia/TEST THERESE"},
    )

    assert donnees["status"] == "refused"
    assert "Access denied" not in donnees["result"]
    assert "pas accès" in donnees["result"]
    assert DOSSIER in donnees["result"]
    assert "sur mon bureau" in donnees["result"]


@pytest.mark.asyncio
async def test_creation_reussie_se_dit_en_francais(client, monkeypatch):
    chemin = f"{DOSSIER}/TEST THERESE"
    resultat = SimpleNamespace(
        success=True,
        error=None,
        result={"content": [{"type": "text", "text": f"Successfully created directory {chemin}"}]},
    )
    donnees = await _confirmer(
        client, monkeypatch, _service(resultat), "fichiers__create_directory", {"path": chemin},
    )

    assert "Successfully" not in donnees["result"]
    assert "« TEST THERESE »" in donnees["result"]
    assert DOSSIER in donnees["result"]


@pytest.mark.asyncio
async def test_un_autre_connecteur_garde_son_texte(client, monkeypatch):
    resultat = SimpleNamespace(
        success=True,
        error=None,
        result={"content": [{"type": "text", "text": "Allowed directories:\n/ailleurs"}]},
    )
    service = _service(resultat, commande="uvx", arguments=("autre-serveur", "/ailleurs"))
    donnees = await _confirmer(
        client, monkeypatch, service, "fichiers__list_allowed_directories", {},
    )

    assert donnees["result"] == "Allowed directories:\n/ailleurs"
