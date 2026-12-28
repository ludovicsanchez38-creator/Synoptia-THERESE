"""j-courrier-012. Décaler un jour ou toute la série, du fil jusqu’à la relecture."""

import json
from datetime import UTC, datetime, time, timedelta

import pytest
from app.models.database import get_session_context
from app.models.entities import Calendar, CalendarEvent
from app.services import changements, workspace_tools
from app.services.calendar.local_provider import LocalCalendarProvider
from app.services.civil_time import PARIS
from sqlmodel import select

from tests.test_092_relance_annoncee_sans_outil import _jouer, flux_texte
from tests.test_093_changer_depuis_la_conversation import (
    JEUDI,
    OUTIL,
    confirmer,
    outils,
    preparer,
    ranger,
    relire,
    rendez_vous,
)

LUNDI = JEUDI + timedelta(days=4)
DEBUT = LUNDI - timedelta(days=28)
REGLE = "RRULE:FREQ=WEEKLY;COUNT=8;BYDAY=MO"
DEMANDE = dict(quoi="rendez_vous", geste="modifier", cible="Réunion d’équipe", moment_actuel=str(LUNDI), heure="11:00")


def reunion(**ajouts):
    return rendez_vous("Réunion d’équipe", DEBUT, 9, recurrence=json.dumps([REGLE]), **ajouts)


@pytest.fixture
async def agenda(client, poste_a_paris):
    workspace_tools.poser_ecran()
    await ranger(Calendar(id="local", summary="Atelier"), reunion(reminders="[10]", location="Dépôt"))
    return client


async def dates():
    async with get_session_context() as session:
        evenements, suite = await LocalCalendarProvider(session).list_events(
            "local", datetime.combine(DEBUT, time.min), datetime.combine(LUNDI + timedelta(days=30), time.min),
            expand_recurring=True,
        )
        assert not suite
        return [(e.start, e.end, e.location, e.reminders) for e in evenements]


def attendues(portee=None, decalage=timedelta(hours=2)):
    avant = [datetime.combine(DEBUT + timedelta(weeks=i), time(9)) for i in range(8)]
    apres = [d + decalage if portee == "serie" or (portee == "jour" and d.date() == LUNDI) else d for d in avant]
    return [(d, d + timedelta(hours=1), "Dépôt", [10]) for d in apres]


@pytest.mark.parametrize("portee", ["jour", "serie", None])
async def test_un_choix_sur_la_carte_du_fil_et_un_seul_accord(agenda, monkeypatch, portee):
    _, cartes, _ = await _jouer(agenda, monkeypatch, "Décale la réunion d’équipe du lundi à 11 h", [
        outils((OUTIL, dict(DEMANDE, portee_rendez_vous="serie"))), flux_texte("Vérifie le changement.")])
    assert set(cartes) == {OUTIL}
    fil, carte = cartes[OUTIL]["conversation_id"], cartes[OUTIL]["confirmation"]
    contenu = carte["arguments"]
    assert "lundi" in contenu["avant"] and "11\u00a0h" in contenu["apres"]
    assert "Atelier" in contenu["a_savoir"] and "série" in contenu["_choix_serie"]["ensemble"]
    assert not {"_cible", "_valeurs", "portee_rendez_vous"} & contenu.keys()
    attente = await agenda.get(f"/api/chat/conversations/{fil}/confirmations")
    assert attente.json()["confirmations"] == [carte]
    accord = dict(confirmation_id=carte["confirmation_id"], approved=True, conversation_id=fil)
    url = "/api/chat/confirm-tool"
    for extra in ({}, {"portee_rendez_vous": "toutes"}, {"accord_tache": True}):
        assert (await agenda.post(url, json={**accord, **extra})).status_code == 422
    assert await dates() == attendues()
    retour = await agenda.post(url, json={**accord, "approved": bool(portee), "portee_rendez_vous": portee})
    assert retour.status_code == 200
    if portee:
        assert ("toute la série" if portee == "serie" else "ce jour seulement") in retour.json()["result"].lower()
    else:
        assert retour.json()["status"] == "cancelled"
    assert (await agenda.post(url, json=accord)).status_code == 404
    assert await dates() == attendues(portee)


