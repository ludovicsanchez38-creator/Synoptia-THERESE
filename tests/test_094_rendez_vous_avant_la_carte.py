"""Ce qui se dit avant le oui, et ce que la carte promettait sans le faire.

Relecture du 28/12/2026. Une répétition demandée était ignorée : une carte, un seul rendez-vous, et une réponse qui parlait de tous les
lundis. « Le 5 janvier », dit fin décembre et écrit avec l'année en cours, partait un an en arrière. Le créneau déjà pris ne se disait
qu'une fois le rendez-vous posé. L'échéance d'une tâche écrite en UTC se lisait à une heure et s'enregistrait à une autre."""
import json
from datetime import date, datetime, time, timedelta

import pytest
from app.models.database import get_session_context
from app.models.entities import Calendar, CalendarEvent, Programmation, Task
from app.services.workspace_tools import CREATE_CALENDAR_EVENT_TOOL, normaliser_arguments_agenda
from sqlmodel import select

from tests.test_093_changer_depuis_la_conversation import outils, ranger
from tests.test_094_cartes_voisines import demander
from tests.test_094_pdf_au_mail import accord

DEMAIN = date.today() + timedelta(days=1)


@pytest.fixture
async def agenda(client, poste_a_paris):
    await ranger(Calendar(id="local", summary="Mon calendrier", provider="local", timezone="Europe/Paris"))
    return client


def rdv(jour=DEMAIN, debut="10:00", fin="11:00", **plus):
    return "create_calendar_event", {"summary": "Yoga", "start": f"{jour}T{debut}:00", "end": f"{jour}T{fin}:00", **plus}


async def en_base(classe=CalendarEvent):
    async with get_session_context() as session:
        return (await session.execute(select(classe))).scalars().all()


@pytest.mark.parametrize("champ", [{"recurrence": ["RRULE:FREQ=WEEKLY;BYDAY=MO"]}, {"recurrence": "chaque lundi"}, {"reminders": [30]}, {"duration": 90}, {"timezone": "America/New_York"}])
async def test_un_champ_que_l_agenda_ne_porte_pas_se_nomme(agenda, monkeypatch, champ):
    _, cartes, _, appels = await demander(agenda, monkeypatch, "Mets le yoga, chaque semaine", outils(rdv(**champ)))
    lu = appels[1]["messages"][-1]["content"]
    assert not cartes and next(iter(champ)) in lu and "ne se répète pas" in lu


@pytest.mark.parametrize("champ", [{"timezone": "Europe/Paris"}, {"timezone": "UTC"}, {"all_day": False}, {"recurrence": []}, {"reminders": None}, {"calendar_id": "primary"}, {"all_day": True}])
async def test_un_champ_sans_effet_ne_perd_pas_la_carte(agenda, monkeypatch, champ):
    """Une heure donnée l'emporte sur « toute la journée »."""
    fil, (carte,), _, _ = await demander(agenda, monkeypatch, "Mets le yoga", outils(rdv(**champ)))
    assert "timezone" not in carte["arguments"] and "Événement créé" in (await accord(agenda, fil, carte)).json()["result"]
    pose, = await en_base()
    assert pose.start_datetime == datetime.combine(DEMAIN, time(10)) and not pose.all_day


def test_la_description_dit_qu_un_rendez_vous_ne_se_repete_pas():
    assert "aucun ne se répète" in CREATE_CALENDAR_EVENT_TOOL["function"]["description"]


