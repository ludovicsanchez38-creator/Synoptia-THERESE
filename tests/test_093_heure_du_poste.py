"""0.93 : ce que THÉRÈSE écrit quand l'ordinateur n'est pas à l'heure de Paris.

L'agenda local range des heures de Paris. Créer un rendez-vous, poser un rappel et surveiller une
réponse suivent l'horloge de la personne. Déplacer un rendez-vous ne la suivait pas : à La Réunion,
« décale-le à 14 h » posait 17 h. Le geste s'arrête, et le dit, tant qu'il ne sait pas faire."""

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


async def _preparer(**arguments):
    async with get_session_context() as session:
        return await changements.preparer({"quoi": "rendez_vous", "cible": "dentiste", **arguments}, session, None, "global", None)


async def _a_l_horloge():
    async with get_session_context() as session:
        pose, = (await session.execute(select(CalendarEvent))).scalars().all()
    return pose.start_datetime.replace(tzinfo=PARIS).astimezone().strftime("%d/%m %H:%M")


@pytest.mark.parametrize("ailleurs", [REUNION, MARTINIQUE, NOUMEA, "UTC"])
@pytest.mark.parametrize("change", [{"heure": "14:00"}, {"date": "2027-01-15"}, {"fin": "12:00"}])
async def test_hors_de_l_heure_de_paris_un_rendez_vous_ne_se_deplace_pas(client, poste, ailleurs, change):
    poste(ailleurs)
    await _creer()
    with pytest.raises(changements.Refus, match="pas encore déplacer") as refus:
        await _preparer(geste="modifier", **change)
    assert "heure de Paris" in str(refus.value) and await _a_l_horloge() == "14/01 10:00", "rien n'a bougé"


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
