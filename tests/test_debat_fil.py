"""Le fil validé en base reste identique après déconnexion ou interruption."""

import asyncio
import json
from datetime import datetime

import pytest
from app.models.board import BoardRequest, BoardSynthesis
from app.models.database import get_session_context
from app.models.entities import BoardDecisionDB
from app.routers.data import _assembler_export_rgpd
from app.services.debat import clore_interrompus
from app.services.debat.fil import Fil, markdown

pytestmark = pytest.mark.asyncio

DEMANDE = BoardRequest(question="Faut-il ouvrir le samedi ?", context="Deux boutiques.")
PLACE = dict(
    id="strategist",
    personnage="Le Stratège",
    fournisseur="mistral",
    modele="hors-grille",
    place=2,
    present=True,
    couleur="#aaa",
    tarif_connu=False,
)
OUVERTURE = dict(participants=[PLACE], plafond_usd=3, appels_max=25, recherche_web=True)


async def lire():
    async with get_session_context() as session:
        return await session.get(BoardDecisionDB, "debat")


async def test_fil_du_debat_interrompu_et_export_portable(db_session):
    fil = await Fil.ouvrir("debat", DEMANDE, OUVERTURE)
    await fil.ajouter(
        "parole",
        agent="strategist",
        tour="table",
        texte="Il faut essayer.",
        repond_a=None,
        duree_s=3,
    )
    avant = json.loads((await lire()).fil_debat)
    assert [e["type"] for e in avant] == ["ouverture", "parole"]
    assert all(datetime.fromisoformat(e["t"]).tzinfo for e in avant)
    await clore_interrompus()
    await clore_interrompus()
    ligne = await lire()
    apres = json.loads(ligne.fil_debat)
    assert apres[:-1] == avant
    assert apres[-1]["seq"] == 3 and apres[-1]["raison"] == "interrompu"
    assert "interrompu" in ligne.recommendation
    assert json.loads(ligne.opinions)[0]["content"] == "Il faut essayer."
    assert _assembler_export_rgpd()["board_decisions"][0]["fil_debat"] == apres


async def test_rejeu_depuis_le_dernier_numero_et_sauvegarde_atomique(db_session):
    fil = await Fil.ouvrir("debat", DEMANDE, OUVERTURE)
    await asyncio.gather(
        *(fil.ajouter("intervention", agent="vous", texte=str(i)) for i in range(5))
    )
    suite = fil.suivre(4)
    assert [e["seq"] for e in [await anext(suite), await anext(suite)]] == [5, 6]
    attente = asyncio.create_task(anext(suite))
    synthese = BoardSynthesis(recommendation="Tester un mois.", confidence="medium")
    await fil.ajouter(
        "parole",
        agent="therese",
        tour="synthese",
        texte=synthese.recommendation,
        repond_a=None,
        duree_s=3,
        synthese=synthese.model_dump(),
    )
    assert (await attente)["seq"] == 7
    await fil.ajouter("fin", raison="termine")
    assert [e["seq"] async for e in suite] == [8]
    await clore_interrompus()
    ligne = await lire()
    assert ligne.recommendation == "Tester un mois." and ligne.confidence == "medium"
    assert [e["seq"] for e in json.loads(ligne.fil_debat)] == list(range(1, 9))
    assert "Tester un mois." in markdown(ligne)
    with pytest.raises(ValueError):
        await fil.ajouter("intervention", agent="vous", texte="Trop tard.")


async def test_export_arrete_marque_absence_et_tarif_inconnu(db_session):
    fil = await Fil.ouvrir("debat", DEMANDE, OUVERTURE)
    await fil.ajouter("intervention", agent="vous", texte="Et le coût ?")
    await fil.ajouter(
        "erreur", agent="strategist", tour="table", message="Tour manqué.", ecarte=False
    )
    await fil.ajouter(
        "cout",
        agent="strategist",
        tour="relance-1",
        tarif_connu=False,
        cout_usd=None,
        total_usd=0,
        detail={},
        appels=1,
    )
    await fil.ajouter(
        "parole", agent="strategist", tour="relance-1", texte="En mars.", repond_a="vous", duree_s=1
    )
    await fil.ajouter("fin", raison="arret")
    texte = markdown(await lire())
    for attendu in (
        "samedi",
        "Deux boutiques",
        "Cloud",
        "Le Stratège",
        "mistral",
        "hors-grille",
        "Et le coût ?",
        "Tour manqué.",
        "Relance 1",
        "En mars.",
        "en réponse à Vous",
        "tarif inconnu",
        "arrêté",
    ):
        assert attendu in texte
    assert "0,00 $" not in texte


