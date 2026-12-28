"""
THERESE v2 - Test Configuration

Pytest fixtures and configuration for all tests.
"""

import os
import sys
import tempfile
from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncGenerator
from unittest.mock import AsyncMock, MagicMock

import pytest
import pytest_asyncio
from fastapi.testclient import TestClient
from keyring import set_keyring
from keyring.backends.fail import Keyring as TrousseauNeutralise
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import SQLModel

# Ensure src/backend is on sys.path so 'app' module is importable
_backend_dir = str(Path(__file__).resolve().parent.parent / "src" / "backend")
if _backend_dir not in sys.path:
    sys.path.insert(0, _backend_dir)

# Set test environment before importing app
os.environ["THERESE_ENV"] = "test"
os.environ["THERESE_SKIP_SERVICES"] = "1"
os.environ["THERESE_SONDE_CATALOGUE"] = "off"  # A2 : pas de GET /models réels en tests
# Neutraliser aussi un backend déjà chargé et les processus de recette enfants.
os.environ["PYTHON_KEYRING_BACKEND"] = "keyring.backends.fail.Keyring"
set_keyring(TrousseauNeutralise())
# B-349 (05/09/2026) : un Ollama vivant sur le poste faisait répondre un
# VRAI modèle à onze tests du chat (100 s au lieu de 0,3 s), et leur tolérance
# « 200 ou 401 ou 503 » absorbait la différence. Fournisseur mort par défaut ;
# un override explicite (CI, dev) reste respecté.
os.environ.setdefault("OLLAMA_BASE_URL", "http://127.0.0.1:9")
# Isolation des données : ne JAMAIS toucher la base réelle de l'utilisateur.
# Les fixtures client/db_session font drop_all/create_all ; sans data dir dédié,
# lancer la suite détruirait ~/.therese. setdefault respecte un override (CI/dev).
os.environ.setdefault("THERESE_DATA_DIR", tempfile.mkdtemp(prefix="therese-test-"))
# US-014 : clé SQLCipher fixe pour la suite - déterministe et sans dépendre
# du trousseau de la machine (Keychain absent en CI, prompts possibles en dev).
# Le chemin chiffré reste ENTIÈREMENT exercé (engines + migration + backup).
os.environ.setdefault("THERESE_DB_KEY", "ad" * 32)
# US-003 : KDF de sauvegarde abaissé en test (480k iterations sinon, inutilement
# coûteux sur des archives jetables et cumulatif sur toute la suite -> timeout CI).
os.environ.setdefault("THERESE_BACKUP_KDF_ITERATIONS", "1000")

from app.main import app  # noqa: E402  (doit être importé APRÈS le setup os.environ ci-dessus)

# US-001 : le middleware d'auth est fail-closed (503 quand aucun token de session).
# Le lifespan de test n'en génère pas ; on coupe donc l'auth explicitement, AU
# NIVEAU MODULE (jamais posé en production). Doit être ici et pas seulement dans
# _test_lifespan : certains tests utilisent un TestClient qui n'entre pas dans le
# contexte de lifespan (ex. sync_client), et se prenaient sinon un 503 générique.
app.state.auth_disabled = True  # noqa: E402


# Remplacer le lifespan par un lifespan minimal pour les tests
# (init DB seulement, pas de Qdrant, embeddings, MCP, skills)
@asynccontextmanager
async def _test_lifespan(_app):
    from app.models.database import close_db, init_db
    from app.services.user_profile import arreter_l_indexation_du_profil
    _app.state.auth_disabled = True
    # B-1116 : db_session peut laisser des pools ouverts entre deux tests.
    # init_db les remplacerait sans les fermer ; un restore pourrait alors
    # tronquer leur SHM encore mappé et provoquer SIGBUS au prochain accès.
    await close_db()
    await init_db()
    try:
        yield
    finally:
        # Une indexation peut encore lire SQL après la réponse HTTP. Attendre
        # sa session avant de disposer le pool et d'arrêter la boucle du client.
        await arreter_l_indexation_du_profil()
        await close_db()

