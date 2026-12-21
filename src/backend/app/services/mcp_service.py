"""
THÉRÈSE v2 - MCP (Model Context Protocol) Service

Manages MCP servers, their tools, and tool execution.
"""

import asyncio
import json
import logging
import os
import shutil
import subprocess
import sys
import uuid
from collections import deque
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import Enum
from pathlib import Path
from typing import Any

from app.services.mcp_odoo import (
    AIDE_TELECHARGEMENT_GENERIQUE,
    OUTIL_DE_CONTROLE,
    OUTILS_LECTURE_ODOO,
    est_echec_de_telechargement,
    est_lecture_seule,
    est_serveur_odoo,
    lire_controle,
    outils_proposes,
    repli_xmlrpc_possible,
    traduire_erreur_odoo,
)
from app.services.sous_processus import ajouter_variables_systeme_windows

logger = logging.getLogger(__name__)

# Whitelist commandes MCP autorisees (SEC-001)
ALLOWED_MCP_COMMANDS = {
    "npx", "node", "python", "python3", "uvx", "uv", "docker",
    "deno", "bun",
}

BLOCKED_COMMANDS = {
    "rm", "rmdir", "dd", "mkfs", "fdisk", "sh", "bash", "zsh",
    "curl", "wget", "nc", "ncat", "telnet", "ssh", "scp",
    "chmod", "chown", "sudo", "su", "kill", "killall",
}

# Variables réseau transmises au programme d'un connecteur, en plus de la liste
# fermée de SEC-005 (0.90.2, B1 de la campagne Bruno) : derrière un proxy
# d'entreprise, uv et npm en ont besoin pour télécharger le connecteur, à
# l'installation comme à chaque relance. Seulement ces noms, seulement s'ils
# existent dans l'environnement du moteur ; les clés des services d'IA ne
# passent toujours pas, et `server.env` garde la priorité.
VARIABLES_RESEAU_TRANSMISES = (
    "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY",
    "http_proxy", "https_proxy", "all_proxy", "no_proxy",
    "SSL_CERT_FILE", "SSL_CERT_DIR", "REQUESTS_CA_BUNDLE", "NODE_EXTRA_CA_CERTS",
)



def ajouter_variables_reseau(
    env: dict[str, str], environ: Mapping[str, str], *, insensible: bool | None = None
) -> None:
    """Ajoute à `env` les variables réseau présentes dans `environ`.

    Sous Windows, le nom d'une variable ne distingue pas la casse :
    `https_proxy` y est la même variable que `HTTPS_PROXY`. Une seule des deux
    écritures est alors transmise (la première de la liste, en majuscules),
    sinon le connecteur recevrait deux fois la même variable.
    """
    if insensible is None:
        insensible = os.name == "nt"
    deja = {nom.upper() for nom in env} if insensible else set()
    for nom in VARIABLES_RESEAU_TRANSMISES:
        if nom not in environ:
            continue
        if insensible:
            if nom.upper() in deja:
                continue
            deja.add(nom.upper())
        env[nom] = environ[nom]


def appliquer_env_propre(
    env: dict[str, str], propre: Mapping[str, str], *, insensible: bool | None = None
) -> None:
    """Pose le réglage propre au connecteur par-dessus `env` : il garde la priorité.

    Sous Windows, une variable de `env` écrite dans une autre casse que celle
    du réglage propre est retirée d'abord : sans cela le connecteur recevrait
    les deux, et Windows n'en garderait qu'une, pas forcément la bonne.
    """
    if insensible is None:
        insensible = os.name == "nt"
    if insensible:
        propres = {nom.upper() for nom in propre}
        for nom in [n for n in env if n.upper() in propres]:
            del env[nom]
    env.update(propre)


# Operateurs shell dangereux dans les arguments (SEC-001)
SHELL_OPERATORS = {";", "|", "&&", "||", "`", "$", ">", "<"}


def _normalize_command_name(command: str) -> str:
    """Normalise un nom de commande pour la whitelist Windows/Linux."""
    normalized_path = command.replace("\\", "/")
    cmd_name_normalized = normalized_path.rsplit("/", 1)[-1].casefold()
    for ext in (".cmd", ".exe", ".bat", ".com"):
        if cmd_name_normalized.endswith(ext):
            cmd_name_normalized = cmd_name_normalized[: -len(ext)]
            break
    return cmd_name_normalized


def resolve_mcp_command(command: str, path_env: str | None = None) -> str | None:
    """Résout une commande MCP avec un PATH explicite si fourni."""
    return shutil.which(command, path=path_env if path_env else None)


