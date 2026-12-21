"""
THÉRÈSE v2 - MCP Router

API endpoints for managing MCP servers and tools.
"""

import asyncio
import logging
from pathlib import Path
from typing import Any, Literal, cast

from app.models.schemas_mcp import (
    MCPServerCreate,
    MCPServerResponse,
    MCPServerUpdate,
    MCPToolCall,
    MCPToolResponse,
    ToolCallResultResponse,
    verifier_noms_de_variables,
)
from app.services.mcp_service import MCPServerStatus, get_mcp_service
from fastapi import APIRouter, HTTPException

logger = logging.getLogger(__name__)

router = APIRouter()


# ============================================================
# Endpoints
# ============================================================


@router.get("/servers")
async def list_servers() -> list[MCPServerResponse]:
    """List all configured MCP servers."""
    service = get_mcp_service()
    servers = service.list_servers()
    return [MCPServerResponse(**s) for s in servers]


@router.post("/servers")
async def create_server(request: MCPServerCreate) -> MCPServerResponse:
    """Add a new MCP server configuration."""
    from app.services.encryption import encrypt_value, is_value_encrypted

    service = get_mcp_service()

    # Chiffrer les env vars (Phase 5 - MCP Security)
    encrypted_env = {}
    for key, value in request.env.items():
        if not is_value_encrypted(value):
            encrypted_env[key] = encrypt_value(value)
        else:
            encrypted_env[key] = value

    # Test global : un doublon de commande levait un ValueError non capturé -> 500
    # opaque. On le traduit en 409 explicite.
    try:
        server = service.add_server(
            name=request.name,
            command=request.command,
            args=request.args,
            env=encrypted_env,
            enabled=request.enabled,
        )
    except ValueError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e

    # Auto-start if enabled : borné par un timeout pour ne pas GELER la requête
    # (spawn npx pouvant bloquer plusieurs dizaines de secondes). Le serveur est
    # créé même si le démarrage traîne (il pourra être démarré ensuite).
    if request.enabled:
        try:
            success = await asyncio.wait_for(service.start_server(server.id), timeout=8)
            if not success:
                logger.warning("Serveur %s cree mais demarrage echoue", server.name)
        except asyncio.TimeoutError:
            logger.warning("Serveur %s cree, demarrage non confirme (timeout 8s)", server.name)
        except Exception as e:
            logger.warning("Serveur %s cree, demarrage en erreur : %s", server.name, e)

    return MCPServerResponse(**server.to_dict())


@router.get("/servers/{server_id}")
async def get_server(server_id: str) -> MCPServerResponse:
    """Get a specific MCP server."""
    service = get_mcp_service()

    if server_id not in service.servers:
        raise HTTPException(status_code=404, detail="Server not found")

    return MCPServerResponse(**service.servers[server_id].to_dict())


@router.put("/servers/{server_id}")
async def update_server(server_id: str, request: MCPServerUpdate) -> MCPServerResponse:
    """Update an MCP server configuration."""
    from app.services.encryption import encrypt_value, is_value_encrypted

    service = get_mcp_service()

    if server_id not in service.servers:
        raise HTTPException(status_code=404, detail="Server not found")

    server = service.servers[server_id]
    was_running = server.status == MCPServerStatus.RUNNING

    # Update fields
    if request.name is not None:
        server.name = request.name
    if request.command is not None:
        server.command = request.command
    if request.args is not None:
        server.args = request.args
    if request.env is not None:
        # Chiffrer les env vars (Phase 5 - MCP Security)
        encrypted_env = {}
        for key, value in request.env.items():
            if not is_value_encrypted(value):
                encrypted_env[key] = encrypt_value(value)
            else:
                encrypted_env[key] = value
        server.env = encrypted_env
    if request.enabled is not None:
        server.enabled = request.enabled

    # Restart if running and config changed
    if was_running and (request.command is not None or request.args is not None or request.env is not None):
        await service.stop_server(server_id)
        await service.start_server(server_id)
    elif request.enabled is True and not was_running:
        await service.start_server(server_id)
    elif request.enabled is False and was_running:
        await service.stop_server(server_id)

    await service._save_config()

    return MCPServerResponse(**server.to_dict())


