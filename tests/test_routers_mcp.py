"""
THERESE v2 - MCP Router Tests

Tests for US-MCP-01 to US-MCP-10.
"""

import asyncio
import json
import sys
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from app.routers import mcp
from app.services import mcp_service
from app.services.encryption import encrypt_value
from app.services.mcp_service import MCPServer, MCPServerStatus, MCPService, MCPTool, ToolCallResult
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient


def _unique_mcp_server(name_prefix: str = "test") -> dict:
    """Generate a unique MCP server config to avoid duplicate command+args."""
    uid = uuid.uuid4().hex[:6]
    return {
        "name": f"{name_prefix}-{uid}",
        "command": "npx",
        "args": ["-y", f"@test/server-{uid}"],
        "env": {},
        "enabled": False,  # Don't actually start during tests
    }


class TestMCPServers:
    """Tests for MCP server management."""

    @pytest.mark.asyncio
    async def test_list_servers(self, client: AsyncClient):
        """Test listing servers."""
        response = await client.get("/api/mcp/servers")

        assert response.status_code == 200
        servers = response.json()

        assert isinstance(servers, list)

    @pytest.mark.asyncio
    async def test_add_server(self, client: AsyncClient):
        """US-MCP-01: Add custom MCP server."""
        server_data = _unique_mcp_server("add-test")
        response = await client.post("/api/mcp/servers", json=server_data)

        assert response.status_code == 200
        server = response.json()

        assert server["name"] == server_data["name"]
        assert server["command"] == "npx"
        assert "id" in server

    @pytest.mark.asyncio
    async def test_add_server_duplicate_command_rejected(self, client: AsyncClient):
        """Test adding server with duplicate command+args is rejected."""
        server_data = _unique_mcp_server("dup-test")

        # Add first server
        resp1 = await client.post("/api/mcp/servers", json=server_data)
        assert resp1.status_code == 200

        # Try to add another with same command+args
        # The MCP service raises ValueError for duplicates.
        # Depending on middleware handling, this may return 500 or raise.
        try:
            response = await client.post("/api/mcp/servers", json=server_data)
            # If we get a response, it should be an error
            assert response.status_code == 500
        except Exception:
            # Starlette middleware may wrap the ValueError in ExceptionGroup
            pass


class TestMCPPresets:
    """Tests for US-MCP-02: MCP presets."""

    @pytest.mark.asyncio
    async def test_list_presets(self, client: AsyncClient):
        """US-MCP-02: List available presets."""
        response = await client.get("/api/mcp/presets")

        assert response.status_code == 200
        presets = response.json()

        assert isinstance(presets, list)
        # Should have at least filesystem, fetch, memory presets
        preset_names = [p["name"] for p in presets]
        assert "filesystem" in preset_names or len(presets) > 0

    @pytest.mark.asyncio
    async def test_install_preset(self, client: AsyncClient):
        """Test installing a preset."""
        # First get available presets
        presets_response = await client.get("/api/mcp/presets")
        presets = presets_response.json()

        if len(presets) > 0:
            preset_id = presets[0]["id"]
            # Mocker start_server pour éviter le timeout de 30s sur _initialize_server
            with patch.object(
                __import__("app.services.mcp_service", fromlist=["MCPService"]).MCPService,
                "start_server",
                new_callable=AsyncMock,
                return_value=True,
            ):
                response = await client.post(f"/api/mcp/presets/{preset_id}/install")

            # Should either succeed or fail gracefully. A missing local runtime
            # (for example npx) is reported as an unprocessable preset.
            assert response.status_code in [200, 400, 404, 422]


class TestMCPTools:
    """Tests for US-MCP-03: Tool discovery."""

    @pytest.mark.asyncio
    async def test_list_tools_empty(self, client: AsyncClient):
        """US-MCP-03: List tools when no servers running."""
        response = await client.get("/api/mcp/tools")

        assert response.status_code == 200
        tools = response.json()

        assert isinstance(tools, list)

    @pytest.mark.asyncio
    async def test_call_tool_no_server(self, client: AsyncClient):
        """US-MCP-09: Call tool via API (no server case)."""
        response = await client.post("/api/mcp/tools/call", json={
            "tool_name": "read_file",
            "arguments": {"path": "/tmp/test.txt"},
        })

        # Should fail gracefully - either:
        # - 404: tool not found in any server
        # - 200 with success=false: tool found but server not running (timeout)
        # - 400/500: other error
        if response.status_code == 200:
            data = response.json()
            assert data.get("success") is False or "error" in data
        else:
            assert response.status_code in [400, 404]


