"""
THÉRÈSE v2 - FastAPI Application

L'assistante souveraine des entrepreneurs français.
"""
# NOTE: slowapi est requis pour le rate limiting (SEC-015)
# Installation : uv add slowapi
import asyncio
import logging
import os
import secrets
import tempfile
from collections.abc import Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path as FilePath

from app.config import settings
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.gzip import GZipMiddleware
from starlette.responses import Response

# Rate limiting (SEC-015) - slowapi est requis (dans pyproject.toml)
try:
    from slowapi import Limiter
    from slowapi.errors import RateLimitExceeded
    from slowapi.middleware import SlowAPIMiddleware
    from slowapi.util import get_remote_address
    HAS_SLOWAPI = True
except ImportError:
    HAS_SLOWAPI = False
    import time as _time
    from collections import defaultdict as _defaultdict
# Configure structured logging (US-014)
from app.core.logging_config import setup_logging
from app.models.database import close_db, db_encryption_enabled, db_is_encrypted, init_db
from app.routers import (
    actions_router,  # Action Agents multi-etapes
    agents_router,  # v0.5 - Agents IA Embarqués (Atelier)
    board_router,
    browser_router,  # v0.6 - Browser Automation (Manus-inspired)
    calc_router,
    calendar_router,  # Phase 2 - ACTIVATED
    chat_router,
    commands_router,  # User Commands
    commands_v3_router,  # V3 - Commands unifiées
    config_router,
    crm_router,  # Phase 5 - Implemented
    dashboard_router,  # US-005 - Dashboard Ma journée
    data_router,
    documents_router,  # Atelier documentaire
    email_router,  # Phase 1 - ACTIVATED
    email_setup_router,  # Phase 1.2 - Email Setup Wizard
    escalation_router,
    files_router,
    follow_ups_router,  # Email Backlog - Follow-ups
    images_router,
    invoices_router,  # Phase 4 - ACTIVATED
    mcp_router,
    memory_router,
    notifications_router,  # US-004 - Notifications push in-app
    perf_router,
    personalisation_router,
    planning_router,
    prestations_router,
    programmations_router,  # 0.93 - point qui revient, rappels
    prompts_router,  # Bibliothèque de prompts
    rgpd_router,  # Phase 6 - RGPD Compliance
    skills_router,
    tasks_router,  # Phase 3 - ACTIVATED
    tools_router,  # V3 - Installed Tools
    variables_router,  # Chantier 4 - Variables V1
    voice_router,
)
from app.routers.bot import gestion as gestion_bot_router
from app.routers.bot import router as bot_router
from app.routers.reglages_bot import gestion as gestion_reglages_bot_router
from app.routers.reglages_bot import router as reglages_bot_router
from app.routers.reprise import router as reprise_router
from app.services.encryption import DelaiTrousseauDepasseError, get_encryption_service
from app.services.maintenance import RequestAdmission, maintenance_mode
from app.services.mcp_service import get_mcp_service, initialize_mcp_service
from app.services.microsoft_auth import MICROSOFT_CALLBACK_PATH
from app.services.qdrant import close_qdrant, init_qdrant
from app.services.skills import close_skills, init_skills

from .services.integration_bot import GESTION_BOT, ErreurBot, chemin_bot, exiger_boucle_locale

setup_logging()

# Legacy basicConfig remplacé par setup_logging() ci-dessus
# logging.basicConfig(
#    level=logging.DEBUG if settings.debug else logging.INFO,
#    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
#)
logger = logging.getLogger(__name__)


async def _load_brave_key():
    """Load Brave Search API key from database into cache."""
    try:
        from app.models.database import get_session_context
        from app.models.entities import Preference
        from app.services.encryption import decrypt_value
        from app.services.web_search import set_brave_api_key
        from sqlalchemy import select

        async with get_session_context() as session:
            result = await session.execute(
                select(Preference).where(Preference.key == "brave_api_key")
            )
            pref = result.scalar_one_or_none()
            if pref and pref.value:
                key = decrypt_value(pref.value)
                set_brave_api_key(key)
                logger.info("Brave Search API key loaded from database")
    except Exception as e:
        logger.debug(f"Brave Search key not configured: {e}")

    # Campagne dix personas : le garde de la recherche web vit dans le service
    # (toute sortie réseau est couverte, pas seulement l'outil du chat). Il lit
    # un cache, comme la clé Brave — sans ce chargement, l'interrupteur ne
    # prendrait effet qu'après un changement de réglage. Cycle 6 : une
    # préférence ILLISIBLE coupe la recherche et le dit (voir le service).
    from app.services.web_search import charger_autorisation_depuis_la_base

    await charger_autorisation_depuis_la_base()

    # Chantier C : le mode cabinet cloisonne le carnet général par dossier.
    # Même motif de cache que ci-dessus.
    try:
        from app.services.cloisonnement import charger_mode_cabinet_depuis_la_base

        actif = await charger_mode_cabinet_depuis_la_base()
        if actif is not None:
            logger.info("Cloisonnement du carnet : %s", "par dossier" if actif else "partagé")
    except Exception as e:
        # B-1655 : un réglage illisible ne rouvre pas le carnet en silence ;
        # il le cloisonne par précaution et le dit.
        from app.services.cloisonnement import poser_mode_cabinet

        poser_mode_cabinet(True)
        logger.warning(f"Mode cabinet illisible ({e}) : carnet cloisonné par précaution")


async def _load_user_profile():
    """Load user profile from database and cache it."""
    from app.services.user_profile import recharger_le_profil_en_cache

    try:
        # Ne pas déclencher d'accès trousseau au boot: le déchiffrement se fera à la demande.
        profile = await recharger_le_profil_en_cache()
        if profile:
            logger.info(f"User profile loaded: {profile.display_name()}")
        else:
            logger.info("No user profile configured (or preload deferred)")
    except Exception as e:
        logger.warning(f"Failed to load user profile: {e}")


def _is_fatal_migration_error(exc: Exception) -> bool:
    """US-008 (RES5-b) : une migration auto qui échoue pour une raison fatale
    (DB en lecture seule, permission refusée, verrou, disque plein) ne doit pas
    être avalée silencieusement — l'app démarrerait avec un schéma incomplet.
    Les erreurs bénignes (colonne déjà présente, table existante) restent
    tolérées (warning)."""
    msg = str(exc).lower()
    fatal_markers = (
        "readonly",
        "read-only",
        "permission",
        "locked",
        "disk i/o",
        "disk full",
        "no space",
        "unable to open database",
    )
    return any(marker in msg for marker in fatal_markers)


