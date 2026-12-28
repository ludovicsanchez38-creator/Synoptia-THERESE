"""La carte porte-t-elle le jour que la personne a dit ?

Relecture du 28/12/2026. « Mets Zoé mardi à 14 h » : le modèle calcule la date. Qu'il se trompe d'un jour ou d'une semaine, la carte
le montrait sans un mot. Il la relit maintenant une fois ; s'il insiste, la carte le dit. Des dates justes tirées sur deux ans ne
déclenchent rien. Personnes inventées."""
import random
from datetime import date, datetime, timedelta

import pytest
from app.models.database import get_session_context
from app.models.entities import Calendar, CalendarEvent, Programmation, Task
from app.services import date_de_la_carte
from app.services.dates_du_mail import MARQUE, jours_dits

from tests.test_093_changer_depuis_la_conversation import outils, ranger
from tests.test_094_cartes_voisines import demander

JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre"]


def _prochain(a, rang):
    return a + timedelta(days=(rang - a.weekday() - 1) % 7 + 1)


def _enieme(a, mois, rang, n):
    for annee in (a.year, a.year + 1):
        premier = date(annee, mois, 1)
        jour = premier + timedelta(days=(rang - premier.weekday()) % 7 + 7 * (n - 1))
        if jour > a:
            return jour
    raise AssertionError


def _facons(r, a):
    """(ce que dit la personne, le jour qu'elle désigne), calculé à part."""
    rang, loin = r.randrange(7), a + timedelta(days=r.randrange(1, 200))
    p, m, q = _prochain(a, rang), r.randrange(1, 13), "1er" if loin.day == 1 else loin.day
    lundi = loin - timedelta(days=loin.weekday()) if loin - timedelta(days=loin.weekday()) > a else loin + timedelta(days=7 - loin.weekday())
    ferme = loin + timedelta(days=4)
    return [
        ("Zoé demain à 9 h, une heure", a + timedelta(1)), ("après-demain à 14 h, Zoé", a + timedelta(2)), ("Zoé ce soir à 18 h", a),
        (f"Zoé {JOURS[rang]} à 10 h", p), (f"{JOURS[rang]} matin, Zoé passe", p), (f"mets Zoé {JOURS[rang]} prochain", p),
        (f"rendez-vous {JOURS[rang]} en huit avec Zoé", p + timedelta(7)), (f"{JOURS[rang]} en quinze, 14 h, Zoé", p + timedelta(14)),
        ("demain en huit à 9 h, Zoé", a + timedelta(8)), ("dans huit jours à 9 h, Zoé", a + timedelta(7)), ("dans quinze jours, Zoé", a + timedelta(14)),
        ("dans une semaine à 9 h, Zoé", a + timedelta(7)), ("dans trois jours, 9 h, Zoé", a + timedelta(3)),
        (f"Zoé le {q} {MOIS[loin.month - 1]} à 14 h", loin), (f"Zoé le {loin:%d/%m} à 14 h", loin), (f"Zoé le {loin:%d/%m/%Y} à 14 h", loin),
        (f"Zoé {JOURS[loin.weekday()]} {q} {MOIS[loin.month - 1]}", loin), (f"rendez-vous Zoé le {p.day} à 14 h", p),
        (f"le premier {JOURS[rang]} de {MOIS[m - 1]}, Zoé", _enieme(a, m, rang, 1)), (f"le deuxième {JOURS[rang]} de {MOIS[m - 1]}, Zoé", _enieme(a, m, rang, 2)),
        (f"fermé toute la semaine du {'1er' if lundi.day == 1 else lundi.day} {MOIS[lundi.month - 1]}", lundi),
        (f"en congés du {q} au {ferme.day} {MOIS[ferme.month - 1]}", loin),
        (f"{JOURS[rang]} de la semaine prochaine à 10 h, Zoé", a + timedelta(7 - a.weekday() + rang)),
    ]


def test_une_date_juste_ne_declenche_rien_une_date_fausse_presque_toujours():
    r = random.Random(94)
    alertes, vues, manquees = [], 0, 0
    for _ in range(400):
        a = date(2026, 1, 1) + timedelta(days=r.randrange(730))
        for phrase, juste in _facons(r, a):
            dits = jours_dits(phrase, a)
            if juste not in dits:
                alertes.append((a.isoformat(), phrase, juste.isoformat()))
            for ecart in (1, -1, 2):
                vues, manquees = (vues, manquees + 1) if juste + timedelta(ecart) in dits else (vues + 1, manquees)
    assert not alertes, f"{len(alertes)} : {alertes[:5]}"
    assert manquees / (vues + manquees) < 0.07, (vues, manquees)


