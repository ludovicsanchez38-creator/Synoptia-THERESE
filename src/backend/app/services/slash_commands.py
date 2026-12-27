"""
THERESE v2 - Commandes slash deterministes (sans LLM).

Regression #bugs-21052026 : /contact, /projet, /rdv passaient par le LLM
(interpretation non deterministe), qui creait des entites EN MASSE et ne
respectait pas l'intention. On les execute desormais directement en CRUD,
sans appel LLM ni boucle d'outils, avec deduplication cote memory_tools.

Syntaxe :
  /contact Prenom Nom [email=... tel=... societe=...]
  /projet Nom du projet [budget=1000 statut=active desc=...]
  /rdv Titre [date=2026-06-03T14:00]

Directives inline (suggestion Dr_logic-3D, avril + 07/07/2026) : les memes
commandes deterministes, insérables N'IMPORTE OU dans un prompt et cumulables :
  [contact: Jean Dupont email=jean@exemple.fr]
  [rdv: Point projet date=2026-07-10T14:00]
Les créations de rendez-vous sont préparées avant l'appel LLM, puis restent en
attente d'une confirmation humaine. Le reste du message suit le flux normal.
"""

import json
import logging
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from app.services.memory_tools import execute_create_contact, execute_create_project
from app.services.tool_confirmations import register_pending
from app.services.workspace_tools import get_calendar_confirmation_destination
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)

DETERMINISTIC_COMMANDS = {"contact", "projet", "rdv"}

# Alias acceptes dans les directives inline [action: ...]
_INLINE_ALIASES = {
    "contact": "contact",
    "projet": "projet",
    "project": "projet",
    "rdv": "rdv",
    "rendez-vous": "rdv",
    "rendezvous": "rdv",
    "evenement": "rdv",
    "événement": "rdv",
}

# Directive inline [action: arguments] - action alphabetique, arguments sans ']'
_INLINE_CMD = re.compile(r"\[([a-zà-ÿ-]+)\s*:\s*([^\]\n]*)\]", re.IGNORECASE)

# Garde-fou anti-abus : au-dela, les directives suivantes sont ignorees
MAX_INLINE_COMMANDS = 10


@dataclass(frozen=True)
class SlashCommandOutcome:
    """Résultat texte et éventuelle action encore en attente de confirmation."""

    content: str
    confirmation: dict[str, Any] | None = None


def parse_inline_commands(message: str) -> tuple[str, list[tuple[str, str]]]:
    """Extrait les directives inline [action: arguments] d'un message.

    Seules les actions connues (_INLINE_ALIASES) sont extraites - un simple
    « [note: penser à X] » dans un texte n'est PAS une directive et reste
    intact dans le message.

    Retourne (message nettoye, [(commande canonique, arguments), ...]).
    """
    if not message or "[" not in message:
        return (message or "").strip(), []

    commands: list[tuple[str, str]] = []

    def _extract(m: re.Match[str]) -> str:
        action = m.group(1).strip().lower()
        canonical = _INLINE_ALIASES.get(action)
        if canonical is None or len(commands) >= MAX_INLINE_COMMANDS:
            return m.group(0)  # pas une directive connue : on laisse tel quel
        commands.append((canonical, m.group(2).strip()))
        return ""

    cleaned = _INLINE_CMD.sub(_extract, message)
    # Nettoyage des espaces laisses par les extractions
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned)
    cleaned = re.sub(r"^[ \t]+$", "", cleaned, flags=re.MULTILINE)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned).strip()
    return cleaned, commands

# Alias de cles -> nom canonique d'argument
_KEY_ALIASES = {
    "email": "email", "mail": "email",
    "tel": "phone", "telephone": "phone", "téléphone": "phone", "phone": "phone",
    "societe": "company", "société": "company", "company": "company", "entreprise": "company",
    "budget": "budget",
    "statut": "status", "status": "status",
    "desc": "description", "description": "description",
    "date": "date", "quand": "date",
}

# Detecte le premier token "cle=" (debut de la zone cle=valeur)
_KV_HEAD = re.compile(r"[A-Za-zÀ-ÿ]+=", re.UNICODE)
# Capture chaque paire cle=valeur (valeur jusqu'a la prochaine cle= ou la fin)
_KV_PAIR = re.compile(r"([A-Za-zÀ-ÿ]+)=(.*?)(?=\s+[A-Za-zÀ-ÿ]+=|$)", re.UNICODE | re.DOTALL)


