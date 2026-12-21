"""
THERESE v2 - Data Router (RGPD)

Endpoints for data export, deletion and privacy compliance.

US-SEC-02: Export toutes les donnees utilisateur
US-SEC-05: Logs d'activite
"""

import asyncio
import json
import logging
import re
from collections import Counter
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from tarfile import TarInfo
from typing import Any, get_args
from urllib.parse import unquote_plus

from app.config import settings
from app.models.database import close_db, get_session
from app.models.entities import (
    Activity,
    AIGeneration,
    BoardDecisionDB,
    BrouillonCourrielLocal,
    Calendar,
    CalendarEvent,
    CloudConsent,
    Contact,
    Conversation,
    Deliverable,
    Document,
    DocumentPiste,
    DocumentSection,
    EmailAccount,
    EmailFollowUp,
    EmailLabel,
    EmailMessage,
    FileMetadata,
    Invoice,
    InvoiceLine,
    MemoryCard,
    MemoryCardUse,
    Message,
    Notification,
    OrigineDocumentaire,
    PlanningResource,
    PlanningSnapshot,
    Preference,
    Prestation,
    Programmation,
    Project,
    PromptTemplate,
    RecuBot,
    Task,
    TaskAllocation,
    TaskDependency,
    TaskSchedule,
    Variable,
)
from app.models.entities_agents import AgentMessage, AgentSession, AgentTask, CodeChange
from app.models.entities_sync import ProjectSyncEntry, ProjectSyncRoot, SyncOperation, SyncPlan
from app.models.processing import ProcessingTask
from app.models.schemas import EtapePipeline, perimetre_normalise
from app.services.audit import (
    ActivityLog,
    AuditAction,
    AuditService,
    log_activity,
)
from app.services.civil_time import heure_locale
from app.services.consignes import (
    DOSSIER_HISTORIQUE,
    FICHIERS_CONSIGNES,
    HISTORIQUE,
    NOM_COPIE,
    SANS_REPLI,
    TEMPORAIRE,
    ecrire_atomiquement,
    entrees_sauvegardees,
    purger_consignes,
    repli_autorise,
    verrou_consignes,
)
from app.services.crm_utils import etiquettes_ecartees, etiquettes_lues
from app.services.encryption import (
    DelaiTrousseauDepasseError,
    decrypt_backup_archive,
    encrypt_backup_archive,
    get_encryption_service,
)
from app.services.error_handler import message_pour_ecran
from app.services.maintenance import maintenance_mode
from app.services.preference_security import est_cle_secrete_de_preference
from app.services.reprise_auto import (
    TEMOIN_RESTAURATION,
    archive_avant_restauration,
    confirmer_restauration,
    nettoyer_restauration_terminee,
    noter_restauration,
)
from fastapi import APIRouter, Body, Depends, HTTPException, Query
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import col, select

logger = logging.getLogger(__name__)

# B-192 : longueur minimale de la phrase de passe d'une sauvegarde chiffrée (P-007).
LONGUEUR_MIN_PASSPHRASE = 12

router = APIRouter()


def _export_row(
    row: Any,
    *,
    exclude: set[str] | None = None,
    json_fields: tuple[str, ...] = (),
) -> dict[str, Any]:
    """Sérialise une ligne SQLModel sans perdre les champs ajoutés au modèle.

    Les colonnes qui contiennent du JSON sous forme de texte sont décodées pour
    produire un export portable. Les secrets de connexion sont exclus par
    l'appelant : un export RGPD contient les données, jamais les identifiants
    permettant d'accéder à un service tiers.
    """
    payload: dict[str, Any] = row.model_dump(mode="json", exclude=exclude or set())
    if isinstance(row, MemoryCard):
        from app.services.memory_cards import date_utc
        for champ in ('created_at', 'updated_at'):
            payload[champ] = date_utc(getattr(row, champ)).isoformat()
    for field in json_fields:
        value = payload.get(field)
        if not isinstance(value, str):
            continue
        try:
            payload[field] = json.loads(value)
        except json.JSONDecodeError:
            # Ne jamais perdre une valeur historique devenue invalide : elle
            # reste exportée telle quelle et pourra être examinée/importée.
            pass
    return payload


# ============================================================
# RGPD Export (US-SEC-02)
# ============================================================


def _cle_de_connexion(cle: str) -> bool:
    nom = cle.lower()
    return (
        est_cle_secrete_de_preference(nom)
        or nom in {"user", "username", "login", "client_id"}
        or nom.endswith(("_user", "_username", "_login", "_client_id"))
    )


_DEBUT_URL = re.compile(r"\b[a-zA-Z][a-zA-Z0-9+.-]*://")
_CARACTERES_DE_SCHEMA = re.compile(r"[a-zA-Z0-9+.-]+")
_INITIALE_DE_SCHEMA = re.compile(r"\b[a-zA-Z]")
# Un nom de paramètre peut suivre un « ; » (ancien séparateur) ; la valeur d'un secret, elle, va jusqu'au « & » ou au « # ».
_NOM_DE_PARAMETRE = re.compile(r"(?<=[?&;#])([^=&;#?]+)=")
_ENTITE_NUMERIQUE = re.compile(r"&#[xX]?[0-9a-fA-F]+;")
_FIN_AUTORITE = "/?#"
_FIN_URL_DANS_UN_TEXTE = "\"'<>\\"
# Ce qui ne peut pas appartenir à un nom d'hôte et ferme une URL dans un texte.
_SEPARATEURS_DE_TEXTE = _FIN_URL_DANS_UN_TEXTE + ",;(){}|^`"
_PONCTUATION_FINALE = ".:!»"


def _debuts_d_urls(texte: str) -> Iterator[tuple[int, int]]:
    """Même reconnaissance que `_DEBUT_URL`, sans réexaminer les suffixes après un point.

    Chaque suite de caractères de schéma est parcourue une seule fois ; seul
    un « :// » à sa fin permet d'y chercher l'initiale à une frontière de mot.
    """
    for schema in _CARACTERES_DE_SCHEMA.finditer(texte):
        if texte[schema.end() : schema.end() + 3] != "://":
            continue
        initiale = _INITIALE_DE_SCHEMA.search(texte, schema.start(), schema.end())
        if initiale:
            yield initiale.start(), schema.end() + 3


def _masquer_parametres_d_une_url(url: str) -> str:
    """Remplace la valeur de chaque paramètre de connexion, sur toute l'étendue de l'URL.

    La lecture ne s'arrête pas à une URL passée en paramètre : `?suite=http://x&password=…`
    et `?suite=http://x/?access_token=…` portent leur secret après elle.
    """
    depart = min((i for i in (url.find("?"), url.find("#")) if i >= 0), default=-1)
    if depart < 0:
        return url
    morceaux: list[str] = []
    position = depart
    for nom in _NOM_DE_PARAMETRE.finditer(url, depart):
        if nom.start() < position or not _cle_de_connexion(unquote_plus(nom.group(1))):
            continue
        fin_valeur = nom.end()
        while fin_valeur < len(url) and url[fin_valeur] != "#":
            if url[fin_valeur] == "&":
                # Dans un attribut HTML, « &#45; » est un caractère de la valeur, pas un séparateur.
                entite = _ENTITE_NUMERIQUE.match(url, fin_valeur)
                if not entite:
                    break
                fin_valeur = entite.end()
                continue
            fin_valeur += 1
        morceaux.extend((url[position : nom.end()], "[REDACTED]"))
        position = fin_valeur
    return url[:depart] + "".join(morceaux) + url[position:]


def _port_plausible(autorite: str) -> bool:
    """`hôte`, `hôte:443`, `hôte:443,` ou une adresse IPv6 entre crochets ; `nom:secret` ne l'est pas."""
    if autorite.startswith("["):
        return True
    _hote, deux_points, suite = autorite.partition(":")
    port = suite.rstrip(_PONCTUATION_FINALE)
    return not deux_points or not port or (port.isascii() and port.isdigit())


def _guillemet_ouvrant(texte: str, schema: int, plancher: int) -> str:
    """Le guillemet ou le chevron qui ouvre la valeur où se trouve l'URL, s'il y en a un.

    `plancher` est la fin du jeton précédent : la lecture arrière ne repasse
    jamais sur un caractère déjà lu, le coût total reste linéaire.
    """
    position = schema - 1
    while position >= plancher and not texte[position].isspace() and texte[position] not in _FIN_URL_DANS_UN_TEXTE:
        position -= 1
    if position >= plancher and texte[position] in "\"'<":
        return texte[position]
    # Dans un attribut HTML, une espace peut séparer le guillemet ouvrant de l'URL (`href=" https://…"`).
    while position >= plancher and texte[position].isspace() and texte[position] not in "\r\n":
        position -= 1
    return texte[position] if position >= plancher and texte[position] in "\"'" else ""


def _debut_de_l_hote(texte: str, debut: int, ouvrant: str, imbriquee: bool) -> int:
    """Où commence l'hôte d'une URL dont l'autorité commence à `debut`.

    L'autorité est lue au plus étroit : elle s'arrête à tout ce qui ne peut pas
    appartenir à un nom d'hôte (espace, guillemet, chevron, virgule,
    parenthèse…), et, pour une URL passée en paramètre d'une autre, au
    séparateur de paramètres. Ce qui y précède le dernier « @ » est un
    identifiant. Un lien HTML ou Markdown suivi d'une adresse e-mail n'est donc
    jamais pris pour un identifiant.

    Un mot de passe saisi tel quel pouvant porter l'un de ces séparateurs, on
    lit au-delà sur deux indices seulement : ce qui précède ne peut pas être un
    hôte et son port (`nom:secret`), ou bien l'URL s'arrête sur un guillemet
    que rien n'a ouvert et qu'une lettre ou un chiffre suit aussitôt. Le « @ »
    doit alors se trouver dans le mot qui suit, sans nouvelle espace. Sans
    indice, une URL s'arrête à son séparateur, quoi qu'il y ait derrière. (Un
    champ qui est une URL entière n'est pas lu ici : voir
    `_masquer_urls_d_un_texte`.)
    """
    fins = _FIN_AUTORITE + ("&;" if imbriquee else "")
    fin = debut
    while fin < len(texte) and not texte[fin].isspace() and texte[fin] not in _SEPARATEURS_DE_TEXTE + fins:
        fin += 1
    arobase = texte.rfind("@", debut, fin)
    if arobase >= 0:
        return arobase + 1
    if fin >= len(texte) or texte[fin] in fins + "\r\n":
        return debut
    fermee = bool(ouvrant) and texte[fin] == (">" if ouvrant == "<" else ouvrant)
    suite = fin
    if not _port_plausible(texte[debut:fin]):
        # `nom:secret` : le mot de passe continue. Derrière le guillemet fermant, il doit suivre aussitôt.
        suite = fin + 1 if fermee else fin
        while not fermee and suite < len(texte) and texte[suite] not in fins + "\r\n" and (
            texte[suite].isspace() or texte[suite] in _SEPARATEURS_DE_TEXTE
        ):
            suite += 1
    elif texte[fin] in "\"'" and not fermee and texte[fin + 1 : fin + 2].isalnum():
        # Un guillemet que rien n'a ouvert, suivi aussitôt d'une lettre ou d'un
        # chiffre : il est dans le mot de passe. Un attribut HTML ou un champ
        # JSON se ferment sur « > », une virgule ou une espace, jamais ainsi.
        suite = fin + 1
    else:
        return debut
    fin_suite = suite
    while fin_suite < len(texte) and not texte[fin_suite].isspace() and texte[fin_suite] not in fins:
        fin_suite += 1
    arobase = texte.rfind("@", suite, fin_suite)
    return arobase + 1 if arobase >= 0 else debut


def _fin_d_une_url_dans_un_texte(url: str) -> int:
    """Où s'arrête vraiment une URL prise dans une phrase, un lien Markdown ou un tableau.

    Ce qui suit cette fin n'est plus masqué : on ne raccourcit donc que si la
    suite est manifestement du texte. Un fermant que l'URL n'a pas ouvert
    (`[texte](https://…)`, mais pas `Page_(test)`), un accent grave ou une
    barre verticale ne ferment l'URL que si la suite a la forme d'un texte :
    plus que de la ponctuation derrière les fermants, un accent grave qui
    termine un code, ou une barre verticale dans une ligne de tableau (qui se
    termine par une barre). Et jamais si cette suite porte un paramètre de
    connexion. Sinon ils font partie de l'URL, et tout part en entier.
    """
    fin = len(url)
    fermants = {")": "(", "]": "[", "}": "{"}
    ouverts = dict.fromkeys(fermants.values(), 0)
    for i, caractere in enumerate(url):
        if caractere in ouverts:
            ouverts[caractere] += 1
        elif caractere in fermants and ouverts[fermants[caractere]]:
            ouverts[fermants[caractere]] -= 1
        elif caractere in fermants or caractere in "`|":
            suite = url[i:].lstrip(")]}")
            ponctuation_seule = not suite.strip(".,;:!?")
            fin_de_code = suite[:1] == "`" and not suite[1:].strip(".,;:!?")
            ligne_de_tableau = suite[:1] == "|" and url.rstrip(".,;:!?").endswith("|")
            porte_un_secret = any(
                _cle_de_connexion(unquote_plus(nom.group(1))) for nom in _NOM_DE_PARAMETRE.finditer(url, i)
            )
            if (ponctuation_seule or fin_de_code or ligne_de_tableau) and not porte_un_secret:
                fin = i
            break
    while fin and url[fin - 1] in ".,;:!?":
        fin -= 1
    return fin