def _ecrire_jeton_prive(token_path: FilePath, token: str) -> None:
    """Publier un fichier privé neuf pour couper aussi les anciens descripteurs."""
    token_path.parent.mkdir(parents=True, exist_ok=True)
    # Même système de fichiers pour un remplacement atomique, après fermeture
    # du fichier (nécessaire sous Windows). Le dossier temporaire est privé.
    with tempfile.TemporaryDirectory(dir=token_path.parent, prefix=".session_token-") as dossier:
        preparation = FilePath(dossier) / "jeton"
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
        with os.fdopen(os.open(preparation, flags, 0o600), "w", encoding="utf-8") as fichier:
            os.chmod(preparation, 0o600)
            fichier.write(token)
        os.replace(preparation, token_path)
        os.chmod(token_path, 0o600)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Application lifespan handler.

    Handles startup and shutdown events.
    """
    # Startup
    logger.info(f"Starting {settings.app_name} v{settings.app_version}")
    logger.info(f"Data directory: {settings.data_dir}")

    app.state.reprise_donnees = None
    app.state.reprise_terminee = False
    try:
        from app.services.reprise_auto import (
            TEMOIN,
            TEMOIN_RESTAURATION,
            confirmer_restauration,
            nettoyer_restauration_terminee,
            verifier_base,
        )

        profil = FilePath(settings.data_dir)
        nettoyer_restauration_terminee(profil)
        if (profil / TEMOIN).exists():
            raise RuntimeError("Une restauration de données a été interrompue.")
        temoin_restauration = profil / TEMOIN_RESTAURATION
        restauration_interrompue = temoin_restauration.exists() or temoin_restauration.is_symlink()
        if restauration_interrompue:
            from app.routers.data import reprendre_restauration_interrompue

            await asyncio.to_thread(reprendre_restauration_interrompue, profil)
        if not os.environ.get("THERESE_DB_KEY") and (
            db_encryption_enabled() or db_is_encrypted(settings.db_path)
        ):
            await get_encryption_service().preparer()
        if settings.db_path.is_file() and settings.db_path.stat().st_size:
            await asyncio.to_thread(verifier_base, settings.db_path)
        # Ne pas faire tourner la rétention avec une base illisible ou une
        # restauration interrompue : cela éliminerait les dernières copies saines.
        from app.services.copie_auto import copier_avant_demarrage
        await asyncio.to_thread(
            copier_avant_demarrage, FilePath(str(settings.data_dir)),
            settings.app_version, base=FilePath(str(settings.db_path)),
        )
        await init_db()
        from app.models.database import apply_adhoc_migrations
        apply_adhoc_migrations(settings.db_path)
        if restauration_interrompue:
            from app.services.consentements import terminer_restauration

            terminer_restauration()
            confirmer_restauration(profil)
            nettoyer_restauration_terminee(profil)
            logger.info("Profil précédent rétabli après une restauration interrompue")
    except Exception as exc:
        logger.exception("Démarrage des données impossible, mode de récupération")
        await close_db()
        app.state.reprise_donnees = "trousseau" if isinstance(exc, DelaiTrousseauDepasseError) else True
        token = secrets.token_urlsafe(32)
        token_path = FilePath(settings.data_dir) / ".session_token"
        _ecrire_jeton_prive(token_path, token)
        app.state.session_token = token
        try:
            yield
        finally:
            token_path.unlink(missing_ok=True)
            app.state.session_token = None
        return
    logger.info("Database initialized")

    # B-1507 : une restauration interrompue par un arrêt brutal laissait sa
    # copie déchiffrée (clé comprise) en clair dans backups/.
    try:
        from app.routers import data as _donnees

        _donnees.effacer_les_dechiffrements_interrompus()
    except Exception:
        logger.exception("Ménage des restaurations interrompues en échec")

    # B-1516 : une dictée ou une synthèse interrompue par un arrêt brutal
    # laissait l'audio de l'utilisatrice dans le dossier temporaire.
    try:
        from app.routers import voice as _voix

        _voix.effacer_les_audios_orphelins()
    except Exception:
        logger.exception("Ménage des audios temporaires en échec")

    # Après migration, un fil sans fin appartient au moteur précédent.
    # Un historique illisible ne doit pas bloquer les autres services.
    try:
        from app.services.debat import clore_interrompus

        await clore_interrompus()
    except Exception:
        logger.warning("La reprise des débats interrompus a échoué.")

    # Une carte acceptée juste avant l'arrêt : dire dans son fil ce qu'on sait de la suite.
    try:
        from app.services.cartes_au_retour import raconter_les_interrompues

        if racontees := await raconter_les_interrompues():
            logger.info(f"Actions interrompues dites dans leur conversation : {racontees}")
    except Exception:
        logger.exception("Récit des actions interrompues en échec")

    # J1a : reprendre les traitements laissés « en cours » par une exécution
    # précédente. Sans ce ménage, un arrêt brutal laisse une tâche affichée
    # comme active pour toujours ; côté Atelier, elle bloque même toute
    # nouvelle mission (`agents.py:199`) sans pouvoir être annulée
    # (409, `agents.py:546`). Se fait après les migrations et avant les
    # services externes : cela ne touche que la base.
    try:
        from app.models.database import get_session_context
        from app.services.task_registry import (
            recuperer_missions_orphelines,
            recuperer_taches_orphelines,
        )

        async with get_session_context() as session:
            reprises = await recuperer_taches_orphelines(session)
            # B-1086 : les missions d'Atelier ont leur propre verrou (AgentTask).
            missions = await recuperer_missions_orphelines(session)
        if reprises:
            logger.info(f"Traitements interrompus repris : {reprises}")
        if missions:
            logger.info(f"Missions d'Atelier interrompues libérées : {missions}")
        # 0.46 : rétention des traitements - les terminées de plus de 30 jours
        # partent, les actives jamais (elles relèvent du récupérateur).
        from app.services.traitements import purger_les_terminees

        await purger_les_terminees(retention_jours=30)
    except Exception as e:
        # Un ménage de démarrage ne doit jamais empêcher l'application de
        # se lancer : au pire les tâches restent affichées comme actives.
        logger.warning(f"Reprise des traitements orphelins ignorée : {e}")

    # En mode test (THERESE_SKIP_SERVICES=1), sauter les services externes
    # qui bloquent les tests (Qdrant, embeddings, MCP, skills)
    skip_services = os.environ.get("THERESE_SKIP_SERVICES") == "1"

    # 0.43 : reclasser les payloads vectoriels indexés avant que le périmètre
    # documentaire existe. Sans ce ménage, un document du projet A indexé en
    # 0.41 est traité comme global et remonte dans une conversation du projet B.
    # Après `init_qdrant`, puisque cela lit la collection.
    async def _reclasser_perimetres_bg() -> None:
        try:
            from app.models.database import get_session_context
            from app.services.perimetre_backfill import (
                reclasser_payloads_sans_perimetre,
                reclasser_pieces_provisoires,
            )
            from app.services.qdrant import get_qdrant_service

            async with get_session_context() as session:
                await reclasser_pieces_provisoires(session, get_qdrant_service())
                await reclasser_payloads_sans_perimetre(session)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            # Au pire les anciens points restent traités comme globaux :
            # l'état d'avant ce correctif, jamais un blocage du démarrage.
            logger.warning(f"Reclassement du périmètre documentaire ignoré : {e}")


    if not skip_services:
        await init_qdrant()
        logger.info("Qdrant vector store initialized")

        # project.sync (0.45, B6) : marquer `interrupted` ne relance RIEN -
        # les plans restés `en_cours` sont repris par un récupérateur dédié,
        # APRÈS l'initialisation de Qdrant (un apply écrit des vecteurs),
        # en tâche de fond référencée.
        try:
            from app.services.project_sync_service import (
                _applies_en_cours,
                reprendre_applies_orphelins,
            )

            reprise_sync = asyncio.get_running_loop().create_task(
                reprendre_applies_orphelins()
            )
            _applies_en_cours.add(reprise_sync)
            reprise_sync.add_done_callback(_applies_en_cours.discard)
        except Exception as e:
            logger.warning(f"Reprise project.sync ignorée : {e}")

        # Reclassement des payloads sans périmètre, en tâche de fond : il peut
        # parcourir une grande collection et ne doit pas retarder /health.
        asyncio.create_task(_reclasser_perimetres_bg())

        await init_skills()
        logger.info("Skills system initialized")

        # US-016 : le spawn des serveurs MCP (processus npx, téléchargements
        # réseau au premier lancement) ne doit pas bloquer le démarrage -
        # /health doit répondre dès que le coeur (DB, Qdrant, skills) est prêt.
        # Si un chat arrive avant la fin, get_tools_for_llm expose simplement
        # moins d'outils le temps que les serveurs montent.
        async def _init_mcp_bg():
            try:
                await initialize_mcp_service()
                logger.info("MCP service initialized")
            except asyncio.CancelledError:
                logger.info("Init MCP annulée (arrêt de l'app pendant le démarrage)")
                raise
            except Exception as e:
                logger.warning(f"Init MCP en arrière-plan échouée : {e}")

        # Référence FORTE + annulation au shutdown (revue adversariale :
        # sans ça, fermer l'app pendant l'init laissait la boucle continuer
        # à spawner des serveurs npx APRÈS le shutdown -> processus orphelins ;
        # et asyncio ne garde qu'une référence faible sur les tasks).
        app.state.mcp_init_task = asyncio.create_task(_init_mcp_bg())

    if not skip_services:
        # Pre-charge le modele d'embeddings en arrière-plan (non-bloquant)
        from app.services.embeddings import preload_embedding_model

        async def _preload_embeddings_bg():
            try:
                await preload_embedding_model()
                logger.info("Embedding model pre-loaded")
            except Exception as e:
                logger.warning(f"Failed to preload embedding model (will lazy-load on first use): {e}")

        asyncio.create_task(_preload_embeddings_bg())

        # Load user profile into cache
        await _load_user_profile()

        # Load Brave Search API key into cache if configured
        await _load_brave_key()

        # Initialize command registry (V3 unified commands)
        from app.services.command_registry import init_command_registry
        await init_command_registry()
        logger.info("Command registry initialized")

        # Start OAuth cleanup background task
        from app.services.oauth import cleanup_expired_flows_periodically
        oauth_cleanup_task = asyncio.create_task(cleanup_expired_flows_periodically())

        from app.services.notification_service import planifier_notifications

        notification_task = asyncio.create_task(planifier_notifications())

        # US-017 - Purge RGPD automatique (une fois par jour)
        from app.services.rgpd_auto import auto_purge_expired_contacts

        async def _rgpd_purge_scheduler():
            """Purge RGPD automatique au demarrage puis toutes les 24h."""
            try:
                await auto_purge_expired_contacts()
                logger.info("Purge RGPD initiale executee")
            except Exception as e:
                logger.error(f"Erreur purge RGPD initiale: {e}")
            while True:
                await asyncio.sleep(86400)  # 24 heures
                try:
                    await auto_purge_expired_contacts()
                except Exception as e:
                    logger.error(f"RGPD purge scheduler error: {e}")

        rgpd_purge_task = asyncio.create_task(_rgpd_purge_scheduler())
    else:
        logger.info("Mode test : services externes ignorés (THERESE_SKIP_SERVICES=1)")
        oauth_cleanup_task = None

    if not skip_services:
        # Register memory cleanup callbacks (US-PERF-03)
        from app.services.performance import get_memory_manager
        memory_manager = get_memory_manager()

        async def cleanup_mcp():
            get_mcp_service()
            return {"mcp": "cleaned"}

        memory_manager.register_cleanup(cleanup_mcp)
        logger.info("Memory cleanup callbacks registered")

    # Generate session auth token (SEC-010)
    token = secrets.token_urlsafe(32)
    # Revue 0.40.1 (F11) : le token suit THERESE_DATA_DIR - une instance de
    # test/E2E n'écrase plus le jeton du profil réel (~/.therese inchangé en prod).
    token_path = FilePath(settings.data_dir) / ".session_token"
    _ecrire_jeton_prive(token_path, token)
    app.state.session_token = token
    logger.info(f"Session token generated and saved to {token_path}")

    yield

    # Shutdown
    logger.info("Shutting down...")

    # project.sync (0.45, B6) : arrêter les applies AVANT de fermer Qdrant et
    # SQLite. L'at-least-once rend l'annulation sûre : l'opération en cours
    # reste `a_faire`, le plan reste `en_cours`, la reprise du prochain
    # démarrage termine le travail.
    try:
        from app.services.project_sync_service import _applies_en_cours

        vivantes = [t for t in _applies_en_cours if not t.done()]
        for tache in vivantes:
            tache.cancel()
        if vivantes:
            # Une tâche annulée se termine à son prochain point d'attente ;
            # seul un hachage en cours dans un thread peut la retenir. On
            # attend jusqu'à 15 s, puis on le DIT : les opérations restées
            # ouvertes sont couvertes par l'at-least-once (le plan reste
            # en_cours, la reprise du prochain démarrage termine) - mais un
            # pending ignoré en silence n'est pas un arrêt coopératif
            # (passe 2 de revue).
            _, pending = await asyncio.wait(vivantes, timeout=15)
            if pending:
                logger.error(
                    "%d apply(s) project.sync non terminés au shutdown - "
                    "la reprise du prochain démarrage terminera leur plan",
                    len(pending),
                )
            else:
                logger.info(f"Applies project.sync arrêtés : {len(vivantes)}")
    except Exception as e:
        logger.warning(f"Arrêt des applies project.sync : {e}")

    if oauth_cleanup_task is not None:
        oauth_cleanup_task.cancel()
        try:
            await oauth_cleanup_task
        except asyncio.CancelledError:
            pass

    # Cancel notification scheduler
    try:
        notification_task.cancel()
        await notification_task
    except (asyncio.CancelledError, NameError):
        pass

    # Cancel RGPD purge scheduler
    try:
        rgpd_purge_task.cancel()
        await rgpd_purge_task
    except (asyncio.CancelledError, NameError):
        pass

    # Cleanup session token
    try:
        token_path = FilePath(settings.data_dir) / ".session_token"
        if token_path.exists():
            token_path.unlink()
    except Exception as e:
        logger.debug("Nettoyage non critique echoue: %s", e)

    # Close global HTTP client pool (Sprint 2 - PERF-2.6)
    from app.services.http_client import close_http_client
    await close_http_client()

    if not skip_services:
        # Fermer le browser agent si actif (v0.6)
        from app.services.browser_agent import get_browser_agent
        browser = get_browser_agent()
        if browser.is_active:
            await browser.stop()

        # Annuler l'init MCP encore en cours AVANT le shutdown du service
        mcp_init_task = getattr(app.state, "mcp_init_task", None)
        if mcp_init_task is not None and not mcp_init_task.done():
            mcp_init_task.cancel()
            try:
                await mcp_init_task
            except asyncio.CancelledError:
                pass

        mcp_service = get_mcp_service()
        await mcp_service.shutdown()
        await close_skills()

    # /health peut ouvrir Qdrant à la demande même si les autres services ont
    # été ignorés au démarrage (THERESE_SKIP_SERVICES=1).
    await close_qdrant()

    await close_db()
    logger.info("Cleanup complete")


# Create FastAPI app
app = FastAPI(
    title=f"{settings.app_name} API",
    description="API backend for THÉRÈSE - L'assistante souveraine des entrepreneurs français",
    version=settings.app_version,
    lifespan=lifespan,
    docs_url="/docs" if settings.debug else None,
    redoc_url="/redoc" if settings.debug else None,
)

# CORS middleware (SEC-018)
# Production: only Tauri origins. Dev: also allow Vite/Tauri dev servers.
_cors_origins = [
    "tauri://localhost",        # Tauri production (macOS/Linux/iOS)
    "https://tauri.localhost",  # Tauri production (HTTPS legacy)
    "http://tauri.localhost",   # Tauri 2.0 production (Windows/Android)
]
if settings.therese_env != "production":
    _cors_origins += [
        "http://localhost:1420",  # Tauri dev
        "http://localhost:5173",  # Vite dev
        "http://127.0.0.1:1420",  # Prototype web local
        "http://127.0.0.1:5173",  # Vite local explicite
    ]
if settings.therese_env == "test":
    port_frontend_e2e = os.environ.get("THERESE_E2E_FRONTEND_PORT", "")
    if port_frontend_e2e.isascii() and port_frontend_e2e.isdecimal() and 1024 <= int(port_frontend_e2e) <= 65535:
        _cors_origins.append(f"http://127.0.0.1:{port_frontend_e2e}")


def _origine_refusee(request: Request) -> JSONResponse | None:
    """Refuse une requête portant une origine de navigateur non autorisée.

    B-164 / B-165 : CORS n'empêche PAS l'envoi de la requête, il empêche
    seulement un script d'en LIRE la réponse. Une route exemptée de jeton qui
    promet « seul Tauri » doit donc vérifier l'en-tête elle-même, sinon une
    page web tierce visitée par l'utilisateur atteint la route pour de bon
    (un POST simple part sans préflight, et le navigateur y met un Origin).

    Une requête SANS Origin n'est pas concernée : c'est le cas du TcpStream
    brut de `lib.rs` et de tout appel non-navigateur. Ce contrôle ne prouve
    jamais l'identité de l'utilisateur système : le jeton reste nécessaire
    pour les routes qui donnent accès aux données.
    """
    origin = request.headers.get("Origin")
    if origin and origin not in _cors_origins:
        return JSONResponse(
            status_code=403,
            content={
                "code": "ORIGINE_NON_AUTORISEE",
                "message": "Origine non autorisée pour cette route.",
            },
        )
    return None


# NOTE: CORSMiddleware est ajouté APRÈS les autres middleware (voir plus bas)
# pour être le outermost et ajouter les headers CORS à TOUTES les réponses,
# y compris les 401 du auth middleware.

# Rate limiting middleware (SEC-015)
if HAS_SLOWAPI:
    # US-006 : sans default_limits, SlowAPIMiddleware ne limitait RIEN (aucune
    # route décorée) alors que le log annonçait « active ». Limite globale
    # généreuse : ne gêne pas l'usage d'une app desktop locale, mais attrape une
    # boucle runaway / un process local abusif (garde-fou de robustesse).
    _RATE_LIMIT_DEFAULT = "600/minute"
    limiter = Limiter(key_func=get_remote_address, default_limits=[_RATE_LIMIT_DEFAULT])
    app.state.limiter = limiter
    app.add_middleware(SlowAPIMiddleware)
    logger.info("SlowAPI rate limiting actif (defaut %s par IP)", _RATE_LIMIT_DEFAULT)
else:
    limiter = None
    logger.error(
        "SECURITE: slowapi non installe - rate limiting degrade actif. "
        "Installer avec: uv add slowapi"
    )

    # Fallback in-memory rate limiter (SEC-015)
    # Protege les endpoints critiques meme sans slowapi
    _request_counts: dict[str, list[float]] = _defaultdict(list)
    _FALLBACK_RATE_LIMIT = 60  # max requests per minute per IP
    _FALLBACK_WINDOW = 60.0  # seconds

    @app.middleware("http")
    async def fallback_rate_limit_middleware(request: Request, call_next):
        """Minimal in-memory rate limiter when slowapi is not available."""
        client_ip = request.client.host if request.client else "unknown"
        now = _time.time()
        # Clean old entries
        _request_counts[client_ip] = [
            t for t in _request_counts[client_ip]
            if now - t < _FALLBACK_WINDOW
        ]
        # US-006 : ne PAS court-circuiter quand la fenêtre est vide, sinon la
        # 1re requête de chaque fenêtre n'est jamais comptée → limiteur no-op.
        if len(_request_counts[client_ip]) >= _FALLBACK_RATE_LIMIT:
            return JSONResponse(
                status_code=429,
                content={
                    "code": "RATE_LIMITED",
                    "message": "Trop de requêtes, patiente un instant.",
                },
            )
        _request_counts[client_ip].append(now)
        return await call_next(request)


# --- Exception handlers (ARCH-029 + SEC-015) ---


# Handler HTTPException natif - laisser FastAPI gérer (ARCH-029)
@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(request: Request, exc: StarletteHTTPException):
    """Re-expose les HTTPException avec un format JSON cohérent."""
    return JSONResponse(
        status_code=exc.status_code,
        content={"code": "HTTP_ERROR", "message": str(exc.detail)},
    )


@app.exception_handler(ErreurBot)
async def erreur_bot_handler(request: Request, exc: ErreurBot) -> JSONResponse:
    return exc.reponse()


# Handler validation Pydantic - erreurs 422 (ARCH-029)
@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    """Retourne les erreurs de validation en 422 au lieu de 500."""
    if chemin_bot(request.url.path) or request.url.path.startswith(GESTION_BOT):
        return ErreurBot(422, "CHAMPS_INVALIDES", "La demande contient des champs invalides.").reponse()
    # Test global : hors debug, 'details' était [] -> le client ne savait pas quel
    # champ manquait. On expose un résumé exploitable (champ + message) sans fuiter
    # les valeurs d'entrée (on ne renvoie le détail Pydantic brut qu'en debug).
    safe_details = [
        {
            "field": ".".join(str(x) for x in err.get("loc", []) if x != "body"),
            # « Value error, Indique l'adresse HTTPS… » : seul le conseil s'affiche, et l'écran ferme la phrase.
            "message": str(err.get("msg", "")).removeprefix("Value error, ").removesuffix("."),
        }
        for err in exc.errors()
    ]
    details_bruts = settings.debug and request.url.path != MICROSOFT_CALLBACK_PATH
    return JSONResponse(
        status_code=422,
        content={
            "code": "VALIDATION_ERROR",
            "message": "Données invalides dans la requête",
            "details": exc.errors() if details_bruts else safe_details,
        },
    )


# Handler rate limiting 429 (SEC-015)
if HAS_SLOWAPI:
    @app.exception_handler(RateLimitExceeded)
    async def rate_limit_handler(request: Request, exc: RateLimitExceeded):
        """Retourne une erreur 429 quand le rate limit est atteint."""
        return JSONResponse(
            status_code=429,
            content={
                "code": "RATE_LIMITED",
                "message": "Trop de requêtes, patiente un instant.",
            },
        )


# Handler TheresError custom (US-ERR-01)
# Les erreurs métier écrites pour l'écran peuvent survenir avant le flux SSE.
from app.services.error_handler import ErreurPourEcran  # noqa: E402


@app.exception_handler(ErreurPourEcran)
async def erreur_pour_ecran_handler(request: Request, exc: ErreurPourEcran) -> JSONResponse:
    return JSONResponse(status_code=400, content={"detail": str(exc), "message": str(exc)})


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    """Handle TheresError et fallback pour les erreurs non gérées."""
    from app.services.error_handler import ErrorCode, TheresError, ecriture_impossible

    if isinstance(exc, TheresError):
        return JSONResponse(
            status_code=400 if exc.recoverable else 500,
            content=exc.to_dict(),
        )

    # Log unexpected errors
    logger.exception(f"Unexpected error: {exc}")

    # Disque plein, base occupée, dossier interdit : tous les écrans disent quoi faire, au lieu de « réessaie » seul.
    cause = ecriture_impossible(exc)
    return JSONResponse(
        status_code=503 if cause else 500,
        content={
            "code": ErrorCode.UNKNOWN_ERROR.value,
            "message": f"{cause}, puis réessaie." if cause else "Une erreur inattendue s'est produite, réessaie.",
            "recoverable": True,
            "details": {"error": str(exc)} if settings.debug else {},
        },
    )



# F-2 : l'amorçage Tauri lit .session_token par IPC, sous le compte courant.
# La route historique exige de connaître déjà ce secret : ni la boucle locale
# ni un Origin autorisé ne distinguent deux comptes système du même poste.

@app.get("/api/auth/token")
async def get_auth_token(request: Request):
    """Retourne le jeton uniquement au client qui le connaît déjà."""
    refus = _origine_refusee(request)
    if refus is not None:
        logger.warning("Jeton de session refusé : origine de navigateur non autorisée")
        return refus
    expected = getattr(request.app.state, "session_token", None)
    token = request.headers.get("X-Therese-Token")
    if not expected or not token or not secrets.compare_digest(token, expected):
        return JSONResponse(
            status_code=401,
            content={"code": "UNAUTHORIZED", "message": "Token de session invalide ou manquant"},
        )
    return {"token": expected}


# Mode maintenance des restaurations
@app.middleware("http")
async def maintenance_middleware(
    request: Request,
    call_next: Callable[[Request], Awaitable[Response]],
) -> Response:
    """Refuse explicitement les API pendant le remplacement des données."""
    admission = maintenance_mode.admit(request.method, request.url.path)
    if admission is RequestAdmission.REJECTED:
        return JSONResponse(
            status_code=503,
            content={
                "code": "MAINTENANCE_MODE",
                "message": (
                    "THÉRÈSE est en mode maintenance pendant la restauration. "
                    "Aucune écriture API n'est acceptée."
                ),
            },
        )

    try:
        return await call_next(request)
    finally:
        maintenance_mode.release(admission)


@app.middleware("http")
async def reprise_middleware(
    request: Request, call_next: Callable[[Request], Awaitable[Response]],
) -> Response:
    reprise = getattr(request.app.state, "reprise_donnees", None)
    if reprise and request.method != "OPTIONS":
        autorisees = {"/health", "/api/auth/token", "/api/shutdown"}
        if reprise != "trousseau":
            autorisees.update({"/api/reprise/copies", "/api/reprise/restaurer"})
        if request.url.path not in autorisees:
            if reprise == "trousseau":
                return JSONResponse(status_code=503, content={
                    "code": "KEYCHAIN_UNAVAILABLE",
                    "message": "Autorise l’accès au trousseau, puis relance THÉRÈSE.",
                })
            return JSONResponse(status_code=503, content={
                "code": "DATA_RECOVERY_REQUIRED",
                "message": "Les données doivent être récupérées avant de continuer.",
            })
    return await call_next(request)


app.include_router(reprise_router)


# Auth middleware (SEC-010)
@app.middleware("http")
async def auth_middleware(
    request: Request, call_next: Callable[[Request], Awaitable[Response]],
) -> Response:
    """Verifie le token de session sur toutes les requetes (sauf health check et bootstrap)."""
    # Laisser passer les requêtes OPTIONS (CORS preflight)
    if request.method == "OPTIONS":
        return await call_next(request)

    # Le navigateur de Microsoft renvoie un formulaire. Seul ce POST exact
    # échappe au jeton local, et le retour exige un état PKCE encore en attente.
    if request.method == "POST" and request.url.path == MICROSOFT_CALLBACK_PATH:
        return await call_next(request)

    chemin = request.url.path
    if chemin_bot(chemin) or chemin == GESTION_BOT or chemin.startswith(GESTION_BOT + "/"):
        try:
            exiger_boucle_locale(request)
        except ErreurBot as erreur:
            return erreur.reponse()
        if chemin_bot(chemin):
            if request.headers.get("origin") is not None:
                return ErreurBot(403, "ORIGINE_NON_AUTORISEE", "Le pont Bot est réservé au client local.").reponse()
            if chemin.endswith("/"):
                return ErreurBot(404, "ROUTE_INTROUVABLE", "Cette route du pont Bot est introuvable.").reponse()
            # Les routes Bot vérifient le jeton d’intégration et la portée métier.
            reponse = await call_next(request)
            reponse.headers["Cache-Control"] = "no-store"
            return reponse
        refus = _origine_refusee(request)
        if refus is not None:
            return refus

    # B-164 et US-005. La fenêtre et la mise à jour utilisent le jeton
    # de la session en cours. Une origine tierce reste refusée avant même
    # de vérifier ce jeton, y compris pendant une restauration.
    if chemin == "/api/shutdown":
        refus = _origine_refusee(request)
        if refus is not None:
            logger.warning("Arrêt refusé, origine de navigateur non autorisée")
            return refus

    exempt_paths = [
        "/api/health", "/api/auth/token",
        "/api/email/auth/callback-redirect",
        "/api/crm/sync/callback",
        "/docs", "/redoc", "/openapi.json", "/health",
    ]
    if any(request.url.path.startswith(p) for p in exempt_paths):
        return await call_next(request)

    # US-001 : le token ne transite plus JAMAIS en clair dans l'URL (?token=).
    # Seul l'en-tete X-Therese-Token est accepte ; les telechargements d'images
    # passent desormais par un fetch authentifie -> blob (plus de token dans le
    # DOM de la webview ni dans les logs d'acces).
    token = request.headers.get("X-Therese-Token")
    expected = getattr(request.app.state, "session_token", None)

    # US-001 : fail-CLOSED. Tant que le token de session n'est pas encore pret,
    # on refuse tout (les endpoints d'amorcage sont deja exemptes plus haut) au
    # lieu de laisser passer toutes les requetes (ancien fail-open : la garde
    # `if expected and ...` sautait entierement quand expected valait None).
    # En production le token est toujours genere au demarrage (startup) avant que
    # l'app ne serve. Le lifespan de TEST ne genere pas de token et pose
    # explicitement app.state.auth_disabled=True pour couper l'auth : c'est le
    # SEUL chemin qui laisse passer sans token, jamais atteignable en production.
    if not expected:
        if getattr(request.app.state, "auth_disabled", False):
            return await call_next(request)
        return JSONResponse(
            status_code=503,
            content={"code": "AUTH_NOT_READY", "message": "Service en cours d'initialisation"},
        )

    # Utilise secrets.compare_digest pour eviter les timing attacks (SEC-025)
    if not token or not secrets.compare_digest(token, expected):
        return JSONResponse(
            status_code=401,
            content={"code": "UNAUTHORIZED", "message": "Token de session invalide ou manquant"},
        )

    return await call_next(request)


# Private Network Access middleware (BUG-022)
# WebView2 v143+ peut bloquer les requêtes de http://tauri.localhost vers http://127.0.0.1
# via la spec Chromium Private Network Access (PNA).
class PrivateNetworkAccessMiddleware:
    """Autorise Private Network Access (WebView2 143+, Chromium PNA spec).

    B-606 (cycle 4) : l'ancienne version, un `@app.middleware("http")`, était
    ENVELOPPÉE par CORSMiddleware (ajouté après, donc plus externe) : le
    pré-vol OPTIONS recevait la réponse de CORS sans jamais atteindre ce code,
    et l'en-tête n'était jamais posé là où Chromium l'exige, sur le pré-vol.
    Middleware ASGI pur, enregistré APRÈS CORS pour l'envelopper.
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        demande_pna = any(
            nom == b"access-control-request-private-network"
            for nom, _valeur in scope.get("headers", [])
        )
        if not demande_pna:
            await self.app(scope, receive, send)
            return

        async def send_avec_en_tete(message):
            if message["type"] == "http.response.start":
                en_tetes = [
                    (nom, valeur) for nom, valeur in message.get("headers", [])
                    if nom != b"access-control-allow-private-network"
                ]
                en_tetes.append((b"access-control-allow-private-network", b"true"))
                message = {**message, "headers": en_tetes}
            await send(message)

        await self.app(scope, receive, send_avec_en_tete)