@pytest.mark.parametrize("portee", ["jour", "serie"])
async def test_de_lundi_a_mardi_sans_perdre_les_premiers_lundis(agenda, portee):
    carte = await preparer(**{**DEMANDE, "date": str(LUNDI + timedelta(days=1)), "heure": None})
    assert "mardi" in carte["apres"]
    assert not (await confirmer(carte))["success"]
    assert await dates() == attendues()
    recu = await confirmer({**carte, "_portee_rendez_vous": portee})
    assert recu["success"], recu
    assert await dates() == attendues(portee, timedelta(days=1))
    assert not (await confirmer({**carte, "_portee_rendez_vous": portee}))["success"]


@pytest.mark.parametrize("champ,valeur", [
    ("summary", "Autre réunion"), ("location", "Ailleurs"), ("recurrence", None),
    ("attendees", '["autre@exemple.test"]'), ("recurrence", '["RRULE:FREQ=WEEKLY;COUNT=9"]'),
])
async def test_serie_changee_depuis_la_carte(agenda, champ, valeur):
    carte = await preparer(**DEMANDE)
    async with get_session_context() as session:
        setattr(await session.get(CalendarEvent, reunion().id), champ, valeur)
        await session.commit()
    assert not (await confirmer({**carte, "_portee_rendez_vous": "jour"}))["success"]
    async with get_session_context() as session:
        lignes = (await session.execute(select(CalendarEvent))).scalars().all()
        assert len(lignes) == 1 and getattr(lignes[0], champ) == valeur


async def test_le_meme_nom_dans_deux_series_demande_laquelle(agenda):
    await ranger(rendez_vous("Réunion d’équipe", DEBUT, 14, recurrence=json.dumps([REGLE])))
    with pytest.raises(changements.Refus, match="Plusieurs"):
        await preparer(**DEMANDE)
    carte = await preparer(**{**DEMANDE, "moment_actuel": f"{LUNDI}T14:00"})
    assert "14\u00a0h" in carte["avant"]


async def test_identifiant_local_avec_jour_precis_et_jour_exclu(agenda):
    carte = await preparer(**{**DEMANDE, "cible": reunion().id})
    assert (await confirmer({**carte, "_portee_rendez_vous": "jour"}))["success"]
    with pytest.raises(changements.Refus, match="Aucun rendez-vous"):
        await preparer(**{**DEMANDE, "cible": reunion().id})
    assert await dates() == attendues("jour")


async def test_la_lecture_signale_la_serie_et_rend_le_bon_creneau(agenda):
    async with get_session_context() as session:
        programme = await workspace_tools._agenda_de_la_periode({"time_min": str(LUNDI), "days": 1}, session)
    assert "série" in programme and "09:00-10:00" in programme


async def test_annuler_une_seance_ne_supprime_jamais_la_serie(agenda):
    """28/12/2026 : le refus envoyait dans « l'agenda d'origine », qu'un agenda local n'a pas. La carte dit ce jour seulement."""
    demande = {champ: valeur for champ, valeur in DEMANDE.items() if champ != "heure"}
    carte = await preparer(**{**demande, "geste": "annuler"})
    assert await dates() == attendues(), "rien ne s'écrit avant l'accord"
    assert carte["apres"] == "supprimé pour ce jour seulement" and "les autres dates restent" in carte["a_savoir"] and "_choix_serie" not in carte
    recu = await confirmer(carte)
    assert recu["success"] and "ce jour seulement" in recu["message"]
    assert await dates() == [d for d in attendues() if d[0].date() != LUNDI]
    # La même carte ne sert pas deux fois, et la séance suivante se retire à son tour.
    assert not (await confirmer(carte))["success"]
    suivante = await preparer(**{**demande, "geste": "annuler", "moment_actuel": str(LUNDI + timedelta(days=7))})
    assert (await confirmer(suivante))["success"] and len(await dates()) == 6