@pytest.mark.parametrize(("debut", "fin", "plus", "dernier"), [
    ("2027-01-11", "2027-01-15", {}, "2027-01-15"), ("2027-01-11", "2027-01-15", {"all_day": True}, "2027-01-15"),
    ("2027-01-11", "", {"all_day": True}, "2027-01-11"), ("2027-01-11T00:00:00", "2027-01-15T23:59:59", {}, "2027-01-15"),
    ("2027-01-11T00:00:00", "2027-01-16T00:00:00", {}, "2027-01-15"), ("2027-01-11T00:00:00", "2027-01-16T00:00:00", {"all_day": True}, "2027-01-15"),
])
async def test_un_dernier_jour_ecrit_sans_heure_est_compris(agenda, monkeypatch, debut, fin, plus, dernier):
    """« Toute la semaine du 11 », que le modèle écrit du 11 au 15, s'arrêtait au jeudi 14."""
    fil, (carte,), _, appels = await demander(agenda, monkeypatch, "Je suis en congés, bloque mon agenda", outils(
        ("create_calendar_event", {"summary": "Congés", "start": debut, "end": fin, **plus})))
    (await accord(agenda, fil, carte)).json()
    pose, = await en_base()
    assert (pose.all_day, pose.start_date, pose.end_date) == (True, "2027-01-11", dernier)
    if fin:
        assert "du lundi 11 janvier" in appels[1]["messages"][-1]["content"] and "vendredi 15 janvier" in appels[1]["messages"][-1]["content"]


async def test_l_annee_oubliee_revient_au_modele(agenda, monkeypatch):
    loin = date.today() - timedelta(days=350)
    _, cartes, _, appels = await demander(agenda, monkeypatch, "Mets le yoga", outils(rdv(loin)))
    assert not cartes and "vérifie l’année" in appels[1]["messages"][-1]["content"]
    _, cartes, _, appels = await demander(agenda, monkeypatch, "Note la tâche", outils(("create_task", {"title": "Livrer", "due_date": loin.isoformat()})))
    assert not cartes and "vérifie l’année" in appels[1]["messages"][-1]["content"]


async def test_la_visite_d_hier_se_note_et_la_carte_le_dit(agenda, monkeypatch):
    fil, (carte,), _, appels = await demander(agenda, monkeypatch, "J'ai vu Zoé hier à 10 h, note-le", outils(rdv(date.today() - timedelta(days=1))))
    assert carte["arguments"]["a_savoir"] == "Cette date est déjà passée." and "déjà passée" in appels[1]["messages"][-1]["content"]
    assert "Événement créé" in (await accord(agenda, fil, carte)).json()["result"]


async def test_le_creneau_deja_pris_se_lit_avant_le_oui(agenda, monkeypatch):
    await ranger(CalendarEvent(id="d", calendar_id="local", summary="Dentiste", start_datetime=datetime.combine(DEMAIN, time(10, 30)), end_datetime=datetime.combine(DEMAIN, time(11))),
                 CalendarEvent(id="s", calendar_id="local", summary="Livraison du bois", start_datetime=datetime.combine(DEMAIN - timedelta(days=14), time(10)),
                               end_datetime=datetime.combine(DEMAIN - timedelta(days=14), time(12)), recurrence=json.dumps(["RRULE:FREQ=WEEKLY"])))
    _, (carte,), _, appels = await demander(agenda, monkeypatch, "Mets le yoga demain à 10 h", outils(rdv()))
    assert carte["arguments"]["a_savoir"] == "À ce moment, ton agenda a déjà : « Livraison du bois », « Dentiste »."
    lu = appels[1]["messages"][-1]["content"]
    assert "Dentiste" in lu and "10\u00a0h à 11\u00a0h" in lu
    _, (libre,), _, _ = await demander(agenda, monkeypatch, "Mets le yoga demain à 12 h", outils(rdv(debut="12:00", fin="13:00")))
    assert "a_savoir" not in libre["arguments"]


@pytest.mark.parametrize("ecrite", ["2027-07-05T14:00:00Z", "2027-07-05T14:00:00+02:00", "2027-07-05T14:00:00+01:00", "2027-07-05T14:00:00", "2027-07-05T23:59:59Z", "2027-07-05T00:00:00Z", "2027-07-05"])
async def test_la_tache_s_enregistre_a_l_heure_de_la_carte(agenda, monkeypatch, ecrite):
    """La carte lisait le décalage, la base non : une heure ou deux d'écart, et le lendemain pour une fin de journée."""
    fil, (carte,), _, _ = await demander(agenda, monkeypatch, "Note de livrer le portail le 5 juillet 2027", outils(("create_task", {"title": "Livrer", "due_date": ecrite})))
    (await accord(agenda, fil, carte)).json()
    tache, = await en_base(Task)
    assert tache.due_date == datetime.fromisoformat(ecrite).replace(tzinfo=None) == datetime.fromisoformat(carte["arguments"]["due_date"])