app.router.lifespan_context = _test_lifespan


# Mock Qdrant : injecter un mock directement dans le singleton du module
# pour que tous les imports (chat.py, memory.py, files.py etc.) le voient
import app.services.qdrant as _qdrant_module  # noqa: E402  (après setup env, cf ci-dessus)

_mock_qdrant = MagicMock()
_mock_qdrant.search.return_value = []
_mock_qdrant.add_memory.return_value = None
_mock_qdrant.add_memories.return_value = 0
_mock_qdrant.delete_by_entity.return_value = 0
_mock_qdrant.delete_by_scope.return_value = 0
_mock_qdrant.async_delete_by_entity = AsyncMock(return_value=0)
_mock_qdrant.async_delete_by_scope = AsyncMock(return_value=0)
_mock_qdrant._initialized = True
_mock_qdrant.is_initialized.return_value = True
_qdrant_module._qdrant_service = _mock_qdrant
_qdrant_module.get_qdrant_service = lambda: _mock_qdrant


# ============================================================
# Awaitable wrappers pour TestClient sync
# ============================================================

class _AwaitableResponse:
    """Wrapper pour que `response = await client.get(...)` fonctionne."""

    def __init__(self, response):
        self._response = response

    def __getattr__(self, name):
        return getattr(self._response, name)

    def __await__(self):
        yield
        return self._response


class _AsyncCompatClient:
    """TestClient dont les méthodes HTTP retournent des awaitables.

    Permet aux tests async existants (await client.get(...)) de fonctionner
    sans modifier chaque fichier de test.
    """

    def __init__(self, tc: TestClient):
        self._tc = tc

    def get(self, *args, **kwargs):
        return _AwaitableResponse(self._tc.get(*args, **kwargs))

    def post(self, *args, **kwargs):
        return _AwaitableResponse(self._tc.post(*args, **kwargs))

    def put(self, *args, **kwargs):
        return _AwaitableResponse(self._tc.put(*args, **kwargs))

    def patch(self, *args, **kwargs):
        return _AwaitableResponse(self._tc.patch(*args, **kwargs))

    def delete(self, *args, **kwargs):
        return _AwaitableResponse(self._tc.delete(*args, **kwargs))


# ============================================================
# Fixtures
# ============================================================

@pytest_asyncio.fixture(scope="function")
async def db_session() -> AsyncGenerator[AsyncSession, None]:
    """Session DB async pour les tests unitaires (services, etc.).

    Utilise le AsyncSessionLocal de l'app (initialisé par le test lifespan)
    pour que les données soient partagées avec les endpoints.
    """
    from app.models import database as db_module

    # S'assurer que la DB est initialisée. NB : close_db() (shutdown du lifespan
    # d'un test HTTP anterieur) remet async_engine a None SANS reinitialiser
    # AsyncSessionLocal -> on teste les deux pour eviter un async_engine None ici.
    if db_module.async_engine is None or db_module.AsyncSessionLocal is None:
        await db_module.init_db()

    # Tables neuves AVANT le test aussi (B-1197) : la fixture `client` ne
    # nettoie qu'en entrée ; un test HTTP suivi d'un test de service laissait
    # ses lignes au second (5 projets comptés au lieu d'un).
    async with db_module.async_engine.begin() as conn:
        await conn.run_sync(SQLModel.metadata.drop_all)
        await conn.run_sync(SQLModel.metadata.create_all)

    async with db_module.AsyncSessionLocal() as session:
        yield session
        await session.rollback()

    # Nettoyer les tables après chaque test
    async with db_module.async_engine.begin() as conn:
        await conn.run_sync(SQLModel.metadata.drop_all)
        await conn.run_sync(SQLModel.metadata.create_all)


@pytest.fixture(autouse=True)
def _qdrant_simule_a_chaque_test():
    """B-1469 : la restauration appelle `close_qdrant()`, qui remet le
    singleton du module à None (en production, le suivant rouvre l'index
    restauré). Posé une seule fois à l'import, le simulacre disparaissait
    pour tous les tests suivants : les imports vCard échouaient à
    l'installation selon l'ordre de la suite."""
    _qdrant_module._qdrant_service = _mock_qdrant
    yield


