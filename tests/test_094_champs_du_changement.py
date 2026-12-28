"""j-courrier-033. Pas de changement partiel quand une partie de la demande est inconnue."""

from datetime import date, datetime

import pytest
from app.models.entities import Task
from app.services import changements

from tests.test_093_changer_depuis_la_conversation import preparer, ranger, relire


@pytest.mark.parametrize(("quoi", "geste", "champ"), [
    ("tache", "modifier", "notes"),
    ("rappel", "modifier", "purchase_order"),
    ("rendez_vous", "modifier", "description"),
    ("point", "modifier", "due_date"),
    ("contact", "modifier", "service_date"),
    ("fiche_memoire", "annuler", "titre"),
    ("projet", "terminer", "titre"),
])
async def test_refus_nomme_avant_meme_la_recherche(client, quoi, geste, champ):
    with pytest.raises(changements.Refus, match=champ):
        await preparer(quoi=quoi, geste=geste, cible="Entretien", **{champ: "Demain"})


@pytest.mark.parametrize("champs", [
    {"titre": "Autre", "notes": "À préciser"},
    {"titre": "Autre", "priority": "forte"},
    {"titre": "Autre", "lieu": "Au dépôt", "service_date": "2027-02-01"},
])
async def test_pas_de_carte_partielle(client, champs):
    identifiant, = await ranger(Task(title="Collecte"))
    with pytest.raises(changements.Refus) as refus:
        await preparer(quoi="tache", geste="modifier", cible="Collecte", **champs)
    for champ in champs.keys() - {"titre"}:
        assert champ in str(refus.value)
    assert (await relire(Task, identifiant)).title == "Collecte"


@pytest.mark.parametrize(("debut", "fin", "demande"), [
    (date(2027, 5, 14), date(2027, 5, 15), {"fin": "15:00"}),
    (datetime(2027, 5, 14, 9), datetime(2027, 5, 14, 12), {"fin": "2027-05-12"}),
])
def test_une_fin_inutilisable_ne_disparait_pas(debut, fin, demande):
    with pytest.raises(changements.Refus, match="fin"):
        changements._nouveau_creneau(demande, debut, fin)


@pytest.mark.parametrize("demande", [
    "Renomme la tâche Collecte en Cueillette et précise le lieu.",
    "Collecte, ça devient Cueillette. Mets aussi l’adresse du verger sur la tâche.",
    "Sur ma tâche de collecte, note le lieu et remplace le titre par Cueillette.",
])
async def test_le_fil_ne_propose_pas_seulement_le_titre(client, monkeypatch, demande):
    from tests.test_092_relance_annoncee_sans_outil import _jouer, flux_texte
    from tests.test_093_changer_depuis_la_conversation import outils

    identifiant, = await ranger(Task(title="Collecte"))
    appel = {"quoi": "tache", "geste": "modifier", "cible": "Collecte", "titre": "Cueillette", "lieu": "Verger"}
    appels, cartes, _ = await _jouer(client, monkeypatch, demande, [
        outils((changements.OUTIL, appel)), flux_texte("Impossible d’enregistrer le lieu sur cette tâche.")])
    assert not cartes
    retours = [m for m in appels[1]["messages"] if m.get("role") == "tool"]
    assert retours and "lieu" in retours[-1]["content"] and "déjà le cas" not in retours[-1]["content"]
    assert (await relire(Task, identifiant)).title == "Collecte"


@pytest.mark.parametrize("champ", ["titre", "date", "notes"])
async def test_pas_de_modification_implicite_en_terminant(client, champ):
    identifiant, = await ranger(Task(title="Collecte"))
    with pytest.raises(changements.Refus, match=champ):
        await preparer(quoi="tache", geste="terminer", cible="Collecte", **{champ: "Demain"})
    assert (await relire(Task, identifiant)).status != "done"


async def test_arret_du_point_refuse_si_heure_contradictoire(client, monkeypatch):
    from tests.test_092_relance_annoncee_sans_outil import _jouer, flux_texte
    from tests.test_093_changer_depuis_la_conversation import confirmer, outils
    from tests.test_094_cartes_des_points import deux, lister

    matin, vendredi = await deux(client)
    appel = {"quoi": "point", "geste": "annuler", "cible": vendredi["id"], "heure": "18:00"}
    appels, cartes, _ = await _jouer(client, monkeypatch, "Arrête le point du vendredi à 18 heures.", [
        outils((changements.OUTIL, appel)), flux_texte("Vérifie l’heure.")])
    assert not cartes
    assert "heure" in str([m for m in appels[1]["messages"] if m.get("role") == "tool"])
    assert not (await confirmer(await preparer(**appel)))["success"]
    assert await lister(client) == [matin, vendredi]
    appel["heure"] = vendredi["heure"]
    assert (await confirmer(await preparer(**appel)))["success"]
    assert await lister(client) == [matin]