@pytest.mark.parametrize("quoi", ["rendez_vous", "rappel", "tache"])
@pytest.mark.parametrize(("champs", "heure"), [
    ({"date": "2027-03-09T14:30:00"}, "14:30"), ({"date": "2027-03-09T14:30"}, "14:30"), ({"date": "2027-03-09 14:30", "heure": ""}, "14:30"),
    ({"date": "2027-03-09T14:30:00+01:00"}, "14:30"), ({"date": "2027-03-09T14:30:00", "heure": "16:00"}, "16:00"),
    ({"date": "2027-03-09T00:00:00"}, "09:00"), ({"date": "2027-03-09"}, "09:00"),
])
async def test_l_heure_ecrite_dans_la_date_n_est_pas_perdue(agenda, quoi, champs, heure):
    """« Décale Zoé à mardi 14 h 30 », écrit dans le seul champ date : la carte gardait l'ancienne heure, sans un mot."""
    from tests.test_093_changer_depuis_la_conversation import confirmer, preparer

    neuf_heures = datetime(2027, 3, 1, 9)
    await ranger(CalendarEvent(id="z", calendar_id="local", summary="Zoé Vidal", start_datetime=neuf_heures, end_datetime=neuf_heures + timedelta(hours=1)),
                 Programmation(id="z", genre="rappel", texte="Appeler Zoé Vidal", heure="09:00", le="2027-03-01", derniere_echeance=""),
                 Task(id="z", title="Livrer Zoé Vidal", due_date=neuf_heures))
    assert (await confirmer(await preparer(quoi=quoi, geste="modifier", cible="Zoé Vidal", **champs)))["success"]
    if quoi == "rappel":
        pose, = await en_base(Programmation)
        assert (pose.le, pose.heure) == ("2027-03-09", heure)
    else:
        pose, = await en_base(CalendarEvent if quoi == "rendez_vous" else Task)
        assert (pose.start_datetime if quoi == "rendez_vous" else pose.due_date) == datetime.fromisoformat(f"2027-03-09T{heure}")


@pytest.mark.parametrize("champs", [
    {"date": f"{DEMAIN}T14:30:00"}, {"date": f"{DEMAIN}T14:30", "heure": None}, {"date": str(DEMAIN), "heure": "14:30:00"}, {"date": str(DEMAIN), "heure": "14:30", "jours": "", "destinataire": None},
])
async def test_un_rappel_ecrit_presque_juste(agenda, monkeypatch, champs):
    fil, (carte,), _, _ = await demander(agenda, monkeypatch, "Rappelle-moi ça demain", outils(("programmer", {"type": "rappel", "texte": "Appeler Karim", **champs})))
    assert (await accord(agenda, fil, carte)).json()["status"] == "executed"
    pose, = await en_base(Programmation)
    assert (pose.le, pose.heure) == (DEMAIN.isoformat(), "14:30")


async def test_une_tache_aux_champs_vides_garde_sa_carte(agenda, monkeypatch):
    fil, (carte,), _, _ = await demander(agenda, monkeypatch, "Note d'appeler Karim", outils(("create_task", {
        "title": "Appeler Karim", "due_date": "", "priority": "", "description": None, "contact_id": ""})))
    assert "Tâche créée" in (await accord(agenda, fil, carte)).json()["result"]


@pytest.mark.parametrize(("champs", "dits"), [
    ({"summary": "", "title": "Zoé"}, ("le titre (summary)", "title")), ({"start": "14:00", "end": "15:00", "date": "2027-01-05"}, ("AAAA-MM-JJTHH:MM:SS", "date")),
])
async def test_tout_ce_qui_manque_se_dit_d_un_coup(agenda, monkeypatch, champs, dits):
    _, cartes, _, appels = await demander(agenda, monkeypatch, "Mets Zoé", outils(rdv(**champs)))
    assert not cartes and all(mot in appels[1]["messages"][-1]["content"] for mot in dits)


