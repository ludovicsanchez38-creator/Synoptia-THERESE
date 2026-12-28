"""
THÉRÈSE v2 - Board de Décision - Router

API endpoints pour le board de décision stratégique.
"""

import asyncio
import contextlib
import json
import logging
from collections.abc import AsyncGenerator, AsyncIterator, Awaitable, Callable
from typing import TYPE_CHECKING, Any

import anyio
from app.models.board import (
    ADVISOR_CONFIG,
    AdvisorInfo,
    AdvisorRole,
    BoardDecisionResponse,
    BoardDeliberationChunk,
    BoardRequest,
    FournisseursDuBoard,
)
from app.models.database import get_session, get_session_context
from app.models.entities import BoardDecisionDB
from app.services.board import BoardService
from app.services.debat import carte, pilotage
from app.services.debat.fil import Evenement, ResumeDebat, lire_fil, markdown
from app.services.error_handler import ErreurPourEcran, message_pour_ecran
from app.services.traitements import TraitementHandle
from fastapi import APIRouter, Depends, Header, HTTPException, Query
from fastapi.responses import PlainTextResponse, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.background import BackgroundTask

if TYPE_CHECKING:  # import différé ailleurs dans le fichier (style local)
    from app.models.processing import EtatTache

logger = logging.getLogger(__name__)

# Second panel de revue : les nettoyages après déconnexion partent dans des
# tâches DÉTACHÉES (l'annulation level-triggered d'anyio coupe tout await
# du bloc except du générateur). Référence forte obligatoire.
_nettoyages_en_cours: set["asyncio.Task[None]"] = set()

router = APIRouter()

async def _terminer_sans_masquer(
    handle: TraitementHandle | None,
    etat: "EtatTache",
    *,
    error: str | None = None,
) -> None:
    """Revue Soso S2-2 : `terminer()` commite et peut lever (base verrouillée).

    Sur un chemin d'échec, cette exception faisait perdre le message métier
    déjà préparé : le client voyait « flux interrompu » au lieu de la cause.
    Le suivi est un TÉMOIN, jamais un acteur - son échec va au log.
    """
    if handle is None:
        return
    try:
        await handle.terminer(etat, error=error)
    except Exception as e:  # noqa: BLE001
        logger.error(
            "Suivi du traitement %s non terminé (%s) : %s", handle.id, etat, e,
            exc_info=True,
        )



def _fiche_conseiller(role: AdvisorRole, config: dict[str, str]) -> AdvisorInfo:
    """Source unique des deux surfaces : la liste et la fiche d'un conseiller.

    B-302 : la fiche construisait son `AdvisorInfo` sans `modele_deprecie` et
    retombait donc sur `None`, qui signifie « non sondé » et NON « tout va
    bien » (cf models/board.py). Ouvrir la fiche faisait disparaître un
    avertissement que la liste affichait, sur le même conseiller au même
    instant.
    """
    from app.services.board import etat_catalogue

    return AdvisorInfo(
        role=role,
        name=config["name"],
        emoji=config["emoji"],
        color=config["color"],
        personality=config["personality"],
        modele_deprecie=etat_catalogue(config.get("preferred_provider")),
    )


@router.get("/fournisseurs", response_model=FournisseursDuBoard)
async def lister_les_fournisseurs(session: AsyncSession = Depends(get_session)) -> FournisseursDuBoard:
    """0.90, lot B : les fournisseurs dont la clé est saisie, le modèle que
    chacun recevra et le choix proposé par conseiller. Aucune valeur de clé."""
    from app.routers.config import _choix_mistral_fait
    from app.services.board import fournisseurs_pour_l_ecran
    from app.services.token_tracker import get_token_tracker

    choix = await fournisseurs_pour_l_ecran()
    # Après le choix, la carte peut annoncer le prix même si on la prépare
    # à nouveau. Ne jamais présenter le plafond du débat comme son coût.
    if any(f.fournisseur == "mistral" for f in choix.disponibles) and await _choix_mistral_fait(session):
        compteur = get_token_tracker()
        large = "mistral-large-4-0"
        if compteur.tarif_connu(large):
            choix.tarif_large_usd_par_million = {
                "entree": compteur.estimate_cost(large, 1_000_000, 0),
                "sortie": compteur.estimate_cost(large, 0, 1_000_000),
            }
    carte.memoriser_catalogue(choix)
    return choix