@router.delete("/servers/{server_id}")
async def delete_server(server_id: str):
    """Remove an MCP server."""
    service = get_mcp_service()

    if server_id not in service.servers:
        raise HTTPException(status_code=404, detail="Server not found")

    await service.remove_server(server_id)

    return {"deleted": True, "server_id": server_id}


@router.post("/servers/{server_id}/start")
async def start_server(server_id: str) -> MCPServerResponse:
    """Start an MCP server."""
    service = get_mcp_service()

    if server_id not in service.servers:
        raise HTTPException(status_code=404, detail="Server not found")

    success = await service.start_server(server_id)
    server = service.servers.get(server_id)
    if server is None:
        raise HTTPException(status_code=404, detail="Server not found")
    if not success and server.status != MCPServerStatus.STOPPED:
        raise HTTPException(
            status_code=500,
            detail=server.aide or f"Failed to start server: {server.error}"
        )

    return MCPServerResponse(**server.to_dict())


@router.post("/servers/{server_id}/stop")
async def stop_server(server_id: str) -> MCPServerResponse:
    """Stop an MCP server."""
    service = get_mcp_service()

    if server_id not in service.servers:
        raise HTTPException(status_code=404, detail="Server not found")

    await service.stop_server(server_id)

    return MCPServerResponse(**service.servers[server_id].to_dict())


@router.post("/servers/{server_id}/restart")
async def restart_server(server_id: str) -> MCPServerResponse:
    """Restart an MCP server."""
    service = get_mcp_service()

    if server_id not in service.servers:
        raise HTTPException(status_code=404, detail="Server not found")

    await service.stop_server(server_id)
    await service.start_server(server_id)

    return MCPServerResponse(**service.servers[server_id].to_dict())


@router.get("/tools")
async def list_tools() -> list[MCPToolResponse]:
    """List all available tools from all running servers."""
    service = get_mcp_service()
    tools = service.get_all_tools()

    return [
        MCPToolResponse(
            name=t.name,
            description=t.description,
            input_schema=t.input_schema,
            server_id=t.server_id,
            server_name=service.servers[t.server_id].name if t.server_id in service.servers else "unknown",
        )
        for t in tools
    ]


@router.get("/tools/llm-format")
async def get_tools_for_llm():
    """Get tools formatted for LLM function calling."""
    service = get_mcp_service()
    return service.get_tools_for_llm()


@router.post("/tools/call")
async def call_tool(request: MCPToolCall) -> ToolCallResultResponse:
    """
    Execute a tool call.

    Désambiguïsation du serveur, par ordre de priorité :
    - server_id explicite dans le corps (lève si le serveur est inconnu ou si
      l'outil n'existe pas sur CE serveur) ;
    - nom qualifié "server_id__tool_name" ;
    - sinon recherche linéaire dans tous les serveurs (premier trouvé).
    """
    service = get_mcp_service()

    if request.server_id:
        # Serveur explicite : on ne tombe plus sur le premier homonyme trouvé.
        if request.server_id not in service.servers:
            raise HTTPException(status_code=404, detail=f"Serveur MCP introuvable: {request.server_id}")

        server = service.servers[request.server_id]
        tool = next((t for t in server.tools if t.name == request.tool_name), None)
        if not tool:
            raise HTTPException(
                status_code=404,
                detail=f"Outil '{request.tool_name}' absent du serveur '{request.server_id}'",
            )

        result = await service.call_tool(request.server_id, request.tool_name, request.arguments)
    elif "__" in request.tool_name:
        # Qualified name
        result = await service.execute_tool_call(request.tool_name, request.arguments)
    else:
        # Search for tool in all servers
        tool = None
        for t in service.get_all_tools():
            if t.name == request.tool_name:
                tool = t
                break

        if not tool:
            raise HTTPException(status_code=404, detail=f"Tool not found: {request.tool_name}")

        result = await service.call_tool(tool.server_id, tool.name, request.arguments)

    return ToolCallResultResponse(
        tool_name=result.tool_name,
        server_id=result.server_id,
        success=result.success,
        result=result.result,
        error=result.error,
        execution_time_ms=result.execution_time_ms,
    )


