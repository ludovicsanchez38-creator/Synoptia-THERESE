"""« Annule le rendez-vous de jeudi avec Mme Delorme » a sa carte, même si le modèle range « jeudi » dans date.

Relecture du 28/12/2026. Nommer un champ non traité est juste ; un champ vide n'est pas un champ reçu, et à
l'annulation la date et l'heure désignent l'élément. Ces demandes avaient leur carte la veille.
"""

from datetime import date, datetime, time, timedelta

import pytest
from app.models.entities import Calendar, CalendarEvent, Contact, Programmation, Task
from app.services import changements

from tests.test_092_relance_annoncee_sans_outil import _jouer, flux_texte
from tests.test_093_changer_depuis_la_conversation import outils, preparer, ranger, relire
from tests.test_094_cartes_des_points import deux, lister

# « Jeudi 14 h » est l'heure de la personne : l'ordinateur de l'essai marque celle de Paris, y compris en CI UTC.
pytestmark = pytest.mark.usefixtures("poste_a_paris")

DEMAIN = date.today() + timedelta(days=1)
JEUDI = date.today() + timedelta(days=(3 - date.today().weekday()) % 7 or 7)
VENDREDI = JEUDI + timedelta(days=1)


async def decor():
    await ranger(Calendar(id="local", summary="Atelier", provider="local", timezone="Europe/Paris"),
                 CalendarEvent(id="rdv", calendar_id="local", summary="Rendez-vous Mme Delorme",
                               start_datetime=datetime.combine(JEUDI, time(14)), end_datetime=datetime.combine(JEUDI, time(15))),
                 Programmation(id="rap", genre="rappel", texte="Appeler le comptable", heure="09:00", le=DEMAIN.isoformat(), derniere_echeance=""),
                 Task(id="tac", title="Commander les gonds", due_date=datetime.combine(DEMAIN, time.min)),
                 Contact(id="del", first_name="Anne", last_name="Delorme", phone="0600000000"))


@pytest.mark.parametrize(("demande", "appel"), [
    ("Décale Mme Delorme à vendredi, même heure",
     {"quoi": "rendez_vous", "geste": "modifier", "cible": "Delorme", "date": VENDREDI.isoformat(), "heure": "", "lieu": " ", "titre": "", "moment_actuel": ""}),
    ("Décale Mme Delorme à vendredi, même heure",
     {"quoi": "rendez_vous", "geste": "modifier", "cible": "Delorme", "date": VENDREDI.isoformat(), "phone": "", "email": None}),
    ("Annule le rendez-vous de jeudi 14 h avec Mme Delorme",
     {"quoi": "rendez_vous", "geste": "annuler", "cible": "Delorme", "date": JEUDI.isoformat(), "heure": "14:00"}),
    ("Annule mon rappel de demain 9 h", {"quoi": "rappel", "geste": "annuler", "cible": "comptable", "date": DEMAIN.isoformat(), "heure": "09:00"}),
    ("La commande des gonds pour demain, c'est fait", {"quoi": "tache", "geste": "terminer", "cible": "gonds", "date": DEMAIN.isoformat()}),
    ("J'ai commandé les gonds aujourd'hui", {"quoi": "tache", "geste": "terminer", "cible": "Commander les gonds", "titre": "Commander les gonds",
                                             "date": date.today().isoformat()}),
    ("Le numéro de Mme Delorme a changé : 06 11 22 33 44",
     {"quoi": "contact", "geste": "modifier", "cible": "Delorme", "phone": "06 11 22 33 44", "email": "", "address": ""}),
])
async def test_la_demande_a_sa_carte_et_l_accord_l_execute(client, monkeypatch, demande, appel):
    await decor()
    _, cartes, _ = await _jouer(client, monkeypatch, demande, [outils((changements.OUTIL, appel)), flux_texte("Vérifie la carte.")])
    carte = cartes[changements.OUTIL]
    assert "Tu parlais" not in str(carte["confirmation"]["arguments"].get("a_savoir"))
    reponse = await client.post("/api/chat/confirm-tool", json={
        "confirmation_id": carte["confirmation"]["confirmation_id"], "approved": True, "conversation_id": carte["conversation_id"]})
    assert reponse.json()["status"] == "executed" and "Rien n’a" not in reponse.json()["result"]