def _masquer_urls_d_un_texte(valeur: str) -> str:
    """Deux passes, sans récursion et en temps linéaire : les identifiants de chaque URL, puis ses paramètres.

    Le reste du texte, casse et ponctuation comprises, sort tel qu'il est entré.
    Un « jeton » est la suite de caractères, sans espace ni guillemet, qui
    contient une URL : ses bornes, son guillemet ouvrant et le début de sa
    requête ne sont calculés qu'une fois, même s'il contient mille URL.
    """
    morceaux = []
    position = 0
    fin_du_jeton = 0
    requete_du_jeton = -1
    ouvrant = ""
    # Un champ qui n'est qu'une URL (adresse d'agenda, hôte de messagerie) se lit
    # comme une bibliothèque d'URL le lit : l'autorité va jusqu'au premier
    # « / », « ? » ou « # », et tout ce qui y précède le dernier « @ » est un
    # identifiant, virgule, guillemet ou parenthèse compris.
    nu = valeur.strip()
    debut_du_champ = len(valeur) - len(valeur.lstrip())
    url_entiere = bool(_DEBUT_URL.match(nu)) and not any(caractere.isspace() for caractere in nu)
    for debut, fin_schema in _debuts_d_urls(valeur):
        if debut < position:
            continue
        nouveau_jeton = debut >= fin_du_jeton
        if nouveau_jeton:
            ouvrant = _guillemet_ouvrant(valeur, debut, fin_du_jeton)
        # Une URL trouvée dans la requête ou le fragment d'une autre lui est imbriquée.
        imbriquee = not nouveau_jeton and 0 <= requete_du_jeton < debut
        morceaux.append(valeur[position:fin_schema])
        if url_entiere and debut == debut_du_champ:
            fin_autorite = fin_schema
            while fin_autorite < len(valeur) and valeur[fin_autorite] not in _FIN_AUTORITE:
                fin_autorite += 1
            position = valeur.rfind("@", fin_schema, fin_autorite) + 1 or fin_schema
        else:
            position = _debut_de_l_hote(valeur, fin_schema, ouvrant, imbriquee)
        if nouveau_jeton or position > fin_du_jeton:
            fin_du_jeton = position
            while (
                fin_du_jeton < len(valeur)
                and not valeur[fin_du_jeton].isspace()
                and valeur[fin_du_jeton] not in _FIN_URL_DANS_UN_TEXTE
            ):
                fin_du_jeton += 1
            requete_du_jeton = min(
                (i for i in (valeur.find("?", position, fin_du_jeton), valeur.find("#", position, fin_du_jeton)) if i >= 0),
                default=-1,
            )
    sans_identifiants = "".join(morceaux) + valeur[position:]
    if url_entiere:
        fin_du_champ = len(sans_identifiants.rstrip())
        return _masquer_parametres_d_une_url(sans_identifiants[:fin_du_champ]) + sans_identifiants[fin_du_champ:]

    morceaux = []
    position = 0
    for debut, fin_schema in _debuts_d_urls(sans_identifiants):
        if debut < position:
            continue
        fin_url = fin_schema
        while (
            fin_url < len(sans_identifiants)
            and not sans_identifiants[fin_url].isspace()
            and sans_identifiants[fin_url] not in _FIN_URL_DANS_UN_TEXTE
        ):
            fin_url += 1
        url = sans_identifiants[debut:fin_url]
        fin = _fin_d_une_url_dans_un_texte(url)
        morceaux.extend((sans_identifiants[position:debut], _masquer_parametres_d_une_url(url[:fin]), url[fin:]))
        position = fin_url

    return "".join(morceaux) + sans_identifiants[position:]


class _NombreJson(str):
    """Le texte exact d'un nombre JSON : il ressort caractère pour caractère."""


class _ObjetJson(list[Any]):
    """Les paires d'un objet JSON dans l'ordre du texte, clés en double comprises."""


def _lire_json_fidelement(texte: str) -> Any:
    return json.loads(
        texte, object_pairs_hook=_ObjetJson, parse_float=_NombreJson, parse_int=_NombreJson, parse_constant=_NombreJson
    )


def _ecrire_json(noeud: Any) -> str:
    if isinstance(noeud, _ObjetJson):
        return "{" + ", ".join(f"{json.dumps(cle, ensure_ascii=False)}: {_ecrire_json(v)}" for cle, v in noeud) + "}"
    if isinstance(noeud, list):
        return "[" + ", ".join(_ecrire_json(element) for element in noeud) + "]"
    if isinstance(noeud, _NombreJson):
        return str(noeud)
    return json.dumps(noeud, ensure_ascii=False)


def _paires_aux_cles_masquees(paires: Any) -> list[tuple[Any, Any]]:
    """Masque les clés sans jamais en confondre deux qui étaient distinctes.

    Deux adresses qui ne diffèrent que par leurs identifiants deviennent la
    même une fois masquées : la seconde reçoit un suffixe, aucune entrée ne
    recouvre l'autre. Une clé que le masquage ne change pas garde son nom.
    """
    lues = [(cle, _masquer_urls_d_un_texte(cle) if isinstance(cle, str) else cle, valeur) for cle, valeur in paires]
    prises = {masquee for cle, masquee, _valeur in lues if masquee == cle}
    attribuees: dict[Any, Any] = {}
    sortie = []
    for cle, masquee, valeur in lues:
        if masquee != cle:
            if cle not in attribuees:
                candidate, rang = masquee, 2
                while candidate in prises:
                    candidate, rang = f"{masquee} ({rang})", rang + 1
                prises.add(candidate)
                attribuees[cle] = candidate
            masquee = attribuees[cle]
        sortie.append((masquee, valeur))
    return sortie


def _masquer_json_lu(noeud: Any) -> Any:
    if isinstance(noeud, _ObjetJson):
        return _ObjetJson(_paires_aux_cles_masquees((cle, _masquer_json_lu(valeur)) for cle, valeur in noeud))
    if isinstance(noeud, list):
        return [_masquer_json_lu(element) for element in noeud]
    if isinstance(noeud, _NombreJson) or not isinstance(noeud, str):
        return noeud
    return _masquer_urls_export(noeud)


def _masquer_urls_export(valeur: Any) -> Any:
    """Retire les identifiants des URL, y compris dans les textes exportés."""
    if isinstance(valeur, dict):
        return dict(_paires_aux_cles_masquees((cle, _masquer_urls_export(element)) for cle, element in valeur.items()))
    if isinstance(valeur, list):
        return [_masquer_urls_export(element) for element in valeur]
    if not isinstance(valeur, str):
        return valeur
    # Un JSON déjà sérialisé (la valeur d'une préférence) se masque champ par
    # champ : lu comme un texte, ses guillemets collent une URL à l'adresse
    # e-mail du champ suivant. Il est lu fidèlement (nombres en texte, clés en
    # double gardées) : sans rien à masquer il ressort tel quel, sinon il est
    # réécrit depuis ce qui a été lu, nombres au caractère près.
    if valeur.lstrip().startswith(("{", "[")):
        try:
            structure = _lire_json_fidelement(valeur)
            if isinstance(structure, list):
                masquee = _masquer_json_lu(structure)
                return valeur if masquee == structure else _ecrire_json(masquee)
        except (ValueError, RecursionError):
            pass
    return _masquer_urls_d_un_texte(valeur)


def _masquer_preferences_structurees(valeur: Any) -> Any:
    if isinstance(valeur, _ObjetJson):
        return _ObjetJson(
            (cle, "[REDACTED]" if _cle_de_connexion(cle) else _masquer_preferences_structurees(element))
            for cle, element in valeur
        )
    if isinstance(valeur, dict):
        return {
            cle: "[REDACTED]" if _cle_de_connexion(cle) else _masquer_preferences_structurees(element)
            for cle, element in valeur.items()
        }
    if isinstance(valeur, list):
        return [_masquer_preferences_structurees(element) for element in valeur]
    return valeur


def _valeur_de_preference_exportable(pref: Preference) -> str:
    """La valeur d'une préférence, telle qu'elle peut sortir de l'export."""
    from app.services.user_profile import PROFILE_KEY

    # B-538 (05/09/2026) : le masque ne testait que « api_key ». Les jetons
    # OAuth du CRM (crm_sheets_access_token, refresh_token), le secret client
    # Google et les mots de passe de messagerie sortaient tels quels dans
    # l'export de portabilité, chiffrés ou non.
    if _cle_de_connexion(pref.key):
        return "[REDACTED]"
    if pref.key == PROFILE_KEY:
        return "[voir la section profil]"
    # Trop imbriquée pour être lue ou parcourue (RecursionError) : ne jamais
    # la rendre telle quelle, elle peut porter un secret jamais atteint.
    try:
        structure = _lire_json_fidelement(pref.value)
    except (TypeError, ValueError):
        structure = None  # pas un JSON : la valeur est un texte simple
    except RecursionError:
        return "[REDACTED]"
    if isinstance(structure, list):  # un objet (ses paires) ou une liste
        try:
            masquee = _masquer_json_lu(_masquer_preferences_structurees(structure))
        except RecursionError:
            return "[REDACTED]"
        if masquee != structure:
            return _ecrire_json(masquee)
    valeur: str = pref.value
    return valeur


def _profil_pour_export() -> dict[str, Any] | None:
    """Le profil de l'utilisateur, en clair, pour l'export RGPD (B-212).

    L'export ne restituait le profil que par la préférence `user_profile`,
    dont la valeur est un jeton chiffré : le nom, la société, le métier,
    l'e-mail et la ville en sortaient illisibles, et aucune section ne portait
    l'identité. Un droit à la portabilité qui rend un blob ne restitue rien.

    Lecture SYNCHRONE : `_assembler_export_rgpd` tourne hors boucle asyncio.
    Un profil illisible ne fait jamais échouer l'export : il rend None.
    """
    from app.models.database import get_sync_session
    from app.services.encryption import decrypt_value, is_value_encrypted
    from app.services.user_profile import (
        PROFILE_CATEGORY,
        PROFILE_KEY,
        UserProfile,
    )

    session = get_sync_session()
    try:
        pref = session.execute(
            select(Preference).where(
                Preference.key == PROFILE_KEY,
                Preference.category == PROFILE_CATEGORY,
            )
        ).scalars().first()
        if pref is None or not pref.value:
            return None
        valeur = pref.value
        if is_value_encrypted(valeur):
            valeur = decrypt_value(valeur)
        profil: dict[str, Any] = UserProfile.from_dict(json.loads(valeur)).to_dict()
        return profil
    except Exception as e:
        logger.error("Profil illisible a l'export RGPD: %s", e)
        return None
    finally:
        session.close()


def _assembler_export_rgpd() -> dict[str, Any]:
    """Construit le JSON RGPD hors de la boucle asyncio (lot F)."""
    from app.models.database import get_sync_session
    from app.services.token_tracker import get_token_tracker

    session = get_sync_session()
    try:
        # Contacts
        contacts_result = session.execute(select(Contact))
        contacts = contacts_result.scalars().all()

        # Projects
        projects_result = session.execute(select(Project))
        projects = projects_result.scalars().all()

        # Conversations
        conversations_result = session.execute(select(Conversation))
        conversations = conversations_result.scalars().all()

        # Messages
        messages_result = session.execute(
            select(Message).order_by(col(Message.created_at), col(Message.id))
        )
        messages = messages_result.scalars().all()
        messages_par_conversation: dict[str, list[Message]] = {}
        for message in messages:
            messages_par_conversation.setdefault(message.conversation_id, []).append(message)

        # Files
        files_result = session.execute(select(FileMetadata))
        files = files_result.scalars().all()

        # Preferences (excluding API keys)
        prefs_result = session.execute(select(Preference))
        preferences = prefs_result.scalars().all()

        # Board decisions
        decisions_result = session.execute(select(BoardDecisionDB))
        decisions = decisions_result.scalars().all()

        # Documents (atelier documentaire - US-SEC-02 / Art. 20)
        documents_result = session.execute(select(Document))
        documents = documents_result.scalars().all()

        document_sections_result = session.execute(select(DocumentSection))
        document_sections = document_sections_result.scalars().all()

        document_pistes_result = session.execute(select(DocumentPiste))
        document_pistes = document_pistes_result.scalars().all()

        # Variables utilisateur (chantier 4 - finding Codex 11 : énumération
        # manuelle, ajout explicite obligatoire)
        variables_result = session.execute(select(Variable))
        variables = variables_result.scalars().all()

        # Données fonctionnelles et connexions. Les secrets des comptes externes
        # sont volontairement exclus plus bas, mais leurs contenus synchronisés
        # font partie du droit à la portabilité.
        prompt_templates = (session.execute(select(PromptTemplate))).scalars().all()
        email_accounts = (session.execute(select(EmailAccount))).scalars().all()
        email_messages = (session.execute(select(EmailMessage))).scalars().all()
        email_local_drafts = (session.execute(select(BrouillonCourrielLocal))).scalars().all()
        email_labels = (session.execute(select(EmailLabel))).scalars().all()
        email_follow_ups = (session.execute(select(EmailFollowUp))).scalars().all()
        calendars = (session.execute(select(Calendar))).scalars().all()
        calendar_events = (session.execute(select(CalendarEvent))).scalars().all()
        tasks = (session.execute(select(Task))).scalars().all()
        prestations = (session.execute(select(Prestation))).scalars().all()
        # B-588 : le socle PERT (P-039) ajoute cinq tables que l'effacement
        # total détruit ; la portabilité doit les rendre.
        task_schedules = (session.execute(select(TaskSchedule))).scalars().all()
        task_dependencies = (session.execute(select(TaskDependency))).scalars().all()
        planning_resources = (session.execute(select(PlanningResource))).scalars().all()
        task_allocations = (session.execute(select(TaskAllocation))).scalars().all()
        planning_snapshots = (session.execute(select(PlanningSnapshot))).scalars().all()
        invoices = (session.execute(select(Invoice))).scalars().all()
        invoice_lines = (session.execute(select(InvoiceLine))).scalars().all()
        activities = (session.execute(select(Activity))).scalars().all()
        deliverables = (session.execute(select(Deliverable))).scalars().all()
        notifications = (session.execute(select(Notification))).scalars().all()
        programmations = (session.execute(select(Programmation))).scalars().all()
        agent_tasks = (session.execute(select(AgentTask))).scalars().all()
        agent_messages = (session.execute(select(AgentMessage))).scalars().all()
        code_changes = (session.execute(select(CodeChange))).scalars().all()
        agent_sessions = (session.execute(select(AgentSession))).scalars().all()

        # Activity logs
        logs_result = session.execute(
            select(ActivityLog).order_by(ActivityLog.timestamp.desc())
        )
        logs = logs_result.scalars().all()

        export_data = {
            "exported_at": datetime.now(UTC).isoformat(),
            "app_version": settings.app_version,
            # Lot D : l'ajout des prestations change le contrat portable. Garder
            # 1.2 ferait croire à un export complet aux anciens consommateurs.
            # B-212 : la section profil suit la même règle, d'où 1.4.
            # P-132 : les prestations parlent le pipeline (`phase` vaut
            # discovery, signature… au lieu de piste, gagne…), d'où 1.5.
            "data_format_version": "1.6",
            "origines_documentaires": [
                _export_row(o) for o in session.execute(select(OrigineDocumentaire)).scalars().all()],
            "memory_cards": [_export_row(f) for f in session.execute(select(MemoryCard)).scalars().all()],
            "profil": _profil_pour_export(),
            "variables": [
                {
                    "id": v.id,
                    "name": v.name,
                    "kind": v.kind,
                    "value": v.parsed_value,
                    "description": v.description,
                    "created_at": v.created_at.isoformat(),
                    "updated_at": v.updated_at.isoformat(),
                }
                for v in variables
            ],
            "contacts": [
                _export_row(item, json_fields=("tags", "extra_data")) for item in contacts
            ],
            "projects": [
                _export_row(item, json_fields=("tags", "extra_data")) for item in projects
            ],
            "conversations": [
                {
                    **_export_row(conv),
                    "messages": [
                        _export_row(m, json_fields=("extra_data",))
                        for m in messages_par_conversation.get(conv.id, [])
                    ],
                }
                for conv in conversations
            ],
            "files": [_export_row(item) for item in files],
            "ai_generations": [_export_row(item) for item in session.execute(select(AIGeneration)).scalars().all()],
            "cloud_consents": [_export_row(item) for item in session.execute(select(CloudConsent)).scalars().all()],
            "preferences": [
                {
                    "id": p.id,
                    "key": p.key,
                    # B-212 : le profil est restitué en clair dans la section
                    # "profil" ; recopier ici son jeton chiffré n'apportait
                    # qu'un blob illisible dans un export de portabilité.
                    "value": _valeur_de_preference_exportable(p),
                    "category": p.category,
                    "created_at": p.created_at.isoformat(),
                    "updated_at": p.updated_at.isoformat(),
                }
                for p in preferences
            ],
            # Le compteur garde les 1 000 derniers usages de cette session.
            # Un Avis rapide annulé y figure sans décision ni texte partiel.
            "board_usage": {
                "currency": "USD",
                "history": get_token_tracker().get_usage_history(limit=1000, conversation_id="board"),
            },
            "board_decisions": [
                _export_row(item, json_fields=("opinions", "synthesis", "fil_debat"))
                for item in decisions
            ],
            "prompt_templates": [_export_row(item) for item in prompt_templates],
            "email_accounts": [
                _export_row(
                    item,
                    exclude={
                        "client_id",
                        "client_secret",
                        "access_token",
                        "refresh_token",
                        "imap_username",
                        "imap_password",
                    },
                    json_fields=("scopes",),
                )
                for item in email_accounts
            ],
            "email_messages": [
                _export_row(
                    item,
                    json_fields=("to_emails", "cc_emails", "bcc_emails", "labels"),
                )
                for item in email_messages
            ],
            "email_labels": [_export_row(item) for item in email_labels],
            "email_local_drafts": [_export_row(item) for item in email_local_drafts],
            "email_follow_ups": [_export_row(item) for item in email_follow_ups],
            "calendars": [
                _export_row(item, exclude={"caldav_username", "caldav_password"}) for item in calendars
            ],
            "calendar_events": [
                _export_row(item, json_fields=("attendees", "recurrence"))
                for item in calendar_events
            ],
            "tasks": [_export_row(item, json_fields=("tags",)) for item in tasks],
            "prestations": [_export_row(item) for item in prestations],
            "task_schedules": [_export_row(item) for item in task_schedules],
            "task_dependencies": [_export_row(item) for item in task_dependencies],
            "planning_resources": [_export_row(item) for item in planning_resources],
            "task_allocations": [_export_row(item) for item in task_allocations],
            "planning_snapshots": [_export_row(item) for item in planning_snapshots],
            "invoices": [_export_row(item) for item in invoices],
            "invoice_lines": [_export_row(item) for item in invoice_lines],
            "activities": [
                _export_row(item, json_fields=("extra_data",)) for item in activities
            ],
            "deliverables": [_export_row(item) for item in deliverables],
            "notifications": [_export_row(item) for item in notifications],
            "programmations": [_export_row(item) for item in programmations],
            "agent_tasks": [
                _export_row(item, json_fields=("files_changed",)) for item in agent_tasks
            ],
            "agent_messages": [
                _export_row(item, json_fields=("tool_calls",)) for item in agent_messages
            ],
            "code_changes": [_export_row(item) for item in code_changes],
            "agent_sessions": [_export_row(item) for item in agent_sessions],
            "documents": [
                {
                    "id": doc.id,
                    "title": doc.title,
                    "brief": doc.brief,
                    "status": doc.status,
                    "project_id": doc.project_id,
                    "contact_id": doc.contact_id,
                    "created_at": doc.created_at.isoformat(),
                    "updated_at": doc.updated_at.isoformat(),
                }
                for doc in documents
            ],
            "document_sections": [
                {
                    "id": s.id,
                    "document_id": s.document_id,
                    "title": s.title,
                    "brief": s.brief,
                    "order": s.order,
                    "depth": s.depth,
                    "content": s.content,
                    "summary": s.summary,
                    "status": s.status,
                    "orphan": s.orphan,
                    "created_at": s.created_at.isoformat(),
                    "updated_at": s.updated_at.isoformat(),
                }
                for s in document_sections
            ],
            "document_pistes": [
                {
                    "id": p.id,
                    "document_id": p.document_id,
                    "section_origine_id": p.section_origine_id,
                    "texte": p.texte,
                    "status": p.status,
                    "created_at": p.created_at.isoformat(),
                }
                for p in document_pistes
            ],
            "activity_logs": [
                {
                    "id": log.id,
                    "timestamp": log.timestamp.isoformat(),
                    "action": log.action,
                    "resource_type": log.resource_type,
                    "resource_id": log.resource_id,
                    "details": log.details,
                }
                for log in logs
            ],
        }

        export_masque: dict[str, Any] = _masquer_urls_export(export_data)
        return export_masque
    finally:
        session.close()




