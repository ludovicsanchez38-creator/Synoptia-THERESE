"""j-courrier-010. Le rendez-vous va dans l’agenda annoncé, même après avoir regardé un autre planning."""

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from app.models.database import get_session_context
from app.models.entities import Calendar, CalendarEvent, EmailAccount, Preference
from app.services import workspace_tools as wt
from sqlmodel import select

from tests.test_092_relance_annoncee_sans_outil import _jouer, flux_texte
from tests.test_093_changer_depuis_la_conversation import JEUDI, outils, ranger, rendez_vous
from tests.test_094_pdf_au_mail import accord

CHOIX = "/api/calendar/agenda-par-defaut"
OUTIL = "create_calendar_event"
VISITE = {"summary": "Visite", "start": f"{JEUDI}T10:00:00", "end": f"{JEUDI}T11:00:00"}
DEMANDE = f"Cale la visite le {JEUDI:%d/%m/%Y} à 10 h"  # JEUDI est celui de la semaine prochaine : « jeudi » en dirait un autre.


@pytest.fixture(autouse=True)
def ecran():
    wt.poser_ecran()
    yield
    wt.poser_ecran()


@pytest.fixture
async def deux(client):
    await ranger(Calendar(id="local", summary="Perso", primary=True), Calendar(id="pro", summary="Équipe"))
    return client


@pytest.fixture
async def choisi(deux):
    await ranger(Preference(key="agenda_par_defaut", category="calendar", value=json.dumps("pro")))
    return deux


async def liste(client):
    reponse = await client.get("/api/calendar/calendars", params={"create_default": False})
    assert reponse.status_code == 200
    return {c["id"]: (c["primary"], c["par_defaut"]) for c in reponse.json()}


async def test_un_choix_reversible_et_distinct_du_principal_du_fournisseur(deux):
    assert await liste(deux) == {"local": (True, False), "pro": (False, False)}
    for identifiant in ("pro", "pro", "local", None):
        resultat = await deux.put(CHOIX, json={"calendar_id": identifiant})
        assert resultat.status_code == 200 and resultat.json() == {"calendar_id": identifiant}
        assert await liste(deux) == {"local": (True, identifiant == "local"), "pro": (False, identifiant == "pro")}
        async with get_session_context() as session:
            if identifiant:
                destination = await wt.get_calendar_confirmation_destination(session)
                assert destination["calendar_id"] == identifiant and destination["par_defaut"]
            else:
                assert "2 agendas" in await wt.agenda_a_demander(session, [DEMANDE])


async def test_agenda_inconnu_ou_compte_absent_ne_remplacent_pas_le_choix(choisi):
    await ranger(Calendar(id="orphelin", summary="Sans compte", provider="google"))
    for autre in ("inconnu", "orphelin", "primary"):
        refuse = await choisi.put(CHOIX, json={"calendar_id": autre})
        assert refuse.status_code == 404 and refuse.json()["message"].startswith("Agenda introuvable.")
    assert (await choisi.put(CHOIX, json={})).status_code == 422
    assert (await liste(choisi))["pro"] == (False, True)


@pytest.mark.parametrize(("demande", "attendu"), [
    (DEMANDE, "pro"), ("Note la visite dans Perso", "local"), ("Perso", "local"),
    ("Ajoute la visite dans mon agenda equipe", "pro"), ("Prévois un rendez-vous perso jeudi", "pro"),
])
async def test_la_demande_du_tour_puis_le_choix_et_non_le_dernier_agenda_affiche(choisi, demande, attendu):
    wt.poser_ecran(calendar_id="local")
    async with get_session_context() as session:
        assert not await wt.agenda_a_demander(session, [demande, "Une autre séance dans Perso"])
        destination = await wt.get_calendar_confirmation_destination(session)
        assert destination["calendar_id"] == attendu
        assert destination["par_defaut"] is (attendu == "pro")
        assert wt._id_agenda_demande() == "local", "l’agenda en lecture n’a pas changé"
    wt.poser_ecran()
    async with get_session_context() as session:
        assert (await wt.get_calendar_confirmation_destination(session))["calendar_id"] == "pro"


async def test_la_lecture_ne_se_limite_pas_au_defaut(choisi):
    await ranger(rendez_vous("Dentiste"))
    async with get_session_context() as session:
        assert not await wt.agenda_a_demander(session, [DEMANDE])
        programme = await wt._list_calendar_events({"days": 30}, session)
        assert "Dentiste" in programme and "Équipe" in programme
        wt.poser_ecran(calendar_id="pro")
        assert "Dentiste" not in await wt._list_calendar_events({"days": 30}, session)


