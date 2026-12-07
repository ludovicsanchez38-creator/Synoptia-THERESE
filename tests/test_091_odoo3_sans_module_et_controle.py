"""Lot odoo3 : Odoo sans le module « MCP Server », erreurs traduites, contrôle
de connexion à l'installation.

Essai du 07/12/2026 sur un Odoo 18 local (`/data/boucle-091-20261207/
essai-odoo-local/RENDU.md`) :
- sans le module (licence propriétaire), le préréglage ne démarrait pas ; le
  serveur 0.9.0 marche alors en mode `ODOO_YOLO`, qui demande en plus
  l'identifiant de connexion (`ODOO_USER`) ;
- l'écran recopiait la pile Python (« 404 NOT FOUND » sur
  `/mcp/xmlrpc/common`, « Authentication failed ») ;
- une adresse fausse affichait « Actif · 16 outils » : le serveur démarre
  quand même et n'échoue qu'au premier appel.
"""

import asyncio
import json
import sys

import pytest
from app.services import mcp_odoo, mcp_service
from app.services.encryption import decrypt_value, is_value_encrypted
from app.services.mcp_service import MCPServerStatus, MCPService
from httpx import AsyncClient

REGLAGES = {
    "ODOO_URL": "https://exemple.odoo.com",
    "ODOO_DB": "exemple-prod",
    "ODOO_API_KEY": "cle-de-test-0101",
}


@pytest.fixture
def service_isole(tmp_path, monkeypatch):
    service = MCPService(config_path=tmp_path / "mcp_servers.json")
    monkeypatch.setattr(mcp_service, "_mcp_service", service)
    monkeypatch.setattr(mcp_service, "resolve_mcp_command", lambda *_a, **_k: "/uv-fictif/uvx")

    async def demarrage_simule(self, server_id):
        return True

    monkeypatch.setattr(MCPService, "start_server", demarrage_simule)
    for nom in ("ODOO_URL", "ODOO_API_KEY", "ODOO_DB", "ODOO_LOCALE", "ODOO_USER", "ODOO_YOLO"):
        monkeypatch.delenv(nom, raising=False)
    return service


async def _odoo(client: AsyncClient) -> dict:
    presets = {p["id"]: p for p in (await client.get("/api/mcp/presets")).json()}
    return presets["odoo"]


# ---------------------------------------------------------------- le choix


@pytest.mark.asyncio
async def test_la_fenetre_propose_le_choix_avec_ou_sans_module(client: AsyncClient):
    odoo = await _odoo(client)
    variantes = {v["id"]: v for v in odoo["variantes"]}
    assert list(variantes) == ["avec_module", "sans_module"]
    avec, sans = variantes["avec_module"], variantes["sans_module"]
    assert avec["libelle"] == "Mon Odoo a le module « MCP Server »"
    assert sans["libelle"] == "Mon Odoo n'a pas ce module"
    # Avec le module : les réglages d'avant, inchangés.
    assert avec["env_required"] == odoo["env_required"] == ["ODOO_URL", "ODOO_DB", "ODOO_API_KEY"]
    assert avec["env_fixes"] == {}
    # Sans le module : l'identifiant en plus, la lecture seule imposée.
    assert sans["env_required"] == ["ODOO_URL", "ODOO_DB", "ODOO_USER", "ODOO_API_KEY"]
    assert sans["env_fixes"] == {"ODOO_YOLO": "read"}
    assert "lecture seule" in sans["explication"]
    assert "identifiant de connexion" in sans["prerequis"]


@pytest.mark.asyncio
async def test_les_droits_reels_sont_dits_avant_la_cle(client: AsyncClient):
    """Un utilisateur Ventes sans droit comptable lit des factures et
    l'agenda des autres (essai du 07/12, rejoué par Syn)."""
    odoo = await _odoo(client)
    for variante in odoo["variantes"]:
        droits = variante["droits"]
        assert "tout ce que cet utilisateur voit dans Odoo" in droits, variante["id"]
        assert "factures comprises selon ses droits" in droits, variante["id"]
        assert "utilisateur dédié" in droits, variante["id"]
    avec = odoo["variantes"][0]["droits"]
    assert "n'active dans le module que les données voulues" in avec