@router.get("/export")
async def export_all_data(
    session: AsyncSession = Depends(get_session),
):
    """
    Export toutes les donnees utilisateur (RGPD Art. 20 - Portabilite).

    Retourne un JSON complet avec :
    - Contacts et projets
    - Conversations et messages
    - Métadonnées des fichiers indexés (pas leur contenu physique)
    - Preferences (sans les cles API)
    - Decisions du Board
    - Logs d'activite

    Les cles API ne sont PAS exportees pour des raisons de securite.
    """
    # Log l'action d'export
    await log_activity(
        session,
        AuditAction.DATA_EXPORTED,
        resource_type="rgpd",
        details=json.dumps({"type": "full_export"}),
    )
    # Lot F : commit avant le thread, sinon le journal d'audit n'est pas
    # visible de la session sync. Le JSON se construit hors boucle.
    await session.commit()
    export_data = await asyncio.to_thread(_assembler_export_rgpd)
    return JSONResponse(
        content=export_data,
        headers={
            "Content-Disposition": f'attachment; filename="therese-export-{datetime.now(UTC).strftime("%Y%m%d-%H%M%S")}.json"'
        },
    )


@router.get("/export/conversations")
async def export_conversations(
    format: str = "json",
    session: AsyncSession = Depends(get_session),
):
    """
    Export uniquement les conversations.

    Args:
        format: json ou markdown
    """
    conversations_result = await session.execute(select(Conversation))
    conversations = conversations_result.scalars().all()

    messages_result = await session.execute(select(Message))
    messages = messages_result.scalars().all()

    if format == "markdown":
        # Export Markdown
        content = "# Export Conversations THERESE\n\n"
        content += f"*Exporte le {datetime.now().astimezone().strftime('%d/%m/%Y a %H:%M')}*\n\n"
        content += "---\n\n"

        for conv in conversations:
            content += f"## {conv.title or 'Sans titre'}\n\n"
            content += f"*ID: {conv.id} - Cree le {(heure_locale(conv.created_at) or conv.created_at).strftime('%d/%m/%Y')}*\n\n"

            conv_messages = [m for m in messages if m.conversation_id == conv.id]
            conv_messages.sort(key=lambda m: m.created_at)

            for msg in conv_messages:
                role_label = "**Vous**" if msg.role == "user" else "**THERESE**"
                content += f"{role_label} :\n\n{msg.content}\n\n---\n\n"

            content += "\n"

        return JSONResponse(
            content={"format": "markdown", "content": content},
            headers={
                "Content-Disposition": f'attachment; filename="therese-conversations-{datetime.now(UTC).strftime("%Y%m%d")}.md"'
            },
        )
    else:
        # Export JSON
        data = {
            "exported_at": datetime.now(UTC).isoformat(),
            "conversations": [
                {
                    "id": conv.id,
                    "title": conv.title,
                    "summary": conv.summary,
                    "project_id": conv.project_id,
                    "memory_scope": conv.memory_scope,
                    "created_at": conv.created_at.isoformat(),
                    "updated_at": conv.updated_at.isoformat(),
                    "messages": [
                        {
                            "id": m.id,
                            "role": m.role,
                            "content": m.content,
                            "tokens_in": m.tokens_in,
                            "tokens_out": m.tokens_out,
                            "model": m.model,
                            "provider": m.provider,
                            "extra_data": m.extra_data,
                            "created_at": m.created_at.isoformat(),
                        }
                        for m in sorted(
                            [msg for msg in messages if msg.conversation_id == conv.id],
                            key=lambda x: x.created_at,
                        )
                    ],
                }
                for conv in conversations
            ],
        }
        return JSONResponse(content=data)


# ============================================================
# Suppression donnees (RGPD Art. 17 - Droit a l'oubli)
# ============================================================


def _oublier_les_cles_en_memoire() -> None:
    """Vide le cache des clés API et le service des modèles (B-023, B-1124).

    Même geste que POST et DELETE /api/config/api-key : le service déjà créé
    garde la clé dans sa configuration, vider le seul cache ne suffit pas.
    """
    from app.services.llm import invalidate_api_key_cache, invalidate_llm_service
    from app.services.web_search import set_brave_api_key

    invalidate_api_key_cache()
    invalidate_llm_service()
    # La clé Brave vit dans son propre cache (B-052, DELETE /api-key).
    set_brave_api_key(None)


@router.delete("/all")
async def delete_all_data(
    confirm: bool = False,
    session: AsyncSession = Depends(get_session),
):
    """
    Supprime TOUTES les donnees utilisateur (RGPD Art. 17).

    ATTENTION: Action irreversible.

    Args:
        confirm: Doit etre True pour confirmer la suppression
    """
    if not confirm:
        raise HTTPException(
            status_code=400,
            detail="Ajoute ?confirm=true pour confirmer la suppression de toutes tes données",
        )

    # B-1260, B-1276 : pendant toute la purge, le chat ne crée plus rien, et
    # les créations déjà en vol sont attendues jusqu'à la dernière.
    from app.services.memory_tools import creations_du_chat_suspendues

    async with verrou_consignes, creations_du_chat_suspendues():
        return await _supprimer_toutes_les_donnees(session)


# B-1277 : l'écran n'a plus de délai (B-1250) ; le serveur plafonne donc ses
# attentes. Un vecteur n'est pas borné (modèle chargé, voire téléchargé, au
# premier appel), et trois attentes se suivent.
DELAI_MAX_TRAVAUX_DE_FOND_S = 120.0
TRAVAUX_DE_FOND_EN_COURS = (
    "Des travaux de fond (création ou indexation) ne sont pas terminés : "
    "rien n'a été modifié. Réessaie dans un instant."
)
# B-1520 : au plafond, un traitement arrêté (délibération, mission, réponse)
# ne reprend pas, contrairement aux fiches : « rien n'a été modifié » serait faux.
TRAVAUX_DE_FOND_ARRETES = (
    "Des travaux de fond ne se sont pas terminés à temps : tes données n'ont "
    "pas été touchées, mais les travaux en cours (Board, Atelier, réponses) "
    "ont été arrêtés. Réessaie dans un instant."
)


async def _arreter_les_traitements_vivants(arretes: set[str]) -> None:
    """B-1520 : Board, Atelier, trame, extraction et réponses en cours
    écrivaient leur fin après la purge (la décision du Board, question
    comprise). Chaque traitement inscrit au registre de ce processus reçoit
    une demande d'arrêt, puis on attend son état terminal en base : le
    producteur le pose après sa dernière écriture (`terminer`), et le seul
    terminal posé par un autre, le CAS queued → cancelled, empêche le
    démarrage. La sortie du registre ne suffit pas : le Board s'y inscrit
    par sa tâche porteuse, qui en sort dès son annulation, alors que la
    décision est commitée par une tâche séparée sous `shield`. La présence
    au registre ne retient pas non plus : une entrée sans ligne ne produira
    plus rien. Le registre est relu à chaque tour : un travail qui s'y
    inscrit pendant l'attente est arrêté et attendu à son tour. Un
    producteur qui ne clôt jamais finit au plafond de
    `_arreter_les_travaux_de_fond` (503, rien d'effacé).
    """
    from app.models.processing import EtatTache
    from app.services import task_registry, traitements

    restants: set[str] = set()
    while True:
        for identifiant in set(task_registry.vivantes()) - arretes:
            arretes.add(identifiant)
            restants.add(identifiant)
            await traitements.demander_arret(identifiant)
        for identifiant in list(restants):
            ligne = await traitements.lire(identifiant)
            if ligne is None or ligne.state in EtatTache.terminaux():
                restants.discard(identifiant)
        # B-1520, suite : un traitement né mais pas encore inscrit retient
        # aussi la purge ; il sera arrêté et attendu dès son inscription.
        if (
            not restants
            and not set(task_registry.vivantes()) - arretes
            and not task_registry.naissances_en_cours()
        ):
            return
        await asyncio.sleep(0.05)


async def _arreter_les_travaux_de_fond() -> None:
    """B-1222, B-1249, B-1251, B-1260 : aucune création du chat ni indexation
    de fond (fiche, profil) ne doit écrire après une purge ou une restauration.
    L'attente précède toute suppression ; au-delà du plafond, rien n'est
    touché et la route répond 503."""
    from app.routers.memory import (
        arreter_les_indexations_de_fiches,
        reprendre_les_indexations_de_fiches,
    )
    from app.services.memory_tools import attendre_les_gestes_de_creation
    from app.services.user_profile import arreter_l_indexation_du_profil

    rendues: list[str] = []
    arretes: set[str] = set()

    async def _attendre() -> None:
        await attendre_les_gestes_de_creation()
        rendues.extend(await arreter_les_indexations_de_fiches())
        await arreter_l_indexation_du_profil()
        await _arreter_les_traitements_vivants(arretes)

    try:
        await asyncio.wait_for(_attendre(), DELAI_MAX_TRAVAUX_DE_FOND_S)
    except BaseException as exc:
        # B-1283 : l'opération n'aura pas lieu ; les fiches laissées en route
        # par l'arrêt reprennent, sinon « rien n'a été modifié » serait faux.
        reprendre_les_indexations_de_fiches(rendues)
        if isinstance(exc, TimeoutError):
            raise HTTPException(
                status_code=503,
                detail=TRAVAUX_DE_FOND_ARRETES if arretes else TRAVAUX_DE_FOND_EN_COURS,
            ) from exc
        raise