def build_mcp_enriched_path() -> str:
    """Construit un PATH enrichi pour retrouver Node/npx/uvx sur macOS/Linux/Windows.

    Unifie la logique utilisée par start_server, check_preset_requirements et
    install_preset (BUG R3 v0.11.4). Utilise os.pathsep pour le séparateur, et
    inclut les chemins Windows (Program Files, AppData\\npm, LocalAppData\\fnm).
    """
    home = os.path.expanduser("~")
    base_path = os.environ.get("PATH", "")

    extra_paths: list[str] = [
        "/usr/local/bin",
        "/opt/homebrew/bin",
        f"{home}/.volta/bin",
    ]
    # B-1473 : Fetch et Time se lancent par uvx, que uv pose dans le
    # répertoire exécutable de l'utilisateur (docs.astral.sh/uv, Storage) :
    # $XDG_BIN_HOME, sinon $XDG_DATA_HOME/../bin, sinon ~/.local/bin
    # (%USERPROFILE%\.local\bin sous Windows). ~/.cargo/bin : anciennes
    # installations.
    xdg_bin = os.environ.get("XDG_BIN_HOME", "")
    if xdg_bin:
        extra_paths.append(xdg_bin)
    xdg_data = os.environ.get("XDG_DATA_HOME", "")
    if xdg_data:
        extra_paths.append(os.path.normpath(os.path.join(xdg_data, "..", "bin")))
    extra_paths.append(os.path.join(home, ".local", "bin"))
    extra_paths.append(os.path.join(home, ".cargo", "bin"))

    for base in [f"{home}/.nvm/versions/node", f"{home}/.fnm/node-versions"]:
        base_obj = Path(base)
        if base_obj.exists():
            try:
                versions = sorted(base_obj.iterdir(), reverse=True)
            except OSError:
                versions = []
            for v in versions:
                bin_dir = v / "bin"
                if bin_dir.exists():
                    extra_paths.append(str(bin_dir))
                    break

    if sys.platform == "win32":
        program_files = os.environ.get("PROGRAMFILES", "")
        program_files_x86 = os.environ.get("PROGRAMFILES(X86)", "")
        appdata = os.environ.get("APPDATA", "")
        local_appdata = os.environ.get("LOCALAPPDATA", "")
        if program_files:
            extra_paths.append(os.path.join(program_files, "nodejs"))
        if program_files_x86:
            extra_paths.append(os.path.join(program_files_x86, "nodejs"))
        if appdata:
            extra_paths.append(os.path.join(appdata, "npm"))
        if local_appdata:
            extra_paths.append(os.path.join(local_appdata, "fnm"))
            extra_paths.append(os.path.join(local_appdata, "Programs", "nodejs"))

    path_parts = base_path.split(os.pathsep) if base_path else []
    for p in extra_paths:
        if p and p not in path_parts and Path(p).exists():
            path_parts.append(p)

    return os.pathsep.join(path_parts)


def validate_mcp_command(command: str, args: list[str] | None = None) -> None:
    """Valide que la commande MCP est dans la whitelist et que les args sont surs."""
    # Resolve symlinks via shutil.which() (SEC-001)
    resolved = resolve_mcp_command(command)
    if resolved:
        cmd_name = Path(resolved).name
    else:
        cmd_name = Path(command).name

    # Normaliser le nom logique pour la whitelist Windows/Linux
    cmd_name_normalized = _normalize_command_name(cmd_name)

    if cmd_name_normalized in BLOCKED_COMMANDS:
        raise ValueError(f"Commande MCP bloquée : '{cmd_name}' est interdite pour des raisons de sécurité")

    if cmd_name_normalized not in ALLOWED_MCP_COMMANDS:
        logger.warning(f"Commande MCP non whitelistee : '{cmd_name}'. Autorisees : {ALLOWED_MCP_COMMANDS}")
        raise ValueError(
            f"Commande MCP non autorisée : '{cmd_name}'. "
            f"Commandes autorisées : {', '.join(sorted(ALLOWED_MCP_COMMANDS))}"
        )

    # B-142 : les deux controles ci-dessus ne portent que sur le NOM DE BASE.
    # Un binaire arbitraire depose sous le nom « npx » et designe par son chemin
    # les satisfaisait donc tous les deux, et etait demarre. La commande se donne
    # par son nom seul : c'est le PATH enrichi de THERESE (build_mcp_enriched_path,
    # consomme par start_server) qui designe le binaire reellement lance.
    if "/" in command or "\\" in command:
        logger.warning(f"Commande MCP donnee par chemin, refusee : '{command}'")
        raise ValueError(
            f"Commande MCP non autorisée : '{command}' est un chemin. "
            f"Indiquer le nom seul (ex. 'npx') : la résolution se fait sur le "
            f"PATH de THÉRÈSE, un chemin explicite contournerait la liste blanche."
        )

    # Valider les arguments contre les operateurs shell (SEC-001)
    if args:
        for arg in args:
            for op in SHELL_OPERATORS:
                if op in arg:
                    raise ValueError(
                        f"Argument MCP invalide : contient l'operateur shell '{op}'. "
                        f"Les operateurs shell ne sont pas autorises dans les arguments MCP."
                    )


class MCPServerStatus(str, Enum):
    """MCP server status."""
    STOPPED = "stopped"
    STARTING = "starting"
    RUNNING = "running"
    ERROR = "error"


@dataclass
class MCPTool:
    """A tool exposed by an MCP server."""
    name: str
    description: str
    input_schema: dict
    server_id: str


@dataclass
class MCPServer:
    """MCP server configuration and state."""
    id: str
    name: str
    command: str
    args: list[str] = field(default_factory=list)
    env: dict[str, str] = field(default_factory=dict)
    enabled: bool = True
    status: MCPServerStatus = MCPServerStatus.STOPPED
    tools: list[MCPTool] = field(default_factory=list)
    error: str | None = None
    # Lot odoo3 : la phrase lisible d'un refus connu (la trace reste dans
    # `error`) et l'utilisateur lu au contrôle de connexion d'Odoo.
    aide: str | None = None
    connecte_en_tant_que: str | None = None
    process: subprocess.Popen | None = field(default=None, repr=False)
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))

    def to_dict(self) -> dict:
        """Convert to dictionary for serialization."""
        return {
            "id": self.id,
            "name": self.name,
            "command": self.command,
            "args": self.args,
            "env": self.env,
            "enabled": self.enabled,
            "status": self.status.value,
            "tools": [
                {
                    "name": t.name,
                    "description": t.description,
                    "input_schema": t.input_schema,
                }
                for t in self.tools
            ],
            "error": self.error,
            "aide": self.aide,
            "connecte_en_tant_que": self.connecte_en_tant_que,
            "created_at": self.created_at.isoformat(),
        }