@router.get("/status")
async def get_status():
    """Get overall MCP service status."""
    service = get_mcp_service()

    servers = list(service.servers.values())
    running = [s for s in servers if s.status == MCPServerStatus.RUNNING]
    tools = service.get_all_tools()

    return {
        "total_servers": len(servers),
        "running_servers": len(running),
        "total_tools": len(tools),
        "servers": {
            s.id: {
                "name": s.name,
                "status": s.status.value,
                "tools_count": len(s.tools),
            }
            for s in servers
        },
    }


# ============================================================
# Preset MCP Servers
# ============================================================


# Versions npm vérifiées sur le registre public le 30/11/2026.
# Un préréglage npx n'entre ici que si son exécutable existe à la version indiquée.
FICHIERS_COMMANDE = "npx"
FICHIERS_ARGUMENTS = ("-y", "@modelcontextprotocol/server-filesystem@2.4.1")

PRESET_SERVERS = [
    # ============================================================
    # Essentiels - Sans API Key
    # ============================================================
    {
        "id": "filesystem",
        "name": "Filesystem",
        "description": "Lecture, écriture, copie de fichiers locaux",
        "category": "essentiels",
        "risk_level": "medium",
        "risk_warning": "Peut lire et modifier tous les fichiers du dossier de travail",
        "command": FICHIERS_COMMANDE,
        "args": [*FICHIERS_ARGUMENTS, "{WORKING_DIRECTORY}"],
    },
    {
        "id": "fetch",
        "name": "Fetch",
        "description": "Récupère le contenu d'URLs (HTTP GET)",
        "category": "essentiels",
        # B-1473 : serveur officiel en Python ; le paquet npm n'existe pas.
        "command": "uvx",
        "args": ["mcp-server-fetch"],
    },
    {
        "id": "time",
        "name": "Time",
        "description": "Conversions timezone, dates, horloge mondiale",
        "category": "essentiels",
        "command": "uvx",
        "args": ["mcp-server-time"],
    },

    # ============================================================
    # Productivite
    # ============================================================
    {
        "id": "todoist",
        "name": "Todoist",
        "description": "Gestion de tâches, projets, deadlines",
        "category": "productivite",
        "popular": True,
        "url": "https://todoist.com",
        "command": "npx",
        "args": ["-y", "todoist-mcp-server@1.0.7"],
        "env_required": ["TODOIST_API_KEY"],
    },
    {
        "id": "trello",
        "name": "Trello",
        "description": "Tableaux Kanban, cartes, listes, checklists",
        "category": "productivite",
        "url": "https://trello.com",
        "command": "npx",
        "args": ["-y", "trello-mcp-server@0.0.4"],
        "env_required": ["TRELLO_API_KEY", "TRELLO_TOKEN"],
    },

    # ============================================================
    # Recherche
    # ============================================================
    {
        "id": "brave-search",
        "name": "Brave Search",
        "description": "Recherche web avancée (web, local, images, news)",
        "category": "recherche",
        "popular": True,
        "url": "https://brave.com/search/api/",
        "command": "npx",
        "args": ["-y", "@modelcontextprotocol/server-brave-search@0.6.2"],
        "env_required": ["BRAVE_API_KEY"],
    },
    {
        "id": "perplexity",
        "name": "Perplexity",
        "description": "Recherche web augmentée par l'IA, avec sources",
        "category": "recherche",
        "url": "https://perplexity.ai",
        "command": "npx",
        "args": ["-y", "@jschuller/perplexity-mcp@3.0.0"],
        "env_required": ["PERPLEXITY_API_KEY"],
    },

    # ============================================================
    # CRM & Ventes
    # ============================================================
    {
        "id": "hubspot",
        "name": "HubSpot CRM",
        "description": "CRM gratuit - contacts, deals, tâches, pipeline",
        "category": "crm",
        "popular": True,
        "url": "https://hubspot.com",
        "command": "npx",
        "args": ["-y", "@hubspot/mcp-server@0.4.0"],
        "env_required": ["HUBSPOT_ACCESS_TOKEN"],
    },
    {
        "id": "pipedrive",
        "name": "Pipedrive",
        "description": "CRM ventes - deals, contacts, activités, pipeline",
        "category": "crm",
        "url": "https://pipedrive.com",
        "command": "npx",
        "args": ["-y", "@iamsamuelfraga/mcp-pipedrive@2.3.0"],
        "env_required": ["PIPEDRIVE_API_TOKEN"],
    },
    {
        # 0.91, point 17 quater (Hydro Group) : le serveur MCP Odoo que le
        # client fait déjà lancer par un autre agent, `uvx mcp-server-odoo`,
        # réglé par variables. Les droits sont ceux de l'utilisateur Odoo qui
        # possède la clé ; chaque appel d'outil reste soumis à confirmation
        # (tool_confirmations.requires_confirmation : un outil MCP est sortant).
        "id": "odoo",
        "name": "Odoo",
        "description": "Ton ERP Odoo : contacts, ventes, achats, stocks, selon les droits de ta clé API",
        "category": "crm",
        "url": "https://www.odoo.com",
        "risk_level": "high",
        # Lot odoo2 : texte et prérequis lus dans le README de mcp-server-odoo
        # 0.9.0 (outils `delete_record`, `read_attachment`, `upload_attachment` ;
        # « Setting up Odoo » ; « Troubleshooting »).
        "risk_warning": (
            "Peut lire, créer, modifier et supprimer des données de ton Odoo "
            "(clients, devis, factures, stocks), pièces jointes comprises, dans la "
            "limite de ce que le module MCP Server autorise et des droits de "
            "l'utilisateur à qui appartient la clé API. "
            "THÉRÈSE te demandera ton accord avant chaque appel."
        ),
        "prerequis": (
            "Avant de coller ta clé : ton Odoo (version 16 ou plus) doit avoir le module "
            "« MCP Server » installé, les données à partager activées dans ses réglages "
            "(rubrique MCP Server), et l'utilisateur de la clé dans le groupe « MCP User ». "
            "Ton administrateur Odoo peut le vérifier."
        ),
        "aide_demarrage": (
            "THÉRÈSE n'a pas pu ouvrir ton Odoo. Vérifie avec ton administrateur que le "
            "module « MCP Server » est installé et que l'utilisateur de la clé est dans le "
            "groupe « MCP User », puis le nom de la base et la clé (sur Odoo 20, la clé "
            "doit avoir la portée « rpc »)."
        ),
        "command": "uvx",
        # Version épinglée comme les préréglages npx : lue sur PyPI, essayée
        # par `uvx mcp-server-odoo==0.9.0 --version` (« odoo-mcp-server v0.9.0 »).
        "args": ["mcp-server-odoo==0.9.0"],
        # L'ordre du mail au client : l'adresse, le nom de la base, la clé.
        # ODOO_DB reste requis : le README le dit facultatif (détecté seul),
        # mais requis dès que la liste des bases est fermée ; le rendre
        # facultatif demanderait un champ facultatif dans la fenêtre.
        "env_required": ["ODOO_URL", "ODOO_DB", "ODOO_API_KEY"],
        # Réponses du serveur en français ; une valeur envoyée la remplace.
        "env_defaults": {"ODOO_LOCALE": "fr_FR"},
        # Lot odoo3 : le mode du serveur ne se règle que par le choix de la
        # fenêtre. Une valeur envoyée par le corps est refusée, pour que
        # l'écriture sans module (`ODOO_YOLO=true`, « never in production »)
        # ne passe jamais par le préréglage.
        "env_refusees": ["ODOO_YOLO", "ODOO_MCP_ENABLE_METHOD_CALLS"],
        # Lot odoo3 : un choix dans la fenêtre. Sans le module « MCP Server »
        # (licence propriétaire, souvent absent), le serveur 0.9.0 ne marche
        # qu'en mode `ODOO_YOLO`, qui demande en plus l'identifiant de
        # connexion (README : « In YOLO mode over XML-RPC, ODOO_USER is
        # required even when using an API key »). Le préréglage n'en ouvre
        # que la lecture seule.
        "variantes": [
            {
                "id": "avec_module",
                "libelle": "Mon Odoo a le module « MCP Server »",
                "env_required": ["ODOO_URL", "ODOO_DB", "ODOO_API_KEY"],
                "env_fixes": {},
                "prerequis": (
                    "Avant de coller ta clé : ton Odoo (version 16 ou plus) doit avoir le module "
                    "« MCP Server » installé, les données à partager activées dans ses réglages "
                    "(rubrique MCP Server), et l'utilisateur de la clé dans le groupe « MCP User ». "
                    "Ton administrateur Odoo peut le vérifier."
                ),
                "droits": (
                    "THÉRÈSE verra tout ce que cet utilisateur voit dans Odoo parmi les données "
                    "activées dans le module, factures comprises selon ses droits. Pour limiter, "
                    "crée-lui un utilisateur dédié, ou n'active dans le module que les données voulues."
                ),
            },
            {
                "id": "sans_module",
                "libelle": "Mon Odoo n'a pas ce module",
                "explication": (
                    "THÉRÈSE se connecte alors en lecture seule : elle peut lire ton Odoo, "
                    "mais ni créer, ni modifier, ni supprimer."
                ),
                # Le risque affiché dans la fenêtre suit le choix ; la
                # confirmation P-106, lue avant, garde le risque du préréglage.
                "risk_warning": (
                    "Peut lire les données de ton Odoo (clients, devis, factures, agenda), "
                    "pièces jointes comprises, avec les droits de l'utilisateur à qui "
                    "appartient la clé API. THÉRÈSE te demandera ton accord avant chaque appel."
                ),
                "env_required": ["ODOO_URL", "ODOO_DB", "ODOO_USER", "ODOO_API_KEY"],
                "env_fixes": {"ODOO_YOLO": "read"},
                "prerequis": (
                    "Avant de coller ta clé : il te faut aussi l'identifiant de connexion de "
                    "l'utilisateur à qui appartient la clé."
                ),
                "droits": (
                    "THÉRÈSE verra tout ce que cet utilisateur voit dans Odoo, factures comprises "
                    "selon ses droits : un vendeur sans droit comptable peut déjà lire des factures "
                    "et l'agenda de ses collègues. Pour limiter, crée un utilisateur dédié aux "
                    "droits réduits."
                ),
            },
        ],
    },

    # ============================================================
    # Finance
    # ============================================================
    {
        "id": "stripe",
        "name": "Stripe",
        "description": "Paiements, clients, factures, liens de paiement",
        "category": "finance",
        "popular": True,
        "url": "https://stripe.com",
        "risk_level": "high",
        "risk_warning": "Accès aux paiements et données financières. Peut créer des factures et des liens de paiement.",
        "command": "npx",
        "args": ["-y", "@stripe/mcp@0.3.4", "--tools=all"],
        "env_required": ["STRIPE_API_KEY"],
    },

    # ============================================================
    # Communication
    # ============================================================
    {
        "id": "whatsapp-business",
        "name": "WhatsApp Business",
        "description": "Messages, templates, contacts WhatsApp Business",
        "category": "communication",
        "url": "https://business.whatsapp.com",
        "risk_level": "medium",
        "risk_warning": "Peut envoyer des messages WhatsApp en ton nom",
        "command": "npx",
        "args": ["-y", "whatsapp-business-mcp-server@1.1.0"],
        "env_required": ["WHATSAPP_API_TOKEN", "WHATSAPP_PHONE_NUMBER_ID", "WHATSAPP_BUSINESS_ACCOUNT_ID"],
    },

    # ============================================================
    # Avance - masques par defaut
    # ============================================================
    {
        "id": "sequential-thinking",
        "name": "Sequential Thinking",
        "description": "Raisonnement structuré, étape par étape",
        "category": "avance",
        "command": "npx",
        "args": ["-y", "@modelcontextprotocol/server-sequential-thinking@2.2.0"],
    },
    {
        "id": "slack",
        "name": "Slack",
        "description": "Envoyer des messages, lire des channels",
        "category": "avance",
        "command": "npx",
        "args": ["-y", "@modelcontextprotocol/server-slack@2025.4.25"],
        "env_required": ["SLACK_BOT_TOKEN"],
    },
    {
        "id": "playwright",
        "name": "Playwright",
        "description": "Automatisation navigateur web (formulaires, extraction)",
        "category": "avance",
        "risk_level": "high",
        "risk_warning": "Peut exécuter des actions dans un navigateur (cliquer, remplir des formulaires, télécharger)",
        "command": "npx",
        "args": ["-y", "@playwright/mcp@0.0.86", "--headless"],
    },
]


