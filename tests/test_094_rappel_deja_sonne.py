"""« Redis-le-moi demain », juste après qu'un rappel a sonné : THÉRÈSE répondait qu'aucun rappel n'existe. Relecture du 28/12/2026."""
from datetime import UTC, date, datetime, timedelta

import pytest
from app.models.entities import Programmation
from app.services import changements

from tests.test_093_changer_depuis_la_conversation import preparer, ranger


def rappel(texte, il_y_a=timedelta(minutes=5), sonne=True, **champs):
    quand = datetime.now() - il_y_a
    return Programmation(genre="rappel", texte=texte, heure=quand.strftime("%H:%M"), le=quand.date().isoformat(), actif=not sonne, derniere_echeance=quand.strftime("%Y-%m-%dT%H:%M"),
                         dernier_passage=datetime.now(UTC) - il_y_a if sonne else None, **champs)


@pytest.mark.parametrize("cible", ["Appeler Karim", "Karim", "mon rappel", "le dernier rappel"])
async def test_le_modele_apprend_qu_il_a_sonne_et_quoi_faire(client, cible):
    await ranger(rappel("Appeler Karim"))
    with pytest.raises(changements.Refus) as refus:
        await preparer(quoi="rappel", geste="modifier", cible=cible, date=(date.today() + timedelta(1)).isoformat())
    assert "« Appeler Karim »" in str(refus.value) and "a déjà sonné" in str(refus.value) and "programmer" in str(refus.value)


async def test_rien_a_annuler_quand_il_a_sonne(client):
    await ranger(rappel("Appeler Karim"))
    with pytest.raises(changements.Refus, match="plus rien à annuler"):
        await preparer(quoi="rappel", geste="annuler", cible="Karim")


async def test_un_rappel_a_venir_passe_d_abord(client):
    await ranger(rappel("Appeler Karim"), Programmation(genre="rappel", texte="Appeler Karim le soir", heure="09:00", derniere_echeance="", le=(date.today() + timedelta(3)).isoformat()))
    carte = await preparer(quoi="rappel", geste="annuler", cible="Karim")
    assert "Karim le soir" in carte["element"]


async def test_un_vieux_rappel_ou_un_rappel_annule_ne_revient_pas(client):
    annule = rappel("Appeler Karim")
    annule.dernier_passage = None
    await ranger(rappel("Appeler Karim", timedelta(days=20)), annule)
    with pytest.raises(changements.Refus, match="Il n’en existe pas"):
        await preparer(quoi="rappel", geste="modifier", cible="Karim", heure="18:00")
