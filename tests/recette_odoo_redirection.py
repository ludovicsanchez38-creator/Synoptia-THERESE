"""Recette explicite avec le vrai serveur MCP, sans téléchargement.

MCP_ODOO_PYTHON doit pointer vers un Python avec mcp-server-odoo 0.9.0.
MCP_ODOO_SRC permet de privilégier une copie des sources de cette version.
RECETTE_ODOO_PORT choisit le port local (8307 par défaut, le suivant sert de cible étrangère).
Lancer pytest tests/recette_odoo_redirection.py -s. Seul Odoo est simulé.
"""

import asyncio
import json
import os
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from xmlrpc.client import dumps, loads

import pytest
from app.routers.mcp import install_preset
from app.services import mcp_service
from app.services.mcp_service import MCPService

PORT = int(os.environ.get("RECETTE_ODOO_PORT", "8307"))
ADRESSE = f"http://127.0.0.1:{PORT}"
COMPTE = {"name": "Essai", "login": "test", "company_id": [1, "Exemple"], "company_ids": [1]}


@pytest.fixture
def site():
    appels = []

    class Odoo(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            appels.append((self.path, self.headers.get("User-Agent"), "Authorization" in self.headers))
            if self.path != "/web/version":
                self.send_error(404)
                return
            self.send_response(self.server.code)
            if self.server.code == 303:
                self.send_header("Location", self.server.cible)
            self.end_headers()
            if self.server.code == 200:
                self.wfile.write(b'{"version":"19.0"}')

        def do_POST(self):
            corps = self.rfile.read(int(self.headers["Content-Length"]))
            if self.path.startswith("/json/2/"):
                appels.append((self.path,))
                if self.server.rediriger_auth:
                    self.send_response(303)
                    self.send_header("Location", self.server.cible)
                    self.end_headers()
                    return
                self.send_response(200)
                self.end_headers()
                self.wfile.write(json.dumps({"uid": 1} if self.path.endswith("/context_get") else [COMPTE]).encode())
                return
            params, methode = loads(corps)
            appels.append((self.path, methode))
            if self.path == "/xmlrpc/2/common" and methode == "version":
                resultat = {"server_version": "18.0"}
            elif self.path == "/xmlrpc/2/common" and methode == "authenticate":
                resultat = 1 if params[:3] == ("essai", "test", "factice") else False
            elif self.path == "/xmlrpc/2/object" and methode == "execute_kw" and params[3:5] == ("res.users", "read"):
                resultat = [COMPTE]
            else:
                self.send_error(404)
                return
            self.send_response(200)
            self.end_headers()
            self.wfile.write(dumps((resultat,), methodresponse=True).encode())

    with HTTPServer(("127.0.0.1", PORT), Odoo) as serveur:
        serveur.code = 303
        serveur.rediriger_auth = False
        serveur.cible = "/en/web/version"
        serveur.appels = appels
        fil = threading.Thread(target=serveur.serve_forever, kwargs={"poll_interval": 0.05})
        fil.start()
        print(f"HTTP 127.0.0.1:{PORT} PID {os.getpid()}")
        try:
            yield serveur
        finally:
            serveur.shutdown()
            fil.join()
            print("Requêtes", appels)


@pytest.fixture
async def connecteur(tmp_path, monkeypatch, site):
    """Remplace uniquement le lanceur uvx par le Python local du paquet."""
    python = os.environ["MCP_ODOO_PYTHON"]
    creer = asyncio.create_subprocess_exec
    transports = []

    async def lancer(commande, *args, env, **options):
        assert commande == "uvx" and args == ("mcp-server-odoo==0.9.0",)
        transports.append(env.get("ODOO_RPC_TRANSPORT", "auto"))
        if source := os.environ.get("MCP_ODOO_SRC"):
            env["PYTHONPATH"] = source
        processus = await creer(
            python, "-B", "-m", "mcp_server_odoo", env=env, cwd=tmp_path, **options,
        )
        print(f"MCP PID {processus.pid}, transport {transports[-1]}")
        return processus

    service = MCPService(config_path=tmp_path / "mcp_servers.json")
    monkeypatch.setattr(mcp_service, "_mcp_service", service)
    monkeypatch.setattr(mcp_service, "resolve_mcp_command", lambda *a, **k: "uvx")
    monkeypatch.setattr(asyncio, "create_subprocess_exec", lancer)

    async def installer(variante="sans_module", **options):
        variables = {
            "ODOO_URL": ADRESSE,
            "ODOO_DB": "essai",
            "ODOO_API_KEY": "factice",
            **options,
        }
        if variante == "sans_module":
            variables["ODOO_USER"] = "test"
        return await install_preset("odoo", variables, variante=variante)

    try:
        yield installer, service, transports
    finally:
        await service.shutdown()
        assert not service._processes


@pytest.mark.parametrize("cible", ["/en/web/version", f"{ADRESSE}/en/web/version"])
async def test_redirection_de_langue(site, connecteur, cible):
    site.cible = cible
    installer, service, transports = connecteur
    etat = await installer()
    assert transports == ["auto", "xmlrpc"]
    assert etat.status == "running" and etat.connecte_en_tant_que == "Essai (test)"
    assert etat.error is None and etat.aide is None
    assert "ODOO_RPC_TRANSPORT" not in service.servers[etat.id].env
    assert site.appels[:3] == [
        ("/web/version", None, False),
        ("/xmlrpc/2/common", "version"),
        ("/xmlrpc/2/common", "authenticate"),
    ]
    assert site.appels[3:] and set(site.appels[3:]) == {("/xmlrpc/2/object", "execute_kw")}
    await service.stop_server(etat.id)
    assert await service.start_server(etat.id)
    assert transports == ["auto", "xmlrpc"] * 2


@pytest.mark.parametrize("code", [404, 200])
async def test_negociation_normale(site, connecteur, code):
    site.code = code
    installer, _, transports = connecteur
    etat = await installer()
    assert transports == ["auto"]
    assert etat.status == "running" and etat.connecte_en_tant_que == "Essai (test)"
    assert site.appels[1][0] == ("/xmlrpc/2/common" if code == 404 else "/json/2/res.users/context_get")


async def test_autre_origine(site, connecteur):
    site.cible = f"http://127.0.0.1:{PORT + 1}/en/web/version"
    installer, _, transports = connecteur
    etat = await installer()
    assert transports == ["auto"]
    assert site.appels == [("/web/version", None, False)]
    assert etat.status == "error" and "HTTP 303" in etat.error
    assert "adresse" in etat.aide and "clé" in etat.aide


async def test_refus_apres_repli(site, connecteur):
    installer, _, transports = connecteur
    etat = await installer(ODOO_API_KEY="refusee")
    assert transports == ["auto", "xmlrpc"]
    assert etat.status == "error" and "refusé la connexion" in etat.aide
    assert site.appels[-1] == ("/xmlrpc/2/common", "authenticate")


async def test_avec_module_ne_sonde_pas_la_version_web(site, connecteur):
    installer, _, transports = connecteur
    etat = await installer(variante="avec_module")
    assert transports == ["auto"]
    assert site.appels == [("/mcp/xmlrpc/common", "version")]
    assert etat.status == "error" and "MCP Server" in etat.aide


async def test_transport_explicite_respecte(site, connecteur):
    installer, _, transports = connecteur
    etat = await installer(ODOO_RPC_TRANSPORT="json2")
    assert transports == ["json2"] and etat.status == "error"
    assert site.appels == [("/web/version", None, False)]
    assert "Garde ta clé" in etat.aide


async def test_pas_de_seconde_authentification_sur_un_303_json2(site, connecteur):
    site.code = 200
    site.rediriger_auth = True
    installer, _, transports = connecteur
    etat = await installer()
    assert transports == ["auto"] and etat.status == "error"
    assert site.appels == [("/web/version", None, False), ("/json/2/res.users/context_get",)]