# CORS debug middleware (BUG-022)
# Log les Origins non autorisés pour diagnostiquer les problèmes CORS.
# Ajouté APRÈS CORSMiddleware (les middlewares Starlette s'exécutent en ordre inverse).
@app.middleware("http")
async def cors_debug_middleware(request: Request, call_next):
    """Log les Origins rejetés par CORS pour faciliter le debug."""
    origin = request.headers.get("origin")
    if origin and origin not in _cors_origins:
        logger.warning(f"CORS: origin '{origin}' non autorisé (attendu: {_cors_origins})")
    return await call_next(request)


# Security headers middleware (SEC-023)
@app.middleware("http")
async def security_headers_middleware(request: Request, call_next):
    """Ajoute les headers de securite standard."""
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-XSS-Protection"] = "1; mode=block"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    return response


# CORS middleware (SEC-018) - DOIT être le dernier middleware ajouté (= outermost)
# pour que les headers CORS soient ajoutés à TOUTES les réponses, y compris
# les 401 du auth middleware. Sinon le navigateur bloque les réponses 401
# comme des erreurs CORS.
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=[
        "Content-Type",
        "Authorization",
        "X-Therese-Token",
        "Accept",
        "Origin",
    ],
    expose_headers=["Content-Disposition"],  # Pour le telechargement de fichiers
)