async def _supprimer_toutes_les_donnees(session: AsyncSession) -> dict[str, Any]:
    await _arreter_les_travaux_de_fond()

    # Log avant suppression
    await log_activity(
        session,
        AuditAction.DATA_DELETED_ALL,
        resource_type="rgpd",
        details=json.dumps({"confirm": True}),
    )

    from sqlalchemy import delete

    # Supprimer dans l'ordre (FK en premier)
    await session.execute(delete(MemoryCardUse))
    await session.execute(delete(MemoryCard))
    await session.execute(delete(OrigineDocumentaire))
    # -- Tables agents
    await session.execute(delete(CodeChange))
    await session.execute(delete(AgentMessage))
    await session.execute(delete(AgentTask))
    await session.execute(delete(AgentSession))
    # -- Atelier documentaire (RGPD Art. 17) : pistes -> sections -> documents
    await session.execute(delete(DocumentPiste))
    await session.execute(delete(DocumentSection))
    await session.execute(delete(Document))
    # -- Tables avec FK
    await session.execute(delete(InvoiceLine))
    await session.execute(delete(Invoice))
    await session.execute(delete(CalendarEvent))
    await session.execute(delete(Calendar))
    await session.execute(delete(EmailFollowUp))
    await session.execute(delete(EmailLabel))
    await session.execute(delete(EmailMessage))
    await session.execute(delete(BrouillonCourrielLocal))
    await session.execute(delete(EmailAccount))
    # Revue COCO 0.67 : les suppressions SQL directes ne déclenchent pas les
    # cascades ORM ; les cinq tables du socle PERT partent explicitement,
    # dans l'ordre des dépendances (allocations avant ressources, tout avant Task).
    await session.execute(delete(TaskAllocation))
    await session.execute(delete(TaskDependency))
    await session.execute(delete(TaskSchedule))
    await session.execute(delete(PlanningSnapshot))
    await session.execute(delete(Task))
    await session.execute(delete(RecuBot))
    # Une prestation contient montant et financeur : la laisser derrière une
    # fiche effacée violerait précisément la promesse « toutes mes données ».
    await session.execute(delete(Prestation))
    await session.execute(delete(Deliverable))
    await session.execute(delete(Activity))
    await session.execute(delete(PromptTemplate))
    await session.execute(delete(Notification))
    await session.execute(delete(Programmation))
    # -- Tables principales (deja presentes)
    await session.execute(delete(Message))
    await session.execute(delete(Conversation))
    await session.execute(delete(PlanningResource))
    await session.execute(delete(Project))
    await session.execute(delete(Contact))
    await session.execute(delete(FileMetadata))
    await session.execute(delete(BoardDecisionDB))
    await session.execute(delete(Variable))
    # B-1129 : les travaux portent des noms de fichiers et des erreurs, la
    # synchro de dossiers des chemins locaux absolus et des empreintes.
    await session.execute(delete(SyncOperation))
    await session.execute(delete(SyncPlan))
    await session.execute(delete(ProjectSyncEntry))
    await session.execute(delete(ProjectSyncRoot))
    await session.execute(delete(ProcessingTask))
    # Les préférences contiennent aussi le profil et les choix personnels :
    # « toutes les données » doit donc réellement remettre cet espace à zéro.
    await session.execute(delete(AIGeneration))
    await session.execute(delete(Preference))
    # On garde les logs d'audit et l'historique des accords.
    await session.commit()

    from app.services.consentements import retirer_tous_accords
    retirer_tous_accords()

    # B-340 (05/09/2026) : la ligne Preference du profil est effacée, mais le
    # cache de processus (`get_cached_profile`) servait encore nom et SIRET au
    # prompt système du chat et au générateur de réponses e-mail après un 200
    # « supprimées conformément au RGPD ». La route DELETE /profile invalide
    # ce cache ; la purge globale doit le faire aussi.
    from app.services.user_profile import set_cached_profile

    set_cached_profile(None)
    # B-1505 : la préférence de recherche web vient d'être effacée ; son cache
    # gardait l'ancien choix jusqu'au redémarrage.
    from app.services.web_search import poser_autorisation_recherche

    poser_autorisation_recherche(None)
    # B-1541 : même chose pour le mode cabinet.
    from app.services.cloisonnement import poser_mode_cabinet

    poser_mode_cabinet(None)

    # B-1124 : jumeau de B-340 pour les clés API. La table Preference est
    # vidée, mais le cache des clés ET le service des modèles déjà créé les
    # servaient encore au chat jusqu'au redémarrage.
    _oublier_les_cles_en_memoire()

    # Purger Qdrant (embeddings vectoriels)
    # B-1469 : un index qui n'a pas pu être vidé se dit à l'écran ; il restait
    # nominatif (profil, contacts) sans aucun message.
    index_vide = True
    try:
        from app.services.qdrant import get_qdrant_service
        from qdrant_client.models import Filter, FilterSelector

        qdrant = get_qdrant_service()
        if qdrant.client:
            # B-1199 : sous Windows, le stockage local de la collection reste
            # verrouillé ; sa suppression échoue ou n'agit pas, et la
            # collection recréée rechargeait les anciens points. Les points
            # partent D'ABORD, la collection ensuite.
            try:
                qdrant.client.delete(
                    collection_name=settings.qdrant_collection,
                    points_selector=FilterSelector(filter=Filter(must=[])),
                )
            except ValueError:
                # B-1224 : collection absente, rien à retirer ; la recréation
                # plus bas ne doit pas être sautée.
                pass
            except Exception:
                index_vide = False
                raise
            try:
                qdrant.client.delete_collection(settings.qdrant_collection)
            except Exception:
                logger.warning(
                    "Suppression de la collection Qdrant impossible (points déjà retirés)",
                    exc_info=True,
                )
            # B-1130 : le service restait initialisé sur une collection
            # absente ; jusqu'au redémarrage, chaque ajout en mémoire se
            # perdait en silence. La collection repart vide.
            qdrant._ensure_collection()
    except Exception:
        index_vide = False
        logger.warning("Impossible de purger la collection Qdrant", exc_info=True)

    # Revue 0.40 : « toutes mes données » doit couvrir les fichiers sur disque
    # (images générées, fichiers produits par les skills), pas seulement les
    # tables. Les sauvegardes sont conservées à dessein (filet de l'utilisateur,
    # supprimables une à une depuis l'interface) - et on l'annonce.
    import shutil
    from pathlib import Path

    data_dir = Path(settings.data_dir)
    # B-1145 : les PDF de factures rangés dans le dossier de données partaient
    # aussi avec « toutes mes données » (le dossier de travail choisi par
    # l'utilisateur, lui, n'est pas touché).
    for sub in ("images", "outputs", "projects", "invoices"):
        target = data_dir / sub
        if target.exists():
            shutil.rmtree(target, ignore_errors=True)
        target.mkdir(parents=True, exist_ok=True)

    # B-1145 : les consignes personnelles survivant sur disque nourrissaient
    # encore le contexte du chat et du Conseil.
    purger_consignes(data_dir)

    # B-193 : les commandes utilisateur sont du texte écrit par l'utilisateur,
    # rangé sur le disque dans commands/user/ et non dans les tables balayées
    # ci-dessus. Elles survivaient à « toutes tes données ont été supprimées »
    # sans figurer dans les exceptions annoncées par la note.
    from app.services.command_registry import get_command_registry
    from app.services.user_commands import UserCommandsService

    UserCommandsService.get_instance().purger_tout()
    get_command_registry().retirer_commandes_utilisateur()

    # B-1341 : les copies automatiques d'avant démarrage contiennent toute la
    # base ; l'utilisateur ne les a pas créées, elles partent avec ses données.
    from app.services.copie_auto import purger_copies_auto

    purger_copies_auto(data_dir)

    backups_dir = data_dir / "backups"
    backups_kept = len(list(backups_dir.glob("*.json"))) if backups_dir.exists() else 0

    logger.warning("Toutes les donnees utilisateur ont ete supprimees (RGPD)")

    note = (
        "Sont conservés : le journal d’audit, l’historique des accords retirés, "
        "les journaux techniques (qui peuvent contenir des noms et des adresses mail), "
        "les fichiers de configuration des connecteurs et les fichiers hors du dossier "
        "de données, notamment les factures exportées. "
        "L’effacement des images, documents produits, projets, factures et copies automatiques "
        "rangés dans le dossier de données a aussi été demandé."
    )
    if backups_kept:
        note += (
            f" {backups_kept} sauvegarde(s) conservée(s) : supprime-les depuis "
            "la liste des sauvegardes si tu veux aussi les effacer."
        )
    if not index_vide:
        note = (
            f"{note.rstrip('.')}. Attention : l'index de recherche n'a pas pu être vidé. "
            "Redémarre THÉRÈSE, puis relance « Effacer toutes mes données »."
        )

    return {
        "deleted": True,
        "message": "Tes données métier et tes réglages ont été effacés de la base locale.",
        "note": note,
        "backups_kept": backups_kept,
        "index_vide": index_vide,
    }


# ============================================================
# Logs d'activite (US-SEC-05)
# ============================================================


@router.get("/logs")
async def get_activity_logs(
    action: str | None = None,
    resource_type: str | None = None,
    # B-183 : déclarés nus, ces deux entiers acceptaient le négatif. Un
    # « limit=-1 » rendait le journal entier au lieu d'une page.
    limit: int = Query(100, ge=1),
    offset: int = Query(0, ge=0),
    session: AsyncSession = Depends(get_session),
):
    """
    Recupere les logs d'activite.

    Args:
        action: Filtrer par type d'action (ex: api_key_set, contact_created)
        resource_type: Filtrer par type de ressource (ex: contact, project)
        limit: Nombre max de resultats (defaut: 100)
        offset: Offset pour pagination
    """
    audit_service = AuditService(session)

    action_enum = None
    if action:
        try:
            action_enum = AuditAction(action)
        except ValueError:
            pass  # On ignore les actions invalides

    logs = await audit_service.get_logs(
        action=action_enum,
        resource_type=resource_type,
        limit=limit,
        offset=offset,
    )

    count = await audit_service.get_logs_count(
        action=action_enum,
        resource_type=resource_type,
    )

    return {
        "logs": [
            {
                "id": log.id,
                "timestamp": log.timestamp.isoformat(),
                "action": log.action,
                "resource_type": log.resource_type,
                "resource_id": log.resource_id,
                "details": json.loads(log.details) if log.details else None,
                "ip_address": log.ip_address,
                "user_agent": log.user_agent,
            }
            for log in logs
        ],
        "total": count,
        "limit": limit,
        "offset": offset,
    }


@router.get("/logs/actions")
async def get_available_actions():
    """Liste les types d'actions disponibles pour le filtrage."""
    return {
        "actions": [action.value for action in AuditAction],
        "categories": {
            "authentication": ["api_key_set", "api_key_deleted", "api_key_rotated", "auth_failed"],
            "profile": ["profile_updated", "profile_deleted"],
            "data": [
                "contact_created", "contact_updated", "contact_deleted",
                "project_created", "project_updated", "project_deleted",
            ],
            "conversations": ["conversation_created", "conversation_deleted"],
            "files": ["file_indexed", "file_deleted"],
            "rgpd": ["data_exported", "data_deleted_all"],
            "config": ["config_changed", "llm_provider_changed"],
            "board": ["board_decision"],
            "errors": ["encryption_error"],
        },
    }


@router.delete("/logs")
async def cleanup_old_logs(
    # Cycle 6 : `days=0` ou négatif posait la borne dans le présent ou le
    # futur et vidait le journal que la purge RGPD conserve.
    days: int = Query(90, ge=1),
    session: AsyncSession = Depends(get_session),
):
    """
    Supprime les logs de plus de N jours.

    Args:
        days: Nombre de jours de retention (defaut: 90)
    """
    audit_service = AuditService(session)
    deleted_count = await audit_service.cleanup_old_logs(days=days)

    return {
        "deleted_count": deleted_count,
        "retention_days": days,
    }


# ============================================================
# Backup & Restore (US-BAK-01 to US-BAK-05)
# ============================================================


def _backups_dir() -> Path:
    """Dossier des backups, sous le data dir (respecte THERESE_DATA_DIR)."""
    d = Path(settings.data_dir) / "backups"
    d.mkdir(parents=True, exist_ok=True)
    return d


def effacer_les_dechiffrements_interrompus(dossier: Path | None = None) -> int:
    """B-1507 : efface au démarrage les archives déchiffrées qu'une
    restauration interrompue par un arrêt brutal a laissées en clair.

    Seul le motif du temporaire de restauration est visé
    (`.<nom>.restore.tar.gz`) : la sauvegarde chiffrée d'origine reste en
    place. Aucune autre archive en clair n'est touchée, une ancienne
    sauvegarde ou l'état d'avant une restauration pouvant en être l'unique
    copie.
    """
    dossier = dossier if dossier is not None else Path(_backups_dir())
    effaces = 0
    for chemin in dossier.glob(".*.restore.tar.gz"):
        chemin.unlink(missing_ok=True)
        effaces += 1
    if effaces:
        logger.warning("Démarrage : %d archive(s) déchiffrée(s) d'une restauration interrompue effacée(s)", effaces)
    return effaces


def nom_sauvegarde_libre(backup_dir: Path, horodatage: str) -> str:
    # Revue 30/08 : deux POST dans la même seconde produisaient le même
    # `therese_backup_YYYYMMDD_HHMMSS`. La seconde écrasait l'archive
    # chiffrée et le JSON de la première. On ne recouvre jamais un nom pris.
    base = f"therese_backup_{horodatage}"
    if not _artefacts_sauvegarde_presents(backup_dir, base):
        return base
    for indice in range(2, 100):
        candidat = f"{base}_{indice}"
        if not _artefacts_sauvegarde_presents(backup_dir, candidat):
            return candidat
    raise HTTPException(
        status_code=409,
        detail=(
            "Une sauvegarde existe déjà pour cet instant. "
            "Réessaie dans une seconde."
        ),
    )


def _artefacts_sauvegarde_presents(backup_dir: Path, nom: str) -> bool:
    suffixes = (".tar.gz", ".tar.gz.enc", ".json", ".db")
    return any((backup_dir / f"{nom}{suffixe}").exists() for suffixe in suffixes)