@pytest.mark.parametrize("demande", ["Bloque jeudi dans Perso ou Équipe", "Crée la visite dans mon agenda Perso"])
async def test_le_doute_ne_choisit_pas_le_defaut(choisi, demande):
    if " ou " not in demande:
        await ranger(Calendar(id="homonyme", summary="Perso"))
    async with get_session_context() as session:
        question = await wt.agenda_a_demander(session, [demande])
    assert "Perso" in question and "Équipe" in question


async def proposer(client, monkeypatch, demande=DEMANDE, **ajouts):
    _, cartes, _ = await _jouer(client, monkeypatch, demande, [
        outils((OUTIL, {**VISITE, **ajouts})), flux_texte("Vérifie la destination.")])
    assert set(cartes) == {OUTIL}
    fil, carte = cartes[OUTIL]["conversation_id"], cartes[OUTIL]["confirmation"]
    retour = await client.get(f"/api/chat/conversations/{fil}/confirmations")
    assert retour.json()["confirmations"] == [carte]
    return fil, carte


async def evenements():
    async with get_session_context() as session:
        return [(e.calendar_id, e.summary) for e in (await session.execute(select(CalendarEvent))).scalars()]


@pytest.mark.parametrize("oui", [False, True])
async def test_carte_reprise_et_un_seul_clic(choisi, monkeypatch, oui):
    fil, carte = await proposer(choisi, monkeypatch)
    destination = carte["arguments"]["_confirmation_destination"]
    assert destination["calendar_name"] == "Équipe" and destination["par_defaut"]
    assert not await evenements()
    reponse = (await accord(choisi, fil, carte, oui)).json()
    assert await evenements() == ([("pro", "Visite")] if oui else [])
    if oui:
        assert "Équipe" in reponse["result"]
    else:
        assert reponse["status"] == "cancelled"
    assert (await accord(choisi, fil, carte)).status_code == 404


@pytest.mark.parametrize("modification", ["nom", "choix", "fournisseur", "cible"])
async def test_carte_perimee_aucune_ecriture(choisi, monkeypatch, modification):
    fil, carte = await proposer(choisi, monkeypatch)
    if modification == "choix":
        assert (await choisi.put(CHOIX, json={"calendar_id": "local"})).status_code == 200
    else:
        async with get_session_context() as session:
            cal = await session.get(Calendar, "pro")
            if modification == "nom":
                cal.summary = "Famille"
            elif modification == "cible":
                cal.remote_id = "autre"
            else:
                cal.provider = "caldav"
    connexion = AsyncMock(side_effect=AssertionError("aucune connexion"))
    monkeypatch.setattr(wt, "_provider_depuis_calendrier", connexion)
    resultat = (await accord(choisi, fil, carte)).json()["result"]
    assert "nouvelle carte" in resultat and not await evenements()
    connexion.assert_not_called()


async def test_choix_disparu_aucun_repli_sur_le_seul_agenda(client, monkeypatch):
    await ranger(Calendar(id="autre", summary="Famille"),
                 Preference(key="agenda_par_defaut", category="calendar", value=json.dumps("disparu")))
    async with get_session_context() as session:
        destination = await wt.get_calendar_confirmation_destination(session)
        assert destination["error"] and "par défaut" in destination["error"] and not destination["calendar_id"]
    _, cartes, _ = await _jouer(client, monkeypatch, DEMANDE, [outils((OUTIL, VISITE)), flux_texte("Vérifie ton agenda.")])
    assert not cartes and not await evenements()
    assert (await liste(client))["autre"] == (False, False)
    assert (await client.put(CHOIX, json={"calendar_id": "autre"})).status_code == 200


@pytest.mark.parametrize("fournisseur", ["google", "microsoft", "caldav"])
async def test_un_compte_connecte_est_montre_et_joint_au_clic_seulement(deux, monkeypatch, fournisseur):
    compte = None
    if fournisseur != "caldav":
        compte = "boite"
        await ranger(EmailAccount(id=compte, provider="gmail" if fournisseur == "google" else fournisseur,
                                  email="atelier@exemple.test"))
    await ranger(Calendar(id="agenda", summary="Chantiers", provider=fournisseur, account_id=compte,
                          remote_id="externe", caldav_url="https://agenda.exemple.test"))
    assert (await deux.put(CHOIX, json={"calendar_id": "agenda"})).status_code == 200
    double = SimpleNamespace(create_event=AsyncMock(side_effect=lambda demande: demande))
    connexion = AsyncMock(return_value=(double, "externe", None))
    monkeypatch.setattr(wt, "_provider_depuis_calendrier", connexion)
    fil, carte = await proposer(deux, monkeypatch)
    destination = carte["arguments"]["_confirmation_destination"]
    assert destination["calendar_name"] == "Chantiers" and destination["provider"] == fournisseur
    assert destination["account"] == ("atelier@exemple.test" if compte else None)
    assert "externe" not in str(carte) and "agenda.exemple.test" not in str(carte)
    connexion.assert_not_called()
    resultat = (await accord(deux, fil, carte)).json()["result"]
    assert "Chantiers" in resultat
    assert connexion.await_args.args[0].id == "agenda"
    double.create_event.assert_awaited_once()
    assert double.create_event.await_args.args[0].calendar_id == "externe"


