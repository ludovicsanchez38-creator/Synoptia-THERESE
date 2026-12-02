"""
THÉRÈSE v2 - MCP Bridge Server

Serveur MCP (Model Context Protocol) qui expose les endpoints THÉRÈSE
comme des tools pour les agents OpenClaw.

8 tools de lecture exposés en 0.40 :
  CRM      : list_contacts, get_contact
  Email    : list_emails
  Factures : list_invoices
  Tâches   : list_tasks
  Calendrier : list_events
  Mémoire  : search_memory, get_project

Protocole : MCP stdio (stdin/stdout JSON-RPC).
Chaque tool fait un appel HTTP vers l API locale THÉRÈSE.
"""

import asyncio
import codecs
import json
import logging
import os
import re
import stat
import sys
from typing import Any
from urllib.parse import quote
from uuid import UUID

import httpx

logger = logging.getLogger(__name__)

THERESE_API_URL = os.environ.get("THERESE_API_URL", "http://127.0.0.1:17293")
THERESE_TOKEN = os.environ.get("THERESE_MCP_TOKEN", "")
FICHIER_JETON_REGLAGES = os.environ.get("THERESE_MCP_REGLAGES_JETON_FICHIER", "")

FAMILLES_REGLAGES = {"regler_modele_chat": "chat", "regler_moteur_images": "images"}
OUTILS_REGLAGES = [
    {
        "name": outil,
        "description": (
            "Demande le choix d’un fournisseur et d’un modèle du catalogue pour le chat dans THÉRÈSE."
            if famille == "chat" else "Demande le choix du moteur par défaut dans le Studio Images de THÉRÈSE."
        ) + " THÉRÈSE indique si un accord manque. Pour une clé manquante, oriente vers les réglages de THÉRÈSE.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "fournisseur": {"type": "string", "minLength": 1, "maxLength": 50},
                **({"modele": {"type": "string", "minLength": 1, "maxLength": 160}} if famille == "chat" else {}),
            },
            "required": ["fournisseur", "modele"] if famille == "chat" else ["fournisseur"],
            "additionalProperties": False,
        },
    }
    for outil, famille in FAMILLES_REGLAGES.items()
]