def _checkpoint_db() -> bool:
    """US-011 : flush le WAL SQLite dans therese.db avant backup/restore.

    En mode WAL, les transactions récentes restent dans `therese.db-wal` et ne
    sont PAS dans l'archive si on copie seulement `therese.db` → perte de
    données. Le checkpoint TRUNCATE les rapatrie dans le fichier principal.

    Retourne ``False`` uniquement lorsque des frames du WAL n'ont pas pu être
    recopiées dans le fichier principal : l'appelant archive alors les sidecars.
    Un SQLite occupé qui a déjà tout recopié (souvent busy=1, log=0,
    checkpointed=0 : une autre connexion empêche seulement de remettre le WAL
    à zéro) est un succès. Les sidecars peuvent disparaître avec cette
    connexion ; les exiger faisait échouer la sauvegarde (« cohérence non
    garantie ») dès que la suite en laissait une se fermer entre les deux.
    Toute réponse absente ou incohérente échoue explicitement.
    """
    from contextlib import closing
    from pathlib import Path
    from time import sleep

    from app.models.database import db_connect

    db_path = settings.db_path
    if not db_path or not Path(str(db_path)).exists():
        return True

    attempts = 3
    # closing() ferme bien la connexion : le context manager natif de sqlite3
    # ne gère que la transaction, pas la fermeture du handle. US-014 :
    # db_connect pose la clé SQLCipher si la base est chiffrée.
    with closing(db_connect(db_path)) as conn:
        for attempt in range(1, attempts + 1):
            row = conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
            if row is None or len(row) < 3:
                raise RuntimeError("SQLite n'a retourné aucun statut de checkpoint WAL")

            try:
                busy, log_frames, checkpointed_frames = (int(row[0]), int(row[1]), int(row[2]))
            except (TypeError, ValueError) as exc:
                raise RuntimeError(f"Statut de checkpoint WAL invalide : {row!r}") from exc

            if busy < 0 or log_frames < 0 or checkpointed_frames < 0:
                raise RuntimeError(
                    "Statut de checkpoint WAL incohérent : "
                    f"busy={busy}, log={log_frames}, checkpointed={checkpointed_frames}"
                )

            # busy=1 n'empêche que la remise à zéro du fichier WAL. Si toutes
            # les frames sont déjà dans therese.db, la copie est cohérente.
            if checkpointed_frames >= log_frames:
                return True

            logger.warning(
                "Checkpoint WAL occupé (%s/%s) : busy=%s, log=%s, checkpointed=%s",
                attempt,
                attempts,
                busy,
                log_frames,
                checkpointed_frames,
            )
            if attempt < attempts:
                sleep(0.05)

    return False


# B-1157 : la purge efface ces éléments ; la sauvegarde les archive, et une
# restauration vide ceux que l'archive COUVRE (dit par son manifeste) avant
# d'extraire. Une archive d'avant ce correctif n'a pas de manifeste : sa
# restauration ne touche pas à ces éléments, qu'elle ne contient pas.
ROLES_IMPORTABLES = frozenset({"user", "assistant"})
ELEMENTS_CONSIGNES = (*FICHIERS_CONSIGNES, DOSSIER_HISTORIQUE)
ELEMENTS_COUVERTS = ("projects", "invoices", "commands", *ELEMENTS_CONSIGNES)
MANIFESTE_SAUVEGARDE = ".manifeste-sauvegarde.json"
REPLI_CONSIGNES_FERME = "repli_consignes_ferme"

# B-1497 : les seules entrées de premier niveau qu'une sauvegarde écrit
# (_create_archive, plus le manifeste et les compagnons WAL). Les anciennes
# versions n'en écrivaient qu'une partie.
NOMS_D_ARCHIVE = frozenset({
    "therese.db", "therese.db-wal", "therese.db-shm", "qdrant", "images",
    "outputs", "mcp_servers.json", "export_profile.json", ".encryption_key",
    ".encryption_salt", "projects", "invoices", "commands", *ELEMENTS_CONSIGNES,
    MANIFESTE_SAUVEGARDE,
})


def _lire_manifeste(tar: Any) -> dict[str, Any]:
    try:
        membre = tar.getmember(MANIFESTE_SAUVEGARDE)
        flux = tar.extractfile(membre)
        manifeste = json.loads(flux.read().decode("utf-8")) if flux else {}
    except (KeyError, ValueError, OSError):
        return {}
    return manifeste if isinstance(manifeste, dict) else {}


def elements_couverts(tar: Any) -> set[str]:
    """Les éléments de ELEMENTS_COUVERTS que le manifeste de `tar` déclare."""
    declares = _lire_manifeste(tar).get("couverts", [])
    return {nom for nom in declares if nom in ELEMENTS_COUVERTS} if isinstance(declares, list) else set()


def _vider_les_elements_couverts(data_dir: Path, couverts: set[str], *, strict: bool = False) -> None:
    import shutil

    for nom in couverts:
        cible = data_dir / nom
        if cible.is_dir() and not cible.is_symlink():
            shutil.rmtree(cible, ignore_errors=not strict)
        elif cible.exists() or cible.is_symlink():
            cible.unlink(missing_ok=True)


# Le verrou de l'index Qdrant embarqué (portalocker), seul fichier que
# THÉRÈSE tient verrouillé pendant qu'elle tourne. Sous Windows ce verrou
# est obligatoire (msvcrt.locking, LockFileEx) : tant que l'index est ouvert,
# la lecture du fichier par une autre poignée échoue (« Permission denied »)
# et la sauvegarde tombait en 503 sur tar.add("qdrant"). Il ne porte aucune
# donnée, et Qdrant le recrée à l'ouverture s'il manque.
VERROU_DE_L_INDEX = "qdrant/.lock"


def _sans_verrou_de_l_index(info: Any) -> Any:
    """Filtre de tar.add : écarte le verrou de l'index avant toute lecture."""
    return None if info.name == VERROU_DE_L_INDEX else info


def _create_archive(archive_path, *, inclure_repli: bool = True) -> list[str]:
    """Crée une archive complète : DB, index, images et fichiers Office.

    Revue adversariale US-014 : sans .encryption_key, le backup n'était PLUS
    restaurable après perte de la machine (DB chiffrée, clé dans le Keychain
    mort) - la raison d'être du backup. L'archive contient déjà Qdrant et les
    images EN CLAIR : inclure la clé n'abaisse pas la posture, mais le fichier
    de backup doit être protégé comme la base elle-même (documenté SECURITY.md).
    """
    import io
    import tarfile
    from pathlib import Path

    archive_path = Path(archive_path)
    checkpoint_complete = _checkpoint_db()
    data_dir = Path(settings.data_dir)
    db_path = Path(settings.db_path) if settings.db_path else None
    targets = [
        (db_path, "therese.db"),
        (Path(settings.qdrant_path) if settings.qdrant_path else None, "qdrant"),
        (data_dir / "images", "images"),
        # Les messages persistent leurs boutons de téléchargement. Sans le
        # fichier associé, restaurer la DB fabrique un succès qui mène à 404.
        (data_dir / "outputs", "outputs"),
        (data_dir / "mcp_servers.json", "mcp_servers.json"),
        (data_dir / "export_profile.json", "export_profile.json"),
        (data_dir / ".encryption_key", ".encryption_key"),
        (data_dir / ".encryption_salt", ".encryption_salt"),
        # B-1157 : ce que la purge efface aussi.
        (data_dir / "projects", "projects"),
        (data_dir / "invoices", "invoices"),
        (data_dir / "commands", "commands"),
    ]

    if not checkpoint_complete:
        if db_path is None:
            raise RuntimeError("Checkpoint WAL incomplet sans chemin de base exploitable")
        wal_path = Path(f"{db_path}-wal")
        shm_path = Path(f"{db_path}-shm")
        missing = [str(path) for path in (wal_path, shm_path) if not path.is_file()]
        if missing:
            raise RuntimeError(
                "Checkpoint WAL toujours occupé et sauvegarde des sidecars impossible : "
                f"fichier(s) absent(s) {', '.join(missing)}"
            )
        targets.extend(((wal_path, "therese.db-wal"), (shm_path, "therese.db-shm")))
        logger.warning(
            "Checkpoint WAL incomplet : therese.db-wal et therese.db-shm seront archivés"
        )

    included: list[str] = []
    try:
        with tarfile.open(archive_path, "w:gz") as tar:
            for src, arcname in targets:
                if src and src.exists():
                    tar.add(str(src), arcname=arcname, filter=_sans_verrou_de_l_index)
                    included.append(arcname)
            for nom, contenu in entrees_sauvegardees(data_dir, inclure_repli=inclure_repli):
                info = tarfile.TarInfo(nom)
                info.mode = 0o600
                info.size = len(contenu)
                tar.addfile(info, io.BytesIO(contenu))
                entree = PurePosixPath(nom).parts[0]
                if entree not in included:
                    included.append(entree)
            manifeste = json.dumps({
                "version": 1,
                "couverts": list(ELEMENTS_COUVERTS),
                REPLI_CONSIGNES_FERME: not repli_autorise(data_dir),
            }).encode("utf-8")
            info = tarfile.TarInfo(MANIFESTE_SAUVEGARDE)
            info.size = len(manifeste)
            tar.addfile(info, io.BytesIO(manifeste))
    except Exception:
        archive_path.unlink(missing_ok=True)
        raise

    if not checkpoint_complete and not {"therese.db-wal", "therese.db-shm"} <= set(included):
        archive_path.unlink(missing_ok=True)
        raise RuntimeError("Archive WAL incomplète : sauvegarde annulée")
    return included


def _verify_restored_db() -> None:
    """Revue adversariale US-014 : la DB restaurée doit être LISIBLE avant de
    déclarer le succès - sinon restore répondait success puis l'app était
    brickée au redémarrage (clé d'une autre machine). Clés candidates : celle
    dérivée du .encryption_key restauré (restauration cross-machine), puis la
    clé locale courante. Une DB claire (backup pré-US-014) est acceptée : elle
    sera re-chiffrée au prochain démarrage."""
    from contextlib import closing
    from pathlib import Path

    from app.models.database import db_is_encrypted

    db_path = Path(str(settings.db_path))
    if not db_path.exists() or not db_is_encrypted(db_path):
        return

    import sqlcipher3
    from app.services.encryption import derive_db_key_from_master, get_db_key_hex

    candidates: list[str] = []
    key_file = Path(settings.data_dir) / ".encryption_key"
    if key_file.exists():
        try:
            candidates.append(derive_db_key_from_master(key_file.read_bytes()))
        except Exception as e:
            logger.warning("Clé du backup illisible : %s", e)
    try:
        current = get_db_key_hex()
        if current not in candidates:
            candidates.append(current)
    except Exception as e:
        logger.warning("Clé locale indisponible : %s", e)

    for key_hex in candidates:
        try:
            with closing(sqlcipher3.connect(str(db_path))) as conn:
                conn.execute(f"PRAGMA key = \"x'{key_hex}'\"")
                conn.execute("SELECT count(*) FROM sqlite_master").fetchone()
            return
        except Exception:
            continue

    raise HTTPException(
        status_code=409,
        detail=(
            "La base restaurée est chiffrée avec une clé introuvable sur cette "
            "machine (archive sans .encryption_key ?). Restauration annulée"
            f"{DONNEES_INTACTES}"
        ),
    )



def _membre_est_sur(dest: str | Path, nom: str) -> bool:
    """Le membre d'archive reste-t-il DANS le dossier de destination ?

    Le garde comparait des chemins par PREFIXE DE CHAINE :

        str(target).startswith(str(dest_resolved))

    Deux defauts, l'un qui refuse, l'autre qui laisse passer :
    - sous Windows, `resolve()` peut rendre une forme courte (RUNNER~1) ou une
      casse differente de celle du parent, et un membre legitime echoue - c'est
      ce qui a rougi la CI Windows du 29/08 sur une archive que l'application
      venait elle-meme de produire ;
    - « /data-autre » commence par « /data » : un VOISIN passait le garde.

    `Path.is_relative_to` repond exactement a la question posee.
    """
    racine = Path(dest).resolve()
    cible = (Path(dest) / nom).resolve()
    return cible == racine or cible.is_relative_to(racine)


def _chemin_d_archive_attendu(dest: str | Path, nom: str) -> bool:
    if nom.startswith("/") or "\\" in nom:
        return False
    segments = [s for s in PurePosixPath(nom).parts if s != "."]
    if not segments or ".." in segments or segments[0] not in NOMS_D_ARCHIVE:
        return False
    return _membre_est_sur(dest, nom)


def _membre_attendu(dest: str | Path, member: Any) -> bool:
    """B-1497 : fichier ou dossier sous une entrée attendue, sans remontée."""
    chemin = PurePosixPath(member.name)
    if chemin.parts and chemin.parts[0] in FICHIERS_CONSIGNES:
        if len(chemin.parts) != 1 or not member.isfile():
            return False
    if chemin.parts and chemin.parts[0] == DOSSIER_HISTORIQUE:
        if len(chemin.parts) != 2 or not (member.isfile() and NOM_COPIE.fullmatch(chemin.name)):
            return False
    return (member.isfile() or member.isdir()) and _chemin_d_archive_attendu(dest, member.name)


def _lien_de_publication_sur(
    member: Any, dest: str | Path, precedents: dict[str, TarInfo],
    fichiers: dict[str, TarInfo], comptes: Counter[str],
) -> bool:
    """Seul un lien vers un PDF provisoire et son compagnon peut être restauré."""
    source, cible = PurePosixPath(member.linkname), PurePosixPath(member.name)
    preuves = (f"{source}.therese.json", f"{cible}.therese.json")
    preuve = next((nom for nom in preuves if comptes[nom] == 1 and nom in fichiers), None)
    if (
        preuve is None
        or str(source) != member.linkname or str(cible) != member.name
        or source.parent != cible.parent or not cible.name.endswith(".pdf")
        or cible.name.startswith(".therese-publication-")
        or not re.fullmatch(r"\.therese-publication-[0-9a-f]{64}-[0-9a-f]{32}\.pdf", source.name)
        or any(comptes[nom] != 1 for nom in (str(source), str(cible)))
        or str(source) not in precedents or not precedents[str(source)].isfile()
        or not all(_chemin_d_archive_attendu(dest, nom) for nom in (str(source), str(cible), preuve))
    ):
        return False
    # Un lien déjà présent sur disque ne doit pas détourner l'extraction vers
    # une autre entrée, même si celle-ci reste dans le dossier des données.
    racine = Path(dest).resolve()
    return all((racine / nom).resolve() == racine / nom for nom in (str(source), str(cible), preuve))


def _lien_de_compagnon_sur(
    member: Any, dest: str | Path, precedents: dict[str, TarInfo],
    publications: dict[str, str], comptes: Counter[str],
) -> bool:
    suffixe = ".therese.json"
    if not member.name.endswith(suffixe) or not member.linkname.endswith(suffixe):
        return False
    source, cible = member.linkname, member.name
    source_pdf, cible_pdf = source[:-len(suffixe)], cible[:-len(suffixe)]
    source_path, cible_path = PurePosixPath(source_pdf), PurePosixPath(cible_pdf)
    if (
        str(source_path) != source_pdf or str(cible_path) != cible_pdf
        or source_path.parent != cible_path.parent or not cible_path.name.endswith(".pdf")
        or cible_path.name.startswith(".therese-publication-")
        or not re.fullmatch(r"\.therese-publication-[0-9a-f]{64}-[0-9a-f]{32}\.pdf", source_path.name)
        or any(comptes[nom] != 1 for nom in (source, cible, cible_pdf))
        or source not in precedents or not precedents[source].isfile()
        or not (
            publications.get(cible_pdf) == source_pdf
            # Les anciennes publications ont pu effacer le PDF provisoire
            # tout en conservant le compagnon provisoire et son lien final.
            or (comptes[source_pdf] == 0 and cible_pdf in precedents and precedents[cible_pdf].isfile())
        )
        or not all(_chemin_d_archive_attendu(dest, nom) for nom in (source, cible, cible_pdf))
    ):
        return False
    racine = Path(dest).resolve()
    return all((racine / nom).resolve() == racine / nom for nom in (source, cible, cible_pdf))


