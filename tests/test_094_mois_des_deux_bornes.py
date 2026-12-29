"""Une borne suivie de son mois n'est pas aussi une échéance du mois courant."""
from datetime import date

import pytest
from app.services.dates_du_mail import a_verifier, jours_dits

pytestmark = pytest.mark.usefixtures("poste_a_paris")
DEPART = date(2027, 3, 1)


@pytest.mark.parametrize(("demande", "premier", "dernier"), [
    ("Révision des montres du 8 au 17 avril.", 8, 17),
    ("Le cuir part le 10 et 15 avril.", 10, 15),
    ("Cartes en exposition du 9 au vingt-trois avril", 9, 23),
])
def test_un_seul_mois_pour_les_deux_dates(demande, premier, dernier):
    assert jours_dits(demande, DEPART) == {date(2027, 4, premier), date(2027, 4, dernier)}
    assert a_verifier(f"Début le {premier} mars", set(), demande, aujourd_hui=DEPART)
    assert not a_verifier(f"Début le {premier} avril", set(), demande, aujourd_hui=DEPART)


def test_date_isolee_en_plus_de_la_periode():
    assert jours_dits("Essai le 8, salon du 8 au 17 avril", DEPART) == {
        date(2027, 3, 8), date(2027, 4, 8), date(2027, 4, 17),
    }