def _verifier_dossier_signale(argument: str, contenu: str) -> str | None:
    titre, _, lignes = contenu.partition("\n")
    if titre != "Allowed directories:" or not lignes:
        return None

    dossier = Path(argument)
    if not dossier.is_absolute():
        return None
    resolu = dossier.resolve(strict=True)
    # Filesystem peut annoncer les deux chemins si le dossier passe par un lien.
    signales = set(lignes.split("\n"))
    if str(resolu) in signales and signales <= {str(dossier), str(resolu)} and resolu.is_dir():
        return str(resolu)
    return None


async def recadrer_connecteur_fichiers(dossier: str) -> Literal["aucun", "inchange", "recadre", "relance", "echec"]:
    """0.91 (point 17 quinquies) : le préréglage Fichiers reçoit son dossier à
    l'installation et le gardait (cause du défaut du 03/12). Quand le dossier
    de travail change, son dernier argument suit, la configuration est
    enregistrée, et un connecteur qui tournait est relancé sur ce périmètre.
    Les autres connecteurs ne bougent pas."""
    service = get_mcp_service()
    etat: Literal["aucun", "inchange", "recadre", "relance", "echec"] = "aucun"
    for server_id, serveur in list(service.servers.items()):
        arguments = tuple(serveur.args)
        if serveur.command != FICHIERS_COMMANDE or arguments[:-1] != FICHIERS_ARGUMENTS:
            continue
        if arguments[-1] == dossier:
            etat = "inchange" if etat == "aucun" else etat
            continue
        tournait = serveur.status == MCPServerStatus.RUNNING
        if tournait:
            await service.stop_server(server_id)
        serveur.args = [*FICHIERS_ARGUMENTS, dossier]
        await service._save_config()
        if not tournait:
            etat = "recadre" if etat in ("aucun", "inchange") else etat
            continue
        try:
            relance = await service.start_server(server_id)
        except Exception:
            logger.exception("Relance du connecteur Fichiers impossible")
            relance = False
        etat = "relance" if relance and etat != "echec" else "echec"
    return etat


