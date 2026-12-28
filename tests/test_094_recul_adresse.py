"""Un numéro de rue ne doit pas faire refuser une carte de rendez-vous."""

from datetime import date, timedelta

from tests.test_093_changer_depuis_la_conversation import outils
from tests.test_094_cartes_voisines import demander


async def test_un_numero_de_rue_ne_fixe_pas_le_jour(client, monkeypatch):
    jour = date.today() + timedelta(days=2)
    numero = 12 if jour.day != 12 else 14
    lieu = f"{numero} rue des Lilas"
    appel = outils(("create_calendar_event", {"summary": "Livraison", "location": lieu,
                                               "start": f"{jour}T14:00:00", "end": f"{jour}T15:00:00"}))
    _, cartes, _, appels = await demander(client, monkeypatch, f"Note la livraison dans 48 heures à 14 h au {lieu}", appel)
    assert len(cartes) == 1, appels[1]["messages"][-1]["content"]
    assert cartes[0]["arguments"]["start"].startswith(jour.isoformat())
    assert "a_savoir" not in cartes[0]["arguments"]


def test_le_jour_reste_controle_a_cote_de_l_adresse():
    from app.services.date_de_la_carte import date_douteuse

    jour = date.today() + timedelta(days=2)
    appel = {"type": "rappel", "date": jour.isoformat(), "heure": "14:00"}
    assert date_douteuse("programmer", appel, f"Livraison demain au {jour.day} bis avenue des Lilas")