def _jeton_reglages() -> str:
    fd = os.open(FICHIER_JETON_REGLAGES, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as fichier:
        info = os.fstat(fichier.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077 or info.st_uid != os.getuid():
            return ""
        valeur = fichier.read(46).decode("ascii").rstrip("\r\n")
    return valeur if re.fullmatch(r"[a-zA-Z0-9_-]{43}", valeur) else ""


async def _executer_reglage(outil: str, arguments: Any) -> dict[str, Any]:
    famille = FAMILLES_REGLAGES.get(outil) if isinstance(outil, str) else None
    champs = {"fournisseur", "modele"} if famille == "chat" else {"fournisseur"}
    if not famille or not isinstance(arguments, dict) or set(arguments) != champs or any(
        not isinstance(valeur, str) or not 1 <= len(valeur) <= (50 if cle == "fournisseur" else 160)
        for cle, valeur in arguments.items()
    ):
        return {"error": "Choisis un outil de réglage et ses arguments du catalogue."}
    if not re.fullmatch(r"http://127\.0\.0\.1:[0-9]{1,5}", THERESE_API_URL):
        return {"error": "Les réglages demandent une adresse HTTP directe sur 127.0.0.1."}
    try:
        jeton = _jeton_reglages()
        if not jeton:
            return {"error": "Le fichier privé du jeton de réglages est invalide."}
        async with httpx.AsyncClient(timeout=20, trust_env=False, follow_redirects=False) as client:
            reponse = await client.post(
                f"{THERESE_API_URL}/api/bot/v1/reglages",
                headers={"X-Therese-Token": jeton},
                json={"famille": famille, **arguments},
            )
        if not reponse.is_success:
            erreurs = {
                401: "L’accès aux réglages est invalide ou révoqué.",
                409: "Vérifie les demandes et les réglages en attente dans THÉRÈSE.",
                422: "Choisis un modèle ou un moteur du catalogue.",
            }
            return {"error": erreurs.get(reponse.status_code, "THÉRÈSE a refusé la demande de réglage.")}
        charge = reponse.json()
        etat = charge["etat"]
        if etat not in ("accord_requis", "applique", "deja_applique", "cle_requise", "accord_cloud_requis"):
            return {"error": "La réponse de THÉRÈSE est invalide."}
        resultat = {
            "etat": etat,
            "cle_disponible": charge.get("cle_disponible") is True,
            "accord_cloud": charge.get("accord_cloud") is True,
        }
        if etat == "accord_requis":
            resultat["id"] = str(UUID(charge["id"]))
        return resultat
    except (AttributeError, KeyError, OSError, TypeError, ValueError, httpx.HTTPError):
        return {"error": "Le pont local des réglages n’a pas rendu de réponse utilisable."}

# ============================================================
# Tools registry
# ============================================================

TOOLS: list[dict[str, Any]] = [
    # --- CRM ---
    {
        "name": "list_contacts",
        "description": (
            "Liste les contacts CRM de THÉRÈSE avec filtrage optionnel. "
            "ATTENTION : la liste est BORNÉE (limit, 50 par défaut, 200 au "
            "maximum) et peut donc être tronquée sans que rien ne le signale. "
            "N'annonce JAMAIS un nombre total de contacts à partir de cette "
            "réponse : dis que tu en vois N, pas qu'il y en a N."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "limit": {"type": "integer", "description": "Nombre max de résultats", "default": 50},
                "search": {"type": "string", "description": "Recherche par nom, email ou entreprise"},
            },
        },
    },
    {
        "name": "get_contact",
        "description": "Récupère les détails d un contact par son ID.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "contact_id": {"type": "string", "description": "ID du contact"},
            },
            "required": ["contact_id"],
        },
    },
    {
        "name": "create_activity",
        "description": "Crée une activité CRM (appel, email, rdv) liée à un contact.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "contact_id": {"type": "string", "description": "ID du contact"},
                "type": {"type": "string", "description": "Type : call, email, meeting, note"},
                "summary": {"type": "string", "description": "Résumé de l activité"},
            },
            "required": ["contact_id", "type", "summary"],
        },
    },
    # --- Email ---
    {
        "name": "list_emails",
        "description": "Liste les emails récents (boîte de réception).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "limit": {"type": "integer", "description": "Nombre max", "default": 20},
                "query": {"type": "string", "description": "Filtre de recherche Gmail"},
            },
        },
    },
    {
        "name": "draft_email",
        "description": "Crée un brouillon d email.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "to": {"type": "string", "description": "Destinataire"},
                "subject": {"type": "string", "description": "Objet"},
                "body": {"type": "string", "description": "Corps du message (texte ou HTML)"},
            },
            "required": ["to", "subject", "body"],
        },
    },
    {
        "name": "send_email",
        "description": "Envoie un email directement.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "to": {"type": "string", "description": "Destinataire"},
                "subject": {"type": "string", "description": "Objet"},
                "body": {"type": "string", "description": "Corps du message"},
            },
            "required": ["to", "subject", "body"],
        },
    },
    # --- Factures ---
    {
        "name": "list_invoices",
        "description": "Liste les factures avec filtrage optionnel par statut.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "status": {"type": "string", "description": "Filtre : draft, sent, paid, overdue"},
                "limit": {"type": "integer", "default": 50},
            },
        },
    },
    {
        "name": "create_invoice",
        "description": "Crée une nouvelle facture pour un contact.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "contact_id": {"type": "string", "description": "ID du contact"},
                "lines": {
                    "type": "array",
                    "description": "Lignes de facture",
                    "items": {
                        "type": "object",
                        "properties": {
                            "description": {"type": "string"},
                            # Bornes 0.55 : sans elles, un modele qui « corrige »
                            # une ligne invente un avoir fantome - un encours
                            # negatif sans qu'aucun avoir existe. On refuse le
                            # negatif, pas la gratuite (0 est une ligne offerte).
                            "quantity": {"type": "number", "exclusiveMinimum": 0},
                            "unit_price": {"type": "number", "minimum": 0},
                        },
                        "required": ["description", "quantity", "unit_price"],
                    },
                },
                "due_days": {"type": "integer", "description": "Délai de paiement en jours", "default": 30},
            },
            "required": ["contact_id", "lines"],
        },
    },
    # --- Tâches ---
    {
        "name": "list_tasks",
        "description": "Liste les tâches avec filtrage optionnel.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "status": {"type": "string", "description": "Filtre : pending, in_progress, done"},
                "limit": {"type": "integer", "default": 50},
            },
        },
    },
    {
        "name": "create_task",
        "description": "Crée une nouvelle tâche.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "title": {"type": "string", "description": "Titre de la tâche"},
                "description": {"type": "string", "description": "Description détaillée"},
                "due_date": {"type": "string", "description": "Date d échéance (ISO 8601)"},
                "priority": {"type": "string", "description": "Priorité : low, medium, high", "default": "medium"},
            },
            "required": ["title"],
        },
    },
    # --- Calendrier ---
    {
        "name": "list_events",
        "description": "Liste les événements du calendrier.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "days": {"type": "integer", "description": "Nombre de jours à partir d aujourd hui", "default": 7},
                "limit": {"type": "integer", "default": 20},
            },
        },
    },
    {
        "name": "create_event",
        "description": "Crée un événement dans le calendrier.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "title": {"type": "string", "description": "Titre de l événement"},
                "start": {"type": "string", "description": "Date/heure de début (ISO 8601)"},
                "end": {"type": "string", "description": "Date/heure de fin (ISO 8601)"},
                "description": {"type": "string", "description": "Description"},
                "location": {"type": "string", "description": "Lieu"},
            },
            "required": ["title", "start", "end"],
        },
    },
    # --- Mémoire ---
    {
        "name": "search_memory",
        "description": "Recherche sémantique dans la mémoire THÉRÈSE (contacts, projets, notes).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Texte de recherche"},
                "limit": {"type": "integer", "default": 10},
            },
            "required": ["query"],
        },
    },
    {
        "name": "get_project",
        "description": "Récupère les détails d un projet par son ID.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_id": {"type": "string", "description": "ID du projet"},
            },
            "required": ["project_id"],
        },
    },
]