@router.get("/servers/{server_id}/access")
async def acces_fichiers(server_id: str) -> dict[str, str | None]:
    """Interroge le seul préréglage Fichiers reconnu, sans appel du modèle."""
    service = get_mcp_service()
    serveur = service.servers.get(server_id)
    if serveur is None:
        raise HTTPException(status_code=404, detail="Connecteur introuvable")

    def etat(
        valeur: Literal["inconnu", "arrete", "a_verifier", "verifie"], dossier: str | None = None
    ) -> dict[str, str | None]:
        return {"etat": valeur, "dossier": dossier}

    arguments = tuple(serveur.args)
    if (
        serveur.command != FICHIERS_COMMANDE
        or arguments[:-1] != FICHIERS_ARGUMENTS
    ):
        return etat("inconnu")
    if serveur.status in (MCPServerStatus.STOPPED, MCPServerStatus.ERROR):
        return etat("arrete")
    outil = "list_allowed_directories"
    if serveur.env or serveur.status != MCPServerStatus.RUNNING or not any(t.name == outil for t in serveur.tools):
        return etat("a_verifier")

    try:
        reponse = await asyncio.wait_for(service.call_tool(server_id, outil), timeout=5)
        resultat = reponse.result
        if not reponse.success or not isinstance(resultat, dict) or resultat.get("isError"):
            return etat("a_verifier")
        donnees = resultat.get("structuredContent")
        contenu = donnees.get("content") if isinstance(donnees, dict) else None
        if not isinstance(contenu, str):
            return etat("a_verifier")
        dossier = await asyncio.to_thread(_verifier_dossier_signale, arguments[-1], contenu)
    except (TimeoutError, OSError, RuntimeError, ValueError):
        return etat("a_verifier")
    if (
        dossier is None
        or serveur.status != MCPServerStatus.RUNNING
        or service.servers.get(server_id) is not serveur
        or serveur.command != FICHIERS_COMMANDE
        or tuple(serveur.args) != arguments
        or serveur.env
    ):
        return etat("a_verifier")
    return etat("verifie", dossier)


