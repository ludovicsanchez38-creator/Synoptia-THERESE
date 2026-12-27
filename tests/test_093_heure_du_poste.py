"""0.93 : ce que THÉRÈSE écrit quand l'ordinateur n'est pas à l'heure de Paris.

L'agenda local range des heures de Paris. Créer un rendez-vous, poser un rappel et surveiller une
réponse suivent l'horloge de la personne. Déplacer un rendez-vous ne la suivait pas : à La Réunion,
« décale-le à 14 h » posait 17 h. La conversation suit désormais le poste de la création au déplacement."""

import json
import os
import time
from collections import defaultdict
from datetime import datetime, timedelta

import pytest
from app.models.database import get_session_context
from app.models.entities import CalendarEvent
from app.services import changements, civil_time, suivi_reponses
from app.services.civil_time import PARIS, poste_a_l_heure_de_paris
from app.services.workspace_tools import execute_workspace_tool, normaliser_arguments_agenda
from sqlmodel import select

REUNION, MARTINIQUE, NOUMEA = "Indian/Reunion", "America/Martinique", "Pacific/Noumea"


@pytest.fixture
def poste():
    if not hasattr(time, "tzset"):
        pytest.skip("le fuseau du processus ne se change pas sous Windows")
    avant = os.environ.get("TZ")

    def poser(nom):
        os.environ["TZ"] = nom
        time.tzset()

    yield poser
    if avant is None:
        os.environ.pop("TZ", None)
    else:
        os.environ["TZ"] = avant
    time.tzset()


async def _creer(debut="2027-01-14T10:00:00", fin="2027-01-14T11:00:00"):
    async with get_session_context() as session:
        recu = await execute_workspace_tool(
            "create_calendar_event", normaliser_arguments_agenda({"summary": "Dentiste", "start": debut, "end": fin}), session)
    assert "Dentiste" in recu
    return recu


async def _preparer(**arguments):
    async with get_session_context() as session:
        return await changements.preparer({"quoi": "rendez_vous", "cible": "dentiste", **arguments}, session, None, "global", None)


async def _a_l_horloge():
    async with get_session_context() as session:
        pose, = (await session.execute(select(CalendarEvent))).scalars().all()
    return pose.start_datetime.replace(tzinfo=PARIS).astimezone().strftime("%d/%m %H:%M")


@pytest.mark.parametrize("ailleurs", [REUNION, MARTINIQUE, NOUMEA, "UTC"])
@pytest.mark.parametrize("change,jour,heures", [
    ({"heure": "14:00"}, "14", "14:00-15:00"),
    ({"date": "2027-01-15"}, "15", "10:00-11:00"),
    ({"fin": "12:00"}, "14", "10:00-12:00"),
])
async def test_hors_de_paris_deplacer_un_rendez_vous_apres_accord(client, poste, ailleurs, change, jour, heures):
    poste(ailleurs)
    await _creer()
    carte = await _preparer(geste="modifier", **change)
    assert "jeudi 14 janvier, de 10\u00a0h à 11\u00a0h" in carte["avant"]
    assert f"{jour} janvier, de {heures[:2]}\u00a0h à {heures[6:8]}\u00a0h" in carte["apres"]
    assert await _a_l_horloge() == "14/01 10:00", "rien ne bouge avant l’accord"
    async with get_session_context() as session:
        recu = json.loads(await execute_workspace_tool(changements.OUTIL, carte, session))
        assert recu["success"] and carte["apres"] in recu["message"]
        lu = await execute_workspace_tool("list_calendar_events", {"time_min": "2027-01-14", "time_max": "2027-01-16"}, session)
    assert await _a_l_horloge() == f"{jour}/01 {heures[:5]}"
    assert f"{jour}/01/2027 {heures}" in lu


@pytest.mark.parametrize("ailleurs", [REUNION, MARTINIQUE, NOUMEA, "UTC"])
async def test_l_heure_du_recu_est_celle_du_poste(client, poste, ailleurs):
    poste(ailleurs)
    assert "le 14/01/2027 10:00" in await _creer()


@pytest.mark.parametrize("ailleurs", [REUNION, MARTINIQUE, NOUMEA, "UTC"])
async def test_le_modele_peut_redonner_l_heure_lue_parmi_deux_homonymes(client, poste, ailleurs):
    poste(ailleurs)
    await _creer()
    await _creer("2027-01-14T14:00", "2027-01-14T15:00")
    async with get_session_context() as session:
        lu = await execute_workspace_tool("list_calendar_events", {"time_min": "2027-01-14", "time_max": "2027-01-15"}, session)
    assert "jeudi 14/01/2027 10:00-11:00" in lu and "jeudi 14/01/2027 14:00-15:00" in lu
    carte = await _preparer(geste="modifier", moment_actuel="2027-01-14T10:00", heure="14:15")
    assert "10\u00a0h à 11\u00a0h" in carte["avant"] and "14\u00a0h\u00a015 à 15\u00a0h\u00a015" in carte["apres"]
    assert "ton agenda a déjà" in carte["a_savoir"]
    async with get_session_context() as session:
        assert json.loads(await execute_workspace_tool(changements.OUTIL, carte, session))["success"]
        poses = (await session.execute(select(CalendarEvent))).scalars().all()
    assert sorted(e.start_datetime.replace(tzinfo=PARIS).astimezone().strftime("%H:%M") for e in poses) == ["14:00", "14:15"]