@pytest.fixture(autouse=True)
def _autorisation_recherche_web_neutre():
    """Le garde de la recherche web tient un cache de module.

    Sans cette remise à zéro globale, un test qui coupe la recherche laisse le
    cache à `False` pour tous les fichiers suivants — et un test de DuckDuckGo
    sans rapport se met à lever `RechercheWebRefusee`. C'est arrivé dès le
    premier lancement complet : la fixture locale du fichier de garde ne
    protégeait que ce fichier.
    """
    from app.services.web_search import poser_autorisation_recherche

    poser_autorisation_recherche(None)
    yield
    poser_autorisation_recherche(None)


@pytest.fixture(autouse=True)
def _etats_de_module_neufs(monkeypatch):
    """B-1297 : un `asyncio.Lock` de module se lie à la boucle de sa première
    attente disputée. Chaque test a sa boucle : un verrou lié à celle d'un
    test précédent faisait lever « bound to a different event loop » dans la
    purge (500), selon l'ordre des tests. En production, une seule boucle :
    rien à changer côté moteur.

    B-1306 : même chose pour les états de la mise au repos (fiches rendues,
    drapeau d'arrêt, créations suspendues) : une fiche rendue laissée par un
    test faisait échouer le suivant."""
    import asyncio

    from app.routers import calendar as agenda
    from app.routers import memory
    from app.services import board, indexation, memory_tools, project_sync_service, user_profile

    monkeypatch.setattr(user_profile, "_VERROU_INDEXATION", asyncio.Lock())
    monkeypatch.setattr(agenda, "_CREATION_CALENDRIER_PAR_DEFAUT", asyncio.Lock())
    monkeypatch.setattr(project_sync_service, "_verrou_racines", asyncio.Lock())
    monkeypatch.setattr(board, "_verrou_sonde", asyncio.Lock())
    # B-1318 : le sémaphore d'indexation se lie à la boucle de la même façon.
    monkeypatch.setattr(
        indexation, "INDEX_SEMAPHORE", asyncio.Semaphore(indexation.MAX_INDEXATIONS_SIMULTANEES)
    )
    monkeypatch.setattr(memory, "_FICHES_RENDUES", [])
    monkeypatch.setattr(memory, "_ARRET_DES_INDEXATIONS", asyncio.Event())
    monkeypatch.setattr(memory_tools, "_CREATIONS_SUSPENDUES", 0)
    # B-1324 : le cache de profil laissé par un test faisait échouer le
    # suivant (setup-status) ; le verrou de sonde du bac à sable, créé à la
    # demande, se lie lui aussi à la boucle de sa première attente.
    from app.services.agents import bac_a_sable

    monkeypatch.setattr(user_profile, "_cached_profile", None)
    monkeypatch.setattr(bac_a_sable, "_SONDE_VERROU", None)
    # B-1332 : le résultat mémorisé de la sonde aussi.
    monkeypatch.setattr(bac_a_sable, "_SONDE_RESULTAT", None)
    # B-1532 : le cache des clés API survit au drop_all des tables. La clé
    # Gemini posée par un test (B-1335) était servie à la sonde du Board d'un
    # test suivant, avant la variable d'environnement qu'il avait posée.
    from app.services import llm as _llm

    _llm.invalidate_api_key_cache()
    # P-132 : les étapes inconnues déjà signalées par un test précédent.
    from app.models import database as base_de_donnees

    monkeypatch.setattr(base_de_donnees, "_ETAPES_INCONNUES_SIGNALEES", set())
    # B-1520, suite : un traitement créé par un test sans être inscrit ni
    # terminé retiendrait la purge d'un test suivant jusqu'à cinq secondes.
    from app.services import task_registry

    monkeypatch.setattr(task_registry, "_naissances", {})