@router.get("/presets")
async def list_presets():
    """List available preset MCP servers."""
    service = get_mcp_service()
    installed_ids = {s.name.lower().replace(" ", "-") for s in service.servers.values()}

    return [
        {
            **preset,
            "installed": preset["id"] in installed_ids,
        }
        for preset in PRESET_SERVERS
    ]


def choisir_variante(preset: dict[str, Any], variante: str | None) -> dict[str, Any] | None:
    """Lot odoo3 : la variante demandée d'un préréglage, ou la première.

    Un préréglage sans variantes refuse un nom de variante ; un nom inconnu
    est refusé aussi, plutôt que de retomber en silence sur un autre mode.
    """
    variantes: list[dict[str, Any]] = preset.get("variantes") or []
    if not variantes:
        if variante:
            raise HTTPException(status_code=422, detail=f"Variante inconnue : {variante}")
        return None
    if variante is None:
        return variantes[0]
    choix = next((v for v in variantes if v["id"] == variante), None)
    if choix is None:
        raise HTTPException(status_code=422, detail=f"Variante inconnue : {variante}")
    return choix


def conseil_d_installation(commande: str) -> str:
    """B-1473 : ce qu'il faut installer pour qu'une commande de préréglage
    existe. Partagé par l'installation et la vérification des prérequis :
    l'écran listait « uvx non trouvé » avec un conseil qui ne parlait que de
    Node.js."""
    if commande in ("npx", "node", "npm"):
        return (
            "Installe Node.js depuis https://nodejs.org/ ou via un gestionnaire "
            "de versions (nvm, fnm, volta), puis relance THÉRÈSE."
        )
    if commande in ("python", "python3"):
        return "Installe Python depuis https://python.org/."
    if commande == "docker":
        return "Installe Docker depuis https://docker.com/."
    if commande in ("uvx", "uv"):
        # Fetch et Time sont des serveurs Python lancés par uvx.
        return "Installe uv depuis https://docs.astral.sh/uv/ (il fournit uvx), puis relance THÉRÈSE."
    return ""