async def test_un_agenda_connecte_garde_ses_suppressions_de_serie(agenda, monkeypatch):
    """Google, Outlook ou iCloud ont un agenda d'origine : on y renvoie toujours."""
    monkeypatch.setattr("app.services.calendar.local_provider.LocalCalendarProvider", type("Ailleurs", (), {}))
    with pytest.raises(changements.Refus):
        await preparer(**{**DEMANDE, "geste": "annuler"})
    assert await dates() == attendues()


async def test_le_deplacement_de_serie_reste_mural_a_paris(client, monkeypatch):
    from app.services import civil_time

    def au_poste(instant):
        from zoneinfo import ZoneInfo
        zone = ZoneInfo("Indian/Reunion")
        return instant.astimezone(zone) if instant.tzinfo else instant.replace(tzinfo=zone)

    monkeypatch.setattr(civil_time, "a_l_heure_du_poste", au_poste)
    await ranger(Calendar(id="local", summary="Atelier"), reunion(location="Dépôt", reminders="[10]"))
    poste = au_poste(datetime.combine(LUNDI, time(9), PARIS))
    carte = await preparer(**{**DEMANDE, "moment_actuel": poste.strftime("%Y-%m-%dT%H:%M"), "heure": f"{poste.hour+2:02}:00"})
    assert (await confirmer({**carte, "_portee_rendez_vous": "serie"}))["success"]
    assert await dates() == attendues("serie")
    assert (await relire(CalendarEvent, reunion().id)).start_datetime == datetime.combine(DEBUT, time(11))


async def test_toute_la_serie_apres_un_jour_seul_ne_retablit_pas_le_creneau_exclu(agenda):
    carte = await preparer(**DEMANDE)
    assert (await confirmer({**carte, "_portee_rendez_vous": "jour"}))["success"]
    autre = await preparer(**{**DEMANDE, "moment_actuel": str(LUNDI + timedelta(weeks=1)), "heure": "14:00"})
    assert "série" in autre["_choix_serie"]["ensemble"] and "séparément" in autre["_choix_serie"]["ensemble"]
    assert (await confirmer({**autre, "_portee_rendez_vous": "serie"}))["success"]
    attendu = attendues("serie", timedelta(hours=5))
    attendu[4] = attendues("jour")[4]
    assert await dates() == attendu


@pytest.mark.parametrize("portee", ["serie", "jour"])
async def test_les_journees_entieres_gardent_les_deux_jours(agenda, portee):
    await ranger(CalendarEvent(id="salon", calendar_id="local", summary="Salon des métiers", all_day=True,
                               start_date=str(DEBUT), end_date=str(DEBUT + timedelta(days=1)), recurrence=json.dumps([REGLE])))
    carte = await preparer(quoi="rendez_vous", geste="modifier", cible="Salon des métiers", moment_actuel=str(LUNDI),
                           date=str(LUNDI + timedelta(days=1)))
    assert (await confirmer({**carte, "_portee_rendez_vous": portee}))["success"]
    async with get_session_context() as session:
        evts, _ = await LocalCalendarProvider(session).list_events(
            "local", datetime.combine(DEBUT, time.min), datetime.combine(LUNDI + timedelta(days=30), time.min),
            expand_recurring=True,
        )
        salons = [(e.start, e.end) for e in evts if e.summary == "Salon des métiers"]
        attendus = attendues(portee, timedelta(days=1))
        assert salons == [(d.date(), d.date() + timedelta(days=1)) for d, *_ in attendus]


