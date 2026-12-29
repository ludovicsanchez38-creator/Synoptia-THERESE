"""Une date dictée reste un seul jour, y compris dans une phrase avec deux échéances."""
from datetime import date

import pytest
from app.services.dates_du_mail import a_verifier, jours_dits

pytestmark = pytest.mark.usefixtures("poste_a_paris")
DEPART = date(2027, 3, 10)


@pytest.mark.parametrize(("mot", "n"), [("dix-sept", 17), ("dix-neuf", 19), ("vingt et un", 21), ("vingt-six", 26), ("trente-et-un", 31)])
def test_un_seul_jour(mot, n):
    texte = f"Livraison le {mot} mai"
    assert jours_dits(texte, DEPART) == {date(2027, 5, n)}
    assert not a_verifier(f"Livraison le {n} mai", set(), texte, aujourd_hui=DEPART)


def test_demain_au_son_et_un_autre_jour():
    assert jours_dits("Dépôt le 9 avril, rappel demin", DEPART) == {date(2027, 4, 9), date(2027, 3, 11)}


def test_deux_bornes_restent_deux_bornes():
    for texte in ["du dix au vingt mai", "du 10-20 mai", "dix et vingt mai"]:
        assert jours_dits(texte, DEPART) == {date(2027, 5, 10), date(2027, 5, 20)}