# OpenClaw ne possède pas encore le protocole de brouillon + confirmation
# humaine de la 0.40. Son bridge reste donc strictement en lecture.
MUTATING_TOOLS = {
    "create_activity",
    "draft_email",
    "send_email",
    "create_invoice",
    "create_task",
    "create_event",
}
TOOLS = [tool for tool in TOOLS if tool["name"] not in MUTATING_TOOLS]

# ============================================================
# Tool → API mapping
# ============================================================

# Mapping tool_name → (method, path_template, body_builder)
# path_template peut contenir {arg_name} pour les paramètres de chemin.

TOOL_ROUTES: dict[str, tuple[str, str]] = {
    "list_contacts": ("GET", "/api/memory/contacts"),
    # Le MEME contrat que le chat : sans ca, l'agent ne voyait que le resume
    # manuscrit, sans les traces qui le contredisent (tranche D du 29/08).
    "get_contact": ("GET", "/api/memory/contacts/{contact_id}/fiche"),
    "create_activity": ("POST", "/api/crm/activities"),
    "list_emails": ("GET", "/api/email/messages"),
    "draft_email": ("POST", "/api/email/drafts"),
    "send_email": ("POST", "/api/email/send"),
    "list_invoices": ("GET", "/api/invoices"),
    "create_invoice": ("POST", "/api/invoices"),
    "list_tasks": ("GET", "/api/tasks"),
    "create_task": ("POST", "/api/tasks"),
    "list_events": ("GET", "/api/calendar/events"),
    "create_event": ("POST", "/api/calendar/events"),
    # B-1496 : la recherche est une lecture servie en POST (corps de requête) ;
    # en GET, l'outil échouait à chaque appel.
    "search_memory": ("POST", "/api/memory/search"),
    "get_project": ("GET", "/api/memory/projects/{project_id}"),
}
TOOL_ROUTES = {
    name: route for name, route in TOOL_ROUTES.items() if name not in MUTATING_TOOLS
}