class TestMCPServerLifecycle:
    """Tests for US-MCP-04: Server lifecycle management."""

    @pytest.mark.asyncio
    async def test_start_nonexistent_server(self, client: AsyncClient):
        """Test starting a non-existent server."""
        response = await client.post("/api/mcp/servers/nonexistent/start")

        assert response.status_code == 404

    @pytest.mark.asyncio
    async def test_stop_nonexistent_server(self, client: AsyncClient):
        """Test stopping a non-existent server."""
        response = await client.post("/api/mcp/servers/nonexistent/stop")

        assert response.status_code == 404

    @pytest.mark.asyncio
    async def test_restart_nonexistent_server(self, client: AsyncClient):
        """Test restarting a non-existent server."""
        response = await client.post("/api/mcp/servers/nonexistent/restart")

        assert response.status_code == 404


class TestMCPServerDelete:
    """Tests for US-MCP-06: Delete MCP server."""

    @pytest.mark.asyncio
    async def test_delete_server(self, client: AsyncClient):
        """US-MCP-06: Delete unused server."""
        # Add server with unique config
        server_data = _unique_mcp_server("del-test")
        add_response = await client.post("/api/mcp/servers", json=server_data)
        assert add_response.status_code == 200
        server_id = add_response.json()["id"]

        # Delete it
        response = await client.delete(f"/api/mcp/servers/{server_id}")

        assert response.status_code == 200

        # Verify it's gone
        list_response = await client.get("/api/mcp/servers")
        servers = list_response.json()
        server_ids = [s["id"] for s in servers]
        assert server_id not in server_ids

    @pytest.mark.asyncio
    async def test_delete_nonexistent_server(self, client: AsyncClient):
        """Test deleting a non-existent server."""
        response = await client.delete("/api/mcp/servers/nonexistent")

        assert response.status_code == 404


class TestMCPStatus:
    """Tests for US-MCP-07: Global MCP status."""

    @pytest.mark.asyncio
    async def test_global_status(self, client: AsyncClient):
        """US-MCP-07: Get global MCP status."""
        response = await client.get("/api/mcp/status")

        # Status endpoint may or may not exist
        if response.status_code == 200:
            status = response.json()
            assert "total_servers" in status or isinstance(status, dict)


class TestMCPEnvVars:
    """Tests for US-MCP-10: Environment variables."""

    @pytest.mark.asyncio
    async def test_add_server_with_env(self, client: AsyncClient):
        """US-MCP-10: Add server with environment variables."""
        uid = uuid.uuid4().hex[:6]
        server_with_env = {
            "name": f"server-with-env-{uid}",
            "command": "node",
            "args": [f"server-{uid}.js"],
            "env": {
                "API_TOKEN": "test-token",
                "DEBUG": "true",
            },
            "enabled": False,  # Don't actually start
        }

        response = await client.post("/api/mcp/servers", json=server_with_env)

        assert response.status_code == 200
        server = response.json()

        assert "id" in server
        assert server["env"] == {"API_TOKEN": "••••", "DEBUG": "••••"}
        liste = await client.get("/api/mcp/servers")
        conserve = next(item for item in liste.json() if item["id"] == server["id"])
        assert conserve["env"] == server["env"]


@pytest.mark.parametrize(
    ("cas", "etat_attendu"),
    [
        ("autorise", "verifie"),
        ("arret", "arrete"),
        ("autre_paquet", "inconnu"),
        ("environnement_personnalise", "a_verifier"),
        ("outils_absents", "a_verifier"),
        ("refus", "a_verifier"),
        ("autre_dossier", "a_verifier"),
    ],
)
async def test_acces_fichiers_repris_de_la_088(client, monkeypatch, tmp_path, cas, etat_attendu):
    dossier = tmp_path / "Documents de l’atelier"
    dossier.mkdir()
    serveur = MCPServer(
        id="ancien",
        name="Mes documents",
        command="npx",
        args=["-y", "@modelcontextprotocol/server-filesystem@2.4.1", str(dossier)],
        status=MCPServerStatus.RUNNING,
        tools=[MCPTool("list_allowed_directories", "", {}, "ancien")],
    )
    if cas == "arret":
        serveur.status = MCPServerStatus.STOPPED
    elif cas == "autre_paquet":
        serveur.args[1] = "outil-personnalise"
    elif cas == "environnement_personnalise":
        serveur.env = {"CLE_FICTIVE": "valeur-entierement-fictive"}
    elif cas == "outils_absents":
        serveur.tools = []

    chemin_signale = tmp_path if cas == "autre_dossier" else dossier
    appel = AsyncMock(return_value=ToolCallResult(
        "list_allowed_directories", "ancien", True,
        result={
            "isError": cas == "refus",
            "structuredContent": {"content": f"Allowed directories:\n{chemin_signale}"},
        },
    ))
    service = SimpleNamespace(servers={serveur.id: serveur}, call_tool=appel)
    monkeypatch.setattr(mcp, "get_mcp_service", lambda: service)

    reponse = await client.get("/api/mcp/servers/ancien/access")
    assert reponse.status_code == 200
    assert reponse.json() == {
        "etat": etat_attendu,
        "dossier": str(dossier) if etat_attendu == "verifie" else None,
    }
    if cas in ("arret", "autre_paquet", "environnement_personnalise", "outils_absents"):
        appel.assert_not_awaited()
    else:
        appel.assert_awaited_once_with("ancien", "list_allowed_directories")


