"""0.93, Plateau (passe 4) : une publicité n'est pas « Important » dans la boîte."""
from datetime import UTC, datetime

import pytest
from app.services.email_classifier_v2 import EmailClassifierV2


@pytest.mark.parametrize(("objet", "extrait", "attendue"), [
    ("-30 % sur les tondeuses", "", "low"), ("Votre sélection de la semaine", "Se désinscrire de cette liste", "low"),
    ("Taille de la haie côté parking", "Est-ce possible, et à quel prix ?", None),
])
def test_la_priorite(objet, extrait, attendue):
    lu = EmailClassifierV2.classify(objet, "news@jardipro.test", "Jardi Pro Actus", extrait, [], date=datetime.now(UTC))
    assert (lu.priority == "low") is (attendue == "low"), (lu.priority, lu.score, lu.reason)