@pytest.mark.asyncio
async def test_sans_module_l_installation_range_l_identifiant_et_la_lecture_seule(
    client: AsyncClient, service_isole: MCPService
):
    reponse = await client.post(
        "/api/mcp/presets/odoo/install?variante=sans_module",
        json={**REGLAGES, "ODOO_USER": "charles.essai"},
    )
    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert set(corps["env"].values()) == {"••••"}
    serveur = service_isole.servers[corps["id"]]
    assert (serveur.command, serveur.args) == ("uvx", ["mcp-server-odoo==0.9.0"])
    assert set(serveur.env) == {*REGLAGES, "ODOO_USER", "ODOO_YOLO", "ODOO_LOCALE"}
    assert all(is_value_encrypted(v) for v in serveur.env.values())
    assert decrypt_value(serveur.env["ODOO_YOLO"]) == "read"
    assert decrypt_value(serveur.env["ODOO_USER"]) == "charles.essai"


@pytest.mark.asyncio
async def test_sans_module_l_identifiant_est_requis(client: AsyncClient, service_isole: MCPService):
    for valeur in (None, "", "  "):
        envoyes = dict(REGLAGES)
        if valeur is not None:
            envoyes["ODOO_USER"] = valeur
        reponse = await client.post("/api/mcp/presets/odoo/install?variante=sans_module", json=envoyes)
        assert reponse.status_code == 400, reponse.text
        assert "ODOO_USER" in reponse.text
    assert service_isole.servers == {}


@pytest.mark.asyncio
@pytest.mark.parametrize("variante", ["", "?variante=avec_module", "?variante=sans_module"])
@pytest.mark.parametrize(
    "interdite", [{"ODOO_YOLO": "true"}, {"ODOO_YOLO": "read"}, {"ODOO_MCP_ENABLE_METHOD_CALLS": "true"}]
)
async def test_le_mode_ne_se_regle_jamais_par_le_corps(
    client: AsyncClient, service_isole: MCPService, variante: str, interdite: dict
):
    """L'écriture sans module (`ODOO_YOLO=true`) ne passe jamais par le
    préréglage : seul le choix de la fenêtre fixe le mode."""
    reponse = await client.post(
        f"/api/mcp/presets/odoo/install{variante}",
        json={**REGLAGES, "ODOO_USER": "charles.essai", **interdite},
    )
    assert reponse.status_code == 422, reponse.text
    assert service_isole.servers == {}


@pytest.mark.asyncio
async def test_une_variante_inconnue_est_refusee(client: AsyncClient, service_isole: MCPService):
    reponse = await client.post("/api/mcp/presets/odoo/install?variante=ecriture", json=REGLAGES)
    assert reponse.status_code == 422
    reponse = await client.post("/api/mcp/presets/time/install?variante=sans_module", json={})
    assert reponse.status_code == 422
    assert service_isole.servers == {}


@pytest.mark.asyncio
async def test_sans_module_le_risque_affiche_ne_promet_pas_l_ecriture():
    """Vu dans l'interface du banc : la phrase de risque disait « créer,
    modifier et supprimer » juste au-dessus de « lecture seule »."""
    from app.routers.mcp import PRESET_SERVERS

    odoo = next(p for p in PRESET_SERVERS if p["id"] == "odoo")
    sans = next(v for v in odoo["variantes"] if v["id"] == "sans_module")
    assert "créer" not in sans["risk_warning"] and "supprimer" not in sans["risk_warning"]
    assert "Peut lire" in sans["risk_warning"] and "factures" in sans["risk_warning"]
    assert "ton accord avant chaque appel" in sans["risk_warning"]
    # Le préréglage garde le risque le plus haut pour la confirmation P-106,
    # lue avant le choix.
    assert "supprimer" in odoo["risk_warning"]


@pytest.mark.asyncio
async def test_sans_variante_le_prereglage_reste_celui_d_avant(
    client: AsyncClient, service_isole: MCPService
):
    reponse = await client.post("/api/mcp/presets/odoo/install", json=REGLAGES)
    assert reponse.status_code == 200, reponse.text
    serveur = service_isole.servers[reponse.json()["id"]]
    assert "ODOO_YOLO" not in serveur.env and "ODOO_USER" not in serveur.env