def _membres_a_extraire(tar: Any, dest: str | Path) -> tuple[list[Any], int]:
    """Les membres qu'une sauvegarde peut extraire, et le nombre de liens
    ignorés. Lève HTTPException 400 au premier chemin inattendu (B-1497)."""
    membres = []
    liens_ignores = 0
    precedents: dict[str, TarInfo] = {}
    publications = {}
    tous = tar.getmembers()
    comptes = Counter(str(PurePosixPath(member.name)) for member in tous)
    fichiers = {member.name: member for member in tous if member.isfile()}
    for member in tous:
        if member.issym() or member.islnk():
            if member.islnk() and _lien_de_publication_sur(member, dest, precedents, fichiers, comptes):
                membres.append(member)
                publications[member.name] = member.linkname
            elif member.islnk() and _lien_de_compagnon_sur(member, dest, precedents, publications, comptes):
                membres.append(member)
            else:
                liens_ignores += 1
            continue
        if not _membre_attendu(dest, member):
            raise HTTPException(
                status_code=400,
                detail="Archive de sauvegarde non sûre : elle contient un chemin inattendu.",
            )
        membres.append(member)
        precedents[member.name] = member
    return membres, liens_ignores


def _safe_extractall(tar, dest) -> None:
    """Extraction d'une sauvegarde : tout membre inattendu refuse l'archive
    entière AVANT la moindre écriture (B-1497), puis filter='data' (PEP 706)
    quand Python le connaît.

    Les liens sont ignorés, sauf ceux d'une publication PDF et de son compagnon
    provisoire, après vérification de leurs noms et de leurs sources uniques
    dans le même dossier. La reprise vérifie ensuite le contenu de la preuve.
    """
    membres, liens_ignores = _membres_a_extraire(tar, dest)
    if liens_ignores:
        logger.warning("Restauration : %d lien(s) de la sauvegarde non restauré(s)", liens_ignores)
    try:
        tar.extractall(dest, members=membres, filter="data")
    except TypeError:
        tar.extractall(dest, members=membres)  # Python < 3.12 : membres vérifiés un à un


@router.post("/backup")
async def create_backup(
    session: AsyncSession = Depends(get_session),
    password: str | None = Body(default=None, embed=True),
):
    """
    Create a complete backup of all data (US-011 / US-BAK-03).

    US-011 : sauvegarde TOUT (DB + Qdrant + images + mcp_servers.json) dans une
    archive .tar.gz, pas seulement therese.db. Sans ça, un restore perdait la
    mémoire vectorielle, les images et la config MCP.

    US-003 : si une passphrase est fournie, l'archive complète est chiffrée
    (.tar.gz.enc) - l'archive contient la clé de chiffrement pour rester
    restaurable après perte de la machine (US-014), donc sans chiffrement elle
    équivaut à une base en clair. La passphrase doit être non vide.
    """
    backup_dir = _backups_dir()

    # US-003 : la passphrase est requise. L'archive embarque la clé de
    # chiffrement (pour rester restaurable après perte de la machine, US-014),
    # donc une sauvegarde en clair équivaudrait à une base en clair : on refuse.
    if password is None or not password.strip():
        raise HTTPException(
            status_code=400,
            detail=(
                "Une passphrase est requise pour chiffrer la sauvegarde. "
                "Conserve-la précieusement : elle est indispensable pour restaurer."
            ),
        )
    # B-192 (P-007, décision de Ludo) : douze caractères minimum. L'archive
    # embarque la clé de la base : une phrase courte se casse hors ligne.
    if len(password.strip()) < LONGUEUR_MIN_PASSPHRASE:
        raise HTTPException(
            status_code=400,
            detail=(
                f"La passphrase doit compter au moins {LONGUEUR_MIN_PASSPHRASE} caractères "
                "(une phrase mémorisable, avec des espaces si tu veux)."
            ),
        )

    try:
        async with verrou_consignes:
            horodatage = datetime.now(UTC).strftime("%Y%m%d_%H%M%S")
            backup_name = nom_sauvegarde_libre(backup_dir, horodatage)
            archive_path = backup_dir / f"{backup_name}.tar.gz"
            included = _create_archive(archive_path)
    except Exception as exc:
        logger.exception("Sauvegarde annulée : impossible de garantir la cohérence")
        raise HTTPException(
            status_code=503,
            detail=message_pour_ecran(exc, ou="pendant la sauvegarde (cohérence non garantie)"),
        ) from exc

    enc_path = backup_dir / f"{backup_name}.tar.gz.enc"
    try:
        encrypt_backup_archive(archive_path, enc_path, password)
    except Exception as exc:
        archive_path.unlink(missing_ok=True)
        enc_path.unlink(missing_ok=True)
        logger.exception("Chiffrement de la sauvegarde échoué")
        raise HTTPException(
            status_code=500, detail=message_pour_ecran(exc, ou="pendant le chiffrement de la sauvegarde")
        ) from exc
    # L'archive en clair ne doit jamais subsister à côté de la version chiffrée.
    archive_path.unlink(missing_ok=True)
    archive_path = enc_path
    encrypted = True

    metadata = {
        "created_at": datetime.now(UTC).isoformat(),
        "app_version": settings.app_version,
        "archive_path": str(archive_path),
        "backup_name": backup_name,
        "included": included,
        "encrypted": encrypted,
    }
    metadata_path = backup_dir / f"{backup_name}.json"
    with open(metadata_path, "w") as f:
        json.dump(metadata, f, indent=2)

    await log_activity(
        session,
        AuditAction.DATA_EXPORTED,
        resource_type="backup",
        resource_id=backup_name,
        details=json.dumps({"type": "backup", "path": str(archive_path)}),
    )

    return {
        "success": True,
        "backup_name": backup_name,
        "path": str(archive_path),
        "created_at": metadata["created_at"],
        "included": included,
        "encrypted": encrypted,
    }


@router.get("/backups")
async def list_backups():
    """
    List available backups (US-BAK-04).
    """
    from pathlib import Path

    backup_dir = _backups_dir()

    backups = []
    for metadata_file in backup_dir.glob("*.json"):
        try:
            with open(metadata_file) as f:
                metadata = json.load(f)

            # US-011 : archive .tar.gz (nouveau) ou .db legacy (compat ascendante)
            artifact = Path(metadata.get("archive_path") or metadata.get("db_path", ""))
            if artifact.exists():
                metadata["size_bytes"] = artifact.stat().st_size
                metadata["exists"] = True
            else:
                metadata["exists"] = False

            backups.append(metadata)
        except Exception as e:
            logger.debug("Erreur lecture metadata backup: %s", e)
            continue

    # Sort by date, most recent first
    backups.sort(key=lambda x: x.get("created_at", ""), reverse=True)

    return {"backups": backups}


def _register_pre_restore_backup(
    backup_dir: Path, name: str, artifact: Path, encrypted: bool, included: list[str]
) -> None:
    """Donne des métadonnées à l'archive de sécurité pre_restore_*.

    Revue 0.40 : sans .json, list_backups ne la voyait pas -> archive invisible
    dans l'interface, impossible à supprimer, ~230 Mo cachés par restauration.
    Ne lève jamais : la restauration a réussi, l'enregistrement est best-effort."""
    try:
        metadata = {
            "created_at": datetime.now(UTC).isoformat(),
            "app_version": settings.app_version,
            "archive_path": str(artifact),
            "backup_name": name,
            "included": included,
            "encrypted": encrypted,
            "kind": "pre_restore",
        }
        with open(backup_dir / f"{name}.json", "w") as f:
            json.dump(metadata, f, indent=2)
    except Exception:
        logger.exception("Métadonnées de l'archive de sécurité non écrites")


def _prune_pre_restore_backups(backup_dir: Path, keep: str) -> None:
    """Rétention : une seule archive de sécurité, la plus récente.

    Purge artefacts ET métadonnées des pre_restore_* antérieurs, y compris les
    archives invisibles laissées par les versions d'avant 0.40.1."""
    try:
        for path in backup_dir.glob("pre_restore_*"):
            if path.name.startswith(keep):
                continue
            path.unlink(missing_ok=True)
    except Exception:
        logger.exception("Purge des anciennes archives de sécurité en échec")


# B-1179 : dit quand la remise en état a échoué, au lieu de la promettre.
DONNEES_INTACTES = ", tes données actuelles sont intactes."
RETOUR_ARRIERE_REUSSI = "Données restaurées à l'état précédent."
ECHEC_DU_RETOUR_ARRIERE = (
    "Le retour à l'état précédent a aussi échoué : des données ont pu être "
    "perdues. Vérifie tes sauvegardes avant toute nouvelle tentative."
)
ECHEC_REOUVERTURE_APRES_RETOUR_ARRIERE = (
    "Les fichiers de l'état précédent ont été remis, mais la base n'a pas pu être "
    "rouverte. Vérifie tes sauvegardes avant toute nouvelle tentative."
)


def _finalize_safety_archive(
    backup_dir: Path,
    name: str,
    plain_archive: Path,
    password: str | None,
    included: list[str],
) -> bool:
    """Convertit l'archive de sécurité pre_restore en sauvegarde chiffrée
    visible, ou la SUPPRIME si le chiffrement est impossible.

    Revue 0.40.1 (F1/F2, US-003) : l'archive contient .encryption_key, donc un
    .tar.gz persistant équivaut à une base en clair - aucun clair ne survit à
    cette fonction, y compris après un échec de restauration ou de chiffrement.
    Quand elle est conservée, l'archive est chiffrée avec la passphrase que
    l'utilisateur vient de saisir pour restaurer (dit explicitement côté
    interface : si cette passphrase vient d'un tiers, ce tiers la connaît).
    Ne lève jamais. Retourne True si une sauvegarde a été conservée."""
    kept = False
    try:
        if password and plain_archive.exists():
            enc = backup_dir / f"{name}.tar.gz.enc"
            try:
                encrypt_backup_archive(plain_archive, enc, password)
                _register_pre_restore_backup(backup_dir, name, enc, True, included)
                kept = True
            except Exception:
                enc.unlink(missing_ok=True)
                logger.exception(
                    "Archive de sécurité non chiffrable : supprimée (US-003, jamais de clair)"
                )
        elif plain_archive.exists():
            logger.info("Restauration sans passphrase : archive de sécurité supprimée (US-003)")
    finally:
        plain_archive.unlink(missing_ok=True)
        _prune_pre_restore_backups(backup_dir, keep=name)
    return kept



def _ecarter_les_compagnons_de_la_base() -> None:
    """B-1523 et B-1536 : retire le -wal et le -shm de la base avant de remettre
    l'état d'avant. Sous Windows, un fichier encore ouvert ne se supprime pas
    (PermissionError) : il est alors vidé, ce qui suffit, SQLite ne rejoue rien
    d'un WAL vide et réinitialise un SHM vide. Rien ici n'arrête le retour
    arrière : s'arrêter laissait la base dans l'état de l'archive fautive."""
    for suffixe in ("-wal", "-shm"):
        compagnon = Path(f"{settings.db_path}{suffixe}")
        try:
            compagnon.unlink(missing_ok=True)
        except PermissionError:
            try:
                if compagnon.exists():
                    with open(compagnon, "wb"):
                        pass
            except OSError:
                logger.warning("Compagnon %s de la base ni supprimé ni vidé", compagnon.name)


def reprendre_restauration_interrompue(profil: Path) -> None:
    """Rétablir l'état d'avant la tentative, avant l'ouverture de la base."""
    import tarfile

    archive = archive_avant_restauration(profil)
    if archive is None:
        raise RuntimeError("La copie du profil avant restauration est indisponible pour la reprise automatique.")
    if settings.db_path != profil / "therese.db" or settings.qdrant_path != profil / "qdrant":
        raise RuntimeError("La reprise automatique exige le dossier de données d’origine.")
    with tarfile.open(archive, "r:gz") as tar:
        membres, _ = _membres_a_extraire(tar, profil)
        if not any(membre.name == "therese.db" and membre.isfile() for membre in membres):
            raise RuntimeError("La copie du profil avant restauration ne contient pas la base.")
        # La copie de sécurité couvre également les fichiers qui étaient absents.
        couverts = NOMS_D_ARCHIVE - {"therese.db", "therese.db-wal", "therese.db-shm"}
        _vider_les_elements_couverts(profil, set(couverts), strict=True)
        for suffixe in ("-wal", "-shm", "-journal"):
            Path(f"{settings.db_path}{suffixe}").unlink(missing_ok=True)
        _safe_extractall(tar, profil)
    (profil / MANIFESTE_SAUVEGARDE).unlink(missing_ok=True)


async def _rouvrir_la_base_apres_restauration() -> bool:
    """B-1470 : rouvre la base si la restauration l'a fermée, puis invalide le
    service de modèles (sa configuration a pu être lue sans base)."""
    from app.models import database as base
    from app.services.encryption import invalidate_encryption_service
    from app.services.llm import invalidate_llm_service

    try:
        if base.sync_engine is None or base.async_engine is None or base.AsyncSessionLocal is None:
            # La restauration peut remettre une autre clé maîtresse. Le probe
            # SQLCipher doit relire cette clé, et aussi celle d'un rollback.
            invalidate_encryption_service()
            await base.close_db()
            await base.init_db()
        if base.sync_engine is None or base.async_engine is None or base.AsyncSessionLocal is None:
            return False
        # Un moteur créé mais incapable de servir une requête n'est pas prêt.
        async with base.AsyncSessionLocal() as session:
            await session.execute(select(1))
        return True
    except Exception:
        logger.exception("Réouverture de la base après restauration impossible")
        return False
    finally:
        invalidate_llm_service()