def parse_slash_command(message: str) -> tuple[str, str] | None:
    """Detecte une commande deterministe en tete de message.

    Retourne (command, rest) si le message commence par une commande connue,
    sinon None (le message suit alors le flux LLM normal).
    """
    if not message:
        return None
    stripped = message.lstrip()
    if not stripped.startswith("/"):
        return None
    body = stripped[1:]
    name, _, rest = body.partition(" ")
    name = name.strip().lower()
    if name not in DETERMINISTIC_COMMANDS:
        return None
    return name, rest.strip()


def _split_positional_and_kwargs(rest: str) -> tuple[str, dict[str, str]]:
    """Separe le texte positionnel des paires cle=valeur."""
    head = _KV_HEAD.search(rest)
    if not head:
        return rest.strip(), {}
    positional = rest[: head.start()].strip()
    kv_part = rest[head.start():]
    kwargs: dict[str, str] = {}
    for m in _KV_PAIR.finditer(kv_part):
        key = m.group(1).strip().lower()
        val = m.group(2).strip()
        canon = _KEY_ALIASES.get(key)
        if canon and val:
            kwargs[canon] = val
    return positional, kwargs


def _cles_ignorees(rest: str, lues: set[str]) -> str:
    """B-1303 : phrase qui nomme les options tapées que la commande ne lit pas
    (inconnues, ou propres à une autre commande) ; vide s'il n'y en a pas."""
    head = _KV_HEAD.search(rest)
    if not head:
        return ""
    ignorees: list[str] = []
    for m in _KV_PAIR.finditer(rest[head.start():]):
        cle = m.group(1).strip().lower()
        if _KEY_ALIASES.get(cle) not in lues and cle not in ignorees:
            ignorees.append(cle)
    return f" Option(s) ignorée(s) : {', '.join(ignorees)}." if ignorees else ""


async def _do_contact(
    rest: str,
    session: AsyncSession,
    scope: str | None = None,
    scope_id: str | None = None,
    conversation_id: str | None = None,
) -> str:
    positional, kw = _split_positional_and_kwargs(rest)
    tokens = positional.split()
    first_name = tokens[0] if tokens else ""
    last_name = " ".join(tokens[1:]) if len(tokens) > 1 else ""
    if not first_name and not kw.get("company"):
        return "Indique au moins un nom : `/contact Prénom Nom` (ou `/contact Prénom societe=...`)."

    args = {
        "first_name": first_name,
        "last_name": last_name,
        "email": kw.get("email"),
        "phone": kw.get("phone"),
        "company": kw.get("company"),
    }
    result = json.loads(
        await execute_create_contact(
            args, session, scope=scope, scope_id=scope_id,
            conversation_id=conversation_id,
        )
    )
    if result.get("error"):
        return f"Impossible de créer le contact : {result['error']}"
    name = result.get("display_name", "contact")
    ignorees = _cles_ignorees(rest, {"email", "phone", "company"})
    if result.get("already_existed"):
        # B-1261 : ce qui a été saisi et n'est pas écrit est dit, comme /projet.
        ignores = result.get("champs_ignores", [])
        suite = f" Non appliqué : {', '.join(ignores)}." if ignores else ""
        return f"Contact **{name}** déjà en mémoire, je le réutilise (pas de doublon).{suite}{ignorees}"
    return f"Contact **{name}** créé en mémoire.{ignorees}"


