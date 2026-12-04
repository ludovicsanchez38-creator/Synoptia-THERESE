"""B-1520, suite : un traitement en cours de création est attendu par la purge.

Construction à blanc de la 0.89 (run Windows 47438658185) : dans
`test_un_traitement_inscrit_pendant_l_attente_est_attendu_aussi`, la création du
second traitement a duré plus longtemps que l'attente du premier. Sa ligne était
commitée mais pas encore inscrite au registre quand le premier a fini : la purge
ne voyait plus rien à attendre, effaçait la table, et `creer_traitement` levait
« Could not refresh instance '<ProcessingTask …>' ». La même fenêtre existe en
0.88 ; sous Linux elle ne dure que quelques millisecondes.

Ici, la création du second est ralentie entre son commit et sa relecture, à
l'endroit exact de l'échec Windows : la purge doit l'attendre comme un inscrit.
"""

import asyncio

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from tests.test_b1520_travaux_de_fond_et_purge import _purger_dans_la_meme_boucle

LENT = "Second, création lente"


@pytest.mark.asyncio
async def test_un_traitement_dont_la_creation_traine_est_attendu(client, monkeypatch):
    from app.models.database import get_session_context
    from app.models.entities import Conversation
    from app.models.processing import EtatTache, ProcessingTask
    from app.services import traitements
    from app.services.task_registry import TravailNonInterruptible, retirer

    relire = AsyncSession.refresh

    async def relire_lentement(self, instance, *args, **kwargs):
        if isinstance(instance, ProcessingTask) and instance.label == LENT:
            await asyncio.sleep(0.6)  # le premier finit pendant ce temps
        return await relire(self, instance, *args, **kwargs)

    monkeypatch.setattr(AsyncSession, "refresh", relire_lentement)

    premier = await traitements.creer_traitement(type="board", label="Premier")
    await premier.demarrer()
    identifiants = [premier.id]
    ecrits: list[str] = []

    async def ecrire_puis_terminer(traitement, delai: float, conv_id: str) -> None:
        await asyncio.sleep(delai)
        async with get_session_context() as session:
            session.add(Conversation(id=conv_id, title="Écrit par un travail de fond"))
            await session.commit()
        ecrits.append(conv_id)
        await traitement.terminer(EtatTache.DONE)

    async def second_travail() -> None:
        await asyncio.sleep(0.1)  # la purge attend déjà le premier
        second = await traitements.creer_traitement(type="board", label=LENT)
        identifiants.append(second.id)
        await second.demarrer()
        await second.lier_adaptateur(TravailNonInterruptible(lambda: None))
        await ecrire_puis_terminer(second, 0.2, "conv-b1520-lent")

    taches = [
        asyncio.create_task(ecrire_puis_terminer(premier, 0.3, "conv-b1520-premier")),
        asyncio.create_task(second_travail()),
    ]
    await premier.lier_adaptateur(TravailNonInterruptible(lambda: None))
    try:
        purge = await _purger_dans_la_meme_boucle()
        await asyncio.gather(*taches)
    finally:
        for tache in taches:
            tache.cancel()
        for identifiant in identifiants:
            retirer(identifiant)

    assert purge.status_code == 200, purge.text
    assert sorted(ecrits) == ["conv-b1520-lent", "conv-b1520-premier"], ecrits
    async with get_session_context() as session:
        assert await session.get(Conversation, "conv-b1520-premier") is None
        assert await session.get(Conversation, "conv-b1520-lent") is None


@pytest.mark.asyncio
async def test_une_naissance_jamais_inscrite_ne_retient_pas_la_purge(client, monkeypatch):
    """Un producteur qui crée sa ligne et n'inscrit jamais rien ne retient la
    purge que le temps de la borne, pas jusqu'au plafond (503)."""
    from app.routers import data
    from app.services import task_registry, traitements

    monkeypatch.setattr(task_registry, "NAISSANCE_MAX_S", 0.3)
    monkeypatch.setattr(data, "DELAI_MAX_TRAVAUX_DE_FOND_S", 3.0)
    orphelin = await traitements.creer_traitement(type="board", label="Jamais inscrit")
    assert orphelin.id in task_registry.naissances_en_cours()

    purge = await _purger_dans_la_meme_boucle()

    assert purge.status_code == 200, purge.text
    assert task_registry.naissances_en_cours() == []


@pytest.mark.asyncio
async def test_la_naissance_se_ferme_a_l_inscription_au_refus_et_au_terminal(client):
    from app.models.processing import EtatTache
    from app.services import task_registry, traitements
    from app.services.task_registry import TravailNonInterruptible, retirer

    inscrit = await traitements.creer_traitement(type="board", label="Inscrit")
    await inscrit.demarrer()
    assert inscrit.id in task_registry.naissances_en_cours()
    await inscrit.lier_adaptateur(TravailNonInterruptible(lambda: None))
    assert inscrit.id not in task_registry.naissances_en_cours()
    retirer(inscrit.id)

    sans_adaptateur = await traitements.creer_traitement(type="email", label="Envoi")
    await sans_adaptateur.demarrer()
    await sans_adaptateur.terminer(EtatTache.DONE)
    assert sans_adaptateur.id not in task_registry.naissances_en_cours()

    refuse = await traitements.creer_traitement(type="board", label="Refusé")
    await traitements.demander_arret(refuse.id)  # queued -> cancelled
    with pytest.raises(traitements.AnnuleAvantDemarrage):
        await refuse.demarrer()
    assert refuse.id not in task_registry.naissances_en_cours()