# ---------------------------------------------------------------- les erreurs

TRACE_404 = (
    "Le serveur s'est arrêté avant de répondre (initialize, code 1) : raise OdooConnectionError("
    'f"Connection test failed: {e}") from e | mcp_server_odoo.odoo_errors.OdooConnectionError: '
    "Connection test failed: <ProtocolError for 127.0.0.1:18069/mcp/xmlrpc/common: 404 NOT FOUND>"
)
TRACE_AUTH = (
    "… Authentication failed: API key (YOLO mode) authentication failed "
    "(YOLO mode - ensure Odoo credentials are correct) …"
)


def test_le_404_du_module_dit_les_deux_causes_et_propose_le_mode_sans_module():
    aide = mcp_odoo.traduire_erreur_odoo(TRACE_404, sans_module=False)
    assert "module" in aide and "« MCP Server »" in aide
    assert "Deux causes possibles" in aide and "la clé" in aide
    assert "« Mon Odoo n'a pas ce module »" in aide
    assert "404" not in aide and "Error" not in aide


def test_un_refus_d_identifiants_est_dit_sans_trace():
    sans = mcp_odoo.traduire_erreur_odoo(TRACE_AUTH, sans_module=True)
    assert "la clé API, l'identifiant de connexion ou le nom de la base" in sans
    avec = mcp_odoo.traduire_erreur_odoo("Authentication failed", sans_module=False)
    assert "« MCP User »" in avec and "nom de la base" in avec
    assert "Authentication" not in sans + avec


@pytest.mark.parametrize(
    "trace",
    [
        "Cannot connect to Odoo server (next attempt in 1s)",
        "Cannot connect to Odoo: the host name does not resolve (next attempt in 1s)",
    ],
)
def test_une_adresse_injoignable_est_dite(trace):
    assert mcp_odoo.traduire_erreur_odoo(trace, sans_module=True) == mcp_odoo.AIDE_ADRESSE


def test_l_identifiant_manquant_est_dit():
    trace = "XML-RPC needs ODOO_USER with the API key. Set ODOO_USER, or connect to Odoo 19 or later."
    assert "identifiant de connexion" in mcp_odoo.traduire_erreur_odoo(trace, sans_module=True)


def test_le_serveur_odoo_est_reconnu_epingle_ou_non():
    assert mcp_odoo.est_serveur_odoo(["mcp-server-odoo==0.9.0"])
    assert mcp_odoo.est_serveur_odoo(["mcp-server-odoo"])
    assert not mcp_odoo.est_serveur_odoo(["mcp-server-time"])
    assert not mcp_odoo.est_serveur_odoo([])


# ------------------------------------------------- le contrôle à l'installation

# Réponse réelle de `get_current_context` (Odoo 18 d'essai, 07/12/2026).
CONTEXTE = {
    "user_name": "Charles Essai",
    "login": "charles.essai",
    "timezone": "Europe/Paris",
    "company_id": 1,
    "company_name": "YourCompany",
    "allowed_companies": None,
}

_FAUX_SERVEUR = r"""
import json, os, sys
mode = os.environ.get("FAUX_MODE", "ok")
journal = os.environ["FAUX_JOURNAL"]
for ligne in sys.stdin:
    msg = json.loads(ligne)
    if "id" not in msg:
        continue
    with open(journal, "a") as f:
        f.write(json.dumps({"method": msg["method"], "params": msg.get("params")}) + "\n")
    if msg["method"] == "initialize":
        res = {"protocolVersion": "2024-11-05", "capabilities": {"tools": {}}, "serverInfo": {"name": "faux"}}
    elif msg["method"] == "tools/list":
        res = {"tools": [{"name": "get_current_context", "inputSchema": {}},
                         {"name": "search_records", "inputSchema": {}}]}
    elif msg["method"] == "tools/call" and mode == "ok":
        ctx = json.loads(os.environ["FAUX_CONTEXTE"])
        res = {"content": [{"type": "text", "text": json.dumps(ctx)}], "isError": False,
               "structuredContent": ctx}
    elif msg["method"] == "tools/call":
        res = {"content": [{"type": "text", "text": "Cannot connect to Odoo server (next attempt in 1s)"}],
               "isError": True}
    else:
        res = {}
    sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": msg["id"], "result": res}) + "\n")
    sys.stdout.flush()
"""


