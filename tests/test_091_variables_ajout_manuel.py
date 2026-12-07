"""0.91, point 17 quater : des variables dans l'ajout manuel d'un connecteur.

L'écran de la 0.91 laisse saisir des variables d'environnement à l'ajout
manuel (Hydro Group : `uvx mcp-server-odoo` et ses ODOO_*). Le moteur les
chiffre déjà (`_chiffrer_variables`). Ce qu'il ne gardait pas : le nom.

B-142 a fermé la commande donnée par chemin, parce que le nom seul est
résolu sur le PATH de THÉRÈSE. Or `start_server` fusionne les variables du
connecteur dans l'environnement AVANT de résoudre la commande : une variable
PATH choisirait quel binaire « uvx » est lancé. Les chargeurs de
bibliothèques (LD_PRELOAD, DYLD_INSERT_LIBRARIES...) injectent du code dans
n'importe quel binaire permis. Ces noms sont refusés à l'écriture, comme un
nom qui n'est pas un nom de variable.
"""

import pytest
from app.services import mcp_service
from app.services.encryption import decrypt_value, is_value_encrypted
from app.services.mcp_service import MCPService
from httpx import AsyncClient


@pytest.fixture
def service_isole(tmp_path, monkeypatch):
    service = MCPService(config_path=tmp_path / "mcp_servers.json")
    monkeypatch.setattr(mcp_service, "_mcp_service", service)
    return service


def _connecteur(env: dict[str, str]) -> dict:
    return {
        "name": "Odoo à la main",
        "command": "uvx",
        "args": ["mcp-server-odoo"],
        "env": env,
        "enabled": False,
    }


@pytest.mark.asyncio
async def test_les_variables_de_l_ajout_manuel_sont_rangees_chiffrees(
    client: AsyncClient, service_isole: MCPService
):
    reponse = await client.post(
        "/api/mcp/servers",
        json=_connecteur({"ODOO_URL": "https://exemple.odoo.com", "ODOO_API_KEY": "cle-de-test"}),
    )
    assert reponse.status_code == 200, reponse.text
    serveur = service_isole.servers[reponse.json()["id"]]
    assert all(is_value_encrypted(v) for v in serveur.env.values())
    assert decrypt_value(serveur.env["ODOO_API_KEY"]) == "cle-de-test"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "nom",
    ["PATH", "path", "LD_PRELOAD", "LD_LIBRARY_PATH", "DYLD_INSERT_LIBRARIES", "ODOO URL", "", "1ODOO", "A=B"],
)
async def test_un_nom_reserve_ou_invalide_est_refuse(
    client: AsyncClient, service_isole: MCPService, nom: str
):
    reponse = await client.post("/api/mcp/servers", json=_connecteur({nom: "valeur"}))
    assert reponse.status_code == 422, (nom, reponse.text)
    assert service_isole.servers == {}


@pytest.mark.asyncio
async def test_la_modification_refuse_aussi_un_path(
    client: AsyncClient, service_isole: MCPService
):
    cree = await client.post("/api/mcp/servers", json=_connecteur({"ODOO_DB": "exemple-prod"}))
    assert cree.status_code == 200, cree.text
    identifiant = cree.json()["id"]
    reponse = await client.put(f"/api/mcp/servers/{identifiant}", json={"env": {"PATH": "/tmp/piege"}})
    assert reponse.status_code == 422, reponse.text
    assert "PATH" not in service_isole.servers[identifiant].env


@pytest.mark.asyncio
async def test_un_prereglage_ne_recoit_pas_de_path_par_son_corps(
    client: AsyncClient, service_isole: MCPService, monkeypatch
):
    """Le corps de l'installation d'un préréglage est un dictionnaire libre :
    la même règle s'y applique."""
    monkeypatch.setattr(mcp_service, "resolve_mcp_command", lambda *_a, **_k: "/uv-fictif/uvx")
    reponse = await client.post("/api/mcp/presets/time/install", json={"PATH": "/tmp/piege"})
    assert reponse.status_code == 422, reponse.text
    assert service_isole.servers == {}