@pytest.fixture
async def mardi(client, monkeypatch, poste_a_paris):
    """(le mardi qui vient, le jour d'après), au jour où l'essai tourne."""
    await ranger(Calendar(id="local", summary="Mon calendrier", provider="local", timezone="Europe/Paris"))
    jour = _prochain(date.today(), 1)
    return jour, jour + timedelta(1)


def rdv(jour, heure="14:00"):
    return outils(("create_calendar_event", {"summary": "Zoé Vidal", "start": f"{jour}T{heure}:00", "end": f"{jour}T18:00:00"}))


async def test_le_modele_relit_puis_la_carte_est_juste(client, monkeypatch, mardi):
    juste, faux = mardi
    _, (carte,), _, appels = await demander(client, monkeypatch, "Mets Zoé Vidal mardi à 14 h", rdv(faux), rdv(juste))
    lu = appels[1]["messages"][-1]["content"]
    assert lu.startswith(MARQUE) and "mercredi" in lu and f"mardi {'1er' if juste.day == 1 else juste.day}" in lu and "Rappelle tout de suite" in lu
    assert carte["arguments"]["start"].startswith(juste.isoformat()) and "a_savoir" not in carte["arguments"]


async def test_s_il_insiste_la_carte_le_dit(client, monkeypatch, mardi):
    _, faux = mardi
    _, (carte,), _, appels = await demander(client, monkeypatch, "Mets Zoé Vidal mardi à 14 h", rdv(faux), rdv(faux))
    assert carte["arguments"]["a_savoir"].startswith("À vérifier : mercredi") and "À vérifier" in appels[2]["messages"][-1]["content"]


@pytest.mark.parametrize("outil", ["rappel", "tache", "deplacer", "reporter"])
async def test_la_meme_garde_partout(client, monkeypatch, mardi, outil):
    juste, faux = mardi
    await ranger(CalendarEvent(id="r", calendar_id="local", summary="Zoé Vidal", start_datetime=datetime.combine(juste + timedelta(9), datetime.min.time().replace(hour=9)),
                               end_datetime=datetime.combine(juste + timedelta(9), datetime.min.time().replace(hour=10))),
                 Programmation(id="p", genre="rappel", texte="Appeler Karim", heure="09:00", derniere_echeance="", le=(juste + timedelta(9)).isoformat()),
                 Task(id="t", title="Livrer le portail", due_date=datetime.combine(juste + timedelta(9), datetime.min.time())))
    appel = {
        "rappel": lambda j: ("programmer", {"type": "rappel", "texte": "Appeler Paul", "date": j.isoformat(), "heure": "09:00"}),
        "tache": lambda j: ("create_task", {"title": "Commander le sable", "due_date": j.isoformat()}),
        "deplacer": lambda j: ("modifier_ou_annuler", {"quoi": "rendez_vous", "geste": "modifier", "cible": "Zoé Vidal", "date": j.isoformat()}),
        "reporter": lambda j: ("modifier_ou_annuler", {"quoi": "rappel", "geste": "modifier", "cible": "Karim", "date": j.isoformat()}),
    }[outil]
    _, (carte,), _, appels = await demander(client, monkeypatch, "Mets ça mardi", outils(appel(faux)), outils(appel(juste)))
    assert appels[1]["messages"][-1]["content"].startswith(MARQUE) and "À vérifier" not in str(carte["arguments"].get("a_savoir"))


@pytest.mark.parametrize("quoi", ["rendez_vous", "rappel", "tache"])
async def test_decale_le_a_vendredi_suit_le_rendez_vous(client, monkeypatch, mardi, quoi):
    """Celui de jeudi en quinze passe au lendemain : « vendredi » est celui de sa semaine, pas celui de cette semaine."""
    jeudi = mardi[0] + timedelta(days=16)
    a_neuf = datetime.combine(jeudi, datetime.min.time().replace(hour=9))
    await ranger(CalendarEvent(id="r", calendar_id="local", summary="Zoé Vidal", start_datetime=a_neuf, end_datetime=a_neuf + timedelta(hours=1)),
                 Programmation(id="p", genre="rappel", texte="Appeler Zoé Vidal", heure="09:00", derniere_echeance="", le=jeudi.isoformat()),
                 Task(id="t", title="Livrer Zoé Vidal", due_date=a_neuf))
    vendredi = (jeudi + timedelta(days=1)).isoformat()
    _, (carte,), _, appels = await demander(client, monkeypatch, "Zoé Vidal, décale à vendredi, même heure", outils(
        ("modifier_ou_annuler", {"quoi": quoi, "geste": "modifier", "cible": "Zoé Vidal", "date": vendredi})))
    assert "vendredi" in carte["arguments"]["apres"] and "À vérifier" not in str(carte["arguments"].get("a_savoir"))