async def test_une_correction_retrouve_le_rendez_vous_du_fil_ailleurs_que_dans_la_vue(choisi, monkeypatch):
    from app.services import changements

    from tests.test_093_changer_depuis_la_conversation import VENDREDI, confirmer, preparer

    fil, carte = await proposer(choisi, monkeypatch)
    assert (await accord(choisi, fil, carte)).json()["status"] == "executed"
    wt.poser_ecran(calendar_id="local")
    changement = await preparer(quoi="rendez_vous", geste="modifier", cible="Visite", date=VENDREDI.isoformat())
    assert "Équipe" in changement["a_savoir"] and changement["_cible"]["agenda"] == "pro"
    assert (await confirmer(changement))["success"]
    assert await evenements() == [("pro", "Visite")]
    await ranger(rendez_vous("Visite"))
    with pytest.raises(changements.Refus, match="Plusieurs rendez-vous"):
        await preparer(quoi="rendez_vous", geste="annuler", cible="Visite")


async def test_le_changement_dans_l_agenda_affiche_le_nomme_aussi(choisi):
    from tests.test_093_changer_depuis_la_conversation import preparer

    await ranger(rendez_vous("Consultation"))
    wt.poser_ecran(calendar_id="local")
    changement = await preparer(quoi="rendez_vous", geste="annuler", cible="Consultation")
    assert "Perso" in changement["a_savoir"] and changement["_cible"]["agenda"] == "local"


@pytest.mark.parametrize("demande", [
    "Bloque jeudi dans l’agenda Vacances", "Crée la visite sur mon calendrier Autre",
    "Note jeudi mais pas dans Perso", "Cale la visite dans l’agenda Équipe ou dans un autre agenda",
])
async def test_aucun_choix_implicite_apres_une_destination_inconnue_ou_ambigue(choisi, demande):
    async with get_session_context() as session:
        question = await wt.agenda_a_demander(session, [demande])
    assert "Perso" in question and "Équipe" in question


async def test_le_modele_ne_choisit_pas_l_agenda(choisi, monkeypatch):
    fil, carte = await proposer(choisi, monkeypatch, calendar_id="local", _agenda_ecran="local",
                               _confirmation_destination={"calendar_id": "local", "provider": "local"})
    assert carte["arguments"]["_confirmation_destination"]["calendar_id"] == "pro"
    assert (await accord(choisi, fil, carte)).json()["status"] == "executed"
    assert await evenements() == [("pro", "Visite")]


async def test_le_document_ne_peut_pas_partir_vers_le_defaut_distant(db_session):
    from tests.test_093_ecriture_apres_document import _carte
    from tests.test_093_ecriture_apres_document import accord as autoriser

    autoriser()
    wt.poser_ecran(calendar_id="local")
    db_session.add_all([Calendar(id="local", summary="Perso"), Calendar(id="pro", summary="Équipe", provider="caldav"),
                        Preference(key="agenda_par_defaut", category="calendar", value=json.dumps("pro"))])
    await db_session.commit()
    cartes, texte, _ = await _carte(db_session, OUTIL, VISITE)
    assert not cartes and "agenda connecté" in texte


async def test_le_rdv_sans_modele_retrouve_sa_destination(choisi):
    from app.services.slash_commands import _prepare_rdv

    wt.poser_ecran(calendar_id="local")
    async with get_session_context() as session:
        preparation = await _prepare_rdv(f"Visite date={VISITE['start']}", session)
    carte = preparation.confirmation
    assert carte["arguments"]["_confirmation_destination"]["calendar_name"] == "Équipe"
    assert (await accord(choisi, None, carte)).json()["status"] == "executed"
    assert await evenements() == [("pro", "Visite")]


async def test_une_commande_sans_destination_ne_pose_pas_de_carte(deux):
    from app.services.slash_commands import _prepare_rdv

    async with get_session_context() as session:
        preparation = await _prepare_rdv(f"Visite date={VISITE['start']}", session)
    assert preparation.confirmation is None
    assert "agenda" in preparation.content and not await evenements()


