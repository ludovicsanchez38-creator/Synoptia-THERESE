"""
THÉRÈSE v2 - Schemas MCP

Request/Response models pour la gestion des serveurs et outils MCP.
"""

import re
from typing import Any

from pydantic import BaseModel, field_validator

# 0.91 : l'écran laisse saisir des variables à l'ajout manuel. `start_server`
# les fusionne dans l'environnement AVANT de résoudre la commande : une
# variable PATH choisirait quel binaire « npx » ou « uvx » est lancé, ce que
# B-142 a fermé pour la commande donnée par chemin ; les chargeurs de
# bibliothèques injectent du code dans n'importe quel binaire permis.
# Comparaison sans la casse (Windows ne la distingue pas).
VARIABLES_RESERVEES = frozenset({
    "PATH",
    "LD_PRELOAD",
    "LD_LIBRARY_PATH",
    "LD_AUDIT",
    "DYLD_INSERT_LIBRARIES",
    "DYLD_LIBRARY_PATH",
    "DYLD_FRAMEWORK_PATH",
    # 0.91 (persona Bruno, D2) : même effet pour les programmes permis.
    # Code chargé au démarrage de node ou de python, ou paquet pris sur un
    # autre dépôt par uvx, pip ou npx. NODE_PATH est déjà fixé par THÉRÈSE.
    "NODE_OPTIONS",
    "NODE_PATH",
    "PYTHONPATH",
    "PYTHONHOME",
    "PYTHONSTARTUP",
    "UV_INDEX",
    "UV_INDEX_URL",
    "UV_EXTRA_INDEX_URL",
    "UV_DEFAULT_INDEX",
    "PIP_INDEX_URL",
    "PIP_EXTRA_INDEX_URL",
    "NPM_CONFIG_REGISTRY",
})
_NOM_DE_VARIABLE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def verifier_noms_de_variables(env: dict[str, str]) -> dict[str, str]:
    """Refuse un nom qui n'est pas un nom de variable ou qui est réservé."""
    for nom in env:
        if not _NOM_DE_VARIABLE.fullmatch(nom):
            raise ValueError(
                f"« {nom} » n'est pas un nom de variable : lettres, chiffres et _ "
                "seulement, sans commencer par un chiffre."
            )
        if nom.upper() in VARIABLES_RESERVEES:
            raise ValueError(
                f"La variable {nom} est réservée : THÉRÈSE la fixe elle-même "
                "pour choisir le programme lancé."
            )
    return env


class MCPServerCreate(BaseModel):
    """Create MCP server request."""

    name: str
    command: str
    args: list[str] = []
    env: dict[str, str] = {}
    enabled: bool = True

    @field_validator("env")
    @classmethod
    def noms_de_variables(cls, env: dict[str, str]) -> dict[str, str]:
        return verifier_noms_de_variables(env)


class MCPServerUpdate(BaseModel):
    """Update MCP server request."""

    name: str | None = None
    command: str | None = None
    args: list[str] | None = None
    env: dict[str, str] | None = None
    enabled: bool | None = None

    @field_validator("env")
    @classmethod
    def noms_de_variables(cls, env: dict[str, str] | None) -> dict[str, str] | None:
        return None if env is None else verifier_noms_de_variables(env)


class MCPToolCall(BaseModel):
    """Tool call request."""

    tool_name: str
    arguments: dict[str, Any] = {}
    # server_id explicite : sans lui, deux serveurs exposant un outil de même nom
    # étaient ambigus et /tools/call renvoyait le PREMIER trouvé (mauvais serveur).
    # Rapport Syn 14/06. Optionnel -> rétrocompatible (None = ancien comportement).
    server_id: str | None = None


class MCPServerResponse(BaseModel):
    """MCP server response."""

    id: str
    name: str
    command: str
    args: list[str]
    env: dict[str, str]
    enabled: bool
    status: str
    tools: list[dict]
    error: str | None
    # Lot odoo3 : phrase lisible d'un refus connu, utilisateur lu au contrôle.
    aide: str | None = None
    connecte_en_tant_que: str | None = None
    created_at: str

    @field_validator("env")
    @classmethod
    def masquer_les_valeurs(cls, variables: dict[str, str]) -> dict[str, str]:
        return dict.fromkeys(variables, "••••")


class MCPToolResponse(BaseModel):
    """MCP tool response."""

    name: str
    description: str
    input_schema: dict
    server_id: str
    server_name: str


class ToolCallResultResponse(BaseModel):
    """Tool call result response."""

    tool_name: str
    server_id: str
    success: bool
    result: Any = None
    error: str | None = None
    execution_time_ms: float
