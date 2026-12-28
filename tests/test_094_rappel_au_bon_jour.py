"""« Rappelle-moi à 10 h vendredi d'appeler Karim » se posait aujourd'hui, avec « Vendredi d'appeler Karim » pour texte.

Relecture du 28/12/2026. Le jour dit après l'heure reste le jour, et « ce soir à 8 h » vaut 20 h.
"""

import random
from datetime import datetime, timedelta

import pytest
from app.services.demandes_programmees import lire_un_rappel
from app.services.premiers_gestes import demande_de_rappel_horaire

MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre"]
JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
LUNDI_MATIN = datetime(2026, 12, 28, 8, 0)


@pytest.mark.parametrize(("phrase", "le", "heure"), [
    ("Rappelle-moi à 10 h vendredi d'appeler Karim", "2027-01-01", "10:00"), ("Rappelle-moi à 10 h demain d'appeler Karim", "2026-12-29", "10:00"),
    ("Rappelle-moi à 8 h demain matin d'appeler Karim", "2026-12-29", "08:00"), ("Rappelle-moi à 7 h demain soir d'appeler Karim", "2026-12-29", "19:00"),
    ("Rappelle-moi à 9 h, lundi prochain, d'appeler Karim", "2027-01-04", "09:00"), ("Rappelle-moi à 9 h le 2 janvier d'appeler Karim", "2027-01-02", "09:00"),
    ("Rappelle-moi à 9 h dans deux semaines d'appeler Karim", "2027-01-11", "09:00"), ("Rappelle-moi à 9 h après-demain d'appeler Karim", "2026-12-30", "09:00"),
    ("Rappelle-moi ce soir à 8 h d'appeler Karim", "2026-12-28", "20:00"), ("Rappelle-moi à 8 h 30 ce soir d'appeler Karim", "2026-12-28", "20:30"),
    ("Rappelle-moi ce soir à 20 h d'appeler Karim", "2026-12-28", "20:00"), ("Rappelle-moi à 10 h aujourd'hui d'appeler Karim", "2026-12-28", "10:00"),
    ("Rappelle-moi à 10 h d'appeler Karim", "2026-12-28", "10:00"), ("Rappelle-moi à 7 h d'appeler Karim", "2026-12-29", "07:00"),
])
def test_le_jour_et_l_heure_dits(phrase, le, heure):
    assert demande_de_rappel_horaire(phrase)
    assert lire_un_rappel(phrase, LUNDI_MATIN) == {"type": "rappel", "le": le, "heure": heure, "texte": "Appeler Karim"}


@pytest.mark.parametrize(("phrase", "texte"), [
    ("Rappelle-moi à 10 h d'appeler Karim demain", "Appeler Karim demain"), ("Rappelle-moi à 10 h : mardi, livraison du bois", "Mardi, livraison du bois"),
    ("Rappelle-moi à 10 h de préparer lundi", "Préparer lundi"),
])
def test_un_jour_dans_la_note_reste_dans_la_note(phrase, texte):
    lu = lire_un_rappel(phrase, LUNDI_MATIN)
    assert (lu["le"], lu["texte"]) == ("2026-12-28", texte)


def test_deux_mille_phrases_contre_un_calcul_a_part():
    """Le jour avant ou après l'heure, deux ans d'horloges : minuits, fins de mois, années. Graine 94."""
    tirage = random.Random(94)
    fautes = []
    for _ in range(2000):
        maintenant = datetime(2026, 1, 1) + timedelta(minutes=tirage.randrange(60 * 24 * 730))
        heure, ecart, genre = tirage.randrange(24), tirage.randrange(1, 200), tirage.choice(["demain", "semaine", "date"])
        cible = maintenant + timedelta(days={"demain": 1, "semaine": (ecart - 1) % 7 + 1}.get(genre, ecart))
        dit = {"demain": "demain", "semaine": JOURS[cible.weekday()], "date": f"le {'1er' if cible.day == 1 else cible.day} {MOIS[cible.month - 1]}"}[genre]
        phrase = f"Rappelle-moi {dit} à {heure} h d'appeler Karim" if genre != "semaine" and tirage.random() < 0.5 else f"Rappelle-moi à {heure} h {dit} d'appeler Karim"
        if not demande_de_rappel_horaire(phrase):
            continue  # « le 1er » avant l'heure part au modèle.
        lu = lire_un_rappel(phrase, maintenant)
        if (lu["le"], lu["heure"], lu["texte"]) != (cible.date().isoformat(), f"{heure:02d}:00", "Appeler Karim"):
            fautes.append((maintenant.isoformat(), phrase, lu))
    assert not fautes, f"{len(fautes)} : {fautes[:3]}"
