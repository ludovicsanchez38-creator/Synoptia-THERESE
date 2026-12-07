"""Point 17 quinquies (0.91), suite du 07/12 (carte val-2026-12-07-14, q4, oui de Ludo) :
« le dossier ouvert dans le volet devient le dossier de travail du connecteur
Fichiers, sur confirmation ».

« Crée un dossier X ici », volet ouvert sur un dossier hors du périmètre
autorisé : une carte « Ouvrir ce dossier à THÉRÈSE ? » montre le chemin. Sur
le oui, le dossier devient le dossier de travail, le connecteur Fichiers est
relancé sur ce périmètre et le dossier demandé est créé sans redemande. Sur le
non, rien ne change et une phrase le dit. Jamais la racine du disque, un
dossier système ni le dossier personnel entier (B-513, décision du 05/09).
"""

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest


@pytest.fixture
def profil_fictif(tmp_path, monkeypatch):
    from app.services import dossiers_du_chat

    domicile = tmp_path / "profil"
    domicile.mkdir()
    monkeypatch.setattr(Path, "home", lambda: domicile)
    monkeypatch.setattr(
        dossiers_du_chat, "dossier_du_systeme",
        lambda lieu: domicile / dossiers_du_chat.LIEUX[lieu][1],
    )
    return domicile


@pytest.fixture
def recadrages(monkeypatch):
    import app.routers.mcp as mcp_mod

    appels: list[str] = []

    async def _recadrer(dossier: str) -> str:
        appels.append(dossier)
        return "relance"

    monkeypatch.setattr(mcp_mod, "recadrer_connecteur_fichiers", _recadrer)
    return appels


async def _demander(client, message, ouvert, conversation=None):
    with patch("app.routers.chat.get_llm_service", side_effect=AssertionError("appel modèle")):
        reponse = await client.post("/api/chat/send", json={
            "message": message, "stream": False, "repertoire_ouvert": ouvert,
            "conversation_id": conversation,
        })
    assert reponse.status_code == 200
    return reponse.json()


async def _decider(client, tour, approuve: bool):
    carte = tour["confirmations"][0]
    reponse = await client.post("/api/chat/confirm-tool", json={
        "confirmation_id": carte["confirmation_id"], "approved": approuve,
        "conversation_id": tour["conversation_id"],
    })
    assert reponse.status_code == 200
    return reponse.json()


async def _dossier_de_travail(client):
    return (await client.get("/api/config/working-directory")).json()


async def test_ici_hors_perimetre_propose_d_ouvrir_le_dossier(client, profil_fictif, recadrages):
    projets = profil_fictif / "Projets"
    projets.mkdir()
    tour = await _demander(client, "Crée un dossier Clients 2027 ici", str(projets))

    carte = tour["confirmations"][0]
    assert carte["tool_name"] == "ouvrir_dossier_volet"
    assert carte["arguments"] == {"chemin": str(projets), "nom": "Clients 2027"}
    assert "Ouvrir ce dossier à THÉRÈSE ?" in tour["content"]
    assert str(projets) in tour["content"]
    assert not (projets / "Clients 2027").exists()
    assert recadrages == []


async def test_oui_change_le_perimetre_relance_le_connecteur_et_cree(client, profil_fictif, recadrages):
    projets = profil_fictif / "Projets"
    projets.mkdir()
    tour = await _demander(client, "Crée un dossier Clients 2027 ici", str(projets))
    resultat = await _decider(client, tour, True)

    assert resultat["status"] == "executed"
    assert (projets / "Clients 2027").is_dir()
    assert resultat["dossier_cree"] == str(projets / "Clients 2027")
    assert str(projets) in resultat["result"]
    assert recadrages == [str(projets)]
    assert (await _dossier_de_travail(client))["path"] == str(projets)


async def test_non_ne_change_rien_et_le_dit(client, profil_fictif, recadrages):
    projets = profil_fictif / "Projets"
    projets.mkdir()
    avant = await _dossier_de_travail(client)
    tour = await _demander(client, "Crée un dossier Clients 2027 ici", str(projets))
    resultat = await _decider(client, tour, False)

    assert resultat["status"] == "cancelled"
    assert "Rien n’a changé" in resultat["result"]
    assert not (projets / "Clients 2027").exists()
    assert recadrages == []
    assert await _dossier_de_travail(client) == avant