async def test_le_rendez_vous_du_meme_nom_dit_le_jour_et_l_heure_du_poste(client, poste):
    poste(NOUMEA)
    await _creer("2027-01-14T00:30", "2027-01-14T01:30")
    recu = await _creer()
    assert "même nom" in recu and "jeudi 14 janvier, 0\u00a0h\u00a030" in recu


async def test_minuit_local_et_changement_de_saison_a_paris(client, poste):
    poste(REUNION)
    await _creer("2027-01-14T23:30", "2027-01-15T00:30")
    async with get_session_context() as session:
        lu = await execute_workspace_tool("list_calendar_events", {"time_min": "2027-01-14", "time_max": "2027-01-15"}, session)
    assert "jeudi 14/01/2027 23:30 jusqu'au vendredi 15/01/2027 00:30" in lu
    carte = await _preparer(geste="modifier", moment_actuel="2027-01-14T19:30Z", date="2027-07-14")
    assert "14 juillet à 23\u00a0h\u00a030 au jeudi 15 juillet à 0\u00a0h\u00a030" in carte["apres"]
    async with get_session_context() as session:
        assert json.loads(await execute_workspace_tool(changements.OUTIL, carte, session))["success"]
        pose, = (await session.execute(select(CalendarEvent))).scalars().all()
    assert (pose.start_datetime, pose.end_datetime) == (datetime(2027, 7, 14, 21, 30), datetime(2027, 7, 14, 22, 30))


async def test_la_carte_d_annulation_dit_la_bonne_heure(client, poste):
    poste(MARTINIQUE)
    await _creer("2027-01-14T21:00", "2027-01-14T22:00")
    carte = await _preparer(geste="annuler", moment_actuel="2027-01-14T21:00-04:00")
    assert "jeudi 14 janvier, de 21\u00a0h à 22\u00a0h" in carte["avant"]


@pytest.mark.parametrize("voisin", ["Europe/Paris", "Europe/Brussels", "Europe/Madrid"])
async def test_a_la_meme_heure_que_paris_le_geste_marche(client, poste, voisin):
    poste(voisin)
    await _creer()
    carte = await _preparer(geste="modifier", heure="14:00")
    async with get_session_context() as session:
        await execute_workspace_tool(changements.OUTIL, carte, session)
    assert "de 14" in carte["apres"] and await _a_l_horloge() == "14/01 14:00"


async def test_ailleurs_renommer_annuler_et_changer_des_conges_restent_possibles(client, poste):
    poste(REUNION)
    await _creer()
    assert "Détartrage" in (await _preparer(geste="modifier", titre="Détartrage"))["apres"]
    assert (await _preparer(geste="annuler"))["apres"] == "supprimé de ton agenda"
    await _creer("2027-02-08T00:00:00", "2027-02-13T00:00:00")
    async with get_session_context() as session:
        conges = (await session.execute(select(CalendarEvent).where(CalendarEvent.all_day))).scalar_one()
        carte = await changements.preparer(
            {"quoi": "rendez_vous", "geste": "modifier", "cible": conges.id, "fin": "2027-02-14"}, session, None, "global", None)
    assert "14 février" in carte["apres"]


@pytest.mark.parametrize("ailleurs", [REUNION, MARTINIQUE, NOUMEA])
async def test_un_rendez_vous_neuf_tombe_a_l_heure_dite(client, poste, ailleurs):
    poste(ailleurs)
    await _creer()
    assert await _a_l_horloge() == "14/01 10:00"


@pytest.mark.parametrize("ailleurs", [REUNION, MARTINIQUE, NOUMEA])
async def test_un_rappel_et_un_mail_suivi_vivent_a_l_horloge_de_la_personne(client, poste, monkeypatch, ailleurs):
    poste(ailleurs)
    maintenant = datetime.now()
    for ecart, attendu in ((timedelta(minutes=-20), 422), (timedelta(minutes=20), 200)):
        quand = maintenant + ecart
        rendu = await client.post("/api/programmations/rappels", json={
            "texte": "Commander les bouchons", "le": quand.date().isoformat(), "heure": quand.strftime("%H:%M")})
        assert rendu.status_code == attendu, (ailleurs, ecart, rendu.text)
    vues = []
    monkeypatch.setattr(suivi_reponses, "suivis_echus", lambda local: vues.append(local) or select(CalendarEvent).where(CalendarEvent.id == "aucun"))
    await suivi_reponses.verifier_les_echeances(ouvrir=lambda *a: None)
    assert vues and abs(vues[0].replace(tzinfo=None) - datetime.now()) < timedelta(minutes=1)


