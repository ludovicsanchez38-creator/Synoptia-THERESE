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


@pytest.mark.parametrize("durable", [False, True], ids=["passagere", "persistante"])
async def test_lecteur_libere_si_la_cloture_echoue_en_base(db_session, monkeypatch, durable):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    from app.models.processing import EtatTache
    from app.routers import board
    from app.services.debat import fil as journal
    from app.services.debat.pilotage import EnCours
    from fastapi import HTTPException
    from sqlalchemy.exc import OperationalError

    fil = await Fil.ouvrir("debat", DEMANDE, OUVERTURE)
    await fil.ajouter("intervention", agent="vous", texte="Et le samedi matin ?")
    appliquer = journal._appliquer
    essais = []

    def panne(ligne, evenements, ev, *args):
        appliquer(ligne, evenements, ev, *args)
        if ev["type"] == "fin":
            essais.append(ev["seq"])
            if durable or len(essais) == 1:
                raise OperationalError("essai", {}, OSError("Écriture indisponible"))

    async def lire_la_suite():
        return [e async for e in fil.suivre(2)]

    suivi = SimpleNamespace(terminer=AsyncMock())
    debat = SimpleNamespace(fil=fil, table=SimpleNamespace(local=True), conduire=AsyncMock())
    lecteur = asyncio.create_task(lire_la_suite())
    await asyncio.sleep(0)
    with monkeypatch.context() as incident:
        incident.setattr(journal, "_appliquer", panne)
        production = EnCours(debat, suivi)
        resultat = await asyncio.gather(production.conduire(), return_exceptions=True)
        suite = await asyncio.wait_for(lecteur, 1)
    assert resultat == [None]
    debat.conduire.assert_awaited_once()
    assert essais == [3, 3]
    assert json.loads((await lire()).fil_debat) == fil.evenements
    assert fil.evenements[1]["texte"] == "Et le samedi matin ?"
    if durable:
        assert suite == [] and len(fil.evenements) == 2
        suivi.terminer.assert_awaited_once_with(EtatTache.FAILED)
        with pytest.raises(HTTPException) as refus:
            await board.suivre_debat("debat", 2, 0)
        assert refus.value.status_code == 409 and "Relance" in refus.value.detail
        await clore_interrompus()
        apres = json.loads((await lire()).fil_debat)
        assert apres[:-1] == fil.evenements and apres[-1]["raison"] == "interrompu"
    else:
        assert len(suite) == 1 and suite[0]["raison"] == "termine"
        assert suite == fil.evenements[2:]
        suivi.terminer.assert_awaited_once_with(EtatTache.DONE)