class DecodeurDeLignes:
    """Assemble des blocs d'octets en lignes complètes, sans casser un caractère.

    B-818 : `data.decode("utf-8")` bloc par bloc levait UnicodeDecodeError quand
    un caractère multi-octets tombait sur la frontière de 4096 octets.
    """

    def __init__(self) -> None:
        self._decodeur = codecs.getincrementaldecoder("utf-8")()
        self._tampon = ""

    def ajouter(self, data: bytes) -> list[str]:
        self._tampon += self._decodeur.decode(data)
        lignes: list[str] = []
        while "\n" in self._tampon:
            ligne, self._tampon = self._tampon.split("\n", 1)
            ligne = ligne.strip()
            if ligne:
                lignes.append(ligne)
        return lignes

def decoder_requete(line: str) -> dict[str, Any] | None:
    """Décode une ligne JSON-RPC ; rend None (et journalise) si elle n'est pas un objet.

    B-798 : une ligne JSON valide mais non-objet (`[]`, `"x"`) levait AttributeError
    hors du try et arrêtait le pont au lieu de sauter la ligne.
    """
    try:
        request = json.loads(line)
    except json.JSONDecodeError:
        logger.warning("JSON invalide reçu par le pont MCP")
        return None
    if not isinstance(request, dict):
        logger.warning("Requête JSON-RPC ignorée (pas un objet): %s", line[:200])
        return None
    return request