# B-606 : enveloppe CORS, donc voit aussi les pré-vols OPTIONS.
app.add_middleware(PrivateNetworkAccessMiddleware)

# GZip compression (US-009 - v0.9.0)
# Compresse les réponses > 500 octets pour réduire la bande passante.
# Note : StreamingResponse (SSE) n'est pas compressée par GZipMiddleware.
app.add_middleware(GZipMiddleware, minimum_size=500)


from starlette.types import ASGIApp, Receive, Scope, Send  # noqa: E402

# B-1336 : contrôle de l'en-tête Host contre le DNS rebinding.
# Une page web piégée fait pointer son propre nom vers 127.0.0.1 : ses requêtes
# arrivent ici avec `Host: <nom de l'attaquant>` et, en GET même-origine, sans
# Origin, ce que `_origine_refusee` laisse passer. Les appelants légitimes
# s'adressent au moteur par 127.0.0.1 (webview, TcpStream de lib.rs) ou
# localhost (retour OAuth) : tout autre nom se refuse avant tout traitement.
_HOTES_LOCAUX = {"127.0.0.1", "localhost", "::1"}
if settings.therese_env == "test":
    _HOTES_LOCAUX |= {"testserver", "test"}  # hôtes des clients de test


def _nom_hote(valeur: str) -> str:
    """Nom d'hôte d'un en-tête Host, sans port ni crochets IPv6, en minuscules."""
    valeur = valeur.strip().lower()
    if valeur.startswith("["):
        return valeur[1:valeur.find("]")] if "]" in valeur else ""
    return valeur.rsplit(":", 1)[0] if valeur.count(":") == 1 else valeur


