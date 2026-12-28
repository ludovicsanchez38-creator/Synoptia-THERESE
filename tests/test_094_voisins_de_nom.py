"""« Le numéro de François Morel a changé » modifiait la fiche de Françoise, sans un mot.

Relecture du 28/12/2026. Un nom voisin se dit sur la carte ; un prénom seul ne désigne pas quelqu'un d'autre.
"""

from datetime import date, datetime, time, timedelta

import pytest
from app.models.entities import Calendar, CalendarEvent, Contact, Programmation, Task
from app.services import changements

from tests.test_093_changer_depuis_la_conversation import preparer, ranger

JEUDI = date.today() + timedelta(days=(3 - date.today().weekday()) % 7 or 7)
NUMERO = "06 22 22 22 22"


async def fiche(prenom, nom, **options):
    await ranger(Contact(id="f", first_name=prenom, last_name=nom, phone="06 11 11 11 11", **options))


@pytest.mark.parametrize(("prenom", "nom", "cible"), [
    ("Françoise", "Morel", "François Morel"), ("Laurence", "Petit", "Laurent Petit"), ("Pauline", "Roux", "Paul Roux"),
    ("Paul", "Martinez", "Paul Martin"), ("Jeanne", "Blanc", "Jean Blanc"), ("Laurence", "Petit", "Laurent"),
])
async def test_la_carte_dit_le_nom_voisin(client, prenom, nom, cible):
    await fiche(prenom, nom)
    carte = await preparer(quoi="contact", geste="modifier", cible=cible, phone=NUMERO)
    assert f"{prenom} {nom}" in carte["element"] and f"Tu as dit « {cible} »" in carte["a_savoir"]


@pytest.mark.parametrize("cible", ["Jean Morel", "M. Jean Morel", "Jean Roy, le plombier"])
async def test_un_prenom_commun_ne_suffit_pas(client, cible):
    await fiche("Jean", "Duval")
    with pytest.raises(changements.Refus, match="Aucun contact ne correspond"):
        await preparer(quoi="contact", geste="modifier", cible=cible, phone=NUMERO)


@pytest.mark.parametrize("cible", ["Delorme", "Mme Delorme", "Anne Delorme", "ANNE DELORME", "Anne", "Delorme, de Volets Sud", "anne@delorme.test", "f"])
async def test_la_bonne_personne_sans_mention(client, cible):
    await fiche("Anne", "Delorme", company="Volets Sud", email="anne@delorme.test")
    carte = await preparer(quoi="contact", geste="modifier", cible=cible, phone=NUMERO)
    assert "Anne Delorme" in carte["element"] and not carte.get("a_savoir")


async def test_annuler_laurent_ne_cache_pas_laurence(client):
    await ranger(Calendar(id="local", summary="Atelier", provider="local", timezone="Europe/Paris"),
                 CalendarEvent(id="rdv", calendar_id="local", summary="Rendez-vous Laurence", start_datetime=datetime.combine(JEUDI, time(14)),
                               end_datetime=datetime.combine(JEUDI, time(15))))
    carte = await preparer(quoi="rendez_vous", geste="annuler", cible="Laurent")
    assert "Laurence" in carte["element"] and "Tu as dit « Laurent »" in carte["a_savoir"]
    assert "Tu as dit" not in str((await preparer(quoi="rendez_vous", geste="annuler", cible="Laurence")).get("a_savoir"))


async def test_les_pluriels_ne_disent_rien(client):
    await ranger(Task(id="t", title="Commander les gaines"), Programmation(id="r", genre="rappel", texte="Appeler le comptable", heure="09:00",
                                                                             le=(date.today() + timedelta(days=1)).isoformat(), derniere_echeance=""))
    assert not (await preparer(quoi="tache", geste="terminer", cible="la gaine")).get("a_savoir")
    assert not (await preparer(quoi="rappel", geste="annuler", cible="les comptables")).get("a_savoir")


@pytest.mark.parametrize("cible", ["Paul le plombier", "Paul de Volx", "Paul (plombier)", "mon beau-frère Paul", "Paul, le plombier", "paul le plombier"])
async def test_le_seul_paul_du_carnet_a_sa_carte(client, cible):
    """« Aucun contact ne correspond » : un métier ou une ville cachait la seule fiche possible. La carte la montre et demande de vérifier."""
    await fiche("Paul", "Giraud")
    await ranger(Contact(id="a", first_name="Anne", last_name="Delorme"))
    carte = await preparer(quoi="contact", geste="modifier", cible=cible, phone=NUMERO)
    assert "Paul Giraud" in carte["element"] and f"Tu as dit « {cible} » : vérifie que c’est bien" in carte["a_savoir"]


@pytest.mark.parametrize(("cible", "prenom"), [("Jean-Pierre le plombier", "Jean"), ("paul morel", "Paul"), ("MOREL Paul", "Paul"), ("Paule la fleuriste", "Paul")])
async def test_un_autre_nom_reste_un_autre(client, cible, prenom):
    await fiche(prenom, "Duval")
    with pytest.raises(changements.Refus, match="Aucun contact ne correspond"):
        await preparer(quoi="contact", geste="modifier", cible=cible, phone=NUMERO)


async def test_deux_paul_ne_se_devinent_pas(client):
    await fiche("Paul", "Giraud")
    await ranger(Contact(id="g", first_name="Paul", last_name="Roy"))
    with pytest.raises(changements.Refus, match="correspond"):
        await preparer(quoi="contact", geste="modifier", cible="Paul le plombier", phone=NUMERO)