async def test_changer_l_heure_ne_parle_pas_du_jour(client, monkeypatch, mardi):
    """« Le rendez-vous de Zoé, mets-le à 15 h, j'ai la livraison vendredi » : le jour du rendez-vous ne bouge pas."""
    juste, _ = mardi
    await ranger(CalendarEvent(id="r", calendar_id="local", summary="Zoé Vidal", start_datetime=datetime.combine(juste, datetime.min.time().replace(hour=9)),
                               end_datetime=datetime.combine(juste, datetime.min.time().replace(hour=10))))
    _, (carte,), _, _ = await demander(client, monkeypatch, "Le rendez-vous de Zoé, mets-le à 15 h, j'ai la livraison vendredi", outils(
        ("modifier_ou_annuler", {"quoi": "rendez_vous", "geste": "modifier", "cible": "Zoé Vidal", "heure": "15:00"})))
    assert "a_savoir" not in carte["arguments"]


@pytest.mark.parametrize("phrase", [
    "Le premier me va", "Rappelle-moi la veille de mardi", "dans deux mois, contrôle technique", "le lendemain du 3 janvier", "deux jours avant vendredi", "à 14 h", "oui",
    "Fermé le lundi de Pâques", "Mets-la au premier créneau libre", "On ferme pour mardi gras", "mardi, la première semaine de mars",
    "mardi de la deuxième semaine d'avril", "un mardi sur deux à partir du 5 janvier", "tous les lundis de mars", "chaque vendredi",
    "D'ici vendredi, trouve-moi une heure", "À partir de lundi, quand tu peux",
])
def test_sans_jour_clair_aucun_avis(phrase):
    arguments = {"type": "rappel", "date": (date.today() + timedelta(40)).isoformat(), "heure": "09:00"}
    assert date_de_la_carte.date_douteuse("programmer", arguments, phrase) is None


@pytest.mark.parametrize(("phrase", "debut", "fin", "doute"), [
    ("En congés du 11 au 15 janvier 2027", "2027-01-11", "2027-01-15", None), ("En congés du 11 au 15 janvier 2027", "2027-01-11", "2027-01-14", "fin le jeudi 14"),
    ("Fermé du lundi 11 au vendredi 15 janvier 2027", "2027-01-11", "2027-01-14", "fin le jeudi 14"),
    ("Fermé toute la semaine du 11 janvier 2027, je reprends le 18 janvier 2027", "2027-01-11", "2027-01-17", None),
    ("Un créneau entre le 11 et le 15 janvier 2027", "2027-01-13", "2027-01-13", None), ("Un créneau entre le 11 et le 15 janvier 2027", "2027-01-19", "2027-01-19", "mardi 19"),
])
def test_les_periodes_dites(poste_a_paris, phrase, debut, fin, doute):
    arguments = {"summary": "Congés", "start": f"{debut}T00:00:00", "end": f"{fin}T23:59:00"}
    lu = date_de_la_carte.date_douteuse("create_calendar_event", arguments, phrase)
    assert (lu is None) if doute is None else (lu is not None and lu[0].startswith(doute)), lu


async def test_le_dernier_jour_des_conges(client, monkeypatch, poste_a_paris):
    """« En congés du 11 au 15 » : la fin écrite à minuit perdait le 15."""
    await ranger(Calendar(id="local", summary="Mon calendrier", provider="local", timezone="Europe/Paris"))
    annee = date.today().year + 1
    def conges(fin):
        return outils(("create_calendar_event", {"summary": "Congés", "start": f"{annee}-03-08T00:00:00", "end": fin}))
    _, (carte,), _, appels = await demander(client, monkeypatch, f"Je suis en congés du 8 au 12 mars {annee}", conges(f"{annee}-03-12T00:00:00"), conges(f"{annee}-03-12T23:59:00"))
    assert appels[1]["messages"][-1]["content"].startswith(f"{MARQUE} : fin le") and "a_savoir" not in carte["arguments"]
    async with get_session_context() as session:
        from app.services.workspace_tools import execute_workspace_tool

        assert "12 mars, journées entières" in str(await execute_workspace_tool("create_calendar_event", carte["arguments"], session))