@dataclass
class ToolCallResult:
    """Result of a tool call."""
    tool_name: str
    server_id: str
    success: bool
    result: Any = None
    error: str | None = None
    execution_time_ms: float = 0


def _odoo_lecture_seule(server: MCPServer) -> bool:
    """Lot odoo4 : serveur Odoo lancé en `ODOO_YOLO=read` (choix « sans module »)."""
    if not est_serveur_odoo(server.args):
        return False
    valeur = server.env.get("ODOO_YOLO")
    if not valeur:
        return False
    from app.services.encryption import decrypt_value, is_value_encrypted

    try:
        if is_value_encrypted(valeur):
            valeur = decrypt_value(valeur)
    except Exception:
        # Illisible : on retient le plus prudent.
        return True
    return bool(est_lecture_seule(valeur))


def _odoo_sans_module(env: dict[str, str]) -> bool:
    """Lot odoo3 : le serveur Odoo tourne-t-il sans module (`ODOO_YOLO`) ?"""
    valeur = env.get("ODOO_YOLO")
    if not valeur:
        return False
    from app.services.encryption import decrypt_value, is_value_encrypted

    try:
        if is_value_encrypted(valeur):
            valeur = decrypt_value(valeur)
    except Exception:
        return True
    return valeur.strip().lower() not in ("", "off", "false", "0", "no")


def _chiffrer_variables(env: dict[str, str] | None) -> dict[str, str]:
    """Chiffre les variables d'environnement au point de passage unique.

    31/08/2026 : `create_server` chiffrait chaque valeur avant d'appeler
    `add_server`, mais `install_preset` transmettait `env_vars` tel quel.
    `add_server` rangeait sans rien faire et `_save_config` ecrivait le
    dictionnaire directement en JSON : installer un serveur MCP par un
    prereglage ecrivait ses cles d'API en clair sur le disque. La lecture,
    qui teste `is_value_encrypted` avant de dechiffrer, tolerait ce clair
    sans jamais s'en plaindre.

    Le chiffrement descend donc ici, pour que tout appelant present et futur
    en beneficie sans avoir a y penser. Une valeur deja chiffree est laissee
    telle quelle : le double chiffrement la rendrait illisible.
    """
    from app.services.encryption import encrypt_value, is_value_encrypted

    if not env:
        return {}
    return {
        cle: valeur if is_value_encrypted(valeur) else encrypt_value(valeur)
        for cle, valeur in env.items()
    }