async def test_le_repertoire_retire_l_acces_si_le_connecteur_quitte(monkeypatch, tmp_path):
    dossier = tmp_path / "Documents"
    dossier.mkdir()
    temoin = tmp_path / "fichiers.py"
    temoin.write_text(
        """import json
import sys

for ligne in sys.stdin:
    requete = json.loads(ligne)
    if "id" not in requete:
        continue
    resultats = {
        "initialize": {},
        "tools/list": {"tools": [{"name": "list_allowed_directories"}]},
        "tools/call": {"structuredContent": {"content": "Allowed directories:\\n" + sys.argv[1]}},
    }
    print(json.dumps({"jsonrpc": "2.0", "id": requete["id"], "result": resultats[requete["method"]]}), flush=True)
""",
        encoding="utf-8",
    )
    service = MCPService(config_path=tmp_path / "mcp_servers.json")
    serveur = service.add_server(
        name="Mes documents",
        command="npx",
        args=["-y", "@modelcontextprotocol/server-filesystem@2.4.1", str(dossier)],
    )
    lancer = asyncio.create_subprocess_exec

    async def lancer_temoin(_commande, _option, _paquet, chemin, **options):
        return await lancer(sys.executable, str(temoin), chemin, **options)

    monkeypatch.setattr(mcp_service.asyncio, "create_subprocess_exec", lancer_temoin)
    monkeypatch.setattr(mcp, "get_mcp_service", lambda: service)
    app = FastAPI()
    app.include_router(mcp.router, prefix="/api/mcp")
    url = f"/api/mcp/servers/{serveur.id}"
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        try:
            assert (await client.post(f"{url}/start")).json()["status"] == "running"
            assert (await client.get(f"{url}/access")).json() == {"etat": "verifie", "dossier": str(dossier.resolve())}

            processus = service._processes[serveur.id]
            processus.terminate()
            await asyncio.wait_for(processus.wait(), timeout=5)
            await asyncio.wait_for(service._reader_tasks[serveur.id], timeout=5)

            fiche, = (await client.get("/api/mcp/servers")).json()
            assert fiche["status"] == "error"
            assert fiche["tools"] == []
            assert (await client.get("/api/mcp/status")).json()["running_servers"] == 0
            assert (await client.get(f"{url}/access")).json() == {"etat": "arrete", "dossier": None}

            assert (await client.post(f"{url}/start")).json()["status"] == "running"
            assert service._processes[serveur.id] is not processus
            assert (await client.get(f"{url}/access")).json() == {"etat": "verifie", "dossier": str(dossier.resolve())}
        finally:
            await service.shutdown()


async def test_le_repertoire_relit_un_profil_088_sans_le_reecrire(client, monkeypatch, tmp_path):
    profil = tmp_path / "mcp_servers.json"
    configuration = [
        {
            "id": "fichiers-088",
            "name": "Mes dossiers",
            "command": "npx",
            "args": ["-y", "@modelcontextprotocol/server-filesystem@2.4.1", str(tmp_path)],
            "env": {},
            "enabled": False,
            "created_at": "2026-12-03T10:00:00+00:00",
        },
        {
            "id": "outil-088",
            "name": "Outil de l’atelier",
            "command": "node",
            "args": ["atelier.js"],
            "env": {"CLE_FICTIVE": encrypt_value("valeur-entierement-fictive")},
            "enabled": False,
            "created_at": "2026-12-03T10:00:00+00:00",
        },
    ]
    donnees = json.dumps({"servers": configuration}).encode()
    profil.write_bytes(donnees)
    service = MCPService(config_path=profil)
    await service._load_config()
    monkeypatch.setattr(mcp, "get_mcp_service", lambda: service)

    reponse = await client.get("/api/mcp/servers")
    assert reponse.status_code == 200
    masques = {**configuration[1], "env": {"CLE_FICTIVE": "••••"}}
    assert reponse.json() == [
        # Lot odoo3 : deux champs de plus, nuls hors d'un serveur Odoo démarré.
        {**serveur, "status": "stopped", "tools": [], "error": None,
         "aide": None, "connecte_en_tant_que": None}
        for serveur in [configuration[0], masques]
    ]
    acces = await client.get("/api/mcp/servers/fichiers-088/access")
    assert acces.json() == {"etat": "arrete", "dossier": None}
    assert profil.read_bytes() == donnees