@router.post("/restore/{backup_name}")
async def restore_backup(
    backup_name: str,
    confirm: bool = False,
    password: str | None = Body(default=None, embed=True),
):
    """
    Restore from a backup (US-BAK-04).

    ATTENTION: This will replace current data.

    US-003 : une sauvegarde chiffrée (.tar.gz.enc) exige la passphrase, déchiffrée
    vers une archive temporaire AVANT toute étape destructive (un mauvais mot de
    passe échoue proprement sans toucher aux données courantes).
    """
    import shutil
    from pathlib import Path

    # Validation du nom de backup (SEC-019)
    if not re.match(r'^[a-zA-Z0-9_\-\.]+$', backup_name):
        raise HTTPException(
            status_code=400,
            detail="Nom de backup invalide. Seuls les caractères alphanumériques, tirets, underscores et points sont autorisés.",
        )

    if not confirm:
        raise HTTPException(
            status_code=400,
            detail="Ajoute ?confirm=true pour confirmer la restauration",
        )

    import tarfile

    backup_dir = _backups_dir()
    data_dir = Path(settings.data_dir)
    temoin = data_dir / TEMOIN_RESTAURATION
    if temoin.exists() or temoin.is_symlink():
        raise HTTPException(503, "Redémarre THÉRÈSE pour reprendre la restauration interrompue.")

    # Verify path is within backups directory
    backup_path = backup_dir / backup_name
    if not str(backup_path.resolve()).startswith(str(backup_dir.resolve())):
        raise HTTPException(status_code=403, detail="Chemin de backup non autorisé")

    archive = backup_dir / f"{backup_name}.tar.gz"
    encrypted_archive = backup_dir / f"{backup_name}.tar.gz.enc"
    legacy_db = backup_dir / f"{backup_name}.db"  # compat ascendante
    metadata_file = backup_dir / f"{backup_name}.json"

    if not archive.exists() and not encrypted_archive.exists() and not legacy_db.exists():
        raise HTTPException(status_code=404, detail=f"Backup '{backup_name}' non trouvé")

    # US-003 : sauvegarde chiffrée -> on déchiffre vers une archive temporaire
    # AVANT toute étape destructive. Passphrase absente/incorrecte = échec propre,
    # aucune donnée courante touchée. Le temp clair est supprimé dans le finally.
    decrypted_temp: Path | None = None
    if encrypted_archive.exists() and not archive.exists():
        if not password:
            raise HTTPException(
                status_code=400,
                detail="Cette sauvegarde est chiffrée : fournis la passphrase pour la restaurer.",
            )
        decrypted_temp = backup_dir / f".{backup_name}.restore.tar.gz"
        try:
            decrypt_backup_archive(encrypted_archive, decrypted_temp, password)
        except BaseException as exc:
            # B-1290 : toute interruption (disque plein, arrêt), pas seulement
            # une mauvaise passphrase, efface le clair partiel (US-003).
            decrypted_temp.unlink(missing_ok=True)
            if isinstance(exc, ValueError):
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            raise
        archive = decrypted_temp

    # US-011 : filet de sécurité COMPLET (DB, Qdrant, images, outputs et MCP),
    # pour pouvoir faire un rollback intégral si l'extraction échoue.
    # %f : deux restaurations dans la même seconde ne doivent pas se partager
    # la même archive de sécurité.
    # B-1524 : l'archive est examinée AVANT toute destruction. Refusée à
    # l'extraction, elle faisait d'abord effacer les dossiers, puis remettre
    # l'état d'avant par un retour arrière. Une archive illisible suit le
    # chemin habituel (retour arrière et message), comme avant.
    if archive.exists():
        try:
            with tarfile.open(archive, "r:gz") as examen:
                _membres_a_extraire(examen, data_dir)
        except tarfile.TarError:
            pass
        except HTTPException:
            if decrypted_temp is not None:
                decrypted_temp.unlink(missing_ok=True)
            raise

    current_backup_name = f"pre_restore_{datetime.now(UTC).strftime('%Y%m%d_%H%M%S_%f')}"
    safety_archive = backup_dir / f"{current_backup_name}.tar.gz"
    safety_included: list[str] = []
    safety_finalized = False
    safety_kept = False
    reouverture_reussie: bool | None = None
    accords_finalises = False

    def _wipe_volatile_dirs() -> None:
        # Restore PROPRE : les fichiers produits après la sauvegarde ne doivent
        # pas se mélanger à l'état restauré ni garder des boutons fantômes.
        for sub in ("qdrant", "images", "outputs"):
            p = data_dir / sub
            if p.exists():
                shutil.rmtree(p, ignore_errors=True)

    def _rollback() -> bool:
        # Rollback INTÉGRAL depuis l'archive de sécurité (état d'avant restore).
        # _wipe_volatile_dirs() a pu détruire les artefacts avant qu'une erreur
        # (corruption OU archive piégée) ne survienne : on remet tout.
        # B-1179 : rend False si la remise en état a elle-même échoué, pour que
        # la réponse ne promette pas des données restaurées.
        try:
            _wipe_volatile_dirs()
            # B-1523 : les compagnons (-wal, -shm) extraits de l'archive fautive
            # restaient à côté de la base remise, et SQLite les rejouait à
            # l'ouverture. Ceux de l'état d'avant, s'il y en avait, sont dans
            # l'archive de sécurité et reviennent avec elle.
            _ecarter_les_compagnons_de_la_base()
            with tarfile.open(safety_archive, "r:gz") as tar:
                _vider_les_elements_couverts(data_dir, elements_couverts(tar) | {TEMPORAIRE})
                _safe_extractall(tar, data_dir)
            (data_dir / MANIFESTE_SAUVEGARDE).unlink(missing_ok=True)
            return True
        except Exception:
            logger.exception("Rollback du restore en échec")
            return False

    def _reprendre_les_accords_apres_echec() -> bool:
        from app.services.consentements import terminer_restauration

        try:
            terminer_restauration()
            return True
        except Exception:
            # Le journal durable continue de bloquer les envois cloud.
            # L'échec de reprise ne doit pas masquer le résultat du retour arrière.
            logger.exception("Reprise des accords cloud après restauration en échec")
            return False

    try:
        await maintenance_mode.begin()
        if get_encryption_service().preparation_en_cours():
            maintenance_mode.end()
            raise DelaiTrousseauDepasseError()
    except BaseException as exc:
        # B-1269 : annulée pendant l'attente de begin() (B-1263), la
        # restauration laissait l'archive déchiffrée en clair (US-003).
        if decrypted_temp is not None:
            decrypted_temp.unlink(missing_ok=True)
        if isinstance(exc, RuntimeError):
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        raise

    # B-1284 : comme la purge (B-1276), le chat ne crée plus rien jusqu'au
    # finally ; begin() ne suit plus une réponse en flux après ses en-têtes.
    from app.services.memory_tools import (
        reprendre_les_creations_du_chat,
        suspendre_les_creations_du_chat,
    )

    suspendre_les_creations_du_chat()
    try:
        # B-1222, B-1235 : la restauration remplace la base et l'index ; une
        # indexation de fond d'avant ne doit plus écrire. L'attente vit DANS
        # le bloc dont le finally clôt le mode maintenance : une annulation à
        # ce moment ne laisse pas l'application verrouillée.
        await _arreter_les_travaux_de_fond()
        # Aucune session n'est injectée à cette route : tous les appels API
        # admis avant le verrou sont terminés. Les pools sont disposés AVANT
        # l'archive de sécurité et, surtout, avant toute extraction.
        from app.services.consentements import preparer_restauration, terminer_restauration

        preparer_restauration()
        await close_db()
        # B-1469 : le client Qdrant aussi. Sinon il garde une connexion vers
        # le fichier que la restauration remplace, et toute écriture
        # vectorielle échoue ensuite (« readonly database »), purge comprise :
        # les noms restaient dans l'index après « Effacer toutes mes données ».
        # Le prochain accès le rouvre sur les fichiers restaurés.
        from app.services.qdrant import close_qdrant

        await close_qdrant()

        try:
            safety_included = _create_archive(safety_archive, inclure_repli=False)
            noter_restauration(data_dir, safety_archive)
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=message_pour_ecran(exc, ou="pendant l'archive de sécurité (restauration annulée)"),
            ) from exc

        # Restore (US-011 : archive complète ; .db legacy = DB seule)
        from app.services.integration_bot import (
            ErreurBot,
            invalider_integration_apres_perte_des_recus,
            retablir_integration_apres_retour,
        )

        integration_avant = invalider_integration_apres_perte_des_recus(data_dir)
        try:
            repli_desactive_par_archive = False
            if archive.exists():
                if not _checkpoint_db():
                    raise RuntimeError(
                        "Checkpoint WAL toujours occupé après fermeture des connexions"
                    )
                _wipe_volatile_dirs()
                with tarfile.open(archive, "r:gz") as tar:
                    couverts = elements_couverts(tar)
                    racines = {
                        PurePosixPath(membre.name).parts[0]
                        for membre in tar.getmembers()
                        if membre.isfile() and PurePosixPath(membre.name).parts
                    }
                    repli_desactive_par_archive = _lire_manifeste(tar).get(REPLI_CONSIGNES_FERME) is True
                    if HISTORIQUE in couverts | racines:
                        # Une sauvegarde de la 0.88 rétablit aussi la source active.
                        couverts.update(ELEMENTS_CONSIGNES)
                    _vider_les_elements_couverts(
                        data_dir, couverts | (racines & set(ELEMENTS_CONSIGNES)) | {TEMPORAIRE}
                    )
                    _safe_extractall(tar, data_dir)
                (data_dir / MANIFESTE_SAUVEGARDE).unlink(missing_ok=True)
                # US-014 : vérifier que la DB restaurée s'ouvre AVANT de déclarer
                # le succès (sinon rollback via le except HTTPException ci-dessous)
                _verify_restored_db()
            else:
                shutil.copy2(legacy_db, settings.db_path)
            if not await _rouvrir_la_base_apres_restauration():
                raise HTTPException(
                    status_code=503,
                    detail=(
                        "La base restaurée n'a pas pu être rouverte. Les fichiers de "
                        "l'état précédent vont être remis ; vérifie la base avant de reprendre."
                    ),
                )
            terminer_restauration()
            if repli_desactive_par_archive:
                ecrire_atomiquement(data_dir / SANS_REPLI, b"")
            confirmer_restauration(data_dir)
            accords_finalises = True
        except Exception as exc:
            await close_db()
            fichiers_retablis = _rollback()
            kept = _finalize_safety_archive(
                backup_dir, current_backup_name, safety_archive, password, safety_included
            )
            safety_finalized = True
            reouverture_reussie = await _rouvrir_la_base_apres_restauration()
            retour_confirme = fichiers_retablis and reouverture_reussie
            avis_bot = ""
            if retour_confirme:
                etat_du_retour = RETOUR_ARRIERE_REUSSI
                if integration_avant is not None:
                    try:
                        retablir_integration_apres_retour(data_dir, integration_avant)
                    except ErreurBot:
                        logger.exception("Rétablissement de l’accès du Bot en échec")
                        avis_bot = " Autorise à nouveau THÉRÈSE Bot dans les paramètres."
            elif fichiers_retablis:
                etat_du_retour = ECHEC_REOUVERTURE_APRES_RETOUR_ARRIERE
            else:
                etat_du_retour = ECHEC_DU_RETOUR_ARRIERE
            copie = (
                " L'état d'avant tentative est conservé en sauvegarde chiffrée "
                "avec la passphrase saisie."
                if kept
                else ""
            )
            accords = ""
            if retour_confirme:
                # Les accords ont leur propre journal et restent fermés jusqu'à leur reprise.
                temoin.unlink(missing_ok=True)
            if reouverture_reussie and not _reprendre_les_accords_apres_echec():
                accords = " Les envois cloud restent suspendus jusqu'à la reprise des accords."
            if isinstance(exc, HTTPException):
                if isinstance(exc.detail, str):
                    # B-1203 : la copie et la réouverture doivent toutes deux
                    # réussir avant de pouvoir dire que l'état est intact.
                    if not retour_confirme:
                        exc.detail = f"{exc.detail.replace(DONNEES_INTACTES, '.')} {etat_du_retour}"
                    exc.detail += copie + accords + avis_bot
                raise
            raise HTTPException(
                status_code=500,
                detail=(
                    f"{message_pour_ecran(exc, ou='pendant la restauration')} "
                    f"{etat_du_retour}{copie}{accords}{avis_bot}"
                ),
            ) from exc
    finally:
        # B-1470 : la base fermée pour la restauration (ou son retour arrière)
        # n'était rouverte qu'au redémarrage : la lecture des préférences
        # échouait et le chat retombait sur le premier modèle Ollama venu. On
        # la rouvre ici, puis le service de modèles relit les préférences.
        try:
            # B-1686 : avant tout await annulable, convertir ou supprimer
            # l'archive de sécurité claire, sauf si le retour arrière l'a déjà fait.
            if not safety_finalized and safety_archive.exists():
                safety_kept = _finalize_safety_archive(
                    backup_dir, current_backup_name, safety_archive, password, safety_included
                )
            if reouverture_reussie is None:
                reouverture_reussie = await _rouvrir_la_base_apres_restauration()
                if reouverture_reussie and not accords_finalises:
                    _reprendre_les_accords_apres_echec()
            # B-1498 : la liste des connecteurs en mémoire suit le fichier remis.
            try:
                from app.services.mcp_service import get_mcp_service

                await get_mcp_service().recharger_la_configuration()
            except Exception:
                logger.exception("Relecture des connecteurs après restauration en échec")
        finally:
            # B-1686 : une annulation à l'un des await doit remonter après
            # le nettoyage local, sans laisser le chat ou la maintenance bloqués.
            reprendre_les_creations_du_chat()
            maintenance_mode.end()
            # US-003 : ne jamais laisser subsister l'archive déchiffrée en clair.
            if decrypted_temp is not None:
                decrypted_temp.unlink(missing_ok=True)

    if not reouverture_reussie:
        raise HTTPException(
            status_code=503,
            detail=(
                "Les fichiers ont été restaurés, mais la base n'a pas pu être rouverte. "
                "Redémarre THÉRÈSE et vérifie tes sauvegardes avant de reprendre."
            ),
        )

    nettoyer_restauration_terminee(data_dir)

    # B-023 : la restauration a remplacé la table `preferences` ENTIÈRE, clés
    # API comprises, sans passer par POST/DELETE /api-key - les deux seules
    # portes qui invalidaient. Le cache mémoire servait donc encore les clés
    # d'avant la restauration.
    # B-1124 : le service des modèles gardait aussi l'ancienne clé.
    _oublier_les_cles_en_memoire()

    # B-1522 : jumeau de B-1505 pour la restauration. La table des
    # préférences vient d'être remplacée ; l'interrupteur de recherche web
    # garde sinon le choix d'avant jusqu'au redémarrage.
    from app.services.web_search import (
        charger_autorisation_depuis_la_base,
        poser_autorisation_recherche,
    )

    poser_autorisation_recherche(None)
    await charger_autorisation_depuis_la_base()

    # B-1540 : le profil (prompt, PDF de facture) et le mode cabinet d'avant restaient servis
    # jusqu'au redémarrage.
    from app.services.cloisonnement import charger_mode_cabinet_depuis_la_base
    from app.services.user_profile import recharger_le_profil_en_cache
    # B-1655 : chacun sa garde ; un profil illisible n'empêche plus de relire
    # le mode cabinet, et un mode cabinet illisible cloisonne par précaution.
    try:
        await recharger_le_profil_en_cache()
    except Exception:
        logger.warning("Relecture du profil après restauration en échec", exc_info=True)
    try:
        await charger_mode_cabinet_depuis_la_base()
    except Exception:
        from app.services.cloisonnement import poser_mode_cabinet

        poser_mode_cabinet(True)
        logger.warning("Mode cabinet illisible après restauration : carnet cloisonné par précaution", exc_info=True)

    # Load metadata if exists
    metadata = {}
    if metadata_file.exists():
        with open(metadata_file) as f:
            metadata = json.load(f)

    return {
        "success": True,
        "restored_from": backup_name,
        "restored_at": datetime.now(UTC).isoformat(),
        "backup_metadata": metadata,
        "safety_backup": current_backup_name if safety_kept else None,
        "note": (
            "Redémarre l'application pour appliquer les changements. "
            + (
                "L'état d'avant restauration est conservé en sauvegarde chiffrée "
                "avec la passphrase que tu viens de saisir."
                if safety_kept
                else "Sans passphrase, l'état d'avant restauration n'est pas conservé "
                "(aucune archive en clair n'est laissée sur disque)."
            )
        ),
    }