async def test_sans_nom_le_oui_ouvre_puis_demande_le_nom(client, profil_fictif, recadrages):
    projets = profil_fictif / "Projets"
    projets.mkdir()
    tour = await _demander(client, "Crée un dossier ici", str(projets))
    assert tour["confirmations"][0]["arguments"] == {"chemin": str(projets)}
    resultat = await _decider(client, tour, True)

    assert resultat["status"] == "executed"
    assert "Quel nom" in resultat["result"]
    assert recadrages == [str(projets)]
    suite = await _demander(client, "Clients 2027", str(projets), tour["conversation_id"])
    assert suite["confirmations"][0]["tool_name"] == "creer_dossier_local"
    assert suite["confirmations"][0]["arguments"]["chemin"] == str(projets / "Clients 2027")


@pytest.mark.parametrize("cas", ["domicile", "racine", "systeme"])
async def test_racine_systeme_ou_dossier_personnel_jamais_proposes(client, profil_fictif, recadrages, cas):
    chemin = {"domicile": str(profil_fictif), "racine": "/", "systeme": "/etc"}[cas]
    tour = await _demander(client, "Crée un dossier Clients ici", chemin)

    assert tour["confirmations"] is None
    assert "ne peut pas être ouvert à THÉRÈSE" in tour["content"]
    assert recadrages == []


async def test_dossier_change_entre_la_carte_et_le_oui(client, profil_fictif, recadrages):
    projets = profil_fictif / "Projets"
    projets.mkdir()
    tour = await _demander(client, "Crée un dossier Clients ici", str(projets))
    projets.rename(profil_fictif / "Renomme")
    projets.mkdir()
    resultat = await _decider(client, tour, True)

    assert resultat["status"] == "refused"
    assert recadrages == []
    assert not (projets / "Clients").exists()


# Le connecteur Fichiers suit le dossier de travail (cause du 03/12).

def _service_fichiers(dossier: str, statut):
    from app.routers.mcp import FICHIERS_ARGUMENTS, FICHIERS_COMMANDE

    fichiers = SimpleNamespace(command=FICHIERS_COMMANDE, args=[*FICHIERS_ARGUMENTS, dossier], status=statut)
    autre = SimpleNamespace(command="uvx", args=["mcp-server-fetch"], status=statut)
    journal: list[str] = []

    class _Service:
        servers = {"fichiers": fichiers, "fetch": autre}

        async def stop_server(self, server_id):
            journal.append(f"stop:{server_id}")
            return True

        async def start_server(self, server_id):
            journal.append(f"start:{server_id}:{self.servers[server_id].args[-1]}")
            return True

        async def _save_config(self):
            journal.append("save")

    return _Service(), journal


async def test_recadrer_relance_le_seul_connecteur_fichiers(monkeypatch):
    import app.routers.mcp as mcp_mod
    from app.services.mcp_service import MCPServerStatus

    service, journal = _service_fichiers("/Users/x/Documents", MCPServerStatus.RUNNING)
    monkeypatch.setattr(mcp_mod, "get_mcp_service", lambda: service)

    assert await mcp_mod.recadrer_connecteur_fichiers("/Users/x/Projets") == "relance"
    assert service.servers["fichiers"].args[-1] == "/Users/x/Projets"
    assert service.servers["fetch"].args == ["mcp-server-fetch"]
    assert journal == ["stop:fichiers", "save", "start:fichiers:/Users/x/Projets"]


async def test_recadrer_un_connecteur_arrete_ne_le_demarre_pas(monkeypatch):
    import app.routers.mcp as mcp_mod
    from app.services.mcp_service import MCPServerStatus

    service, journal = _service_fichiers("/Users/x/Documents", MCPServerStatus.STOPPED)
    monkeypatch.setattr(mcp_mod, "get_mcp_service", lambda: service)

    assert await mcp_mod.recadrer_connecteur_fichiers("/Users/x/Projets") == "recadre"
    assert service.servers["fichiers"].args[-1] == "/Users/x/Projets"
    assert journal == ["save"]


async def test_les_reglages_defont_le_choix_et_recadrent_le_connecteur(client, profil_fictif, recadrages):
    autre = profil_fictif / "Autre"
    autre.mkdir()
    reponse = await client.post("/api/config/working-directory", json={"path": str(autre)})

    assert reponse.status_code == 200
    assert recadrages == [str(autre.resolve())]