async def _demarrer(tmp_path, monkeypatch, args_en_plus, mode):
    monkeypatch.setattr("app.services.mcp_service.validate_mcp_command", lambda *a, **k: None)
    journal = tmp_path / "appels.jsonl"
    service = MCPService(config_path=tmp_path / "mcp_servers.json")
    serveur = service.add_server(
        name="Odoo",
        command=sys.executable,
        args=["-c", _FAUX_SERVEUR, *args_en_plus],
        env={
            "FAUX_MODE": mode,
            "FAUX_JOURNAL": str(journal),
            "FAUX_CONTEXTE": json.dumps(CONTEXTE),
            "ODOO_YOLO": "read",
        },
    )
    try:
        demarre = await asyncio.wait_for(service.start_server(serveur.id), timeout=30)
        etat = service.servers[serveur.id].to_dict()
    finally:
        await service.shutdown()
    appels = [json.loads(ligne) for ligne in journal.read_text(encoding="utf-8").splitlines()] if journal.exists() else []
    return demarre, etat, appels


@pytest.mark.asyncio
async def test_une_adresse_fausse_ne_passe_plus_pour_active(tmp_path, monkeypatch):
    demarre, etat, appels = await _demarrer(tmp_path, monkeypatch, ["mcp-server-odoo==0.9.0"], "injoignable")
    assert demarre is False
    assert etat["status"] == MCPServerStatus.ERROR.value
    assert "Cannot connect to Odoo server" in etat["error"]
    assert etat["aide"] == mcp_odoo.AIDE_ADRESSE
    assert etat["connecte_en_tant_que"] is None
    assert [a["params"] for a in appels if a["method"] == "tools/call"] == [
        {"name": "get_current_context", "arguments": {}}
    ]


@pytest.mark.asyncio
async def test_une_connexion_reussie_dit_sous_qui(tmp_path, monkeypatch):
    demarre, etat, appels = await _demarrer(tmp_path, monkeypatch, ["mcp-server-odoo==0.9.0"], "ok")
    assert demarre is True
    assert etat["status"] == MCPServerStatus.RUNNING.value
    assert etat["connecte_en_tant_que"] == "Charles Essai (charles.essai)"
    assert etat["error"] is None and etat["aide"] is None
    # Un seul appel, l'outil de contexte : aucune donnée métier lue.
    assert [a["params"]["name"] for a in appels if a["method"] == "tools/call"] == ["get_current_context"]


@pytest.mark.asyncio
async def test_les_autres_connecteurs_ne_sont_pas_controles(tmp_path, monkeypatch):
    demarre, etat, appels = await _demarrer(tmp_path, monkeypatch, ["mcp-server-time"], "injoignable")
    assert demarre is True
    assert etat["status"] == MCPServerStatus.RUNNING.value
    assert [a for a in appels if a["method"] == "tools/call"] == []
    assert etat["connecte_en_tant_que"] is None


def test_le_guide_dit_le_choix_sans_module_et_le_controle():
    from pathlib import Path

    guide = (Path(__file__).resolve().parents[1] / "docs" / "USER_GUIDE_ALPHA.md").read_text(
        encoding="utf-8"
    )
    section = guide.split("### 10. Connecteurs", 1)[1].split("\n### ", 1)[0]
    for attendu in ("**Mon Odoo n’a pas ce module**", "identifiant de connexion", "lecture seule",
                    "factures comprises selon ses droits", "utilisateur dédié",
                    "**Connecté en tant que**", "**Détail technique**"):
        assert attendu in section, attendu


def test_lire_controle_tient_un_texte_sans_contenu_structure():
    reussi, qui, trace = mcp_odoo.lire_controle(
        {"content": [{"type": "text", "text": json.dumps({"login": "admin"})}], "isError": False}
    )
    assert (reussi, qui, trace) == (True, "admin", None)
    reussi, qui, trace = mcp_odoo.lire_controle({"content": [], "isError": True})
    assert reussi is False and trace