async def test_la_serie_et_le_creneau_libre_restent_dans_le_dossier(agenda):
    from app.models.entities import Conversation, Project

    await ranger(Project(id="ici", name="Atelier"), Project(id="ailleurs", name="Autres commandes"))
    await ranger(Conversation(id="fil", memory_scope="project", project_id="ici"),
                 rendez_vous("Confidentiel", LUNDI, 11, project_id="ailleurs"))
    async with get_session_context() as session:
        (await session.get(CalendarEvent, reunion().id)).project_id = "ici"
        await session.commit()
        carte = await changements.preparer(DEMANDE, session, "fil")
        assert "Confidentiel" not in str(carte)
    assert (await confirmer({**carte, "_portee_rendez_vous": "jour"}))["success"]
    async with get_session_context() as session:
        assert len((await session.execute(select(CalendarEvent).where(CalendarEvent.project_id == "ici"))).scalars().all()) == 2


async def test_la_carte_isolee_ne_devient_pas_une_autorisation_de_changer_la_serie(agenda):
    identifiant, = await ranger(rendez_vous("Banque", LUNDI))
    carte = await preparer(**{**DEMANDE, "cible": "Banque"})
    async with get_session_context() as session:
        (await session.get(CalendarEvent, identifiant)).recurrence = json.dumps([REGLE])
        await session.commit()
    assert not (await confirmer(carte))["success"]
    assert (await relire(CalendarEvent, identifiant)).start_datetime.hour == 17


async def test_une_reunion_par_jour_sans_date_propose_la_prochaine(agenda):
    await ranger(rendez_vous("Brief quotidien", JEUDI, 15, recurrence=json.dumps(["RRULE:FREQ=DAILY"])))
    carte = await preparer(quoi="rendez_vous", geste="modifier", cible="Brief quotidien", heure="16:00")
    assert carte["_cible"]["debut"].startswith(str(JEUDI))
    assert carte["_choix_serie"]["ensemble"]


async def test_la_carte_ne_suit_pas_un_fil_qui_change_de_dossier(agenda):
    from app.models.entities import Conversation, Project

    await ranger(Project(id="ici", name="Atelier"), Project(id="ailleurs", name="Autres commandes"))
    await ranger(Conversation(id="fil", memory_scope="project", project_id="ici"))
    async with get_session_context() as session:
        (await session.get(CalendarEvent, reunion().id)).project_id = "ici"
        await session.commit()
        carte = await changements.preparer(DEMANDE, session, "fil")
        (await session.get(Conversation, "fil")).project_id = "ailleurs"
        await session.commit()
    assert not (await confirmer({**carte, "_portee_rendez_vous": "serie"}))["success"]
    assert await dates() == attendues()


async def test_un_lundi_lu_avant_le_changement_d_heure_garde_les_seances_d_ete(agenda):
    premier = LUNDI.replace(month=3, day=1)
    premier += timedelta(days=(-premier.weekday()) % 7)
    ete = premier + timedelta(weeks=6)
    dernier = premier + timedelta(weeks=7)
    fin = datetime.combine(dernier, time(9), PARIS).astimezone(UTC)
    regle = f"RRULE:FREQ=WEEKLY;BYDAY=MO;UNTIL={fin:%Y%m%dT%H%M%SZ}"
    await ranger(rendez_vous("Pose", premier, 9, recurrence=json.dumps([regle])))
    carte = await preparer(**{**DEMANDE, "cible": "Pose", "moment_actuel": str(ete)})
    assert (await confirmer({**carte, "_portee_rendez_vous": "serie"}))["success"]
    async with get_session_context() as session:
        evts, _ = await LocalCalendarProvider(session).list_events(
            "local", datetime.combine(premier, time.min), datetime.combine(dernier + timedelta(days=8), time.min),
            expand_recurring=True,
        )
    assert [e.start for e in evts if e.summary == "Pose"] == [datetime.combine(premier + timedelta(weeks=i), time(11)) for i in range(8)]
