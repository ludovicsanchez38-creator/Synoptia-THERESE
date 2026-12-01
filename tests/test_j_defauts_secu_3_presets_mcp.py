import re
from unittest.mock import AsyncMock

import pytest
from app.routers import mcp
from app.services.mcp_service import MCPService
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_catalogue_expose_uniquement_des_versions_npm_explicites(client: AsyncClient):
    reponse = await client.get("/api/mcp/presets")
    assert reponse.status_code == 200
    choix = {item["id"]: item for item in reponse.json()}
    assert {"filesystem", "playwright", "fetch"} <= choix.keys()
    assert not {"google-workspace", "notion", "airtable", "brevo"} & choix.keys()

    version_exacte = re.compile(r"(?:@[\w.-]+/)?[\w.-]+@[0-9]+\.[0-9]+\.[0-9]+")
    for item in choix.values():
        if item["command"] == "npx":
            assert item["args"][0] == "-y"
            assert version_exacte.fullmatch(item["args"][1]), item["id"]


@pytest.mark.asyncio
async def test_l_installation_transmet_la_version_et_refuse_un_paquet_absent(client, monkeypatch):
    from app.services import mcp_service

    monkeypatch.setattr(mcp_service, "resolve_mcp_command", lambda *_: "/npm-fictif/npx")
    demarrer = AsyncMock(return_value=True)
    monkeypatch.setattr(MCPService, "start_server", demarrer)
    service = mcp.get_mcp_service()
    reponse = await client.post("/api/mcp/presets/playwright/install")
    assert reponse.status_code == 200
    serveur = service.servers[reponse.json()["id"]]
    assert serveur.args == ["-y", "@playwright/mcp@0.0.86", "--headless"]
    demarrer.assert_awaited_once_with(serveur.id)

    reponse = await client.post("/api/mcp/presets/google-workspace/install")
    assert reponse.status_code == 404
    demarrer.assert_awaited_once()