@pytest.mark.parametrize(("ailleurs", "heure"), [("Europe/Paris", "10"), (REUNION, "13"), (MARTINIQUE, "5"), (NOUMEA, "20")])
def test_le_point_du_matin_dit_l_heure_de_la_personne(poste, ailleurs, heure):
    """À La Réunion, un rendez-vous de 22 h y était annoncé à 19 h."""
    from datetime import date

    from app.services.point_du_jour import rubriques_du_jour

    poste(ailleurs)
    donnees = defaultdict(list, summary={}, events=[{
        "summary": "Dentiste", "location": None, "all_day": False, "start_datetime": "2027-01-14T10:00:00+01:00"}])
    assert f"{heure}\u00a0h : Dentiste" in rubriques_du_jour(donnees, date(2027, 1, 14))[0]


@pytest.mark.parametrize(("decalage", "attendu"), [("Europe/Brussels", True), (REUNION, False), ("UTC", False), ("Europe/London", False)])
def test_les_decalages_se_comparent_sans_changer_l_horloge(monkeypatch, decalage, attendu):
    """Joué aussi sous Windows."""
    from zoneinfo import ZoneInfo

    monkeypatch.setattr(civil_time, "a_l_heure_du_poste", lambda instant: instant.astimezone(ZoneInfo(decalage)))
    assert poste_a_l_heure_de_paris(datetime(2027, 1, 14, 10)) is attendu
    assert poste_a_l_heure_de_paris(datetime(2027, 7, 14, 10)) is attendu


async def test_en_conversation_l_heure_lue_designe_le_rendez_vous_jusqu_a_l_accord(client, poste, monkeypatch):
    from tests.test_092_relance_annoncee_sans_outil import _jouer, flux_texte
    from tests.test_093_changer_depuis_la_conversation import outils

    poste(REUNION)
    await _creer()
    nom = changements.OUTIL
    appels, cartes, _ = await _jouer(client, monkeypatch, "Décale mon rendez-vous chez le dentiste du 14 janvier de 10 h à 14 h.", [
        outils(("list_calendar_events", {"time_min": "2027-01-14", "time_max": "2027-01-15"})),
        outils((nom, {"quoi": "rendez_vous", "geste": "modifier", "cible": "Dentiste", "moment_actuel": "2027-01-14T10:00", "heure": "14:00"})),
        flux_texte("Dès ton accord, ce sera à 14 h."),
    ])
    assert "jeudi 14/01/2027 10:00-11:00" in json.dumps(appels[1]["messages"], ensure_ascii=False)
    assert set(cartes) == {nom}
    carte = cartes[nom]["confirmation"]
    assert "10\u00a0h à 11\u00a0h" in carte["arguments"]["avant"]
    assert "14\u00a0h à 15\u00a0h" in carte["arguments"]["apres"]
    assert await _a_l_horloge() == "14/01 10:00"
    reponse = await client.post("/api/chat/confirm-tool", json={
        "confirmation_id": carte["confirmation_id"], "approved": True, "conversation_id": cartes[nom]["conversation_id"]})
    assert reponse.status_code == 200 and reponse.json()["status"] == "executed"
    assert await _a_l_horloge() == "14/01 14:00"


async def test_un_horaire_inexistant_ne_pose_pas_une_autre_heure(client, poste):
    poste("Europe/Paris")
    await _creer()
    with pytest.raises(changements.Refus, match="n’existe pas"):
        await _preparer(geste="modifier", date="2027-03-28", heure="02:30")
    assert await _a_l_horloge() == "14/01 10:00"


@pytest.mark.parametrize("ailleurs", [REUNION, MARTINIQUE, NOUMEA, "UTC"])
async def test_les_conges_ne_debordent_pas_sur_un_autre_jour_du_poste(client, poste, ailleurs):
    poste(ailleurs)
    await _creer("2027-01-14T00:00", "2027-01-15T00:00")
    async with get_session_context() as session:
        for jour in (13, 14, 15):
            lu = await execute_workspace_tool("list_calendar_events", {
                "time_min": f"2027-01-{jour}", "time_max": f"2027-01-{jour + 1}"}, session)
            assert ("Dentiste" in lu) is (jour == 14), (jour, lu)


@pytest.mark.parametrize("ailleurs,heure", [(REUNION, "00:30"), (MARTINIQUE, "22:30"), (NOUMEA, "07:00")])
async def test_la_carte_previent_d_un_jour_de_conge_au_bord_de_minuit(client, poste, ailleurs, heure):
    poste(ailleurs)
    await _creer()
    async with get_session_context() as session:
        await execute_workspace_tool("create_calendar_event", {
            "summary": "Congés", "start": "2027-01-15T00:00", "end": "2027-01-16T00:00"}, session)
    carte = await _preparer(geste="modifier", moment_actuel="2027-01-14T10:00", date="2027-01-15", heure=heure)
    assert "« Congés »" in carte.get("a_savoir", "")