@router.get("/advisors", response_model=list[AdvisorInfo])
async def list_advisors():
    """
    Liste tous les conseillers disponibles.

    Returns:
        Liste des conseillers avec leurs métadonnées
    """
    return [
        _fiche_conseiller(role, config) for role, config in ADVISOR_CONFIG.items()
    ]


@router.get("/advisors/{role}", response_model=AdvisorInfo)
async def get_advisor(role: AdvisorRole):
    """
    Récupère les informations d'un conseiller.

    Args:
        role: Rôle du conseiller

    Returns:
        Informations sur le conseiller
    """
    if role not in ADVISOR_CONFIG:
        raise HTTPException(status_code=404, detail="Advisor not found")

    return _fiche_conseiller(role, ADVISOR_CONFIG[role])


async def _clore_apres_deconnexion(
    porteur: "asyncio.Task[None]",
    board_service: BoardService,
    handle: TraitementHandle | None,
    decision_sauvee: "Callable[[], Awaitable[bool]]",
    ressources: contextlib.AsyncExitStack | None = None,
) -> None:
    """Clôture d'une délibération dont le client a disparu - exécutée hors
    du scope annulé : attend la fin réelle du porteur ET de la persistance
    protégée avant de trancher done/cancelled.

    B-653 (ronde B, D3) : `ressources` porte la session du générateur. Fermée
    DANS le scope annulé par BaseHTTPMiddleware (annulation re-livrée à chaque
    await), la connexion aiosqlite était terminée à mi-course et restait hors
    du pool ; une requête suivante échouait en « no active connection ». Elle
    est rendue ici, dans une tâche détachée, quoi qu'il arrive avant.
    """
    from app.models.processing import EtatTache

    try:
        await asyncio.gather(porteur, return_exceptions=True)
        persistance = board_service._persistance_en_cours
        if persistance is not None:
            await asyncio.gather(persistance, return_exceptions=True)
        if handle is None:
            return
        try:
            if await decision_sauvee():
                await _terminer_sans_masquer(handle, EtatTache.DONE)
            else:
                await _terminer_sans_masquer(handle, EtatTache.CANCELLED)
        except Exception:
            logger.warning(
                "Clôture après déconnexion impossible pour le Board",
                exc_info=True,
            )
    finally:
        if ressources is not None:
            try:
                await ressources.aclose()
            except Exception:
                logger.warning(
                    "Session du Board non rendue proprement après déconnexion",
                    exc_info=True,
                )


_BOARD_OCCUPE = "Un débat ou un avis rapide est déjà en cours. Attends sa fin ou arrête-le."


class Intervention(BaseModel):
    texte: str = Field(min_length=1, max_length=1200, pattern=r"\S")


def _dresser(demande: BoardRequest) -> carte.Table:
    try:
        return carte.dresser(demande)
    except ErreurPourEcran as exc:
        raise HTTPException(400, str(exc)) from exc


@router.post("/debats/preparer")
async def preparer_debat(demande: BoardRequest) -> dict[str, Any]:
    from app.services.token_tracker import get_token_tracker

    table = _dresser(demande)
    preparation = dict(table.preparer())
    if not table.local:
        proche = get_token_tracker().plafond_proche(table.limites.plafond_usd)
        if proche is not None:
            preparation["plafond_proche"] = proche
    return preparation


@router.post("/debats")
async def lancer_debat(confirmation: carte.Confirmation) -> dict[str, str]:
    table = _dresser(confirmation.demande)
    if not table.confirmer(confirmation):
        raise HTTPException(409, "Prépare le débat à nouveau pour confirmer ses destinataires.")
    identifiant = await pilotage.lancer(table)
    if identifiant is None:
        raise HTTPException(409, _BOARD_OCCUPE)
    return {"debat_id": identifiant}


