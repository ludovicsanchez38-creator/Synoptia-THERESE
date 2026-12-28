"""Trente façons de dire un moment, lues sur le poste, contre un calcul à part. Les autres vont au modèle, entières.

Relecture du 28/12/2026. Tout ce qui suivait l'heure était pris pour la note : « demain à 7 h du soir d'appeler Karim » se posait
à 7 h du matin avec « Du soir d'appeler Karim » ; « à 18 h mardi en huit » se posait une semaine trop tôt ; « à 9 h le premier
lundi de mars » se posait le jour même. La table est lue aussi par l'écran (`demandesProgrammees.test.ts`)."""
import json
import random
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from app.services.demandes_programmees import carte_locale, lire_un_rappel
from app.services.premiers_gestes import demande_de_briefing_recurrent, demande_de_rappel_horaire

TABLE = json.loads((Path(__file__).parent / "donnees/demandes_programmees.json").read_text(encoding="utf-8"))
LUNDI_MATIN = datetime(2026, 12, 28, 8, 0)
JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre"]


@pytest.mark.parametrize("cas", TABLE["rappels"], ids=lambda cas: cas["texte"])
def test_le_moment_dit_est_celui_de_la_carte(cas):
    assert demande_de_rappel_horaire(cas["texte"])
    lu = lire_un_rappel(cas["texte"], LUNDI_MATIN)
    assert (lu["le"], lu["heure"], lu["texte"]) == (cas["le"], cas["heure"], cas["note"])


@pytest.mark.parametrize("phrase", TABLE["moments_au_modele"])
def test_ce_que_le_poste_ne_comprend_pas_va_au_modele(phrase):
    assert not demande_de_rappel_horaire(phrase) and not demande_de_briefing_recurrent(phrase)
    assert carte_locale(phrase, LUNDI_MATIN, suivi_local=True) is None


def test_le_briefing_des_jours_ouvres_garde_ses_jours():
    phrase = "Programme mon briefing tous les jours ouvrés à 7 h"
    assert not demande_de_briefing_recurrent(phrase)
    assert carte_locale(phrase, LUNDI_MATIN)[1] == {"type": "point", "heure": "07:00", "jours": "12345"}


def test_trois_mille_phrases_a_des_jours_tires_sur_deux_ans():
    """Graine 28. Changements d'heure, fins de mois et passages d'année compris."""
    tirage = random.Random(28)
    fautes = []
    for _ in range(3000):
        maintenant = datetime(2026, 1, 1) + timedelta(minutes=tirage.randrange(60 * 24 * 730))
        ecart = tirage.randrange(1, 330)
        moment, bas, haut = tirage.choice([("", 6, 23), (" du matin", 6, 12), (" du soir", 18, 23), (" de l'après-midi", 13, 18)])
        heure = tirage.randrange(bas, haut)
        dite = heure - 12 if heure > 12 and moment else heure
        genre = tirage.choice(["demain", "semaine", "date", "jour et date", "apres"])
        cible = maintenant.date() + timedelta(days={"demain": 1, "semaine": (ecart - 1) % 7 + 1, "apres": 2}.get(genre, ecart))
        date_dite = f"{'1er' if cible.day == 1 else cible.day} {MOIS[cible.month - 1]}"
        jour = {"demain": "demain", "semaine": JOURS[cible.weekday()], "date": f"le {date_dite}",
                "jour et date": f"{JOURS[cible.weekday()]} {date_dite}", "apres": "après-demain"}[genre]
        if moment and tirage.random() < 0.5:
            quand = f"{jour} {moment.split()[-1].removeprefix(chr(108) + chr(39))}"  # « demain soir », « lundi après-midi »
        else:
            quand = f"{moment} {jour}".strip()
        phrase = f"Rappelle-moi à {dite} h {quand} d'appeler Karim"
        lu = lire_un_rappel(phrase, maintenant) if demande_de_rappel_horaire(phrase) else None
        if lu is None or (lu["le"], lu["heure"], lu["texte"]) != (cible.isoformat(), f"{heure:02d}:00", "Appeler Karim"):
            fautes.append((maintenant.isoformat(), phrase, lu))
    assert not fautes, f"{len(fautes)} : {fautes[:4]}"
