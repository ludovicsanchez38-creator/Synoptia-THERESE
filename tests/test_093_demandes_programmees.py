"""Reconnaître ces demandes sur le poste, avec la même table que l'écran."""

import json
from datetime import date, datetime
from pathlib import Path

import pytest
from app.services.demandes_programmees import (
    carte_locale,
    lire_un_point,
    lire_un_rappel,
    lire_un_suivi,
)

TABLE = json.loads((Path(__file__).parent / "donnees/demandes_programmees.json").read_text(encoding="utf-8"))
LUNDI = date(2026, 12, 21)


@pytest.mark.parametrize("cas", TABLE["reconnues"], ids=lambda cas: cas["texte"][:60])
def test_demande_reconnue(cas):
    attendu = {cle: valeur for cle, valeur in cas.items() if cle != "texte"}
    assert (lire_un_point(cas["texte"]) or lire_un_suivi(cas["texte"], LUNDI)) == attendu


@pytest.mark.parametrize("texte", TABLE["ordinaires"])
def test_demande_rendue_au_modele(texte):
    assert lire_un_point(texte) is None and lire_un_suivi(texte, LUNDI) is None


@pytest.mark.parametrize(("texte", "attendu"), [
    ("Rappelle-moi à 10 h", ("2026-12-22", "10:00", "")),
    ("Rappelle-moi à 23h15 de fermer le four", ("2026-12-21", "23:15", "Fermer le four")),
    ("Rappelle moi demain à 10h d’appeler Mme Garcia.", ("2026-12-22", "10:00", "Appeler Mme Garcia")),
    ("Rappelle-moi le 9 janvier à 8:30 de relire la note Vitrail.", ("2027-01-09", "08:30", "Relire la note Vitrail")),
    ("Rappelle-moi le 31 février à 9 h", (None, "09:00", "")),
])
def test_rappel_horaire(texte, attendu):
    carte = lire_un_rappel(texte, datetime(2026, 12, 21, 22, 0))
    assert (carte["le"], carte["heure"], carte["texte"]) == attendu


def test_un_jour_nomme_est_toujours_a_venir():
    assert lire_un_suivi("Préviens-moi si je n'ai pas de réponse lundi", LUNDI)["echeance"] == "2026-12-28"


def test_un_long_message_part_au_modele():
    assert carte_locale("Préviens-moi si a@" + "a." * 10_000, datetime(2026, 12, 21, 22, 0)) is None