async def _call_therese_api(
    method: str,
    path: str,
    params: dict[str, Any] | None = None,
    body: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Appelle l API THÉRÈSE locale."""
    headers: dict[str, str] = {"Content-Type": "application/json"}
    if THERESE_TOKEN:
        headers["X-Therese-Token"] = THERESE_TOKEN

    url = f"{THERESE_API_URL}{path}"

    async with httpx.AsyncClient(timeout=20.0) as client:
        if method == "GET":
            resp = await client.get(url, params=params, headers=headers)
        elif method == "POST":
            resp = await client.post(url, json=body, headers=headers)
        elif method == "PUT":
            resp = await client.put(url, json=body, headers=headers)
        elif method == "DELETE":
            resp = await client.delete(url, headers=headers)
        else:
            return {"error": f"Méthode HTTP non supportée: {method}"}

        try:
            charge = resp.json()
        except Exception:
            charge = {"text": resp.text}
        if not resp.is_success:
            # B-487 (05/09/2026) : un 401 « Jeton absent » arrivait à l'agent
            # comme s'il s'agissait du résultat demandé.
            message = charge.get("message") if isinstance(charge, dict) else None
            return {
                "error": message or f"THÉRÈSE a refusé la requête ({resp.status_code}).",
                "status": resp.status_code,
                "code": charge.get("code") if isinstance(charge, dict) else None,
            }
        return charge


async def execute_tool(tool_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    """Exécute un tool MCP en appelant l API THÉRÈSE correspondante.

    Args:
        tool_name: Nom du tool (ex: "list_contacts").
        arguments: Arguments passés par l agent.

    Returns:
        Résultat de l appel API.
    """
    if tool_name in MUTATING_TOOLS:
        return {
            "error": "Action désactivée : OpenClaw est limité à la lecture tant qu'une confirmation humaine 0.40 n'est pas disponible."
        }
    route = TOOL_ROUTES.get(tool_name)
    if not route:
        return {"error": f"Tool inconnu: {tool_name}"}

    method, path_template = route

    # Résoudre les paramètres de chemin ({contact_id}, {project_id}, etc.)
    # B-022 : la valeur est ENCODÉE avant d'être collée. Sans quote(), un
    # `contact_id` valant `../../config/llm?x=` sortait de la route déclarée :
    # le `?` avalait le suffixe `/fiche` du gabarit et httpx normalisait les
    # `../`. Le garde-fou de lecture, qui ne juge que le nom de l'outil,
    # laissait alors l'agent atteindre n'importe quelle route GET de l'API.
    # `safe=""` : aucun séparateur ne survit, pas même `/`.
    path = path_template
    path_params: list[str] = []
    for key, value in list(arguments.items()):
        placeholder = "{" + key + "}"
        if placeholder in path:
            path = path.replace(placeholder, quote(str(value), safe=""))
            path_params.append(key)

    # Séparer query params et body
    remaining = {k: v for k, v in arguments.items() if k not in path_params}

    if method == "GET":
        return await _call_therese_api(method, path, params=remaining)
    else:
        return await _call_therese_api(method, path, body=remaining)


# ============================================================
# MCP JSON-RPC handler (stdio)
# ============================================================


async def handle_request(request: dict[str, Any]) -> dict[str, Any]:
    """Traite une requête MCP JSON-RPC.

    Supporte :
      - initialize : handshake MCP
      - tools/list : retourne les tools de lecture avec leurs schémas
      - tools/call : exécute un tool

    Args:
        request: Requête JSON-RPC.

    Returns:
        Réponse JSON-RPC.
    """
    method = request.get("method", "")
    req_id = request.get("id")
    # B-837 : `"params": null` est un JSON-RPC valide ; None doit valoir « aucun paramètre ».
    params = request.get("params") or {}
    if FICHIER_JETON_REGLAGES and (
        method not in ("initialize", "notifications/initialized", "tools/list", "tools/call")
        or not isinstance(params, dict)
        or type(req_id) not in (int, str, type(None))
    ):
        return {
            "jsonrpc": "2.0",
            "id": None,
            "error": {"code": -32600, "message": "Requête de réglage invalide."},
        }

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}},
                "serverInfo": {
                    "name": "therese-mcp-bridge",
                    "version": "1.0.0",
                },
            },
        }

    if method == "notifications/initialized":
        # Notification, pas de réponse requise
        return {}

    if method == "tools/list":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {"tools": OUTILS_REGLAGES if FICHIER_JETON_REGLAGES else TOOLS},
        }

    if method == "tools/call":
        tool_name = params.get("name", "")
        arguments = params.get("arguments", {})

        try:
            if FICHIER_JETON_REGLAGES:
                result = await _executer_reglage(tool_name, arguments)
            else:
                result = await execute_tool(tool_name, arguments)
            resultat_mcp: dict[str, Any] = {
                "content": [
                    {
                        "type": "text",
                        "text": json.dumps(result, ensure_ascii=False, default=str),
                    }
                ],
            }
            if isinstance(result, dict) and result.get("error"):
                # B-487 : un refus de l'API est une erreur pour l'agent aussi.
                resultat_mcp["isError"] = True
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": resultat_mcp,
            }
        except Exception as e:
            if FICHIER_JETON_REGLAGES:
                logger.error("Erreur interne du pont des réglages")
                message = "L’outil de réglage est indisponible."
            else:
                logger.error("Erreur execute_tool %s: %s", tool_name, e)
                message = str(e)
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [
                        {
                            "type": "text",
                            "text": json.dumps({"error": message}, ensure_ascii=False),
                        }
                    ],
                    "isError": True,
                },
            }

    # Méthode inconnue
    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {
            "code": -32601,
            "message": f"Méthode inconnue: {method}",
        },
    }


async def run_stdio_server() -> None:
    """Boucle principale du serveur MCP stdio.

    Lit les requêtes JSON-RPC sur stdin, envoie les réponses sur stdout.
    """
    if FICHIER_JETON_REGLAGES and (
        os.name != "posix" or not all(hasattr(os, nom) for nom in ("O_NOFOLLOW", "O_NONBLOCK", "getuid"))
    ):
        logger.error("Le relais MCP des paramètres requiert Unix et ses primitives de lecture privée.")
        raise SystemExit(1)

    logger.info("MCP THÉRÈSE Bridge démarré (stdio)")

    reader = asyncio.StreamReader()
    protocol = asyncio.StreamReaderProtocol(reader)
    await asyncio.get_running_loop().connect_read_pipe(lambda: protocol, sys.stdin.buffer)

    decodeur = DecodeurDeLignes()
    while True:
        try:
            data = await reader.read(4096)
            if not data:
                break

            # Traiter chaque ligne JSON complète
            for line in decodeur.ajouter(data):
                request = decoder_requete(line)
                if request is None:
                    continue

                response = await handle_request(request)

                # Les notifications n ont pas de réponse
                if response:
                    output = json.dumps(response, ensure_ascii=False) + "\n"
                    sys.stdout.write(output)
                    sys.stdout.flush()

        except Exception as e:
            if FICHIER_JETON_REGLAGES:
                logger.error("Erreur de lecture du pont des réglages")
            else:
                logger.error("Erreur serveur MCP: %s", e)
            break

    logger.info("MCP THÉRÈSE Bridge arrêté")


# Point d entrée direct : python -m app.services.mcp_therese_server
if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(run_stdio_server())
