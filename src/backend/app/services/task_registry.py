"""
THÉRÈSE - Registre des traitements longs (J1a, 31/07/2026).

Deux couches, volontairement séparées :

- **durable** : `ProcessingTask` en base, ce qui survit à un redémarrage ;
- **runtime** : ce module, qui garde le moyen d'ARRÊTER un traitement vivant.

Le dépôt contenait déjà quatre registres en mémoire, chacun avec sa propre
mécanique d'annulation et aucun lien entre eux :

| Registre | Fichier | Mécanique |
|---|---|---|
| `_active_generations` | `routers/chat.py:90` | drapeau consulté entre deux chunks |
| `_running_agent_tasks` | `routers/agents.py:63` | `asyncio.Task.cancel()` |
| `ActionRunner._tasks` | `services/action_agents.py:509` | `asyncio.Event` coopératif |
| flux du Board | `services/board.py:452` | annulation à la fermeture du flux |

Ces mécaniques ne sont PAS interchangeables : on ne les remplace pas, on les
enveloppe derrière un adaptateur commun.
"""
import asyncio
import contextlib
import logging
import time
import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Protocol

from app.models.processing import EtatTache, ProcessingTask
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select

logger = logging.getLogger(__name__)

# Identifiant de CETTE exécution du sidecar. Une tâche portant une autre
# instance et un état actif est forcément orpheline : son processus est mort.
_INSTANCE_COURANTE = uuid.uuid4().hex


def instance_courante() -> str:
    return _INSTANCE_COURANTE


class AdaptateurAnnulation(Protocol):
    """Sait interrompre un traitement d'une famille donnée."""

    async def annuler(self) -> bool:
        """Demande l'arrêt. Retourne True si le travail est réellement coupé.

        False signifie « demande transmise, arrêt non garanti » : l'appelant
        doit alors laisser la tâche en `cancel_requested`, jamais la marquer
        `cancelled`.
        """
        ...


class AnnulationParTacheAsyncio:
    """Atelier : `asyncio.Task.cancel()` (`agents.py:229`).

    `cancel()` pose une DEMANDE, il ne garantit pas l'arrêt : la coroutine peut
    différer sa fermeture, ou attraper `CancelledError` et poursuivre. Retourner
    `True` sans attendre reviendrait à afficher « annulé » pendant que le
    traitement consomme encore — précisément ce que la distinction
    `cancel_requested` / `cancelled` doit empêcher (revue Soso, finding 6).
    """

    #: Au-delà, on considère que la tâche ne s'arrêtera pas tout de suite et on
    #: rend la main : l'appelant laissera l'état sur `cancel_requested`.
    DELAI_DE_GRACE_S = 0.5

    def __init__(self, tache: "asyncio.Task[object]") -> None:
        self._tache = tache

    async def annuler(self) -> bool:
        if self._tache.done():
            return True
        self._tache.cancel()
        # Laisser la tâche se refermer, sans bloquer l'interface : on ne
        # confirme l'arrêt que s'il a réellement eu lieu.
        with contextlib.suppress(asyncio.CancelledError, TimeoutError, Exception):
            await asyncio.wait_for(
                asyncio.shield(self._tache), timeout=self.DELAI_DE_GRACE_S
            )
        return self._tache.done()


class AnnulationCooperative:
    """Actions : un drapeau consulté entre les étapes (`action_agents.py:515`).

    L'étape en cours va à son terme : l'arrêt n'est pas immédiat, donc False.
    """

    def __init__(self, poser_drapeau: Callable[[], None]) -> None:
        self._poser = poser_drapeau

    async def annuler(self) -> bool:
        self._poser()
        return False


class AnnulationParFlux:
    """Board : fermer le flux annule les conseillers (`board.py:452`)."""

    def __init__(self, fermer: Callable[[], Awaitable[None]]) -> None:
        self._fermer = fermer

    async def annuler(self) -> bool:
        await self._fermer()
        return True


class TravailNonInterruptible:
    """Extraction de fichier : un thread ne s'interrompt pas.

    `run_in_threadpool` s'appuie sur AnyIO en `abandon_on_cancel=False` : le
    traitement déjà lancé ira à son terme. On note la demande, et les étapes
    suivantes (encodage, écriture vectorielle) la consulteront.
    """

    def __init__(self, poser_drapeau: Callable[[], None]) -> None:
        self._poser = poser_drapeau

    async def annuler(self) -> bool:
        self._poser()
        return False


_adaptateurs: dict[str, AdaptateurAnnulation] = {}