async def test_un_appel_par_reponse_donne_une_carte_par_rendez_vous(agenda, monkeypatch):
    """« Zoé demain à 10 h et Paul à 14 h » : le second n'avait ni carte ni phrase. Le même appel redit n'en a toujours qu'une."""
    zoe, paul = rdv(), rdv(debut="14:00", fin="15:00")
    rappel = ("programmer", {"type": "rappel", "texte": "Appeler Karim", "date": DEMAIN.isoformat(), "heure": "09:00"})
    autre = ("programmer", {**rappel[1], "heure": "17:00"})
    fil, cartes, _, _ = await demander(agenda, monkeypatch, "Mets Zoé à 10 h, Paul à 14 h, et deux rappels", outils(zoe), outils(paul), outils(rappel), outils(autre))
    assert [c["tool_name"] for c in cartes] == ["create_calendar_event"] * 2 + ["programmer"] * 2
    for carte in cartes:
        assert (await accord(agenda, fil, carte)).json()["status"] == "executed"
    assert len(await en_base()) == 2 and len(await en_base(Programmation)) == 2


@pytest.mark.parametrize("ensemble", [True, False])
async def test_les_deux_premiers_rendez_vous_sans_aucun_agenda(client, poste_a_paris, monkeypatch, ensemble):
    """Le premier oui crée « Mon calendrier », annoncé par les deux cartes. Le second était refusé : « l'agenda a changé »."""
    zoe, paul = rdv(), rdv(debut="14:00", fin="15:00")
    fil, cartes, _, _ = await demander(client, monkeypatch, "Mets Zoé à 10 h et Paul à 14 h", *([outils(zoe, paul)] if ensemble else [outils(zoe), outils(paul)]))
    assert [c["arguments"]["_confirmation_destination"]["will_create_calendar"] for c in cartes] == [True, True]
    for carte in cartes:
        assert "Événement créé" in (await accord(client, fil, carte)).json()["result"]
    agenda_cree, = await en_base(Calendar)
    assert agenda_cree.summary == "Mon calendrier" and {e.calendar_id for e in await en_base()} == {agenda_cree.id} and len(await en_base()) == 2


@pytest.mark.parametrize("arrive", [{"summary": "Famille"}, {"summary": "Mon calendrier", "provider": "caldav"}])
async def test_un_autre_agenda_apparu_entre_temps_refait_la_carte(client, poste_a_paris, monkeypatch, arrive):
    fil, (carte,), _, _ = await demander(client, monkeypatch, "Mets le yoga", outils(rdv()))
    await ranger(Calendar(id="neuf", **arrive))
    assert (await accord(client, fil, carte)).json()["status"] == "refused" and not await en_base()


async def test_le_meme_rendez_vous_redit_n_a_qu_une_carte(agenda, monkeypatch):
    _, cartes, _, _ = await demander(agenda, monkeypatch, "Mets Zoé à 10 h", outils(rdv()), outils(rdv(summary="Rendez-vous yoga")), outils(rdv()))
    assert len(cartes) == 1


def test_normaliser_deux_fois_ne_bouge_rien():
    une = normaliser_arguments_agenda({"summary": "Congés", "start": "2027-01-11", "end": "2027-01-15", "all_day": True, "timezone": "Europe/Paris"})
    assert normaliser_arguments_agenda(une) == une


async def test_limite_des_rappels_avant_les_deux_cartes(agenda, monkeypatch):
    from tests.test_chat_tool_confirmation import _parse_chunks

    await ranger(*(Programmation(genre="rappel", heure="10:00", le=str(DEMAIN), texte=f"Client {n}",
                                 derniere_echeance="2026-01-01T10:00") for n in range(50)))
    fil, cartes, _, appels = await demander(agenda, monkeypatch, "Rappelle-moi ça demain", outils(
        ("programmer", {"type": "rappel", "texte": "Appeler Karim", "date": str(DEMAIN), "heure": "14:30"})))
    assert not cartes and "50 rappels" in appels[1]["messages"][-1]["content"]
    rep = await agenda.post("/api/chat/send", json={"message": "Rappelle-moi demain à 9 h d'appeler Karim", "stream": True})
    flux = _parse_chunks(rep.text.splitlines())
    assert not any(e.get("carte_locale") for e in flux)
    assert "50 rappels" in "".join(e["content"] for e in flux if e["type"] == "text")