async def test_compte_gmail_sans_agenda_synchronise(client, monkeypatch):
    await ranger(EmailAccount(id="g", email="g@exemple.test", provider="gmail"))
    double = SimpleNamespace(create_event=AsyncMock(side_effect=lambda demande: demande))
    fabrique = AsyncMock(return_value="fictif")
    monkeypatch.setattr("app.routers.email.ensure_valid_access_token", fabrique)
    monkeypatch.setattr("app.services.calendar.google_provider.GoogleCalendarProvider", lambda **kwargs: double)
    fil, carte = await proposer(client, monkeypatch)
    assert carte["arguments"]["_confirmation_destination"]["account"] == "g@exemple.test"
    fabrique.assert_not_called()
    double.create_event.assert_not_called()
    assert "Calendrier principal" in (await accord(client, fil, carte)).json()["result"]
    double.create_event.assert_awaited_once()
    assert double.create_event.await_args.args[0].calendar_id == "primary"


async def test_premiere_carte_ne_bascule_pas_sur_un_agenda_apparu_depuis(client, monkeypatch):
    fil, carte = await proposer(client, monkeypatch)
    assert carte["arguments"]["_confirmation_destination"]["will_create_calendar"]
    await ranger(Calendar(id="seul", summary="Famille"))
    assert (await accord(client, fil, carte)).json()["status"] == "refused"
    assert not await evenements()


@pytest.mark.parametrize("modification", ["compte", "adresse", "distant", "defaut"])
async def test_destination_reverifiee_apres_connexion(choisi, monkeypatch, modification):
    await ranger(EmailAccount(id="boite", email="un@exemple.test", provider="microsoft"),
                 EmailAccount(id="autre", email="deux@exemple.test", provider="microsoft"))
    async with get_session_context() as session:
        agenda = await session.get(Calendar, "pro")
        agenda.provider, agenda.account_id, agenda.remote_id = "microsoft", "boite", "premier"
    fil, carte = await proposer(choisi, monkeypatch)
    double = SimpleNamespace(create_event=AsyncMock())

    async def ouvrir(agenda, session):
        async with get_session_context() as autre:
            if modification == "compte":
                (await autre.get(Calendar, "pro")).account_id = "autre"
            elif modification == "adresse":
                (await autre.get(EmailAccount, "boite")).email = "trois@exemple.test"
            elif modification == "distant":
                (await autre.get(Calendar, "pro")).remote_id = "second"
            else:
                choix = (await autre.execute(select(Preference).where(Preference.key == "agenda_par_defaut"))).scalar_one()
                choix.value = json.dumps("local")
        return double, "premier", None

    monkeypatch.setattr(wt, "_provider_depuis_calendrier", ouvrir)
    retour = (await accord(choisi, fil, carte)).json()
    assert retour["status"] == "refused" and "nouvelle carte" in retour["result"]
    double.create_event.assert_not_called()


async def test_apres_document_la_destination_controlee_est_celle_de_la_carte(db_session, monkeypatch):
    from tests.test_093_ecriture_apres_document import _carte
    from tests.test_093_ecriture_apres_document import accord as autoriser

    autoriser()
    db_session.add_all([Calendar(id="local", summary="Perso"), Calendar(id="pro", summary="Équipe", provider="caldav"),
                        Preference(key="agenda_par_defaut", category="calendar", value=json.dumps("local"))])
    await db_session.commit()
    choisir = wt.get_calendar_confirmation_destination
    premiere = await choisir(db_session)
    distante = await choisir(db_session, "pro")
    monkeypatch.setattr(wt, "get_calendar_confirmation_destination", AsyncMock(side_effect=[premiere, distante]))
    cartes, _, _ = await _carte(db_session, OUTIL, VISITE)
    assert len(cartes) == 1
    assert cartes[0]["arguments"]["_confirmation_destination"] == premiere


async def test_apres_document_une_carte_distante_n_appelle_pas_le_fournisseur(db_session, monkeypatch):
    db_session.add(Calendar(id="agenda", summary="Chantiers", provider="caldav", remote_id="autre"))
    await db_session.commit()
    destination = await wt.get_calendar_confirmation_destination(db_session)
    connexion = AsyncMock(side_effect=AssertionError("aucune connexion"))
    monkeypatch.setattr(wt, "_provider_depuis_calendrier", connexion)
    retour = await wt._create_calendar_event(
        {**VISITE, "_provenance_documents": "documents", "_confirmation_destination": destination}, db_session)
    connexion.assert_not_called()
    assert "Aucun rendez-vous" in retour