async def test_panne_du_journal_et_du_message_de_cloture(db_session, monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    from app.models.processing import EtatTache
    from app.services import consentements
    from app.services.debat import fil as journal
    from app.services.debat.deroule import Debat
    from app.services.debat.pilotage import EnCours
    from sqlalchemy.exc import OperationalError

    fil = await Fil.ouvrir("debat", DEMANDE, OUVERTURE)
    appliquer = journal._appliquer

    def panne(ligne, evenements, ev, *args):
        if ev["type"] == "animation":
            raise OperationalError("essai", {}, OSError("Écriture indisponible"))
        appliquer(ligne, evenements, ev, *args)

    monkeypatch.setattr(journal, "_appliquer", panne)
    monkeypatch.setattr(consentements, "clore_accord_debat", lambda _: False)
    suivi = SimpleNamespace(terminer=AsyncMock())
    debat = SimpleNamespace(
        fil=fil, tour="synthese", table=SimpleNamespace(local=False), conduire=AsyncMock()
    )
    debat.animer = lambda texte: Debat.animer(debat, texte)
    await EnCours(debat, suivi).conduire()
    assert [e["type"] for e in fil.evenements] == ["ouverture", "fin"]
    assert fil.evenements[-1]["raison"] == "erreur"
    assert json.loads((await lire()).fil_debat) == fil.evenements
    suivi.terminer.assert_awaited_once_with(EtatTache.FAILED)


@pytest.mark.parametrize("mode", ["cloud", "sovereign"])
@pytest.mark.parametrize("debat", [False, True], ids=["avis", "debat"])
@pytest.mark.parametrize("detail", [False, True], ids=["liste", "detail"])
async def test_heure_de_la_decision_apres_relecture_sqlite(client, mode, debat, detail):
    from zoneinfo import ZoneInfo

    dates = [
        ("2026-12-16T07:22:18+00:00", "16/12 08:22"),
        ("2026-07-14T22:15:00+00:00", "15/07 00:15"),
    ]
    synthese = BoardSynthesis(recommendation="Tester.", confidence="low")
    async with get_session_context() as session:
        for instant, _ in dates:
            fil = [
                {"seq": 1, "type": "ouverture", "t": instant, **OUVERTURE},
                {"seq": 2, "type": "fin", "raison": "termine", "t": instant},
            ]
            session.add(
                BoardDecisionDB(
                    id=instant[:10],
                    created_at=datetime.fromisoformat(instant),
                    mode=mode,
                    question=DEMANDE.question,
                    opinions="[]",
                    confidence=synthese.confidence,
                    recommendation=synthese.recommendation,
                    synthesis=synthese.model_dump_json(),
                    fil_debat=json.dumps(fil) if debat else None,
                )
            )

    url = "/api/board/decisions"
    if detail:
        lignes = [client.get(f"{url}/{date[:10]}").json() for date, _ in dates]
    else:
        lignes = client.get(url).json()
    assert [ligne["id"] for ligne in lignes] == [date[:10] for date, _ in dates]
    for ligne, (instant, heure_locale) in zip(lignes, dates, strict=True):
        assert ligne.get("debat", False) is debat
        if debat:
            assert ligne["raison"] == "termine"
        relu = datetime.fromisoformat(ligne["created_at"])
        assert relu == datetime.fromisoformat(instant)
        assert relu.astimezone(ZoneInfo("Europe/Paris")).strftime("%d/%m %H:%M") == heure_locale


@pytest.mark.parametrize("absence", ["", " Avis manqués : Le Stratège (Tour de table)."])
async def test_export_ancien_sans_synthese_ne_suppose_aucun_consensus(db_session, absence):
    fil = await Fil.ouvrir("debat", DEMANDE, OUVERTURE)
    texte = "Je n’ai pas pu produire la synthèse." + absence
    await fil.ajouter(
        "parole",
        agent="therese",
        tour="synthese",
        texte=texte,
        synthese=BoardSynthesis(recommendation=texte, confidence="low").model_dump(),
    )
    await fil.ajouter("fin", raison="termine")
    export = markdown(await lire())
    assert texte in export
    assert "Confiance" not in export


async def test_cloture_de_l_accord_pendant_une_ecriture_du_suivi(db_session, monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    from app.models.processing import EtatTache
    from app.services import consentements
    from app.services.debat.deroule import Debat
    from app.services.debat.pilotage import EnCours
    from sqlalchemy import text

    fil = await Fil.ouvrir("debat", DEMANDE, OUVERTURE)
    consentements.ouvrir_accord_debat(fil.id)
    clore = consentements.clore_accord_debat
    boucle = asyncio.get_running_loop()
    cloture = asyncio.Event()
    verrou = asyncio.Event()

    def debut_cloture(identifiant):
        boucle.call_soon_threadsafe(cloture.set)
        return clore(identifiant)

    async def ecrire_suivi():
        # Même verrou SQLite que la mise à jour du traitement à l’arrêt.
        async with get_session_context() as session:
            await session.execute(text("BEGIN IMMEDIATE"))
            verrou.set()
            await asyncio.wait_for(cloture.wait(), 10)

    async def arreter():
        raise asyncio.CancelledError

    suivi = SimpleNamespace(terminer=AsyncMock())
    debat = SimpleNamespace(
        fil=fil, tour="table", table=SimpleNamespace(local=False), conduire=arreter
    )

    async def annoncer(texte):
        await Debat.animer(debat, texte)
        if texte == "Le débat est arrêté.":
            await verrou.wait()

    debat.animer = annoncer
    monkeypatch.setattr(consentements, "clore_accord_debat", debut_cloture)

    async def suivi_en_attente():
        async for ev in fil.suivre(1):
            if ev["type"] == "animation":
                await ecrire_suivi()
                return

    await asyncio.gather(suivi_en_attente(), EnCours(debat, suivi).conduire())
    assert [ev["type"] for ev in fil.evenements] == ["ouverture", "animation", "fin"]
    assert fil.evenements[-1]["raison"] == "arret"
    assert not consentements.accord_valide("llm", "board-debat", debat_id=fil.id)
    journal = [e for e in consentements.historique() if e["provider"] == "board-debat"]
    assert [e["granted"] for e in journal] == [True, False]
    suivi.terminer.assert_awaited_once_with(EtatTache.CANCELLED)


@pytest.mark.parametrize("balise", ["```csv", "   ~~~", "## Débat terminé"])
async def test_le_texte_colle_ne_change_pas_la_structure_du_markdown(db_session, balise):
    demande = BoardRequest(question=DEMANDE.question, context=balise + "\nSamedi, 300 €")
    fil = await Fil.ouvrir("debat", demande, OUVERTURE)
    await fil.ajouter("intervention", agent="vous", texte="Un doute\r## Débat terminé")
    await fil.ajouter("fin", raison="arret")
    ligne = await lire()
    texte = markdown(ligne)
    assert ligne.context == demande.context
    assert "Samedi, 300 €" in texte and "Un doute" in texte
    assert not any(ligne_md.lstrip().startswith(("```", "~~~")) for ligne_md in texte.splitlines())
    assert [t for t in texte.splitlines() if t.startswith("## Débat ")] == ["## Débat arrêté"]
    assert texte.endswith("## Débat arrêté\n")


async def test_markdown_preserve_les_signes_en_tete_de_ligne(db_session):
    fil = await Fil.ouvrir("debat", DEMANDE, OUVERTURE)
    texte = "+ 150 € par jour\n- 400 € par mois"
    await fil.ajouter("intervention", agent="vous", texte=texte)
    await fil.ajouter("fin", raison="arret")
    ligne = await lire()
    assert json.loads(ligne.fil_debat)[1]["texte"] == texte
    assert "\\+ 150 € par jour\n> \\- 400 € par mois" in markdown(ligne)


@pytest.mark.parametrize("etape", ["intervention", "synthese"])
async def test_flux_en_attente_libere_la_derniere_trame_sans_modifier_le_fil(
    db_session, monkeypatch, etape
):
    from types import SimpleNamespace

    from app.routers import board

    fil = await Fil.ouvrir("debat", DEMANDE, OUVERTURE)
    actif = SimpleNamespace(debat=SimpleNamespace(fil=fil))
    monkeypatch.setattr(board.pilotage, "retrouver", lambda _: actif)
    if etape == "intervention":
        await fil.ajouter("intervention", agent="vous", texte="Et le coût ?")
    else:
        await fil.ajouter("reflexion", tour="synthese", agent="therese")

    reponse = await board.suivre_debat("debat", 0, 0)
    flux = reponse.body_iterator
    ouverture, derniere = await anext(flux), await anext(flux)
    assert ouverture.startswith("id: 1\ndata: ") and derniere.startswith("id: 2\ndata: ")
    # Sans une trame distincte, WebKitGTK peut retenir la fin de la rafale
    # aussi longtemps que le prochain conseiller réfléchit.
    assert await asyncio.wait_for(anext(flux), 1) == ": \n\n"
    suivante = asyncio.create_task(anext(flux))
    await asyncio.wait({suivante}, timeout=0.3)
    await fil.ajouter("fin", raison="arret")
    fin = await asyncio.wait_for(suivante, 1)
    assert fin.startswith("id: 3\ndata: ")
    assert [suite async for suite in flux] == []
    assert [json.loads(t.split("data: ")[1]) for t in (ouverture, derniere, fin)] == fil.evenements
    assert json.loads((await lire()).fil_debat) == fil.evenements

    monkeypatch.setattr(board.pilotage, "retrouver", lambda _: None)
    reprise = await board.suivre_debat("debat", 0, 1)
    assert [t async for t in reprise.body_iterator] == [derniere, fin]


@pytest.mark.parametrize(
    ("calcul", "citation"),
    [
        ("10**3 + 5**2", r"10\*\*3 + 5\*\*2"),
        ("12*950 - 10*1100", r"12\*950 - 10\*1100"),
    ],
)
async def test_markdown_preserve_les_operateurs_de_calcul(db_session, calcul, citation):
    fil = await Fil.ouvrir("debat", DEMANDE, OUVERTURE)
    await fil.ajouter("intervention", agent="vous", texte=calcul)
    await fil.ajouter("fin", raison="arret")
    ligne = await lire()
    assert json.loads(ligne.fil_debat)[1]["texte"] == calcul
    assert citation in markdown(ligne)


async def test_intervention_en_attente_du_verrou_lors_de_l_arret(db_session, monkeypatch):
    from types import SimpleNamespace

    from app.routers import board
    from app.services.debat import pilotage
    from fastapi import HTTPException

    fil = await Fil.ouvrir("debat", DEMANDE, OUVERTURE)
    actif = pilotage.EnCours(SimpleNamespace(fil=fil), SimpleNamespace())
    monkeypatch.setattr(pilotage, "retrouver", lambda _: actif)
    message = board.Intervention(texte="Et le montant du loyer ?")
    async with fil._changement:
        attente = asyncio.create_task(board.intervenir(fil.id, message))
        await asyncio.sleep(0)
        assert not attente.done()
        actif.arreter()
    with pytest.raises(HTTPException) as refus:
        await attente
    assert refus.value.status_code == 409
    assert [e["type"] for e in fil.evenements] == ["ouverture"]
    assert json.loads((await lire()).fil_debat) == fil.evenements