async def _do_projet(
    rest: str,
    session: AsyncSession,
    scope: str | None = None,
    scope_id: str | None = None,
    conversation_id: str | None = None,
) -> str:
    positional, kw = _split_positional_and_kwargs(rest)
    name = positional.strip()
    if not name:
        return "Indique un nom de projet : `/projet Nom du projet [budget=... statut=...]`."

    budget: float | str | None = None
    if kw.get("budget"):
        brut = kw["budget"]
        try:
            budget = float(
                brut.replace(",", ".").replace("€", "").replace("\u00a0", "").replace(" ", "")
            )
        except ValueError:
            # B-1257 : la valeur brute part à l'outil, qui l'écarte ET le dit ;
            # la jeter ici faisait répondre « Projet créé » sans le budget.
            budget = brut

    args = {
        "name": name,
        "description": kw.get("description"),
        # B-1252 : pas de statut injecté ; l'outil prend « active » à la
        # création, et un projet réutilisé ne se voit rien reprocher.
        "status": kw.get("status"),
        "budget": budget,
    }
    result = json.loads(
        await execute_create_project(
            args, session, scope=scope, scope_id=scope_id,
            conversation_id=conversation_id,
        )
    )
    if result.get("error"):
        return f"Impossible de créer le projet : {result['error']}"
    pname = result.get("name", "projet")
    # B-1238 : ce que l'outil a écarté ou ignoré est dit, pas tu.
    notes = " ".join(f"({e})" for e in result.get("ecarte", []))
    ignorees = _cles_ignorees(rest, {"budget", "status", "description"})
    if result.get("already_existed"):
        ignore = result.get("champs_ignores", [])
        suite = f" Non appliqué : {', '.join(ignore)}." if ignore else ""
        return f"Projet **{pname}** déjà en mémoire, je le réutilise (pas de doublon).{suite}{ignorees}"
    return f"Projet **{pname}** créé en mémoire.{' ' + notes if notes else ''}{ignorees}"


async def _prepare_rdv(
    rest: str, session: AsyncSession, conversation_id: str | None = None
) -> SlashCommandOutcome:
    positional, kw = _split_positional_and_kwargs(rest)
    title = positional.strip()
    if not title:
        return SlashCommandOutcome("Indique un titre : `/rdv Titre date=2026-06-03T14:00`.")
    date_str = kw.get("date")
    if not date_str:
        return SlashCommandOutcome(
            "Pour créer un rendez-vous, précise une date au format ISO : "
            "`/rdv " + title + " date=2026-06-03T14:00`."
        )
    try:
        start = datetime.fromisoformat(date_str)
    except ValueError:
        return SlashCommandOutcome(
            f"Date invalide : '{date_str}'. Format attendu ISO 8601, ex : 2026-06-03T14:00."
        )
    end = start + timedelta(hours=1)
    destination = await get_calendar_confirmation_destination(session)
    if destination.get("error"):
        return SlashCommandOutcome(destination["error"])
    arguments = {
        "summary": title,
        "start": start.isoformat(),
        "end": end.isoformat(),
        "description": kw.get("description"),
        "timezone": "Europe/Paris",
        "_confirmation_destination": destination,
        # Directive explicite : aucun contexte documentaire lu par le modèle.
        "_provenance_documents": "sans_document",
    }
    confirmation_id = register_pending(
        "create_calendar_event", arguments, conversation_id=conversation_id
    )
    return SlashCommandOutcome(
        content=(
            f"Rendez-vous préparé : **{title}**, le "
            f"{start.strftime('%d/%m/%Y à %H:%M')}. Rien n'est créé avant ta confirmation."
            # B-1314 : comme /contact et /projet (B-1303).
            f"{_cles_ignorees(rest, {'date', 'description'})}"
        ),
        confirmation={
            "confirmation_id": confirmation_id,
            "tool_name": "create_calendar_event",
            "arguments": arguments,
        },
    )


async def execute_slash_command_outcome(
    command: str,
    rest: str,
    session: AsyncSession,
    scope: str | None = None,
    scope_id: str | None = None,
    conversation_id: str | None = None,
) -> SlashCommandOutcome:
    """Exécute une commande sûre ou prépare une mutation à confirmer.

    0.43 : `/contact` crée une entité. Sans le périmètre de la conversation,
    elle naissait GLOBALE — donc lisible depuis tous les dossiers clients, y
    compris quand la commande était lancée depuis une conversation de projet.
    """
    if command == "contact":
        return SlashCommandOutcome(
            await _do_contact(
                rest, session, scope=scope, scope_id=scope_id,
                conversation_id=conversation_id,
            )
        )
    if command == "projet":
        return SlashCommandOutcome(
            await _do_projet(
                rest, session, scope=scope, scope_id=scope_id,
                conversation_id=conversation_id,
            )
        )
    if command == "rdv":
        return await _prepare_rdv(rest, session, conversation_id)
    return SlashCommandOutcome(f"Commande inconnue : /{command}")


async def execute_slash_command(command: str, rest: str, session: AsyncSession) -> str:
    """Compatibilité : retourne le texte, sans jamais exécuter un rendez-vous."""
    return (await execute_slash_command_outcome(command, rest, session)).content
