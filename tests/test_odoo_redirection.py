"""Repli limité à la sonde de version du préréglage en lecture seule."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from app.routers import mcp
from app.services.mcp_odoo import AIDE_REDIRECTION, repli_xmlrpc_possible, traduire_erreur_odoo
from app.services.mcp_service import MCPService
from fastapi import HTTPException

PAQUET = ["mcp-server-odoo==0.9.0"]
REGLAGES = {
    "ODOO_URL": "https://exemple.invalid/",
    "ODOO_DB": "essai",
    "ODOO_API_KEY": "factice",
    "ODOO_USER": "test",
    "ODOO_YOLO": "read",
}
TRACE = (
    "OdooConnectionError: Odoo redirected the request (HTTP 303) to /en/web/version. "
    "Set ODOO_URL to the address it redirects to."
)


@pytest.mark.parametrize("cible", [
    "/en/web/version", "https://exemple.invalid/fr_FR/web/version", "/pt-br/web/version",
])
def test_langue_sur_la_meme_origine(cible):
    assert repli_xmlrpc_possible(PAQUET, REGLAGES, TRACE.replace("/en/web/version", cible))


@pytest.mark.parametrize("cible", [
    "//autre.invalid/en/web/version", "https://exemple.invalid.autre.invalid/en/web/version",
    "https://exemple.invalid:8000/en/web/version", "http://exemple.invalid/en/web/version",
    "/en/web/version?suivant=1", "/web/login", "/en/json/2/res.users/read",
])
def test_aucune_autre_destination(cible):
    assert not repli_xmlrpc_possible(PAQUET, REGLAGES, TRACE.replace("/en/web/version", cible))


@pytest.mark.parametrize("reglage", [
    {"ODOO_YOLO": ""}, {"ODOO_YOLO": "true"}, {"ODOO_USER": " "}, {"ODOO_API_KEY": ""},
    {"ODOO_DB": ""}, {"ODOO_RPC_TRANSPORT": "json2"}, {"odoo_rpc_transport": "xmlrpc"},
    {"ODOO_URL": "http://exemple.invalid"}, {"ODOO_URL": "https://exemple.invalid/base"},
])
def test_pas_de_repli_hors_du_prereglage(reglage):
    assert not repli_xmlrpc_possible(PAQUET, {**REGLAGES, **reglage}, TRACE)


def test_aucun_autre_paquet_ni_autre_erreur():
    assert not repli_xmlrpc_possible(["mcp-server-odoo"], REGLAGES, TRACE)
    assert not repli_xmlrpc_possible(PAQUET, REGLAGES, TRACE.replace("303", "302"))
    assert not repli_xmlrpc_possible(PAQUET, REGLAGES, "Authentication failed")
    assert traduire_erreur_odoo("ProtocolError for h/xmlrpc/2/common: 303 SEE OTHER", True) == AIDE_REDIRECTION


async def test_demarrer_un_profil_existant_reessaie_une_fois_et_donne_une_aide(tmp_path, monkeypatch):
    chemin = tmp_path / "serveurs.json"
    initial = MCPService(config_path=chemin)
    serveur = initial.add_server(name="Odoo", command="uvx", args=PAQUET, env=REGLAGES)
    service = MCPService(config_path=chemin)
    await service._load_config()
    monkeypatch.setattr(mcp, "get_mcp_service", lambda: service)
    processus = [SimpleNamespace(
        stdout=None, stderr=None, terminate=Mock(), wait=AsyncMock(return_value=1),
    ) for _ in range(2)]
    lancer = AsyncMock(side_effect=processus)
    monkeypatch.setattr(asyncio, "create_subprocess_exec", lancer)
    monkeypatch.setattr(service, "_initialize_server", AsyncMock(side_effect=RuntimeError(TRACE)))

    with pytest.raises(HTTPException) as refus:
        await mcp.start_server(serveur.id)
    assert [appel.kwargs["env"].get("ODOO_RPC_TRANSPORT") for appel in lancer.await_args_list] == [None, "xmlrpc"]
    for appel, enfant in zip(lancer.await_args_list, processus, strict=True):
        assert appel.kwargs["env"]["ODOO_YOLO"] == "read"
        assert appel.kwargs["env"]["ODOO_URL"] == REGLAGES["ODOO_URL"]
        enfant.wait.assert_awaited_once()
    assert not service._processes and not service._reader_tasks and not service._stderr_reader_tasks
    fiche = service.servers[serveur.id]
    assert "ODOO_RPC_TRANSPORT" not in fiche.env
    assert fiche.error == TRACE
    assert refus.value.detail == fiche.aide == AIDE_REDIRECTION
    assert "Garde ta clé" in fiche.aide and "administrateur" in fiche.aide
    assert all(mot not in fiche.aide for mot in ("303", "ODOO_URL", "redirected", "XML", "/en"))