@router.delete("/backups/{backup_name}")
async def delete_backup(backup_name: str):
    """Delete a backup."""

    # Validation du nom de backup (SEC-019)
    if not re.match(r'^[a-zA-Z0-9_\-\.]+$', backup_name):
        raise HTTPException(
            status_code=400,
            detail="Nom de backup invalide. Seuls les caractères alphanumériques, tirets, underscores et points sont autorisés.",
        )

    backup_dir = _backups_dir()

    # Verify path is within backups directory
    backup_path = backup_dir / backup_name
    if not str(backup_path.resolve()).startswith(str(backup_dir.resolve())):
        raise HTTPException(status_code=403, detail="Chemin de backup non autorisé")

    # US-011/US-003 : archive .tar.gz (pré-chiffrement), .tar.gz.enc (0.40+,
    # seul format encore produit) ou .db legacy. Revue 0.40 : sans le .enc,
    # toute sauvegarde récente répondait 404 et restait sur disque.
    from pathlib import Path

    candidates = [
        backup_dir / f"{backup_name}.tar.gz",
        backup_dir / f"{backup_name}.tar.gz.enc",
        backup_dir / f"{backup_name}.db",
    ]
    metadata_file = backup_dir / f"{backup_name}.json"

    # L'artefact référencé par les métadonnées fait foi (chemin borné au
    # dossier backups, même garde que le nom plus haut).
    if metadata_file.exists():
        try:
            with open(metadata_file) as f:
                metadata = json.load(f)
            artifact = Path(str(metadata.get("archive_path") or metadata.get("db_path") or ""))
            if artifact.name and str(artifact.resolve()).startswith(str(backup_dir.resolve())):
                candidates.append(artifact)
        except Exception:
            logger.debug("Métadonnées illisibles pour le backup %s", backup_name)

    if not any(c.exists() for c in candidates) and not metadata_file.exists():
        raise HTTPException(status_code=404, detail=f"Backup '{backup_name}' non trouvé")

    for chemin in (*candidates, metadata_file):
        if chemin.exists():
            chemin.unlink()

    return {"deleted": True, "backup_name": backup_name}


def _portee_importee(portee: object, projet_id: str | None) -> str:
    """B-1596 : seule une portée « project » sans projet se rabat sur global."""
    valeur = portee if isinstance(portee, str) and portee else "global"
    if valeur == "project" and not projet_id:
        return "global"
    return valeur


@router.post("/import/conversations")
async def import_conversations(
    data: dict,
    session: AsyncSession = Depends(get_session),
):
    """
    Import conversations from JSON export (US-BAK-02).

    Expects format from /export/conversations endpoint.
    """
    if "conversations" not in data:
        raise HTTPException(status_code=400, detail="Format invalide: 'conversations' manquant")

    # B-191 : la forme de la valeur se verifie comme sa presence. Une chaine
    # ou une liste de nombres sortait en 500 « reessaie » sur un AttributeError
    # ('str' object has no attribute 'get'), alors que l'import ne pouvait
    # jamais aboutir. Verification AVANT la boucle : rien n'est ecrit a moitie
    # par construction, plutot que par la grace d'un rollback.
    conversations = data["conversations"]
    if not isinstance(conversations, list):
        raise HTTPException(
            status_code=400,
            detail="Format invalide: 'conversations' doit etre une liste",
        )
    for index, conv_data in enumerate(conversations):
        if not isinstance(conv_data, dict):
            raise HTTPException(
                status_code=400,
                detail=f"Format invalide: conversation #{index} n'est pas un objet",
            )
        messages = conv_data.get("messages")
        if messages is not None and not isinstance(messages, list):
            raise HTTPException(
                status_code=400,
                detail=f"Format invalide: 'messages' de la conversation #{index} doit etre une liste",
            )
        for rang, msg_data in enumerate(messages or []):
            if not isinstance(msg_data, dict):
                raise HTTPException(
                    status_code=400,
                    detail=(
                        f"Format invalide: message #{rang} de la conversation "
                        f"#{index} n'est pas un objet"
                    ),
                )

    imported = {"conversations": 0, "messages": 0}

    for conv_data in conversations:
        # Check if conversation already exists (by ID)
        existing = await session.execute(
            select(Conversation).where(Conversation.id == conv_data.get("id"))
        )
        if existing.scalar_one_or_none():
            continue  # Skip existing

        # B-1483 : un projet absent de la base n'est pas recopié. Le
        # rattachement le refuse (404) ; l'import cloisonnait la conversation
        # sur un projet fantôme, sans plus aucun document visible.
        projet_id = conv_data.get("project_id")
        if not isinstance(projet_id, str) or await session.get(Project, projet_id) is None:
            projet_id = None

        # Create conversation
        conversation_kwargs: dict[str, Any] = {
            "title": conv_data.get("title"),
            "summary": conv_data.get("summary"),
            "project_id": projet_id,
            # Une politique « project » sans projet cloisonnerait sur du vide ;
            # B-1596 : « all » (Tous les projets) n'a pas de projet et reste.
            "memory_scope": _portee_importee(conv_data.get("memory_scope"), projet_id),
        }
        if conv_data.get("id"):
            conversation_kwargs["id"] = conv_data["id"]
        for field in ("created_at", "updated_at"):
            if conv_data.get(field):
                try:
                    conversation_kwargs[field] = datetime.fromisoformat(
                        str(conv_data[field]).replace("Z", "+00:00")
                    )
                except ValueError as exc:
                    raise HTTPException(
                        status_code=400,
                        detail=f"Date de conversation invalide ({field})",
                    ) from exc
        conversation = Conversation(**conversation_kwargs)
        session.add(conversation)
        await session.flush()
        imported["conversations"] += 1

        # Import messages
        for msg_data in conv_data.get("messages", []):
            # B-1182 : le moteur ne stocke que des tours user et assistant ; un
            # autre rôle (dont « system ») serait rejoué au modèle tel quel.
            role = msg_data.get("role", "user")
            # B-1202 : un rôle non textuel (liste, objet) levait TypeError.
            if not isinstance(role, str) or role not in ROLES_IMPORTABLES:
                continue
            message_kwargs: dict[str, Any] = {
                "conversation_id": conversation.id,
                "role": msg_data.get("role", "user"),
                "content": msg_data.get("content", ""),
                "tokens_in": msg_data.get("tokens_in"),
                "tokens_out": msg_data.get("tokens_out"),
                "model": msg_data.get("model"),
                "provider": msg_data.get("provider"),
                "extra_data": (
                    json.dumps(msg_data["extra_data"], ensure_ascii=False)
                    if isinstance(msg_data.get("extra_data"), (dict, list))
                    else msg_data.get("extra_data")
                ),
            }
            if msg_data.get("id"):
                message_kwargs["id"] = msg_data["id"]
            if msg_data.get("created_at"):
                try:
                    message_kwargs["created_at"] = datetime.fromisoformat(
                        str(msg_data["created_at"]).replace("Z", "+00:00")
                    )
                except ValueError as exc:
                    raise HTTPException(
                        status_code=400,
                        detail="Date de message invalide (created_at)",
                    ) from exc
            message = Message(**message_kwargs)
            session.add(message)
            imported["messages"] += 1

    await session.commit()

    return {
        "success": True,
        "imported": imported,
    }


def _adresse_restauree(valeur: object) -> str | None:
    """Une adresse douteuse ou double n'est pas recopiée (B-1119)."""
    if not isinstance(valeur, str) or not valeur.strip():
        return None
    from app.models.schemas import adresse_unique_valide

    return valeur.strip() if adresse_unique_valide(valeur) else None


def _date_restauree(valeur: Any) -> datetime | None:
    """B-1126 : date ISO de l'export, ou None si absente ou illisible."""
    if not isinstance(valeur, str) or not valeur.strip():
        return None
    try:
        return datetime.fromisoformat(valeur.strip().replace("Z", "+00:00"))
    except ValueError:
        return None


def _score_restaure(valeur: Any) -> int:
    """B-1126 : score de l'export sur l'échelle 0-100 (B-1165), sinon 50."""
    if isinstance(valeur, int) and not isinstance(valeur, bool) and 0 <= valeur <= 100:
        return valeur
    return 50


def _etape_restauree(valeur: Any) -> str:
    """B-1182 : une étape hors pipeline (B-167) prend le défaut, comme ailleurs."""
    return valeur if valeur in get_args(EtapePipeline) else "contact"


def _perimetre_restaure(valeur: Any) -> str:
    """B-1126 : périmètre normalisé (B-1165), « global » s'il est vide ou inconnu."""
    if isinstance(valeur, str) and valeur.strip():
        try:
            perimetre: str | None = perimetre_normalise(valeur)
        except ValueError:
            perimetre = None
        if perimetre:
            return perimetre
    return "global"


@router.post("/import/contacts")
async def import_contacts(
    data: dict,
    session: AsyncSession = Depends(get_session),
):
    """
    Import contacts from JSON export (US-BAK-02).
    """
    if "contacts" not in data:
        raise HTTPException(status_code=400, detail="Format invalide: 'contacts' manquant")

    # B-542 (05/09/2026) : même garde de forme que l'import de conversations
    # (B-191). Une chaîne ou une liste de nombres sortait en 500 « réessaie »
    # sur un AttributeError, alors que l'import ne pouvait jamais aboutir.
    contacts = data["contacts"]
    if not isinstance(contacts, list):
        raise HTTPException(status_code=400, detail="Format invalide : 'contacts' doit être une liste")
    if any(not isinstance(element, dict) for element in contacts):
        raise HTTPException(
            status_code=400,
            detail="Format invalide : chaque contact doit être un objet (dictionnaire)",
        )

    imported = 0
    ecartees = 0

    for contact_data in contacts:
        # Check if contact already exists
        existing = await session.execute(
            select(Contact).where(Contact.id == contact_data.get("id"))
        )
        if existing.scalar_one_or_none():
            continue

        # B-1126 : tout ce que l'export écrit revient, RGPD compris ; sans
        # quoi un contact exclu de la purge redevenait purgeable et un contact
        # cloisonné redevenait global. Une valeur hors règle prend le défaut.
        maintenant = datetime.now(UTC)
        extra = contact_data.get("extra_data")
        contact = Contact(
            id=contact_data.get("id"),
            first_name=contact_data.get("first_name"),
            last_name=contact_data.get("last_name"),
            company=contact_data.get("company"),
            # B-1119 : même règle que les autres imports (B-1074, B-1081).
            email=_adresse_restauree(contact_data.get("email")),
            phone=contact_data.get("phone"),
            address=contact_data.get("address"),
            notes=contact_data.get("notes"),
            # B-1264, B-1275 : règle unique des étiquettes importées (textes
            # d'une liste, ou texte découpé sur les virgules).
            tags=json.dumps(etiquettes) if (etiquettes := etiquettes_lues(contact_data.get("tags"))) else None,
            extra_data=json.dumps(extra) if isinstance(extra, (dict, list)) else (extra if isinstance(extra, str) else None),
            stage=_etape_restauree(contact_data.get("stage")),
            score=_score_restaure(contact_data.get("score")),
            source=contact_data.get("source"),
            last_interaction=_date_restauree(contact_data.get("last_interaction")),
            next_follow_up=_date_restauree(contact_data.get("next_follow_up")),
            rgpd_base_legale=contact_data.get("rgpd_base_legale"),
            rgpd_date_collecte=_date_restauree(contact_data.get("rgpd_date_collecte")),
            rgpd_date_expiration=_date_restauree(contact_data.get("rgpd_date_expiration")),
            rgpd_consentement=contact_data.get("rgpd_consentement") is True,
            purge_excluded=contact_data.get("purge_excluded") is True,
            scope=_perimetre_restaure(contact_data.get("scope")),
            scope_id=contact_data.get("scope_id"),
            created_at=_date_restauree(contact_data.get("created_at")) or maintenant,
            updated_at=_date_restauree(contact_data.get("updated_at")) or maintenant,
        )
        session.add(contact)
        imported += 1
        # B-1286 : ce qui est écarté se compte et se dit.
        ecartees += etiquettes_ecartees(contact_data.get("tags"))

    await session.commit()

    return {"success": True, "imported": imported, "etiquettes_ecartees": ecartees}


@router.get("/backup/status")
async def get_backup_status():
    """
    Get backup status and recommendations.
    """
    # US-011 : respecter THERESE_DATA_DIR (cohérence avec list/create/restore).
    backup_dir = _backups_dir()

    # Find most recent backup
    backups = list(backup_dir.glob("*.json"))
    if not backups:
        return {
            "has_backups": False,
            "last_backup": None,
            "recommendation": "Aucune sauvegarde. Creez-en une maintenant.",
        }

    latest = None
    latest_time = None

    for metadata_file in backups:
        try:
            with open(metadata_file) as f:
                metadata = json.load(f)
            created = datetime.fromisoformat(metadata.get("created_at", ""))
            if latest_time is None or created > latest_time:
                latest_time = created
                latest = metadata
        except Exception as e:
            logger.debug("Erreur lecture metadata backup: %s", e)
            continue

    if not latest:
        return {
            "has_backups": False,
            "last_backup": None,
            "recommendation": "Aucune sauvegarde valide. Creez-en une maintenant.",
        }

    # Check if backup is recent
    if latest_time.tzinfo is None:
        latest_time = latest_time.replace(tzinfo=UTC)
    age_days = (datetime.now(UTC) - latest_time).days
    recommendation = None

    if age_days > 7:
        recommendation = f"Ta dernière sauvegarde date de {age_days} jours. Pense à en créer une nouvelle."
    elif age_days > 1:
        recommendation = f"Dernière sauvegarde il y a {age_days} jours."

    return {
        "has_backups": True,
        "last_backup": latest,
        "days_since_backup": age_days,
        "recommendation": recommendation,
    }
