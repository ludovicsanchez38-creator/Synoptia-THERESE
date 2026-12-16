"""B-1539 (RFC P-125 V4, R-125-10) : une délibération du Board dont le client
part avant le premier octet restait « en attente » jusqu'au redémarrage.

La ligne de suivi est créée dans le corps de la route ; le générateur qui la
démarre et la termine ne s'exécute jamais si la réponse est annulée avant son
premier pas (une tâche annulée avant son premier pas n'entre jamais dans son
`try`). L'appel est fait directement en ASGI, dans la boucle du test : le
client envoie sa requête puis se déconnecte aussitôt.
"""

import asyncio
import json

import httpx
import pytest


async def _deliberer_puis_partir(depart: asyncio.Event | None = None) -> None:
    from app.main import app

    corps = json.dumps({"question": "Faut-il embaucher un second salarié ?"}).encode()
    messages = [
        {"type": "http.request", "body": corps, "more_body": False},
        {"type": "http.disconnect"},
    ]

    async def recevoir():
        if messages:
            message = messages.pop(0)
            if message["type"] == "http.disconnect":
                if depart is None:
                    await asyncio.sleep(0)
                else:
                    await depart.wait()
            return message
        await asyncio.Future()

    async def envoyer(_message):
        return None

    scope = {
        "type": "http", "asgi": {"version": "3.0", "spec_version": "2.3"}, "http_version": "1.1",
        "method": "POST", "scheme": "http", "path": "/api/board/deliberate",
        "raw_path": b"/api/board/deliberate", "query_string": b"", "root_path": "",
        "headers": [(b"content-type", b"application/json"), (b"host", b"test"),
                    (b"content-length", str(len(corps)).encode())],
        "client": ("127.0.0.1", 50000), "server": ("test", 80),
    }
    await asyncio.wait_for(app(scope, recevoir, envoyer), 10)


@pytest.mark.asyncio
async def test_une_deliberation_quittee_avant_le_debut_ne_reste_pas_en_attente(client):
    from app.main import app
    from app.models.processing import EtatTache

    await _deliberer_puis_partir()

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as meme_boucle:
        lignes = (await meme_boucle.get("/api/processing-tasks")).json()["traitements"]
    board = [ligne for ligne in lignes if ligne["type"] == "board"]

    assert board, "aucune ligne de délibération : le test ne mesure rien"
    assert all(ligne["state"] in EtatTache.terminaux() for ligne in board), [ligne["state"] for ligne in board]


@pytest.mark.asyncio
async def test_la_deliberation_lancee_avant_le_depart_du_client_est_annulee(client, monkeypatch):
    """La tâche porteuse est créée avant le démarrage du suivi : un client
    parti à ce moment laissait la délibération tourner sans lecteur (appels
    aux modèles payés pour rien, décision éventuellement enregistrée)."""
    from app.services.board import BoardService

    commencee = asyncio.Event()
    annulee = asyncio.Event()

    async def deliberation_longue(self, *args, **kwargs):
        commencee.set()
        try:
            await asyncio.Future()
        finally:
            annulee.set()
        yield  # pragma: no cover

    monkeypatch.setattr(BoardService, "deliberate", deliberation_longue)
    await _deliberer_puis_partir(depart=commencee)
    await asyncio.wait_for(annulee.wait(), timeout=3)

    assert commencee.is_set(), "la délibération n'a pas démarré : le test ne mesure rien"
    assert annulee.is_set(), "la délibération tourne encore sans client"


@pytest.mark.asyncio
async def test_une_ligne_demarree_puis_abandonnee_avant_la_boucle_est_close(client, monkeypatch):
    """Le client part après le démarrage du suivi mais avant la boucle
    d'événements : la ligne est en cours et plus aucun producteur ne la
    clora. La clôture la termine en « cancelled »."""
    from app.main import app
    from app.models.processing import EtatTache
    from app.services.traitements import TraitementHandle

    liaison_entree = asyncio.Event()

    async def liaison_bloquee(self, adaptateur):
        liaison_entree.set()
        await asyncio.Future()

    monkeypatch.setattr(TraitementHandle, "lier_adaptateur", liaison_bloquee)
    await _deliberer_puis_partir(depart=liaison_entree)
    assert liaison_entree.is_set(), "le client est parti avant l’entrée dans la liaison"

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as meme_boucle:
        lignes = (await meme_boucle.get("/api/processing-tasks")).json()["traitements"]
    board = [ligne for ligne in lignes if ligne["type"] == "board"]

    assert [ligne["state"] for ligne in board] == [EtatTache.CANCELLED], [ligne["state"] for ligne in board]


@pytest.mark.asyncio
async def test_depart_pendant_le_commit_du_demarrage(client, monkeypatch):
    """Le modèle s’arrête aussitôt. La clôture attend la fin de l’écriture SQLite."""
    from app.models.processing import EtatTache
    from app.services import traitements
    from app.services.board import BoardService
    from sqlalchemy.ext.asyncio import AsyncSession

    en_ecriture = asyncio.Event()
    annulee = asyncio.Event()
    validee = asyncio.Event()
    demarrer = traitements.TraitementHandle.demarrer
    commit = AsyncSession.commit
    tache = None
    identifiant = None

    async def suivre_demarrage(self):
        nonlocal tache, identifiant
        tache = asyncio.current_task()
        identifiant = self.id
        try:
            await demarrer(self)
        finally:
            tache = None

    async def ecrire(self):
        if asyncio.current_task() is not tache:
            return await commit(self)
        en_ecriture.set()
        await asyncio.wait_for(annulee.wait(), timeout=2)
        await commit(self)
        validee.set()

    async def deliberer(self, *args, **kwargs):
        try:
            await asyncio.Future()
        finally:
            annulee.set()
        yield  # pragma: no cover

    monkeypatch.setattr(traitements.TraitementHandle, "demarrer", suivre_demarrage)
    monkeypatch.setattr(AsyncSession, "commit", ecrire)
    monkeypatch.setattr(BoardService, "deliberate", deliberer)
    await _deliberer_puis_partir(depart=en_ecriture)

    assert en_ecriture.is_set() and annulee.is_set()
    assert validee.is_set(), "le départ a coupé la transaction en cours"
    assert (await traitements.lire(identifiant)).state == EtatTache.CANCELLED