async def test_un_fil_endommage_ne_bloque_ni_la_reprise_ni_la_liste(db_session):
    from app.routers import board

    await Fil.ouvrir("invalide", DEMANDE, OUVERTURE)
    async with get_session_context() as session:
        ligne = await session.get(BoardDecisionDB, "invalide")
        ligne.fil_debat = '[{"seq":1'
    await Fil.ouvrir("debat", DEMANDE, OUVERTURE)
    await clore_interrompus()
    historique = await board.list_decisions(limit=50, session=db_session)
    assert {d.id: d.raison for d in historique} == {"invalide": "erreur", "debat": "interrompu"}
    assert (await db_session.get(BoardDecisionDB, "invalide")).fil_debat == '[{"seq":1'
    from fastapi import HTTPException

    for consultation in (board.suivre_debat("invalide", 0, 0), board.exporter_debat("invalide")):
        with pytest.raises(HTTPException) as erreur:
            await consultation
        assert erreur.value.status_code == 409


async def test_la_raison_de_la_main_ne_clot_pas_le_debat(db_session):
    from app.routers import board

    fil = await Fil.ouvrir("debat", DEMANDE, OUVERTURE)
    raison = "Je souhaite contredire cet avis."
    await fil.ajouter("main", agent="strategist", tour="relance-1", levee=True, raison=raison)
    async with get_session_context() as session:
        historique = await board.list_decisions(limit=50, session=session)
        detail = await board.get_decision("debat", session=session)
    assert detail["fil"][-1]["raison"] == raison
    assert historique[0].raison is None and detail["raison"] is None
    await fil.ajouter("fin", raison="arret")
    async with get_session_context() as session:
        historique = await board.list_decisions(limit=50, session=session)
        detail = await board.get_decision("debat", session=session)
    assert historique[0].raison == detail["raison"] == "arret"


async def test_arret_ne_perd_pas_le_cout_en_attente_du_verrou(db_session):
    fil = await Fil.ouvrir("debat", DEMANDE, OUVERTURE)
    async with fil._changement:
        ecriture = asyncio.create_task(
            fil.ajouter(
                "cout", agent="strategist", tour="table", cout_usd=0.01,
                tarif_connu=True, total_usd=0.01, detail={}, appels=1,
            )
        )
        await asyncio.sleep(0)
        ecriture.cancel()
    with pytest.raises(asyncio.CancelledError):
        await ecriture
    await fil.ajouter("fin", raison="plafond")
    en_base = json.loads((await lire()).fil_debat)
    assert [ev["type"] for ev in en_base] == ["ouverture", "cout", "fin"]
    assert en_base[1]["total_usd"] == 0.01


async def test_article_du_destinataire_dans_un_fil_deja_enregistre(db_session):
    places = [
        PLACE,
        dict(PLACE, id="analyst", personnage="L'Analyste"),
        dict(PLACE, id="devil", personnage="L’Avocat du Diable"),
    ]
    fil = await Fil.ouvrir("debat", DEMANDE, dict(OUVERTURE, participants=places))
    for cible in ("analyst", "devil", "therese"):
        await fil.ajouter(
            "parole", agent="strategist", tour="relance-1", texte="Un essai.", repond_a=cible
        )
    await fil.ajouter("fin", raison="termine")
    texte = markdown(await lire())
    assert "en réponse à l'Analyste" in texte
    assert "en réponse à l’Avocat du Diable" in texte
    assert "en réponse à Thérèse" in texte


@pytest.mark.parametrize("connu", [True, False])
async def test_export_interrompu_avant_le_premier_cout(db_session, connu):
    ouverture = dict(OUVERTURE, participants=[dict(PLACE, tarif_connu=connu)])
    fil = await Fil.ouvrir("debat", DEMANDE, ouverture)
    await fil.ajouter("reflexion", tour="table", agent="therese")
    await clore_interrompus()
    texte = markdown(await lire())
    assert "## Débat interrompu" in texte
    assert "Aucun coût enregistré" in texte
    assert ("tarif inconnu" in texte) == (not connu)
    assert "0 $" not in texte


async def test_export_distingue_un_cout_nul_enregistre(db_session):
    ouverture = dict(OUVERTURE, participants=[dict(PLACE, tarif_connu=True)])
    fil = await Fil.ouvrir("debat", DEMANDE, ouverture)
    await fil.ajouter(
        "cout", agent="strategist", tour="table", cout_usd=0.0, tarif_connu=True,
        total_usd=0.0, detail={}, appels=1,
    )
    await fil.ajouter("fin", raison="arret")
    texte = markdown(await lire())
    assert "## Coût\n\n0 $" in texte
    assert "Aucun coût enregistré" not in texte