class MCPService:
    """
    Service for managing MCP servers and executing tools.

    Uses stdio transport to communicate with MCP servers.
    """

    def __init__(self, config_path: Path | None = None):
        """Initialize MCP service."""
        # Respecte settings.data_dir (isolation par espace) au lieu de ~/.therese
        # en dur : un espace THERESE_DATA_DIR distinct voyait la config MCP d'un
        # autre espace (finding Codex 16/07).
        from app.config import settings

        self.config_path = config_path or Path(str(settings.data_dir)) / "mcp_servers.json"
        self.servers: dict[str, MCPServer] = {}
        self._processes: dict[str, asyncio.subprocess.Process] = {}
        self._demarrages: dict[str, asyncio.Task[bool]] = {}
        self._arrets_demandes: set[str] = set()
        self._arrets: dict[str, asyncio.Task[bool]] = {}
        self._request_id = 0
        self._pending_requests: dict[int, asyncio.Future] = {}
        self._pending_timestamps: dict[int, float] = {}  # Sprint 2 - PERF-2.14
        # B-350 : échéance PAR REQUÊTE (délai demandé par l'appelant), sinon le
        # ménage tuait à 60 s un appel d'outil autorisé jusqu'à 120 s.
        self._pending_deadlines: dict[int, float] = {}
        self._reader_tasks: dict[str, asyncio.Task] = {}
        self._stderr_reader_tasks: dict[str, asyncio.Task] = {}  # Sprint 2 - PERF-2.8
        # B-1473 : dernières lignes d'erreur de chaque serveur, pour dire
        # pourquoi il s'est arrêté (paquet introuvable, dépendance absente).
        self._dernieres_erreurs: dict[str, deque[str]] = {}
        self._cleanup_task: asyncio.Task | None = None  # Sprint 2 - PERF-2.14

    async def initialize(self):
        """Load saved servers and start enabled ones."""
        await self._load_config()
        # Start cleanup task for pending requests (Sprint 2 - PERF-2.14)
        self._cleanup_task = asyncio.create_task(self._cleanup_pending_requests())
        for server in self.servers.values():
            if server.enabled:
                await self.start_server(server.id)

    async def recharger_la_configuration(self) -> None:
        """B-1498 : relit `mcp_servers.json` après une restauration.

        Le fichier n'était relu qu'au démarrage : jusqu'au redémarrage, la
        liste en mémoire restait celle d'avant, et la première modification
        d'un connecteur la réécrivait sur la configuration restaurée. Les
        connecteurs lancés sont arrêtés ; rien n'est redémarré ici (l'écran
        demande de redémarrer THÉRÈSE).
        """
        for server_id in self._processes.keys() | self._demarrages.keys() | self._arrets.keys():
            await self.stop_server(server_id)
        self.servers = {}
        await self._load_config()

    async def _load_config(self):
        """Load server configurations from disk."""
        if not self.config_path.exists():
            logger.info("No MCP config found, starting fresh")
            return

        a_rechiffrer = False
        try:
            with open(self.config_path) as f:
                data = json.load(f)

            for server_data in data.get("servers", []):
                server = MCPServer(
                    id=server_data["id"],
                    name=server_data["name"],
                    command=server_data["command"],
                    args=server_data.get("args", []),
                    # B-508 : un fichier d'avant le 31/08 porte ses clés en clair ; elles
                    # sont chiffrées au chargement et le fichier est réécrit chiffré.
                    env=_chiffrer_variables(server_data.get("env", {})),
                    enabled=server_data.get("enabled", True),
                    created_at=datetime.fromisoformat(server_data.get("created_at", datetime.now(UTC).isoformat())),
                )
                self.servers[server.id] = server
                logger.info(f"Loaded MCP server config: {server.name}")
                brut = server_data.get("env") or {}
                if any(brut.get(k) != v for k, v in server.env.items()):
                    a_rechiffrer = True

            if a_rechiffrer:
                self._ecrire_config()
                logger.info("Configuration MCP réécrite avec ses variables chiffrées (B-508)")
        except Exception as e:
            # B-457 (05/09/2026) : une corruption disparaissait dans une ligne
            # de journal et tous les connecteurs avec elle. Le fichier fautif
            # est conservé à côté pour diagnostic.
            logger.error(f"Failed to load MCP config: {e}")
            try:
                if self.config_path.exists():
                    horodatage = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
                    copie = self.config_path.with_name(
                        f"{self.config_path.name}.corrompu-{horodatage}"
                    )
                    copie.write_bytes(self.config_path.read_bytes())
                    logger.error("Configuration MCP corrompue conservée dans %s", copie)
            except Exception as copie_err:
                logger.warning("Copie de la configuration corrompue impossible : %s", copie_err)

    async def _save_config(self):
        """Save server configurations to disk (voir _ecrire_config)."""
        self._ecrire_config()

    def _ecrire_config(self) -> None:
        """Écrit la configuration de façon ATOMIQUE.

        B-457 (05/09/2026) : le fichier était ouvert en 'w' AVANT json.dump,
        donc tronqué ; une panne pendant l'écriture laissait 25 octets et
        tous les connecteurs disparaissaient au rechargement. On écrit dans
        un fichier temporaire du même dossier puis on le substitue.
        """
        self.config_path.parent.mkdir(parents=True, exist_ok=True)

        data = {
            "servers": [
                {
                    "id": s.id,
                    "name": s.name,
                    "command": s.command,
                    "args": s.args,
                    "env": s.env,
                    "enabled": s.enabled,
                    "created_at": s.created_at.isoformat(),
                }
                for s in self.servers.values()
            ]
        }

        temporaire = self.config_path.with_name(self.config_path.name + ".tmp")
        try:
            with open(temporaire, "w") as f:
                json.dump(data, f, indent=2)
            os.replace(temporaire, self.config_path)
        finally:
            if temporaire.exists():
                temporaire.unlink(missing_ok=True)

    def add_server(
        self,
        name: str,
        command: str,
        args: list[str] | None = None,
        env: dict[str, str] | None = None,
        enabled: bool = True,
    ) -> MCPServer:
        """Add a new MCP server configuration."""
        # Detect duplicates (same command + args)
        check_args = args or []
        for existing in self.servers.values():
            if existing.command == command and existing.args == check_args:
                raise ValueError(
                    f"Un serveur MCP avec la meme commande existe deja : '{existing.name}' (id: {existing.id})"
                )

        server_id = str(uuid.uuid4())[:8]
        server = MCPServer(
            id=server_id,
            name=name,
            command=command,
            args=args or [],
            env=_chiffrer_variables(env),
            enabled=enabled,
        )
        self.servers[server_id] = server
        # B-457 : sauvegarde SYNCHRONE et attendue. Détachée dans une tâche,
        # elle n'existait pas encore au retour et son échec n'était jamais
        # rendu (« Task exception was never retrieved »).
        try:
            self._ecrire_config()
        except Exception:
            self.servers.pop(server_id, None)
            raise
        logger.info(f"Added MCP server: {name} ({server_id})")
        return server

    async def remove_server(self, server_id: str) -> bool:
        """Remove an MCP server."""
        if server_id not in self.servers:
            return False

        await self.stop_server(server_id)
        del self.servers[server_id]
        await self._save_config()
        logger.info(f"Removed MCP server: {server_id}")
        return True

    async def start_server(self, server_id: str) -> bool:
        """Start an MCP server process."""
        while (arret := self._arrets.get(server_id)) is not None:
            await asyncio.shield(arret)

        if server_id not in self.servers:
            logger.error(f"Server not found: {server_id}")
            return False

        demarrage_en_cours = self._demarrages.get(server_id)
        if demarrage_en_cours is not None:
            return await asyncio.shield(demarrage_en_cours)

        server = self.servers[server_id]
        if server.status == MCPServerStatus.RUNNING:
            logger.warning(f"Server already running: {server.name}")
            return True

        demarrage = asyncio.get_running_loop().create_task(self._demarrer_serveur(server))
        self._demarrages[server_id] = demarrage
        try:
            return await asyncio.shield(demarrage)
        except asyncio.CancelledError:
            if server_id not in self._arrets_demandes:
                demarrage.cancel()
            await asyncio.gather(demarrage, return_exceptions=True)
            raise
        finally:
            self._demarrages.pop(server_id, None)
            self._arrets_demandes.discard(server_id)

    async def _demarrer_serveur(self, server: MCPServer, *, repli_xmlrpc: bool = False) -> bool:
        server_id = server.id
        try:
            # Après une rupture de la liaison, fermer l'ancien transport
            # avant de remplacer son processus et ses lecteurs.
            if server_id in self._processes:
                await self._arreter_processus(server_id)
            if server_id in self._arrets_demandes:
                server.status = MCPServerStatus.STOPPED
                server.error = None
                return False

            server.status = MCPServerStatus.STARTING
            server.error = None
            server.aide = None
            server.connecte_en_tant_que = None
            self._dernieres_erreurs[server_id] = deque(maxlen=20)

            # Validate command and args (SEC-001)
            validate_mcp_command(server.command, server.args)

            # Merge environment et dechiffrer les env vars (Phase 5 - MCP Security)
            from app.services.encryption import decrypt_value, is_value_encrypted

            # Env minimal pour subprocess MCP (SEC-005)
            # Ne PAS copier tout os.environ pour eviter de leaker les cles API
            home = os.environ.get("HOME", os.path.expanduser("~"))

            # BUG-062, BUG-078, R3 v0.11.4 : PATH enrichi unifié
            # (macOS/Linux/Windows, factorisé via build_mcp_enriched_path)
            enriched_path = build_mcp_enriched_path()

            env = {
                "PATH": enriched_path,
                "HOME": home,
                "USER": os.environ.get("USER", ""),
                "LANG": os.environ.get("LANG", "en_US.UTF-8"),
                "TERM": os.environ.get("TERM", "xterm-256color"),
                "NODE_PATH": os.environ.get("NODE_PATH", ""),
                "TMPDIR": os.environ.get("TMPDIR", "/tmp"),
            }
            # Ajouter npm/node paths si presents
            for key in ["NVM_DIR", "NVM_BIN", "NPM_CONFIG_PREFIX"]:
                if key in os.environ:
                    env[key] = os.environ[key]
            # 0.90.2 (B1) : proxy et certificats d'entreprise, pour que uvx et
            # npx téléchargent le connecteur derrière un proxy. Noms seuls,
            # jamais journalisés (une adresse de proxy peut porter un mot de passe).
            ajouter_variables_reseau(env, os.environ)
            # Sans SYSTEMROOT, uv échoue à résoudre les noms sous Windows
            # (erreur 11003). Le réglage du connecteur reste prioritaire.
            ajouter_variables_systeme_windows(env, os.environ)
            decrypted_env = {}
            for key, value in server.env.items():
                if is_value_encrypted(value):
                    try:
                        decrypted_env[key] = decrypt_value(value)
                    except Exception as e:
                        logger.error(f"Failed to decrypt env var {key}: {e}")
                        decrypted_env[key] = value
                else:
                    decrypted_env[key] = value
            appliquer_env_propre(env, decrypted_env)
            if repli_xmlrpc:
                env["ODOO_RPC_TRANSPORT"] = "xmlrpc"

            # Build command - résoudre le chemin complet avec le PATH enrichi
            resolved_cmd = resolve_mcp_command(server.command, env.get("PATH")) or server.command
            cmd = [resolved_cmd] + server.args

            # Start process with stdio transport
            process = await asyncio.create_subprocess_exec(
                *cmd,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                env=env,
            )

            self._processes[server_id] = process
            if server_id in self._arrets_demandes:
                await self._arreter_processus(server_id)
                return False

            # Start reader tasks (stdout and stderr)
            self._reader_tasks[server_id] = asyncio.create_task(
                self._read_server_output(server_id)
            )
            # Sprint 2 - PERF-2.8: Read stderr to log errors without blocking
            self._stderr_reader_tasks[server_id] = asyncio.create_task(
                self._read_server_stderr(server_id)
            )

            # Initialize the server (send initialize request)
            try:
                await self._initialize_server(server_id)
            except RuntimeError as erreur:
                # Une seule reprise avant toute authentification. Le début de
                # cette méthode ferme le premier processus et ses lecteurs,
                # vérifie les arrêts demandés et réinitialise le diagnostic.
                if repli_xmlrpc or server.command != "uvx" or not repli_xmlrpc_possible(
                    server.args, env, str(erreur)
                ):
                    raise
                return await self._demarrer_serveur(server, repli_xmlrpc=True)

            # Get available tools
            await self._list_tools(server_id)

            if server.status == MCPServerStatus.ERROR:
                raise RuntimeError(server.error)
            if est_serveur_odoo(server.args):
                await self._controler_connexion_odoo(server)
            server.status = MCPServerStatus.RUNNING
            logger.info(f"Started MCP server: {server.name} (PID {process.pid})")
            return True

        except asyncio.CancelledError:
            await self._arreter_processus(server_id)
            if server_id in self._arrets_demandes:
                server.status = MCPServerStatus.STOPPED
                return False
            server.status = MCPServerStatus.ERROR
            server.error = "Le démarrage du serveur MCP a été interrompu."
            raise
        except Exception as e:
            await self._arreter_processus(server_id)
            if server_id in self._arrets_demandes:
                server.status = MCPServerStatus.STOPPED
                return False
            server.status = MCPServerStatus.ERROR
            server.error = f"Commande introuvable : {server.command}" if isinstance(e, FileNotFoundError) else str(e)
            if not isinstance(e, FileNotFoundError):
                # Le détail n'affiche que les trois dernières lignes : le
                # classement lit toute la sortie gardée (l'adresse de pypi est
                # plus haut dans celle de uv).
                trace = "\n".join([server.error, *self._dernieres_erreurs.get(server_id, ())])
                if est_serveur_odoo(server.args):
                    server.aide = traduire_erreur_odoo(trace, _odoo_sans_module(server.env))
                elif est_echec_de_telechargement(trace):
                    server.aide = AIDE_TELECHARGEMENT_GENERIQUE
            logger.error(f"Failed to start {server.name}: {server.error}")
            return False

    async def _controler_connexion_odoo(self, server: MCPServer) -> None:
        """Lot odoo3 : un appel de lecture sans effet après le démarrage.

        `get_current_context` ne rend que l'utilisateur, son fuseau et sa
        société (README 0.9.0, vérifié sur un Odoo 18 d'essai). Contrôle
        interne : il ne passe ni par le modèle ni par une carte de
        confirmation. Un échec lève, et le démarrage finit en erreur avec
        sa phrase lisible.
        """
        resultat = await self._send_request(server.id, "tools/call", {
            "name": OUTIL_DE_CONTROLE,
            "arguments": {},
        }, timeout=30.0)
        reussi, utilisateur, trace = lire_controle(resultat)
        if not reussi:
            raise RuntimeError(f"Contrôle de connexion à Odoo : {trace}")
        server.connecte_en_tant_que = utilisateur

    async def stop_server(self, server_id: str) -> bool:
        """Arrête le processus ou attend que le démarrage cède ses ressources."""
        demarrage = self._demarrages.get(server_id)
        if demarrage is not None and not demarrage.done():
            if server_id not in self._arrets_demandes:
                self._arrets_demandes.add(server_id)
                # Avant d'avoir le processus, laisser sa création rendre le
                # descripteur. Ensuite, interrompre l'initialisation MCP.
                if server_id in self._processes:
                    demarrage.cancel()
            await asyncio.shield(demarrage)
            return True
        return await self._arreter_processus(server_id)

    async def _arreter_processus(self, server_id: str) -> bool:
        # Le nettoyage survit à la requête qui l'a demandé. Les autres
        # arrêts attendent le même résultat et les démarrages attendent sa fin.
        arret = self._arrets.get(server_id)
        if arret is None:
            process = self._processes.pop(server_id, None)
            if process is None:
                return False
            arret = asyncio.create_task(self._terminer_processus(server_id, process))
            self._arrets[server_id] = arret
        return await asyncio.shield(arret)

    async def _terminer_processus(self, server_id: str, process: asyncio.subprocess.Process) -> bool:
        try:
            try:
                process.terminate()
                await asyncio.wait_for(process.wait(), timeout=5.0)
            except asyncio.TimeoutError:
                try:
                    process.kill()
                    await process.wait()
                except ProcessLookupError:
                    pass
            except ProcessLookupError:
                pass

            # Attendre la fin effective des lecteurs avant de rendre la main.
            lecteurs = [
                t for t in (
                    self._reader_tasks.pop(server_id, None),
                    self._stderr_reader_tasks.pop(server_id, None),
                ) if t is not None
            ]
            for lecteur in lecteurs:
                lecteur.cancel()
            if lecteurs:
                await asyncio.gather(*lecteurs, return_exceptions=True)

            if server_id in self.servers:
                self.servers[server_id].status = MCPServerStatus.STOPPED
                self.servers[server_id].tools = []

            logger.info(f"Stopped MCP server: {server_id}")
            return True
        finally:
            self._arrets.pop(server_id, None)

    async def _read_server_output(self, server_id: str):
        """Read and process output from MCP server."""
        process = self._processes.get(server_id)
        if not process or not process.stdout:
            return

        try:
            while True:
                line = await process.stdout.readline()
                if not line:
                    break

                try:
                    message = json.loads(line.decode())
                    await self._handle_server_message(server_id, message)
                except json.JSONDecodeError:
                    logger.debug(f"Non-JSON output from {server_id}: {line.decode().strip()}")

            erreur = "Le connecteur ne répond plus. Clique sur Démarrer pour rétablir l’accès."
        except asyncio.CancelledError:
            return
        except Exception as e:
            logger.error(f"Error reading from {server_id}: {e}")
            erreur = str(e)

        # Un arrêt demandé retire déjà ce processus. Son lecteur ne doit
        # modifier ni l'état arrêté ni celui d'un transport plus récent.
        serveur = self.servers.get(server_id)
        if serveur is not None and self._processes.get(server_id) is process:
            serveur.status = MCPServerStatus.ERROR
            serveur.error = erreur
            serveur.tools = []

    async def _read_server_stderr(self, server_id: str):
        """
        Read and log stderr output from MCP server (Sprint 2 - PERF-2.8).

        This prevents stderr buffer from filling up and blocking the process.
        Errors are logged but don't interrupt server operation.
        """
        process = self._processes.get(server_id)
        if not process or not process.stderr:
            return

        server_name = self.servers.get(server_id, MCPServer(id=server_id, name=server_id, command="")).name

        try:
            while True:
                line = await process.stderr.readline()
                if not line:
                    break

                stderr_text = line.decode().strip()
                if stderr_text:
                    self._dernieres_erreurs.setdefault(server_id, deque(maxlen=20)).append(stderr_text)
                    # Log at appropriate level based on content
                    lower_text = stderr_text.lower()
                    if "error" in lower_text or "fatal" in lower_text:
                        logger.error(f"[MCP:{server_name}] {stderr_text}")
                    elif "warn" in lower_text:
                        logger.warning(f"[MCP:{server_name}] {stderr_text}")
                    else:
                        logger.debug(f"[MCP:{server_name}] {stderr_text}")

        except asyncio.CancelledError:
            pass
        except Exception as e:
            logger.warning(f"Error reading stderr from {server_id}: {e}")

    async def _cleanup_pending_requests(self):
        """
        Periodically clean up stale pending requests (Sprint 2 - PERF-2.14).

        Requests older than 60 seconds are cancelled to prevent memory leaks.
        """
        import time
        CLEANUP_INTERVAL = 30  # Check every 30 seconds

        try:
            while True:
                await asyncio.sleep(CLEANUP_INTERVAL)

                stale_ids = self._purger_les_requetes_echues(time.time())
                if stale_ids:
                    logger.info(f"Cleaned up {len(stale_ids)} stale MCP pending requests")

        except asyncio.CancelledError:
            pass
        except Exception as e:
            logger.error(f"Error in pending requests cleanup: {e}")

    def _purger_les_requetes_echues(self, now: float) -> list[int]:
        """Tue les requêtes dont l'échéance PROPRE est dépassée (B-350)."""
        REQUEST_TIMEOUT = 60
        stale_ids = []
        for request_id, timestamp in list(self._pending_timestamps.items()):
            echeance = self._pending_deadlines.get(request_id, timestamp + REQUEST_TIMEOUT)
            if now > echeance:
                stale_ids.append(request_id)
        for request_id in stale_ids:
            self._pending_timestamps.pop(request_id, None)
            self._pending_deadlines.pop(request_id, None)
            future = self._pending_requests.pop(request_id, None)
            if future is not None and not future.done():
                future.set_exception(
                    asyncio.TimeoutError(f"Request {request_id} timed out (échéance dépassée)")
                )
            logger.warning(f"Cleaned up stale pending request: {request_id}")
        return stale_ids

    async def _handle_server_message(self, server_id: str, message: dict):
        """Handle a message from an MCP server."""
        msg_id = message.get("id")

        if msg_id and msg_id in self._pending_requests:
            # This is a response to a request
            future = self._pending_requests.pop(msg_id)
            self._pending_timestamps.pop(msg_id, None)  # Sprint 2 - PERF-2.14
            self._pending_deadlines.pop(msg_id, None)
            if "error" in message:
                future.set_exception(Exception(message["error"].get("message", "Unknown error")))
            else:
                future.set_result(message.get("result"))

    async def _send_request(
        self, server_id: str, method: str, params: dict | None = None, timeout: float = 60.0,
    ) -> Any:
        """Send a JSON-RPC request to an MCP server."""
        import time

        if server_id not in self._processes:
            raise RuntimeError(f"Server not running: {server_id}")

        process = self._processes[server_id]
        if not process.stdin:
            raise RuntimeError(f"No stdin for server: {server_id}")

        self._request_id += 1
        request_id = self._request_id

        request = {
            "jsonrpc": "2.0",
            "id": request_id,
            "method": method,
        }
        if params:
            request["params"] = params

        # Create future for response
        future: asyncio.Future = asyncio.Future()
        self._pending_requests[request_id] = future
        self._pending_timestamps[request_id] = time.time()  # Sprint 2 - PERF-2.14
        self._pending_deadlines[request_id] = time.time() + timeout + 5.0  # B-350

        # B-1473 : attendre la réponse OU la fin du processus. Un serveur mort
        # avant de répondre (paquet npm introuvable) faisait attendre le délai
        # entier, 90 s pour `initialize`, puis disait « Request timeout » sans
        # la cause.
        fin_du_processus = None
        try:
            # Même un pipe fermé pendant l'envoi doit libérer la requête.
            request_line = json.dumps(request) + "\n"
            process.stdin.write(request_line.encode())
            await process.stdin.drain()
            fin_du_processus = asyncio.ensure_future(process.wait())
            await asyncio.wait(
                {future, fin_du_processus}, timeout=timeout, return_when=asyncio.FIRST_COMPLETED,
            )
            if not future.done() and fin_du_processus.done():
                # Ce qu'il a écrit avant de sortir se lit jusqu'au bout.
                await self._laisser_les_lecteurs_finir(server_id)
            if future.done():
                return future.result()
            if fin_du_processus.done():
                raise RuntimeError(self._cause_de_l_arret(server_id, method, process.returncode))
            raise RuntimeError(f"Request timeout: {method}")
        finally:
            if fin_du_processus is not None and not fin_du_processus.done():
                fin_du_processus.cancel()
            self._pending_requests.pop(request_id, None)
            self._pending_timestamps.pop(request_id, None)  # Sprint 2 - PERF-2.14
            self._pending_deadlines.pop(request_id, None)
            if not future.done():
                future.cancel()

    async def _laisser_les_lecteurs_finir(self, server_id: str) -> None:
        lecteurs = [
            t for t in (self._reader_tasks.get(server_id), self._stderr_reader_tasks.get(server_id))
            if t is not None
        ]
        if lecteurs:
            await asyncio.wait(lecteurs, timeout=2.0)

    def _cause_de_l_arret(self, server_id: str, method: str, code: int | None) -> str:
        lignes = list(self._dernieres_erreurs.get(server_id, ()))[-3:]
        cause = " | ".join(lignes)[:500]
        debut = f"Le serveur s'est arrêté avant de répondre ({method}, code {code})"
        return f"{debut} : {cause}" if cause else debut

    async def _initialize_server(self, server_id: str):
        """Send initialize request to MCP server."""
        try:
            # BUG-062: timeout 90s pour l'init (npx télécharge le package au premier lancement)
            result = await self._send_request(server_id, "initialize", {
                "protocolVersion": "2024-11-05",
                "capabilities": {
                    "tools": {},
                },
                "clientInfo": {
                    "name": "THERESE",
                    "version": "2.0",
                },
            }, timeout=90.0)
            logger.info(f"Initialized MCP server {server_id}: {result}")

            # Send initialized notification
            await self._send_notification(server_id, "notifications/initialized", {})

        except Exception as e:
            logger.error(f"Failed to initialize {server_id}: {e}")
            raise

    async def _send_notification(self, server_id: str, method: str, params: dict | None = None):
        """Send a JSON-RPC notification (no response expected)."""
        if server_id not in self._processes:
            return

        process = self._processes[server_id]
        if not process.stdin:
            return

        notification = {
            "jsonrpc": "2.0",
            "method": method,
        }
        if params:
            notification["params"] = params

        notification_line = json.dumps(notification) + "\n"
        process.stdin.write(notification_line.encode())
        await process.stdin.drain()

    async def _list_tools(self, server_id: str):
        """Get list of available tools from MCP server."""
        try:
            result = await self._send_request(server_id, "tools/list", {})
            tools = result.get("tools", [])

            server = self.servers[server_id]
            server.tools = [
                MCPTool(
                    name=t["name"],
                    description=t.get("description", ""),
                    input_schema=t.get("inputSchema", {}),
                    server_id=server_id,
                )
                for t in tools
            ]
            # Lot odoo4 : en lecture seule, les outils d'écriture ne sont ni
            # proposés au modèle ni comptés à l'écran.
            if est_serveur_odoo(server.args):
                server.tools = outils_proposes(server.tools, _odoo_lecture_seule(server))
            logger.info(f"Server {server.name} has {len(server.tools)} tools")

        except Exception as e:
            logger.error(f"Failed to list tools for {server_id}: {e}")

    async def call_tool(
        self,
        server_id: str,
        tool_name: str,
        arguments: dict | None = None,
    ) -> ToolCallResult:
        """Execute a tool on an MCP server."""
        import time
        start_time = time.time()

        if server_id not in self.servers:
            return ToolCallResult(
                tool_name=tool_name,
                server_id=server_id,
                success=False,
                error="Server not found",
            )

        if self.servers[server_id].status != MCPServerStatus.RUNNING:
            return ToolCallResult(
                tool_name=tool_name,
                server_id=server_id,
                success=False,
                error="Server not running",
            )

        if _odoo_lecture_seule(self.servers[server_id]) and tool_name not in OUTILS_LECTURE_ODOO:
            # Lot odoo4 : un nom d'outil d'écriture inventé ne part pas ; le
            # serveur refuserait aussi de son côté.
            return ToolCallResult(
                tool_name=tool_name,
                server_id=server_id,
                success=False,
                error="Write operation refused: this Odoo connection is read-only.",
            )

        # L'enveloppe d'une confirmation contient des données du moteur qui
        # ne font pas partie du contrat MCP. Les noms publics, même avec un
        # underscore, sont préservés à l'identique.
        from app.services.tool_confirmations import ArgumentsConfirmes
        publics = arguments.publics if isinstance(arguments, ArgumentsConfirmes) else arguments
        try:
            result = await self._send_request(server_id, "tools/call", {
                "name": tool_name,
                "arguments": dict(publics or {}),
            }, timeout=120.0)

            execution_time = (time.time() - start_time) * 1000
            erreur = None
            if isinstance(result, dict) and result.get("isError") is True:
                contenu = result.get("content")
                textes = [
                    bloc["text"].strip()
                    for bloc in contenu
                    if isinstance(bloc, dict) and bloc.get("type") == "text"
                    and isinstance(bloc.get("text"), str) and bloc["text"].strip()
                ] if isinstance(contenu, list) else []
                erreur = "\n".join(textes) or "Le connecteur a signalé un échec."

            return ToolCallResult(
                tool_name=tool_name,
                server_id=server_id,
                success=erreur is None,
                result=result,
                error=erreur,
                execution_time_ms=execution_time,
            )

        except Exception as e:
            execution_time = (time.time() - start_time) * 1000
            logger.error(f"Tool call failed: {tool_name} on {server_id}: {e}")
            return ToolCallResult(
                tool_name=tool_name,
                server_id=server_id,
                success=False,
                error=str(e),
                execution_time_ms=execution_time,
            )

    def get_all_tools(self) -> list[MCPTool]:
        """Get all tools from all running servers."""
        tools = []
        for server in self.servers.values():
            if server.status == MCPServerStatus.RUNNING:
                tools.extend(server.tools)
        return tools

    def get_tools_for_llm(self) -> list[dict]:
        """
        Get tools formatted for LLM function calling.

        Returns tools in OpenAI/Anthropic compatible format.
        """
        tools = []
        for tool in self.get_all_tools():
            tools.append({
                "type": "function",
                "function": {
                    "name": f"{tool.server_id}__{tool.name}",  # Prefix with server ID
                    "description": tool.description,
                    "parameters": tool.input_schema,
                },
            })
        return tools

    async def execute_tool_call(self, tool_call_name: str, arguments: dict) -> ToolCallResult:
        """
        Execute a tool call from LLM response.

        Tool name format: {server_id}__{tool_name}
        """
        if "__" not in tool_call_name:
            return ToolCallResult(
                tool_name=tool_call_name,
                server_id="unknown",
                success=False,
                error="Invalid tool name format",
            )

        server_id, tool_name = tool_call_name.split("__", 1)
        return await self.call_tool(server_id, tool_name, arguments)

    def list_servers(self) -> list[dict]:
        """Get list of all configured servers."""
        return [s.to_dict() for s in self.servers.values()]

    async def shutdown(self):
        """Stop all servers and cleanup."""
        # Cancel cleanup task (Sprint 2 - PERF-2.14)
        if self._cleanup_task:
            self._cleanup_task.cancel()
            self._cleanup_task = None

        for server_id in self._processes.keys() | self._demarrages.keys() | self._arrets.keys():
            await self.stop_server(server_id)

        # Clear any remaining pending requests
        for future in self._pending_requests.values():
            if not future.done():
                future.cancel()
        self._pending_requests.clear()
        self._pending_timestamps.clear()
        self._pending_deadlines.clear()

        logger.info("MCP service shut down")


# Global instance
_mcp_service: MCPService | None = None


def get_mcp_service() -> MCPService:
    """Get global MCP service instance."""
    global _mcp_service
    if _mcp_service is None:
        _mcp_service = MCPService()
    return _mcp_service


async def initialize_mcp_service():
    """Initialize the global MCP service."""
    service = get_mcp_service()
    await service.initialize()
    return service