@router.get("/presets/check-requirements")
async def check_preset_requirements():
    """
    Vérifie si les prérequis système pour les presets MCP sont satisfaits.

    BUG-083 : npx propose dans les presets mais absent du systeme.
    R3 v0.11.4 : PATH enrichi unifié via build_mcp_enriched_path (Windows-aware).
    Retourne la disponibilite de chaque commande utilisee par les presets.
    """
    import shutil
    import sys

    from app.services.mcp_service import build_mcp_enriched_path

    enriched_path = build_mcp_enriched_path()

    # Collecter les commandes uniques utilisees par les presets
    commands_needed = {p["command"] for p in PRESET_SERVERS}
    results: dict[str, dict] = {}

    for cmd in sorted(commands_needed):
        resolved = shutil.which(cmd, path=enriched_path)
        results[cmd] = {
            "available": resolved is not None,
            "path": resolved,
            "aide": conseil_d_installation(cmd),
        }

    # B-1473 : un conseil pour CHAQUE commande manquante, pas seulement npx.
    conseils = [
        f"{cmd} : {r['aide']}" for cmd, r in results.items() if not r["available"] and r["aide"]
    ]
    help_message = " ".join(conseils) or None

    return {
        "commands": results,
        "all_satisfied": all(r["available"] for r in results.values()),
        "help_message": help_message,
        "platform": sys.platform,
        "enriched_path": enriched_path,
    }