@pytest.mark.parametrize(("nom", "type_agenda"), [("Surprise", "caldav"), ("Mon calendrier", "local")])
async def test_aucun_basculement_au_moment_de_creer_le_premier_agenda(db_session, monkeypatch, nom, type_agenda):
    destination = await wt.get_calendar_confirmation_destination(db_session)
    assert destination["will_create_calendar"]
    resoudre = wt._resoudre_calendrier

    async def concurrente(*args, **kwargs):
        reponse = await resoudre(*args, **kwargs)
        if reponse[1] and reponse[1].startswith(wt.AUCUN_AGENDA):
            db_session.add(Calendar(id="autre", summary=nom, provider=type_agenda))
            await db_session.flush()
        return reponse

    monkeypatch.setattr(wt, "_resoudre_calendrier", concurrente)
    connexion = AsyncMock(side_effect=AssertionError("aucune connexion distante"))
    monkeypatch.setattr(wt, "_provider_depuis_calendrier", connexion)
    resultat = await wt._create_calendar_event({**VISITE, "_confirmation_destination": destination}, db_session)
    connexion.assert_not_called()
    assert "nouvelle carte" in resultat


async def test_la_carte_de_changement_nomme_aussi_le_defaut_affiche(choisi, monkeypatch):
    from tests.test_093_changer_depuis_la_conversation import confirmer, preparer

    fil, carte = await proposer(choisi, monkeypatch)
    assert (await accord(choisi, fil, carte)).json()["status"] == "executed"
    wt.poser_ecran(calendar_id="pro")
    changement = await preparer(quoi="rendez_vous", geste="annuler", cible="Visite")
    assert "Agenda par défaut" in changement["a_savoir"] and "Équipe" in changement["a_savoir"]
    async with get_session_context() as session:
        (await session.get(Calendar, "pro")).summary = "Autre équipe"
    assert not (await confirmer(changement))["success"]
    assert await evenements() == [("pro", "Visite")]


@pytest.mark.parametrize("fournisseur", ["caldav", "microsoft"])
async def test_la_recherche_du_rendez_vous_du_fil_transmet_la_reference_du_fournisseur(choisi, monkeypatch, fournisseur):
    from app.services.calendar.base_provider import CalendarEventDTO

    from tests.test_093_changer_depuis_la_conversation import preparer

    if fournisseur == "microsoft":
        await ranger(EmailAccount(id="boite", email="un@exemple.test", provider="microsoft"))
    async with get_session_context() as session:
        agenda = await session.get(Calendar, "pro")
        agenda.provider, agenda.remote_id = fournisseur, "cible-distante"
        if fournisseur == "microsoft":
            agenda.account_id = "boite"
    rdv = rendez_vous("Livraison")
    dto = CalendarEventDTO(id="ev", calendar_id="cible-distante", summary="Livraison",
                           start=rdv.start_datetime, end=rdv.end_datetime)
    double = SimpleNamespace(list_events=AsyncMock(return_value=([dto], None)))
    connexion = AsyncMock(return_value=(double, "cible-distante", None))
    monkeypatch.setattr(wt, "_provider_depuis_calendrier", connexion)
    wt.poser_ecran(calendar_id="pro")
    carte = await preparer(quoi="rendez_vous", geste="annuler", cible="Livraison")
    assert double.list_events.await_args.kwargs["calendar_id"] == "cible-distante"
    assert "Équipe" in carte["a_savoir"] and carte["_cible"]["agenda"] == "pro"
    assert "cible-distante" not in str(carte)


async def test_nom_de_l_agenda_dans_un_titre_et_non_une_destination(choisi):
    async with get_session_context() as session:
        for demande in ("Mets dans mon agenda jeudi une visite perso", "Ajoute une visite dans mon agenda à 9 h"):
            assert not await wt.agenda_a_demander(session, [demande])
            assert (await wt.get_calendar_confirmation_destination(session))["calendar_id"] == "pro"


async def test_changement_de_compte_principal_sans_synchro(client, monkeypatch):
    await ranger(EmailAccount(id="g", email="g@exemple.test", provider="gmail"))
    fil, carte = await proposer(client, monkeypatch)
    async with get_session_context() as session:
        (await session.get(EmailAccount, "g")).provider = "imap"
        (await session.get(EmailAccount, "g")).email = "ancien@exemple.test"
    await ranger(EmailAccount(id="nouveau", email="g@exemple.test", provider="gmail"))
    ouverture = AsyncMock(side_effect=AssertionError("autre compte"))
    monkeypatch.setattr("app.routers.email.ensure_valid_access_token", ouverture)
    assert (await accord(client, fil, carte)).json()["status"] == "refused"
    ouverture.assert_not_called()