# B-1520, suite (construction à blanc de la 0.89, Windows) : la ligne d'un
# traitement est commitée AVANT son inscription au registre (creer_traitement,
# demarrer, puis lier_adaptateur). Pendant cette naissance, la purge ne le
# voyait pas : si son attente finissait là, elle effaçait la ligne sous le
# producteur (« Could not refresh instance »). Une naissance retient donc la
# purge comme une inscription. Elle se ferme à l'inscription, au refus de
# démarrage, à l'état terminal, et au plus tard après NAISSANCE_MAX_S, pour
# qu'un producteur qui n'inscrit jamais rien ne retienne pas la purge.
NAISSANCE_MAX_S = 5.0
_naissances: dict[str, float] = {}


def naitre(task_id: str) -> None:
    """Le traitement existe en base, pas encore au registre."""
    _naissances[task_id] = time.monotonic()


def fin_de_naissance(task_id: str) -> None:
    _naissances.pop(task_id, None)


def naissances_en_cours() -> list[str]:
    """B-1520 : les traitements de ce processus nés depuis moins de NAISSANCE_MAX_S
    et pas encore inscrits."""
    limite = time.monotonic() - NAISSANCE_MAX_S
    for task_id in [i for i, debut in _naissances.items() if debut < limite]:
        _naissances.pop(task_id, None)
    return list(_naissances)


def inscrire(task_id: str, adaptateur: AdaptateurAnnulation) -> None:
    """Inscrit un traitement vivant, et prévoit son retrait.

    Finding 8 de la revue : rien ne retirait l'entrée à la fin du travail.
    `est_vivante` restait vrai pour toujours et une annulation portant le même
    identifiant croyait avoir un traitement à couper. Quand l'adaptateur
    s'appuie sur une `asyncio.Task`, on s'accroche à sa fin pour nettoyer.
    """
    _adaptateurs[task_id] = adaptateur
    # Sans point d'attente entre les deux : la purge le voit toujours.
    _naissances.pop(task_id, None)
    tache = getattr(adaptateur, "_tache", None)
    if isinstance(tache, asyncio.Task):
        tache.add_done_callback(lambda _t: retirer(task_id))


def retirer(task_id: str) -> None:
    _adaptateurs.pop(task_id, None)


def est_vivante(task_id: str) -> bool:
    return task_id in _adaptateurs


def vivantes() -> list[str]:
    """B-1520 : les traitements inscrits dans ce processus."""
    return list(_adaptateurs)


async def demander_annulation(task_id: str) -> bool:
    """Demande l'arrêt d'un traitement. True si le travail est réellement coupé."""
    adaptateur = _adaptateurs.get(task_id)
    if adaptateur is None:
        return False
    return await adaptateur.annuler()


async def recuperer_taches_orphelines(session: AsyncSession) -> int:
    """Passe en `interrupted` les tâches d'une exécution précédente.

    Sans ce ménage, une tâche restée « en cours » après un arrêt brutal reste
    affichée comme active pour toujours. Sur les missions d'Atelier, elle bloque
    même toute nouvelle mission (`agents.py:199`) sans pouvoir être annulée
    (409 si le processus n'est plus là, `agents.py:546`).
    """
    resultat = await session.execute(
        select(ProcessingTask).where(
            ProcessingTask.state.in_(tuple(EtatTache.actifs())),
            ProcessingTask.run_instance_id != _INSTANCE_COURANTE,
        )
    )
    orphelines = list(resultat.scalars().all())
    if not orphelines:
        return 0

    maintenant = datetime.now(UTC)
    for tache in orphelines:
        tache.state = EtatTache.INTERRUPTED
        tache.finished_at = maintenant
        tache.error = "Traitement interrompu par l'arrêt de l'application."
    await session.commit()
    logger.info("Traitements orphelins repris : %d", len(orphelines))
    return len(orphelines)


async def recuperer_missions_orphelines(session: AsyncSession) -> int:
    """B-1086 : libère les missions d'Atelier d'une exécution précédente.

    Le verrou de l'Atelier compte les AgentTask `pending` ou `in_progress`
    (409 sur /request et /spawn). `recuperer_taches_orphelines` ne reprend
    que les ProcessingTask : après un arrêt brutal, une mission restait
    « en cours » et verrouillait l'Atelier à vie. Appelée au démarrage, avant
    toute nouvelle mission : toute mission active est alors orpheline.
    """
    from app.models.entities_agents import AgentTask

    resultat = await session.execute(
        select(AgentTask).where(AgentTask.status.in_(("pending", "in_progress")))
    )
    orphelines = list(resultat.scalars().all())
    if not orphelines:
        return 0
    maintenant = datetime.now(UTC)
    for mission in orphelines:
        mission.status = "error"
        mission.error = "Mission interrompue par l'arrêt de l'application."
        mission.updated_at = maintenant
    await session.commit()
    logger.info("Missions d'Atelier orphelines libérées : %d", len(orphelines))
    return len(orphelines)