@router.post("/presets/{preset_id}/install")
async def install_preset(
    preset_id: str,
    env: dict[str, str] | None = None,
    variante: str | None = None,
) -> MCPServerResponse:
    """Install a preset MCP server."""
    preset = next((p for p in PRESET_SERVERS if p["id"] == preset_id), None)

    if not preset:
        raise HTTPException(status_code=404, detail=f"Preset not found: {preset_id}")

    # Lot odoo3 : un préréglage à variantes (Odoo avec ou sans module).
    # Sans variante nommée, la première s'applique : le comportement d'avant.
    choix = choisir_variante(cast(dict[str, Any], preset), variante)
    refusees = sorted(set(cast(dict[str, Any], preset).get("env_refusees", [])) & set(env or {}))
    if refusees:
        raise HTTPException(
            status_code=422,
            detail=(
                f"Réglage non modifiable pour {preset['name']} : {', '.join(refusees)}. "
                "Il découle du choix fait dans la fenêtre d'installation."
            ),
        )

    service = get_mcp_service()

    # BUG-083, R3 v0.11.4 : PATH enrichi unifié (Windows-aware)
    import os
    import shutil

    from app.services.mcp_service import build_mcp_enriched_path, resolve_mcp_command

    home_dir = os.path.expanduser("~")
    enriched_path = build_mcp_enriched_path()

    cmd = preset["command"]
    resolved = shutil.which(cmd, path=enriched_path) or resolve_mcp_command(cmd, enriched_path)
    if not resolved:
        conseil = conseil_d_installation(cmd)
        install_hint = f" {conseil}" if conseil else ""

        raise HTTPException(
            status_code=422,
            detail=(
                f"La commande '{cmd}' n'est pas disponible sur ce système. "
                f"Le serveur MCP '{preset['name']}' ne peut pas être installé "
                f"sans ce prérequis.{install_hint}"
            ),
        )

    # Replace placeholders in args (SEC-006)
    # Resolve WORKING_DIRECTORY from DB preference, fallback to HOME/Documents
    working_directory = os.path.join(home_dir, "Documents")
    try:
        import asyncio

        from app.models.entities import Preference
        from sqlmodel import select as sql_select

        async def _get_working_dir():
            from app.models.database import AsyncSessionLocal
            async with AsyncSessionLocal() as session:
                result = await session.execute(
                    sql_select(Preference).where(Preference.key == "working_directory")
                )
                pref = result.scalar_one_or_none()
                if pref and os.path.isdir(pref.value):
                    return pref.value
            return os.path.join(home_dir, "Documents")

        try:
            asyncio.get_running_loop()
            # We are inside an async context, use await
            working_directory = await _get_working_dir()
        except RuntimeError:
            # No running loop, create one
            working_directory = asyncio.run(_get_working_dir())
    except Exception as e:
        logger.warning(f"Could not resolve working directory from DB: {e}. Using fallback: {working_directory}")

    args = [
        arg.replace("{HOME}", home_dir).replace("{WORKING_DIRECTORY}", working_directory)
        for arg in preset["args"]
    ]

    # Check required env vars
    # 0.91 (Odoo) : un préréglage peut fixer une valeur par défaut
    # (`env_defaults`), qu'une valeur envoyée par l'écran remplace.
    env_vars = {
        **cast(dict[str, Any], preset).get("env_defaults", {}),
        **(env or {}),
        **(choix or {}).get("env_fixes", {}),
    }
    env_required = (choix or {}).get("env_required", cast(dict[str, Any], preset).get("env_required", []))
    # Le corps est un dictionnaire libre : même règle de noms que l'ajout manuel.
    try:
        verifier_noms_de_variables(env_vars)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
    if env_required:
        for var in env_required:
            # Une valeur vide ou faite d'espaces ne vaut pas réglage : le
            # serveur démarrerait sans adresse ni clé.
            if not (env_vars.get(var) or "").strip() and not os.environ.get(var):
                raise HTTPException(
                    status_code=400,
                    detail=f"Missing required environment variable: {var}"
                )

    server = service.add_server(
        name=preset["name"],
        command=preset["command"],
        args=args,
        env=env_vars,
        enabled=True,
    )

    success = await service.start_server(server.id)
    if not success:
        error_detail = getattr(server, "error", None) or "Echec du demarrage"
        logger.warning("Preset %s installe mais demarrage echoue : %s", preset_id, error_detail)

    return MCPServerResponse(**server.to_dict())