@pytest.fixture(scope="function")
def client():
    """Test client HTTP sync, compatible await.

    Le TestClient lance le lifespan (init_db), donc la DB est prête.
    Les tables sont recréées à chaque test pour l'isolation.
    """
    with TestClient(app, raise_server_exceptions=False) as tc:
        # Isolation : drop + recreate toutes les tables avant chaque test
        from app.models import database as db_module
        if db_module.sync_engine is not None:
            SQLModel.metadata.drop_all(db_module.sync_engine)
            SQLModel.metadata.create_all(db_module.sync_engine)
        yield _AsyncCompatClient(tc)


@pytest.fixture
def sync_client() -> TestClient:
    """Test client synchrone classique."""
    return TestClient(app)


@pytest.fixture
def journal_restauration_isole(tmp_path, monkeypatch) -> None:
    """Garde le journal durable des restaurations irrécupérables propre à chaque test."""
    from app.services import consentements

    chemin = tmp_path / "accords-restauration.json"
    monkeypatch.setattr(consentements, "_journal_restauration", lambda: chemin)


@pytest.fixture
def profil_restauration_isole(tmp_path, monkeypatch) -> None:
    """Les pannes irrécupérables laissent leur témoin sur un profil dédié."""
    from app.config import settings
    from app.services import mcp_service

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(settings, "db_path", tmp_path / "therese.db")
    monkeypatch.setattr(settings, "qdrant_path", tmp_path / "qdrant")
    monkeypatch.setattr(mcp_service, "_mcp_service", None)


# ============================================================
# Mock data fixtures
# ============================================================

@pytest.fixture
def sample_contact_data():
    """Sample contact data for tests."""
    return {
        "first_name": "Jean",
        "last_name": "Dupont",
        "company": "Synoptia",
        "email": "jean@synoptia.fr",
        "phone": "+33612345678",
        "notes": "Contact test",
        "tags": ["client", "vip"],
    }


@pytest.fixture
def sample_project_data():
    """Sample project data for tests."""
    return {
        "name": "Projet Test",
        "description": "Description du projet test",
        "status": "active",
        "budget": 10000.0,
        "tags": ["dev", "ia"],
    }


@pytest.fixture
def sample_chat_message():
    """Sample chat message for tests."""
    return {
        "message": "Bonjour, comment vas-tu ?",
        "conversation_id": None,
        "include_memory": False,
        "stream": False,
    }


@pytest.fixture
def sample_roi_request():
    """Sample ROI calculation request."""
    return {
        "investment": 10000,
        "gain": 15000,
    }


@pytest.fixture
def sample_ice_request():
    """Sample ICE score request."""
    return {
        "impact": 8,
        "confidence": 7,
        "ease": 6,
    }


@pytest.fixture
def sample_rice_request():
    """Sample RICE score request."""
    return {
        "reach": 1000,
        "impact": 2,
        "confidence": 80,
        "effort": 2,
    }


@pytest.fixture
def sample_npv_request():
    """Sample NPV calculation request."""
    return {
        "initial_investment": 100000,
        "cash_flows": [30000, 40000, 50000, 60000],
        "discount_rate": 0.10,
    }


@pytest.fixture
def sample_breakeven_request():
    """Sample break-even calculation request."""
    return {
        "fixed_costs": 50000,
        "variable_cost_per_unit": 20,
        "price_per_unit": 50,
    }


@pytest.fixture
def sample_board_request():
    """Sample board deliberation request."""
    return {
        "question": "Dois-je investir dans l'IA pour mon entreprise ?",
        "context": "PME de 15 salaries, secteur services",
    }


@pytest.fixture
def sample_mcp_server():
    """Sample MCP server configuration."""
    return {
        "name": "test-server",
        "command": "npx",
        "args": ["-y", "@modelcontextprotocol/server-filesystem"],
        "env": {},
        "enabled": True,
    }


# ============================================================
# Helper functions
# ============================================================

def assert_response_ok(response, expected_status=200):
    """Assert response is successful."""
    assert response.status_code == expected_status, (
        f"Expected {expected_status}, got {response.status_code}: {response.text}"
    )


