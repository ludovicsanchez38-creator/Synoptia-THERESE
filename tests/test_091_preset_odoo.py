"""0.91, point 17 quater : brancher le serveur MCP Odoo sans ligne de commande.

Hydro Group fait déjà lancer `uvx mcp-server-odoo` par un autre agent, réglé
par quatre variables : ODOO_URL, ODOO_API_KEY, ODOO_DB et ODOO_LOCALE
(fr_FR conseillé). Les droits sont ceux de l'utilisateur Odoo qui possède la
clé. Un mail parti au client le 07/12 promet : « La 0.91 saura le brancher :
il suffira d'y renseigner l'adresse de votre Odoo, le nom de la base et une
clé API. »

Ce que la 0.90.1 ne savait pas faire : le catalogue n'avait pas d'entrée
Odoo, et l'ajout manuel n'envoyait aucune variable.
"""

import re

import pytest
from app.services import mcp_service
from app.services.encryption import decrypt_value, is_value_encrypted
from app.services.mcp_service import MCPService
from httpx import AsyncClient

VARIABLES_ODOO = ("ODOO_URL", "ODOO_API_KEY", "ODOO_DB", "ODOO_LOCALE")


@pytest.fixture
def service_isole(tmp_path, monkeypatch):
    """Un service MCP à part : l'installation n'écrit pas dans le profil."""
    service = MCPService(config_path=tmp_path / "mcp_servers.json")
    monkeypatch.setattr(mcp_service, "_mcp_service", service)
    monkeypatch.setattr(mcp_service, "resolve_mcp_command", lambda *_a, **_k: "/uv-fictif/uvx")

    async def demarrage_simule(self, server_id):
        return True

    monkeypatch.setattr(MCPService, "start_server", demarrage_simule)
    # Une variable posée dans l'environnement du moteur ne doit pas masquer
    # un champ oublié : le serveur lancé ne la recevrait pas (SEC-005).
    for nom in VARIABLES_ODOO:
        monkeypatch.delenv(nom, raising=False)
    return service


async def _preset_odoo(client: AsyncClient) -> dict:
    reponse = await client.get("/api/mcp/presets")
    assert reponse.status_code == 200
    presets = {p["id"]: p for p in reponse.json()}
    assert "odoo" in presets, "le catalogue n'a pas d'entrée Odoo"
    return presets["odoo"]


@pytest.mark.asyncio
async def test_le_catalogue_propose_odoo_lance_par_uvx(client: AsyncClient):
    odoo = await _preset_odoo(client)
    # 0.91 (lot odoo2) : version épinglée comme les préréglages npx, lue
    # sur PyPI et lancée pour de vrai (`uvx mcp-server-odoo==0.9.0 --version`
    # répond « odoo-mcp-server v0.9.0 »).
    assert (odoo["command"], odoo["args"]) == ("uvx", ["mcp-server-odoo==0.9.0"])
    assert re.fullmatch(r"[\w.-]+==[0-9]+\.[0-9]+\.[0-9]+", odoo["args"][0])
    # L'ordre du mail : l'adresse, le nom de la base, la clé.
    assert odoo["env_required"] == ["ODOO_URL", "ODOO_DB", "ODOO_API_KEY"]
    assert odoo["env_defaults"] == {"ODOO_LOCALE": "fr_FR"}
    assert odoo["category"] == "crm"


@pytest.mark.asyncio
async def test_le_risque_d_odoo_est_dit_avant_l_installation(client: AsyncClient):
    """Il lit et écrit dans l'ERP selon les droits de la clé : risque élevé,
    donc une confirmation avant toute installation (P-106)."""
    odoo = await _preset_odoo(client)
    assert odoo["risk_level"] == "high"
    avertissement = odoo["risk_warning"]
    assert "modifier" in avertissement
    assert "droits" in avertissement
    assert "clé" in avertissement
    assert "Odoo" in odoo["description"]
    # README de mcp-server-odoo 0.9.0 : `delete_record`, et les pièces
    # jointes (`read_attachment`, `upload_attachment`). Les droits sont ceux
    # de l'utilisateur de la clé ET ce que le module « MCP Server » autorise.
    assert "supprimer" in avertissement
    assert "pièces jointes" in avertissement
    assert "module" in avertissement


@pytest.mark.asyncio
async def test_le_prerequis_d_odoo_se_lit_avant_la_cle(client: AsyncClient):
    """README, mode standard : le module Odoo « MCP Server » (Odoo 16.0 ou
    plus), les modèles activés dans ses réglages, l'utilisateur de la clé dans
    le groupe « MCP User ». Sans cela le serveur refuse la clé au démarrage."""
    odoo = await _preset_odoo(client)
    prerequis = odoo["prerequis"]
    assert "« MCP Server »" in prerequis
    assert "« MCP User »" in prerequis
    assert "16" in prerequis


@pytest.mark.asyncio
async def test_un_refus_au_demarrage_dit_quoi_verifier(client: AsyncClient):
    """README, Troubleshooting : module, groupe, base, clé ; sur Odoo 20, la
    portée « rpc » de la clé. Une phrase, pas une trace technique."""
    odoo = await _preset_odoo(client)
    aide = odoo["aide_demarrage"]
    for mot in ("« MCP Server »", "« MCP User »", "base", "clé", "Odoo 20", "« rpc »"):
        assert mot in aide, mot
    assert "Traceback" not in aide and "Error" not in aide