async def _lire_debat(identifiant: str) -> BoardDecisionDB:
    async with get_session_context() as session:
        ligne = await session.get(BoardDecisionDB, identifiant)
        if ligne is None or ligne.fil_debat is None:
            raise HTTPException(404, "Débat introuvable.")
        session.expunge(ligne)
        return ligne


@router.get("/debats/{identifiant}/flux")
async def suivre_debat(identifiant: str, apres: int = Query(default=0, ge=0),
                       dernier: int = Header(default=0, alias="Last-Event-ID", ge=0)) -> StreamingResponse:
    debut = max(apres, dernier)
    actif = pilotage.retrouver(identifiant)
    # Ne pas retenir une connexion SQL pendant la diffusion du fil.
    sauvegarde = [] if actif else lire_fil((await _lire_debat(identifiant)).fil_debat)
    if not actif and not sauvegarde:
        raise HTTPException(409, "Le fil de ce débat est illisible.")
    if not actif and sauvegarde[-1]["type"] != "fin":
        raise HTTPException(
            409,
            "La fin du débat n’a pas pu être enregistrée. Relance THÉRÈSE pour retrouver "
            "les échanges enregistrés dans l’historique.",
        )

    async def evenements() -> AsyncIterator[Evenement]:
        if actif is not None:
            async for e in actif.debat.fil.suivre(debut):
                yield e
        else:
            for e in sauvegarde[debut:]:
                yield e

    async def diffuser() -> AsyncIterator[str]:
        async for evenement in evenements():
            yield f"id: {evenement['seq']}\ndata: {json.dumps(evenement, ensure_ascii=False)}\n\n"
            if actif is not None:
                # WebKitGTK peut retenir la fin d’une rafale pendant tout un appel.
                # Un seul commentaire SSE après un silence libère la dernière trame.
                # Une nouvelle donnée ou la fin du débat réveille le lecteur aussitôt.
                try:
                    async with asyncio.timeout(0.2):
                        await actif.debat.fil.attendre_suite(evenement["seq"])
                except TimeoutError:
                    yield ": \n\n"

    return StreamingResponse(diffuser(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


@router.post("/debats/{identifiant}/interventions")
async def intervenir(identifiant: str, message: Intervention) -> Evenement:
    actif = pilotage.retrouver(identifiant)
    if not actif or actif.arrete:
        raise HTTPException(409, "La prise de parole est terminée.")
    try:
        return await actif.debat.fil.ajouter("intervention", agent="vous", texte=message.texte.strip())
    except ValueError as exc:
        raise HTTPException(409, "La prise de parole est terminée.") from exc


@router.post("/debats/{identifiant}/arret")
async def arreter_debat(identifiant: str) -> dict[str, str]:
    from app.services import traitements

    actif = pilotage.retrouver(identifiant)
    if not actif:
        raise HTTPException(409, "Ce débat n’est plus en cours.")
    # Couper les envois avant la première attente en base. Le même arrêt
    # est idempotent quand le suivi durable le transmet à son tour.
    actif.arreter()
    await traitements.demander_arret(actif.suivi.id)
    if actif.supervision:
        await asyncio.shield(actif.supervision)
    return {"debat_id": identifiant}


@router.get("/debats/{identifiant}/markdown")
async def exporter_debat(identifiant: str) -> PlainTextResponse:
    ligne = await _lire_debat(identifiant)
    try:
        texte = markdown(ligne)
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        raise HTTPException(409, "Le fil de ce débat est illisible.") from exc
    return PlainTextResponse(texte, media_type="text/markdown")


def _informations(decision: Any, *, detail: bool = False) -> dict[str, Any]:
    contenu = getattr(decision, "fil_debat", None)
    if contenu is None:
        return {}
    fil = lire_fil(contenu)
    raison = None
    if not fil:
        raison = "erreur"
    elif fil[-1]["type"] == "fin":
        raison = fil[-1]["raison"]
    return {"debat": True, "raison": raison, **({"fil": fil} if detail else {})}


@router.post("/deliberate")
async def deliberate(
    request: BoardRequest,
):
    """
    Lance une délibération du board en streaming SSE.

    Le board consulte chaque conseiller puis génère une synthèse.

    Flow:
    1. Pour chaque conseiller:
       - advisor_start: Début de la consultation
       - advisor_chunk: Chunks de texte en streaming
       - advisor_done: Fin de la consultation
    2. synthesis_start: Début de la synthèse
    3. synthesis_chunk: Synthèse en JSON
    4. done: ID de la décision sauvegardée

    Args:
        request: Question et contexte

    Returns:
        Stream SSE avec les avis et la synthèse
    """

    from uuid import uuid4

    from app.models.processing import EtatTache
    from app.services import task_registry, traitements

    # 0.47 : le decision_id est préalloué ICI - entity_id du traitement posé
    # dès la création, pas de rattachement après coup.
    decision_id = str(uuid4())
    if not pilotage.reserver(decision_id):
        raise HTTPException(409, _BOARD_OCCUPE)
    handle = None
    try:
        handle = await traitements.creer_traitement(
            type="board",
            label=request.question[:80],
            entity_id=decision_id,
        )
    except asyncio.CancelledError:
        pilotage.liberer(decision_id)
        raise
    except Exception:
        logger.warning(
            "Suivi indisponible pour la délibération du Board", exc_info=True
        )

    def _sse(data: dict[str, object]) -> str:
        return f"data: {json.dumps(data, ensure_ascii=False)}\n\n"

    async def _decision_sauvee() -> bool:
        from app.models.entities import BoardDecisionDB
        from sqlmodel import select

        async with get_session_context() as session:
            resultat = await session.execute(
                select(BoardDecisionDB).where(BoardDecisionDB.id == decision_id)
            )
            return resultat.scalars().first() is not None

    pris_en_charge = False

    async def generate() -> AsyncIterator[str]:
        try:
            async with contextlib.aclosing(produire()) as flux:
                async for evenement in flux:
                    yield evenement
        finally:
            pilotage.liberer(decision_id)

    async def produire() -> AsyncGenerator[str]:
        nonlocal pris_en_charge
        # La garantie d'arrêt GLOBALE vient de l'annulation de la tâche
        # PORTEUSE : le finally du service ne couvre que la branche cloud
        # parallèle (ni recherche web, ni mode souverain, ni synthèse).
        file_evenements: asyncio.Queue[BoardDeliberationChunk | None] = (
            asyncio.Queue()
        )
        persistance_autorisee = asyncio.Event()

        async def arret_avant_persistance() -> bool:
            await persistance_autorisee.wait()
            return handle is not None and await handle.annulation_demandee()

        # B-653 : la session n'est plus tenue par un `async with` dans le
        # générateur. À la déconnexion du client, sa fermeture aurait lieu dans
        # le scope annulé et la connexion serait terminée à mi-course ; la pile
        # de contextes est remise à la clôture détachée, hors de ce scope.
        ressources = contextlib.AsyncExitStack()
        session = await ressources.enter_async_context(get_session_context())
        remis_a_la_cloture = False
        try:
            board_service = BoardService(session)

            def interruption(type_: str, message: str = "") -> str:
                # La porteuse a fini de compter les envois interrompus. Aucun
                # avis partiel ne doit être enregistré comme une décision.
                donnees: dict[str, object] = {"type": type_, "content": message}
                if releves := getattr(board_service, "releves_avis", None):
                    donnees["releves"] = releves
                return _sse(donnees)

            async def porteur() -> None:
                try:
                    async for chunk in board_service.deliberate(
                        request,
                        decision_id=decision_id,
                        annulation_demandee=arret_avant_persistance,
                    ):
                        await file_evenements.put(chunk)
                finally:
                    file_evenements.put_nowait(None)

            tache = asyncio.create_task(porteur())

            # B-1539 : un client parti ici (démarrage du suivi, premier
            # événement) n'entrait dans aucun gestionnaire : la porteuse
            # délibérait sans lecteur et la ligne restait en attente. La
            # porteuse est annulée ; la ligne est close par
            # `clore_si_jamais_pris_en_charge`, après la réponse.
            demarrage = None
            try:
                if handle is not None:
                    try:
                        # B-1539 : le départ du client doit arrêter la délibération
                        # sans couper la transaction SQLite du suivi en plein vol.
                        demarrage = asyncio.create_task(handle.demarrer())
                        await asyncio.shield(demarrage)
                        await handle.lier_adaptateur(
                            task_registry.AnnulationParTacheAsyncio(tache)
                        )
                    except traitements.AnnuleAvantDemarrage:
                        # demander_arret a déjà posé CANCELLED durable.
                        tache.cancel()
                        await asyncio.gather(tache, return_exceptions=True)
                        yield interruption("cancelled")
                        return
                    except Exception as e:
                        tache.cancel()
                        await asyncio.gather(tache, return_exceptions=True)
                        message = message_pour_ecran(e, ou="pendant la délibération")
                        await _terminer_sans_masquer(handle, EtatTache.FAILED, error=message[:200])
                        yield interruption("error", message)
                        return

                # Premier événement : l'identité du traitement - sans elle,
                # aucun bouton Annuler ne peut viser le chemin canonique.
                yield _sse({"type": "task", "content": handle.id if handle else ""})
            except (GeneratorExit, asyncio.CancelledError):
                tache.cancel()
                if demarrage is not None:
                    # La clôture relit la ligne juste après la fin du générateur.
                    with anyio.CancelScope(shield=True):
                        await asyncio.gather(demarrage, return_exceptions=True)
                raise

            try:
                pris_en_charge = True
                # Dès maintenant la clôture attend le commit protégé, même
                # si le client quitte pendant que la décision s’écrit.
                persistance_autorisee.set()
                while True:
                    chunk = await file_evenements.get()
                    if chunk is None:
                        break
                    yield _sse(chunk.model_dump())
                await asyncio.gather(tache, return_exceptions=True)

                if tache.cancelled():
                    # Revue jalon (F3) : attendre la persistance PROTÉGÉE
                    # avant de trancher - un commit lent sous shield aboutit
                    # après l'annulation de la porteuse.
                    persistance = board_service._persistance_en_cours
                    if persistance is not None:
                        await asyncio.gather(
                            persistance, return_exceptions=True
                        )
                    if await _decision_sauvee():
                        # Le commit a gagné la course : la décision existe,
                        # un cancel_requested tardif se résout en done
                        # (contrat 0.46) - et le client doit l'apprendre.
                        if handle is not None:
                            await _terminer_sans_masquer(handle, EtatTache.DONE)
                        yield _sse({"type": "done", "content": decision_id})
                    else:
                        if handle is not None:
                            await _terminer_sans_masquer(handle, EtatTache.CANCELLED)
                        yield interruption("cancelled")
                elif tache.exception() is not None:
                    erreur = tache.exception()
                    logger.error("Board deliberation error", exc_info=erreur)
                    if await _decision_sauvee():
                        # Passe 3 (P3-7) : le commit a abouti avant la panne
                        # (ex. vérification en échec) - done gagne, le
                        # client doit apprendre que sa décision existe.
                        if handle is not None:
                            await _terminer_sans_masquer(handle, EtatTache.DONE)
                        yield _sse({"type": "done", "content": decision_id})
                    else:
                        message = message_pour_ecran(
                            erreur, ou="pendant la délibération"
                        )
                        if handle is not None:
                            await _terminer_sans_masquer(handle,
                                EtatTache.FAILED, error=message[:200]
                            )
                        yield interruption("error", message)
                else:
                    if handle is not None:
                        await handle.progresser(progress=1.0)
                        await _terminer_sans_masquer(handle, EtatTache.DONE)
            except (GeneratorExit, asyncio.CancelledError):
                # Déconnexion du client : pas de partiel - une décision à
                # moitié délibérée ne se sauve pas. Si le commit avait déjà
                # eu lieu, done reste la vérité.
                #
                # Second panel de revue : sous uvicorn/Starlette, cette
                # annulation est LEVEL-TRIGGERED (re-livrée à chaque await
                # de ce bloc). Tout nettoyage attendu ICI serait coupé et
                # la ligne resterait running à jamais : il part donc dans
                # une tâche détachée, insensible au scope annulé.
                tache.cancel()
                remis_a_la_cloture = True
                nettoyage = asyncio.create_task(
                    _clore_apres_deconnexion(
                        tache, board_service, handle, _decision_sauvee, ressources
                    )
                )
                _nettoyages_en_cours.add(nettoyage)
                nettoyage.add_done_callback(_nettoyages_en_cours.discard)
                raise
        finally:
            if not remis_a_la_cloture:
                await ressources.aclose()

    async def clore_si_jamais_pris_en_charge() -> None:
        pilotage.liberer(decision_id)
        # B-1539 : un client parti avant la boucle d'événements laissait la
        # ligne de suivi « en attente » (ou en cours, sans producteur)
        # jusqu'au redémarrage. Passé l'entrée de la boucle, son propre
        # nettoyage (ou la clôture détachée) pose l'état terminal.
        if pris_en_charge or handle is None:
            return
        ligne = await traitements.lire(handle.id)
        if ligne is None or ligne.state in EtatTache.terminaux():
            return
        if ligne.state == EtatTache.QUEUED:
            # Sans producteur, l'arrêt d'une ligne en attente est le CAS
            # queued -> cancelled.
            await traitements.demander_arret(handle.id)
        else:
            # Démarrée puis abandonnée avant la boucle : la porteuse est
            # annulée, plus personne d'autre ne clora cette ligne.
            await _terminer_sans_masquer(handle, EtatTache.CANCELLED)

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
        background=BackgroundTask(clore_si_jamais_pris_en_charge),
    )


@router.get("/decisions", response_model=list[ResumeDebat | BoardDecisionResponse])
async def list_decisions(
    limit: int = Query(default=50, ge=1, le=200),
    session: AsyncSession = Depends(get_session),
):
    """
    Liste les décisions passées.

    Args:
        limit: Nombre maximum de décisions à retourner

    Returns:
        Liste des décisions
    """
    board_service = BoardService(session)
    decisions = await board_service.list_decisions(limit=limit)

    return [_resume(d) for d in decisions]


def _resume(d: Any) -> BoardDecisionResponse:
    resume = BoardDecisionResponse(
        id=d.id,
        question=d.question,
        context=d.context,
        recommendation=d.synthesis.recommendation,
        confidence=d.synthesis.confidence,
        mode=d.mode,
        created_at=d.created_at,
    )
    infos = _informations(d)
    return ResumeDebat(**resume.model_dump(), **infos) if infos else resume


@router.get("/decisions/{decision_id}")
async def get_decision(
    decision_id: str,
    session: AsyncSession = Depends(get_session),
):
    """
    Récupère une décision complète.

    Args:
        decision_id: ID de la décision

    Returns:
        La décision avec tous les avis et la synthèse
    """
    board_service = BoardService(session)
    decision = await board_service.get_decision(decision_id)

    if not decision:
        raise HTTPException(status_code=404, detail="Decision not found")

    return {**decision.model_dump(), **_informations(decision, detail=True)}


@router.delete("/decisions/{decision_id}")
async def delete_decision(
    decision_id: str,
    session: AsyncSession = Depends(get_session),
):
    """
    Supprime une décision.

    Args:
        decision_id: ID de la décision

    Returns:
        Confirmation de suppression
    """
    board_service = BoardService(session)
    if pilotage.retrouver(decision_id):
        raise HTTPException(409, "Arrête le débat avant de le supprimer.")
    deleted = await board_service.delete_decision(decision_id)

    if not deleted:
        raise HTTPException(status_code=404, detail="Decision not found")

    return {"deleted": True, "id": decision_id}