def assert_contains_keys(data: dict, keys: list):
    """Assert dictionary contains expected keys."""
    for key in keys:
        assert key in data, f"Missing key: {key}"


# ============================================================
# Sortie propre : éviter le hang post-suite (threads orphelins)
# ============================================================
# Certains tests async (TestClient + appels réseau) laissent des threads
# non-daemon ouverts : pytest affiche bien "N passed" mais le process ne rend
# pas la main, et la CI le tue après 5 min (exit 124) -> job rouge à tort
# (cf. warning "threads orphelins" du workflow CI). On force la sortie juste
# après la fin de session en préservant le code de sortie pytest. On ne
# court-circuite pas pytest-cov (qui écrit ses rapports en sessionfinish).
@pytest.hookimpl(trylast=True)
def pytest_sessionfinish(session, exitstatus):
    import sys

    if any(arg.startswith("--cov") for arg in sys.argv):
        return
    import os

    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(int(exitstatus))


@pytest.fixture(autouse=True)
def poste_de_reference(monkeypatch):
    """0.92 : la mémoire vive règle le débat local et la fenêtre d'Ollama.
    Sans cette fixture, 67 essais passaient sur une machine de 20 Gio et
    échouaient sur les exécuteurs « 16 Go » de la CI (15,6 Gio lus, refus
    du débat local). Chaque essai joue un poste de 32 Gio, quelle que soit
    la machine ; un essai qui veut un petit poste le déclare lui-même
    (tests/poste_de_reference.py)."""
    from tests.poste_de_reference import fixer

    fixer(poser=monkeypatch.setattr)
    yield


@pytest.fixture(autouse=True)
def cles_du_board_simulees(request, monkeypatch):
    """0.90, lot B : le Board choisit ses fournisseurs parmi les clés saisies.
    Les essais historiques du Board simulent `get_llm_service_for_provider`
    et supposent, sans le dire, les cinq clés des conseillers saisies : cette
    fixture rend la supposition explicite. Un essai marqué
    `cles_du_board_reelles` garde la vraie lecture (test_c090_board_cles.py)."""
    if request.node.get_closest_marker("cles_du_board_reelles"):
        yield
        return
    from app.services import board as module

    monkeypatch.setattr(
        module, "fournisseurs_avec_cle",
        lambda: ["anthropic", "openai", "grok", "mistral", "gemini"],
    )
    yield


@pytest.fixture(autouse=True)
def sonde_imap_hors_reseau(request, monkeypatch):
    """B-194 : la mise en route IMAP teste la connexion avant d'enregistrer.
    Aucun test ne parle au réseau : la sonde réussit par défaut ; un test qui
    veut une panne remplace lui-même `ImapSmtpProvider.test_connection_details`.
    Un test marqué `imap_reel` garde la vraie méthode (il fournit ses propres
    faux serveurs, cf. B-039)."""
    if request.node.get_closest_marker("imap_reel"):
        yield
        return
    from app.services.email import imap_smtp_provider as module

    async def _ok(self):
        # Même contrat que la vraie méthode (revue COCO 0.68.0 : la fixture
        # répondait `ok` et masquait la clé `success` lue par la route).
        return {"success": True, "imap_ok": True, "smtp_ok": True, "message": "Connexion IMAP et SMTP réussie"}

    monkeypatch.setattr(module.ImapSmtpProvider, "test_connection_details", _ok)
    yield


@pytest.fixture
def poste_a_paris(monkeypatch):
    """Les scénarios de l'agenda qui donnent et attendent une heure de Paris, y compris en CI UTC."""
    from app.services import civil_time, point_du_jour, workspace_tools

    def a_paris(instant):
        if instant.tzinfo is None:
            return instant.replace(tzinfo=civil_time.PARIS)
        return instant.astimezone(civil_time.PARIS)

    # Deux modules ont pris la fonction par son nom : la changer dans civil_time seul ne les atteint pas.
    for module in (civil_time, point_du_jour, workspace_tools):
        monkeypatch.setattr(module, "a_l_heure_du_poste", a_paris)