@pytest.mark.asyncio
async def test_l_installation_range_les_trois_reglages_chiffres_et_la_langue(
    client: AsyncClient, service_isole: MCPService
):
    reponse = await client.post(
        "/api/mcp/presets/odoo/install",
        json={
            "ODOO_URL": "https://exemple.odoo.com",
            "ODOO_DB": "exemple-prod",
            "ODOO_API_KEY": "cle-de-test-0001",
        },
    )
    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    # La réponse ne rend jamais une valeur.
    assert set(corps["env"].values()) == {"••••"}

    serveur = service_isole.servers[corps["id"]]
    assert (serveur.command, serveur.args) == ("uvx", ["mcp-server-odoo==0.9.0"])
    assert set(serveur.env) == set(VARIABLES_ODOO)
    assert all(is_value_encrypted(valeur) for valeur in serveur.env.values())
    assert decrypt_value(serveur.env["ODOO_API_KEY"]) == "cle-de-test-0001"
    assert decrypt_value(serveur.env["ODOO_URL"]) == "https://exemple.odoo.com"
    assert decrypt_value(serveur.env["ODOO_DB"]) == "exemple-prod"
    assert decrypt_value(serveur.env["ODOO_LOCALE"]) == "fr_FR"


@pytest.mark.asyncio
async def test_une_langue_choisie_remplace_celle_par_defaut(
    client: AsyncClient, service_isole: MCPService
):
    reponse = await client.post(
        "/api/mcp/presets/odoo/install",
        json={
            "ODOO_URL": "https://exemple.odoo.com",
            "ODOO_DB": "exemple-prod",
            "ODOO_API_KEY": "cle-de-test-0002",
            "ODOO_LOCALE": "en_US",
        },
    )
    assert reponse.status_code == 200, reponse.text
    serveur = service_isole.servers[reponse.json()["id"]]
    assert decrypt_value(serveur.env["ODOO_LOCALE"]) == "en_US"


@pytest.mark.asyncio
@pytest.mark.parametrize("manquante", ["ODOO_URL", "ODOO_DB", "ODOO_API_KEY"])
async def test_un_reglage_manquant_ou_vide_refuse_l_installation(
    client: AsyncClient, service_isole: MCPService, manquante: str
):
    reglages = {
        "ODOO_URL": "https://exemple.odoo.com",
        "ODOO_DB": "exemple-prod",
        "ODOO_API_KEY": "cle-de-test-0003",
    }
    for valeur in (None, "", "   "):
        envoyes = dict(reglages)
        if valeur is None:
            envoyes.pop(manquante)
        else:
            envoyes[manquante] = valeur
        reponse = await client.post("/api/mcp/presets/odoo/install", json=envoyes)
        assert reponse.status_code == 400, (manquante, valeur, reponse.text)
        assert manquante in reponse.text
    assert service_isole.servers == {}


@pytest.mark.asyncio
async def test_le_mode_sans_module_se_regle_par_l_ajout_manuel(
    client: AsyncClient, service_isole: MCPService
):
    """Le préréglage ne propose pas le mode sans module (`ODOO_YOLO`, réservé
    aux essais par l'éditeur ; décision de Ludo). Un client sans module peut le
    régler dans Configuration avancée : ODOO_YOLO, ODOO_USER et ODOO_PASSWORD
    sont acceptés, chiffrés, et jamais rendus."""
    reglages = {
        "ODOO_URL": "https://exemple.odoo.com",
        "ODOO_DB": "exemple-prod",
        "ODOO_USER": "compta@exemple.fr",
        "ODOO_API_KEY": "cle-de-test-0004",
        "ODOO_YOLO": "read",
        "ODOO_LOCALE": "fr_FR",
    }
    reponse = await client.post(
        "/api/mcp/servers",
        json={
            "name": "Odoo essai",
            "command": "uvx",
            "args": ["mcp-server-odoo==0.9.0"],
            "env": reglages,
        },
    )
    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert set(corps["env"].values()) == {"••••"}
    serveur = service_isole.servers[corps["id"]]
    assert set(serveur.env) == set(reglages)
    assert all(is_value_encrypted(valeur) for valeur in serveur.env.values())
    assert decrypt_value(serveur.env["ODOO_YOLO"]) == "read"
    assert decrypt_value(serveur.env["ODOO_USER"]) == "compta@exemple.fr"


def test_le_guide_presente_le_prereglage_odoo():
    """Le guide d'utilisation dit le prérequis côté Odoo, les trois réglages
    et la carte à chaque appel ; il compte les préréglages du catalogue."""
    from pathlib import Path

    from app.routers.mcp import PRESET_SERVERS

    guide = (Path(__file__).resolve().parents[1] / "docs" / "USER_GUIDE_ALPHA.md").read_text(
        encoding="utf-8"
    )
    section = guide.split("### 10. Connecteurs", 1)[1].split("\n### ", 1)[0]
    assert f"Le catalogue propose {len(PRESET_SERVERS)} préréglages" in section
    assert "HubSpot CRM, Pipedrive, Odoo" in section
    for attendu in ("**MCP Server**", "**MCP User**", "16 ou plus", "nom de la base", "clé API",
                    "ton accord avant chaque appel"):
        assert attendu in section, attendu