class HoteLocalMiddleware:
    """Refuse toute requête HTTP ou WebSocket dont le Host n'est pas la boucle locale."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return
        hote = next(
            (valeur.decode("latin-1") for nom, valeur in scope.get("headers", []) if nom == b"host"),
            "",
        )
        if _nom_hote(hote) in _HOTES_LOCAUX:
            await self.app(scope, receive, send)
            return
        logger.warning("Requête refusée : en-tête Host non local (%r)", hote[:80])
        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 1008})
            return
        reponse = JSONResponse(
            status_code=400,
            content={"code": "HOTE_NON_AUTORISE", "message": "Hôte non autorisé."},
        )
        await reponse(scope, receive, send)


# Dernier ajouté = le plus externe : le contrôle passe avant CORS et les pré-vols.
app.add_middleware(HoteLocalMiddleware)


# Include routers
app.include_router(chat_router, prefix="/api/chat", tags=["Chat"])
app.include_router(memory_router, prefix="/api/memory", tags=["Memory"])
from app.routers.project_sync import router as project_sync_router  # noqa: E402

app.include_router(project_sync_router, prefix="/api/projects", tags=["ProjectSync"])
app.include_router(planning_router, prefix="/api/projects", tags=["Planning"])
from app.routers.processing_tasks import router as processing_tasks_router  # noqa: E402

app.include_router(
    processing_tasks_router, prefix="/api/processing-tasks", tags=["Traitements"]
)
app.include_router(files_router, prefix="/api/files", tags=["Files"])
app.include_router(config_router, prefix="/api/config", tags=["Config"])
app.include_router(gestion_bot_router)
app.include_router(bot_router)
app.include_router(gestion_reglages_bot_router)
app.include_router(reglages_bot_router)
app.include_router(skills_router, prefix="/api/skills", tags=["Skills"])
app.include_router(voice_router, prefix="/api/voice", tags=["Voice"])
app.include_router(images_router, prefix="/api/images", tags=["Images"])
app.include_router(board_router, prefix="/api/board", tags=["Board"])
app.include_router(calc_router, prefix="/api/calc", tags=["Calculators"])
app.include_router(mcp_router, prefix="/api/mcp", tags=["MCP"])
app.include_router(data_router, prefix="/api/data", tags=["Data & RGPD"])
app.include_router(variables_router, prefix="/api/variables", tags=["Variables"])
app.include_router(perf_router, prefix="/api/perf", tags=["Performance"])
app.include_router(personalisation_router, prefix="/api/personalisation", tags=["Personalisation"])
app.include_router(escalation_router, prefix="/api/escalation", tags=["Escalation & Limites"])

# Phase 1-4: Core Native Features (ACTIVATED)
app.include_router(email_router, prefix="/api/email", tags=["Email"])  # Phase 1
app.include_router(
    email_setup_router, prefix="/api/email/setup",
    tags=["Email Setup"],
)  # Phase 1.2 - Setup Wizard
app.include_router(calendar_router, prefix="/api/calendar", tags=["Calendar"])  # Phase 2
app.include_router(tasks_router, prefix="/api/tasks", tags=["Tasks"])  # Phase 3
# Tranche C du 29/08 : le prefixe est porte par le routeur lui-meme.
app.include_router(prestations_router, tags=["Prestations"])
app.include_router(invoices_router, prefix="/api/invoices", tags=["Invoices"])  # Phase 4

# Phase 5: CRM
app.include_router(crm_router, prefix="/api/crm", tags=["CRM"])  # Phase 5

# Phase 6: RGPD Compliance
app.include_router(rgpd_router, prefix="/api/rgpd", tags=["RGPD"])  # Phase 6

# User Commands
app.include_router(commands_router, prefix="/api/commands", tags=["Commands"])

# V3 - Commands unifiées
app.include_router(commands_v3_router, prefix="/api/v3/commands", tags=["Commands V3"])

# V3 - Installed Tools
app.include_router(tools_router, prefix="/api/tools", tags=["Tools"])

# v0.5 - Agents IA Embarqués (Atelier)
app.include_router(agents_router, prefix="/api/agents", tags=["Agents"])

# v0.6 - Browser Automation (Manus-inspired)
app.include_router(browser_router, prefix="/api/browser", tags=["Browser"])

# Email Backlog - Follow-ups
app.include_router(follow_ups_router, prefix="/api/follow-ups", tags=["Follow-Ups"])

# US-004 - Notifications push in-app (v0.9.0)
app.include_router(notifications_router, prefix="/api/notifications", tags=["Notifications"])
app.include_router(programmations_router, prefix="/api/programmations", tags=["Programmations"])
#  US-005 - Dashboard Ma journée (v0.9.0)
app.include_router(dashboard_router, prefix="/api/dashboard", tags=["Dashboard"])
app.include_router(prompts_router, prefix="/api/prompts", tags=["Prompts"])
app.include_router(actions_router, prefix="/api/actions", tags=["Actions"])

# Atelier documentaire (design 07/07/2026) - CRUD documents/sections/pistes
app.include_router(documents_router, prefix="/api/documents", tags=["Documents"])


# Health endpoints
@app.get("/")
async def root():
    """Root endpoint with basic info."""
    return {
        "name": settings.app_name,
        "version": settings.app_version,
        "status": "running",
        "tagline": "L'assistante souveraine des entrepreneurs français",
    }


@app.post("/api/shutdown")
async def shutdown_backend(request: Request):
    """Arrêt graceful du backend (appelé par Tauri à la fermeture de l'app).

    Envoie un signal d'arrêt à uvicorn après un court délai pour laisser la réponse HTTP partir.
    Sur Windows : SIGINT (SIGTERM = TerminateProcess brutal, pas de cleanup).
    Sur Unix : SIGTERM (intercepté proprement par uvicorn).
    L’origine et le jeton sont vérifiés par le middleware d’authentification.
    """
    import asyncio
    import os
    import signal
    import sys

    _shutdown_task: asyncio.Task | None = None  # Éviter le GC de la task

    async def _delayed_shutdown():
        await asyncio.sleep(0.5)
        if sys.platform == "win32":
            # Windows : SIGTERM appelle TerminateProcess (brutal, pas de cleanup)
            # SIGINT déclenche KeyboardInterrupt → uvicorn shutdown graceful
            os.kill(os.getpid(), signal.SIGINT)
        else:
            os.kill(os.getpid(), signal.SIGTERM)

    _shutdown_task = asyncio.create_task(_delayed_shutdown())  # noqa: F841
    logger.info("Shutdown demandé via /api/shutdown")
    return {"status": "shutting_down"}


async def _check_database_available() -> bool:
    """US-008 (RES2) : teste réellement la connexion DB.

    `text()` est obligatoire sous SQLAlchemy 2.x : une chaîne SQL brute lève,
    ce qui marquait à tort la DB indisponible en permanence.
    """
    from app.models.database import get_session_context
    from sqlalchemy import text

    try:
        async with get_session_context() as session:
            await session.execute(text("SELECT 1"))
        return True
    except Exception:
        return False


async def _check_qdrant_available() -> bool:
    """B-086 : sonde Qdrant réelle, partagée par les deux routes de santé.

    `get_stats()` est un appel réseau SYNCHRONE : lancé tel quel depuis une
    route async, il bloque la boucle d'événements le temps du timeout d'un
    Qdrant injoignable (le défaut de BUG-155). `/health` étant la route la plus
    sollicitée, la mesure passe par un thread.
    """
    import asyncio

    def _sonder() -> bool:
        # L'import reste DANS le try, comme dans /health/services avant ce
        # partage : un module Qdrant qui ne s'importe pas est un Qdrant
        # indisponible, pas un 500 sur la sonde de vie de l'application.
        try:
            from app.services.qdrant import get_qdrant_service

            get_qdrant_service().get_stats()
            return True
        except Exception:
            return False

    return await asyncio.to_thread(_sonder)


@app.get("/health")
async def health():
    """Health check endpoint for monitoring."""
    reprise = getattr(app.state, "reprise_donnees", None)
    if reprise:
        etat = "keychain_unavailable" if reprise == "trousseau" else "recovery"
        return {"status": etat, "version": settings.app_version}
    from app.services.error_handler import get_service_status

    status = get_service_status()

    # US-008 (RES2) : tester réellement la DB, pas lire un statut singleton stale.
    status.set_available("database", await _check_database_available())
    # B-086 : même exigence pour Qdrant. Le verdict healthy/degraded reposait
    # sur un état mémorisé qui pouvait dater de n'importe quand, ou n'avoir
    # jamais été écrit - alors que /health/services sondait, elle, en direct.
    status.set_available("qdrant", await _check_qdrant_available())
    services = status.get_all_statuses()

    # Check critical services
    all_healthy = all(services.values()) if services else True

    return {
        "status": "healthy" if all_healthy else "degraded",
        "version": settings.app_version,
        "services": services,
    }


@app.get("/health/services")
async def service_status():
    """Get detailed service status (US-ERR-03)."""
    from app.services.error_handler import get_service_status

    status = get_service_status()

    # Check Qdrant (B-086 : via le helper partagé, même mesure que /health)
    qdrant_available = await _check_qdrant_available()

    status.set_available("qdrant", qdrant_available)

    # Check database (US-008 RES2 : via le helper partagé, text() obligatoire)
    db_available = await _check_database_available()
    status.set_available("database", db_available)

    return {
        "services": {
            "database": {
                "available": db_available,
                "critical": True,
                "fallback": None,
            },
            "qdrant": {
                "available": qdrant_available,
                "critical": False,
                "fallback": "Chat fonctionne sans memoire semantique",
            },
            **{
                k: {"available": v, "critical": False}
                for k, v in status.get_all_statuses().items()
                if k not in ["database", "qdrant"]
            },
        },
    }


# Run with uvicorn if executed directly
if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "app.main:app",
        host=settings.host,
        port=settings.port,
        reload=settings.debug,
    )

from app.routers.consents import router as consents_router  # noqa: E402

app.include_router(consents_router, prefix="/api/consents", tags=["Confidentialité"])