async def test_la_date_departage_deux_rendez_vous(client):
    await decor()
    await ranger(CalendarEvent(id="suite", calendar_id="local", summary="Rendez-vous Mme Delorme",
                               start_datetime=datetime.combine(VENDREDI, time(10)), end_datetime=datetime.combine(VENDREDI, time(11))))
    with pytest.raises(changements.Refus, match="Plusieurs rendez-vous"):
        await preparer(quoi="rendez_vous", geste="annuler", cible="Delorme")
    for jour, voulu in ((JEUDI, "rdv"), (VENDREDI, "suite")):
        carte = await preparer(quoi="rendez_vous", geste="annuler", cible="Delorme", date=jour.isoformat())
        assert carte["_cible"]["id"] == voulu
    assert (await preparer(quoi="rendez_vous", geste="annuler", cible="Delorme", heure="10:00"))["_cible"]["id"] == "suite"


async def test_un_ecart_se_dit_sur_la_carte(client):
    """Un seul rendez-vous Delorme, jeudi ; la personne a dit vendredi. La carte le montre et le dit."""
    await decor()
    carte = await preparer(quoi="rendez_vous", geste="annuler", cible="Delorme", date=VENDREDI.isoformat())
    assert "jeudi" in carte["avant"] and "Tu parlais de vendredi" in carte["a_savoir"]
    assert await relire(CalendarEvent, "rdv")


async def test_le_jour_designe_le_point_a_arreter(client):
    matin, vendredi = await deux(client)
    carte = await preparer(quoi="point", geste="annuler", cible="point", jours=vendredi["jours"])
    assert carte["_cible"]["id"] == vendredi["id"]
    assert await lister(client) == [matin, vendredi]


@pytest.mark.parametrize(("appel", "champ"), [
    ({"quoi": "tache", "geste": "terminer", "cible": "gonds", "titre": "Commander les vis"}, "titre"),
    ({"quoi": "tache", "geste": "modifier", "cible": "gonds", "titre": "Gonds", "lieu": "Dépôt"}, "lieu"),
])
async def test_un_vrai_champ_non_traite_reste_nomme(client, appel, champ):
    await decor()
    with pytest.raises(changements.Refus, match=champ):
        await preparer(**appel)


async def test_un_champ_vide_la_ou_il_y_a_une_valeur_se_dit(client):
    """« Nouveau numéro, et enlève son ancienne adresse » : l'adresse vide disparaissait de la carte sans un mot, et elle partait sur la facture."""
    await decor()
    await ranger(Contact(id="faure", first_name="Lucie", last_name="Faure", address="1 rue Haute, 04100 Manosque", phone="06 11 11 11 11"))
    carte = await preparer(quoi="contact", geste="modifier", cible="Lucie Faure", phone="06 22 22 22 22", address="", email="", company="")
    assert carte["_valeurs"] == {"phone": "06 22 22 22 22"} and "Adresse : « 1 rue Haute, 04100 Manosque » reste" in carte["a_savoir"]
    assert "E-mail" not in carte["a_savoir"] and "Entreprise" not in carte["a_savoir"], "rien à enlever là où il n'y a rien"
    with pytest.raises(changements.Refus, match="1 rue Haute.* reste.*Rien ne change"):
        await preparer(quoi="contact", geste="modifier", cible="Lucie Faure", address="")


async def test_une_date_vide_avec_une_heure_ne_demande_rien(client):
    """« À 10 h » arrive avec une date vide : le jour ne change pas. Seule, à côté d'un titre, elle demande d'enlever l'échéance : la carte le dit."""
    await decor()
    await ranger(Task(id="pose", title="Pose chez Faure", due_date=datetime.combine(JEUDI, time(9))))
    assert not (await preparer(quoi="tache", geste="modifier", cible="Pose chez Faure", heure="10:00", date="")).get("a_savoir")
    assert "Échéance" in (await preparer(quoi="tache", geste="modifier", cible="Pose chez Faure", titre="Pose des volets", date=""))["a_savoir"]
