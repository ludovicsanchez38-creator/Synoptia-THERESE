"""Une date juste, un âge ou un numéro de téléphone n'empêchent plus d'écrire à tous ses clients.

Relecture du 28/12/2026 : « préviens tous mes clients que je ferme le 15 janvier » était refusé quand le
modèle écrivait « vendredi 15 janvier 2027 », et une signature « 06.12.34.56.78 » passait pour une date.
"""

from datetime import date, datetime, timedelta

import pytest
from app.models.entities import Calendar, CalendarEvent
from app.services import dates_du_mail
from app.services.civil_time import jour_en_clair
from app.services.contexte_execution import DatesAgenda

from tests import test_094_mail_a_tous as envoi_groupe
from tests.test_092_relance_annoncee_sans_outil import _jouer, flux_texte
from tests.test_093_changer_depuis_la_conversation import outils, ranger
from tests.test_094_mail_a_tous import MAIL

boite, carnet = envoi_groupe.boite, envoi_groupe.carnet
LUNDI_28 = date(2026, 12, 28)


@pytest.mark.parametrize(("demande", "mail"), [
    ("Je ferme lundi", "Fermé lundi 4 janvier 2027."), ("Je ferme demain", "Fermé demain, mardi 29 décembre."),
    ("Je ferme après-demain", "Fermé le mercredi 30 décembre 2026."), ("Je ferme le 15 janvier", "Fermé vendredi 15 janvier 2027."),
    ("Je ferme le 15", "Fermé le vendredi 15 janvier."), ("Mes tarifs changent au premier janvier", "Nouveaux tarifs au 1er janvier 2027."),
    ("Je ferme du 24 au 2 janvier", "Fermé du 24 décembre au 2 janvier 2027 inclus."), ("Je ferme la semaine prochaine", "Fermé du lundi 4 au dimanche 10 janvier."),
    ("Marché ce week-end", "Marché samedi 2 et dimanche 3 janvier."), ("Je reviens dans deux semaines", "De retour lundi 11 janvier."),
    ("Je ferme de lundi à vendredi", "Fermé du lundi 4 au vendredi 8 janvier."), ("Je ferme le 02/01", "Fermé le samedi 2 janvier."),
    ("Je déménage", "Manosque, le 28 décembre 2026. L'atelier déménage."),
])
def test_le_calendrier_explique_la_date(demande, mail):
    assert dates_du_mail.a_verifier(mail, None, demande, aujourd_hui=LUNDI_28) == []


@pytest.mark.parametrize(("demande", "mail", "doute"), [
    ("Je ferme le 15 janvier", "Fermé jeudi 15 janvier.", ["jeudi 15 janvier"]),
    ("Je ferme le 15 janvier", "Fermé le 15 janvier, réouverture le 18 janvier.", ["18 janvier"]),
    ("Je ferme lundi", "Fermé le 15 février.", ["15 février"]), ("Je ferme bientôt", "Fermé du 1er au 3 mars 2027.", ["1er mars 2027", "3 mars 2027"]),
    ("Je ferme le 15 janvier", "Fermé le 15 janvier 2028.", ["15 janvier 2028"]), ("Je ferme le 15 mars", "Fermé le 15 janvier.", ["15 janvier"]),
])
def test_une_date_que_rien_n_explique_se_dit(demande, mail, doute):
    assert dates_du_mail.a_verifier(mail, None, demande, aujourd_hui=LUNDI_28) == doute


@pytest.mark.parametrize("texte", [
    "Appelez-moi au 06.12.34.56.78.", "Tél : 06.12.11.10.09 ou 04-92-12-10-11", "Atelier pour les 8-12 ans.", "Comptez 2-3 semaines de délai.",
    "Joignables 24/7.", "Rendez-vous mardi 9 heures.", "Rempli aux 3/4, prix 12.05 €.", "Code du portail 04-12",
    "Ouvert 9-12 h et 14-18 h.", "Une demi-journée, 1/2 tarif.", "Tél. 06/12/11/10/09",
])
def test_ce_qui_n_est_pas_une_date(texte):
    assert dates_du_mail.a_verifier(texte, None, "", aujourd_hui=LUNDI_28) == []
    assert dates_du_mail.dates_ecrites(texte, {LUNDI_28}) == set()


@pytest.mark.parametrize(("texte", "doute"), [
    ("Fermeture exceptionnelle : 04/01.", ["4 janvier"]), ("Fermé les 04/01 et 06/01.", ["4 janvier", "6 janvier"]), ("Réouverture 11/01 à 8 h.", ["11 janvier"]),
    ("Fermeture 04/01-08/01.", ["4 janvier", "8 janvier"]), ("Fermeture exceptionnelle : 05/01.", []),
    # Un tube de cuivre compte aussi pour une date : une remarque de trop sur la carte, jamais une date fausse passée sous silence.
    ("Tube cuivre 10/12.", ["10 décembre"]),
])
def test_deux_chiffres_de_chaque_cote_d_une_barre_sont_une_date(texte, doute):
    """« Fermeture : 04/01 » au lieu du 5 : sans « le » devant, la date fausse ne se disait plus."""
    assert dates_du_mail.a_verifier(texte, None, "Préviens tous mes clients que je ferme le 5 janvier", aujourd_hui=LUNDI_28) == doute


async def test_la_carte_ne_dit_que_ce_qui_a_ete_lu(client, monkeypatch, carnet):  # noqa: F811
    """« Je ne les trouve ni dans ton agenda » s'affichait sans l'avoir ouvert, alors que la fermeture y était."""
    mail = outils(("send_email", {**MAIL, "body": "Fermé le vendredi 15 janvier."}))
    appels, cartes, _ = await _jouer(client, monkeypatch, "Préviens tous mes clients", [mail, mail, flux_texte("Vérifie.")])
    dit = cartes["send_email"]["confirmation"]["arguments"]["a_savoir"]
    assert "je n’ai pas regardé ton agenda" in dit and "ni dans ton agenda" not in dit
    assert "relis-le avec list_calendar_events" in str(appels[1]["messages"][-1])


async def test_l_agenda_relu_retire_la_remarque(client, monkeypatch, carnet):  # noqa: F811
    jour = date.today() + timedelta(days=18)
    await ranger(Calendar(id="local", summary="Boutique", provider="local", timezone="Europe/Paris"),
                 CalendarEvent(id="conge", calendar_id="local", summary="Fermeture", all_day=True, start_datetime=datetime.combine(jour, datetime.min.time()),
                               end_datetime=datetime.combine(jour, datetime.min.time()), start_date=jour.isoformat(), end_date=(jour + timedelta(days=1)).isoformat()))
    mail = outils(("send_email", {**MAIL, "body": f"Fermé le {jour_en_clair(jour)}."}))
    _, cartes, _ = await _jouer(client, monkeypatch, "Préviens tous mes clients de ma fermeture", [mail, outils(("list_calendar_events", {"days": 40})), mail, flux_texte("Vérifie.")])
    assert not cartes["send_email"]["confirmation"]["arguments"].get("a_savoir")


def test_l_agenda_lu_compte_toujours():
    lu = DatesAgenda(bornes={date(2027, 1, 18), date(2027, 1, 31)}, ecrites={date(2027, 2, 1): {date(2027, 1, 18), date(2027, 1, 31)}})
    mail = "Fermé du 18 au 31 janvier 2027. Réouverture lundi 1er février."
    assert dates_du_mail.a_verifier(mail, lu, "", aujourd_hui=LUNDI_28) == []
    assert dates_du_mail.a_verifier(mail.replace("1er", "8"), lu, "", aujourd_hui=LUNDI_28) == ["lundi 8 février"]


async def test_la_carte_du_premier_coup(client, carnet, monkeypatch):
    lundi = date.today() + timedelta(days=7 - date.today().weekday())
    from app.services.civil_time import jour_en_clair

    corps = f"Bonjour, la boutique sera fermée {jour_en_clair(lundi)} {lundi.year}.\n\nZoé\n06.12.34.56.78"
    appels, cartes, _ = await _jouer(client, monkeypatch, "Préviens tous mes clients que la boutique sera fermée lundi.", [
        outils(("send_email", {**MAIL, "body": corps})), flux_texte("Vérifie la carte.")])
    vue = cartes["send_email"]["confirmation"]["arguments"]
    assert len(appels) == 2 and vue["body"] == corps and not vue.get("a_savoir")


async def test_plus_court_garde_les_dates_de_l_annonce(client, carnet, monkeypatch):
    """La seconde demande ne redit pas la date : elle est dans l'annonce déjà en carte."""
    from tests.test_094_mail_apres_brouillon import reprendre

    demande, corps = "Préviens tous mes clients que je ferme le 15 janvier", "Bonjour, l'atelier sera fermé le vendredi 15 janvier."
    _, cartes, _ = await _jouer(client, monkeypatch, demande, [outils(("send_email", {**MAIL, "body": corps})), flux_texte("Vérifie.")])
    reprendre(client, monkeypatch, cartes["send_email"]["conversation_id"])
    appels, cartes, _ = await _jouer(client, monkeypatch, "plus court", [
        outils(("send_email", {**MAIL, "body": "Fermé le vendredi 15 janvier."})), flux_texte("Vérifie.")])
    assert len(appels) == 2 and not cartes["send_email"]["confirmation"]["arguments"].get("a_savoir")


@pytest.mark.parametrize(("description", "lue"), [
    ("Tél 06.12.34.56.78, sonner au portail", None), ("Prévoir 2-3 ouvriers", None), ("Reprise le 15 janvier 2027", "15/01/2027"),
])
async def test_la_description_du_rendez_vous(client, monkeypatch, description, lue):
    """« Pose chez Mme Delorme (dates dans la description : mercredi 06/12/2034) » : c'était son téléphone."""
    demain = (datetime.now() + timedelta(days=1)).replace(hour=9, minute=0, second=0, microsecond=0)
    await ranger(Calendar(id="local", summary="Atelier", provider="local", timezone="Europe/Paris"),
                 CalendarEvent(id="pose", calendar_id="local", summary="Pose chez Mme Delorme", description=description,
                               start_datetime=demain, end_datetime=demain + timedelta(hours=1)))
    appels, _, _ = await _jouer(client, monkeypatch, "J'ai quoi demain ?", [outils(("list_calendar_events", {"days": 3})), flux_texte("Une pose.")])
    ligne = next(li for m in appels[1]["messages"] if m.get("role") == "tool" for li in m["content"].splitlines() if "Delorme" in li)
    assert (lue in ligne) if lue else ("dates dans la description" not in ligne)


def test_mille_horloges_contre_un_calcul_a_part():
    """La personne dit le jour à sa façon, le mail l'écrit en entier. Juste, rien ne se dit ; décalé, le doute se dit. Graine 94."""
    import random

    mois = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre"]
    semaine = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
    tirage, faux, muets = random.Random(94), [], []

    def ecrire(jour, forme):
        un = "1er" if jour.day == 1 else str(jour.day)
        return {"tout": f"{semaine[jour.weekday()]} {un} {mois[jour.month - 1]} {jour.year}", "sans an": f"{semaine[jour.weekday()]} {un} {mois[jour.month - 1]}",
                "chiffres": f"le {jour.day:02d}/{jour.month:02d}/{jour.year}"}[forme]

    for _ in range(1000):
        aujourd_hui = date(2026, 1, 1) + timedelta(days=tirage.randrange(730))
        genre = tirage.choice(["demain", "semaine", "date", "jours"])
        ecart = {"demain": 1, "semaine": tirage.randrange(1, 8), "date": tirage.randrange(1, 300), "jours": tirage.randrange(2, 60)}[genre]
        cible = aujourd_hui + timedelta(days=ecart)
        dit = {"demain": "demain", "semaine": semaine[cible.weekday()], "date": f"le {cible.day} {mois[cible.month - 1]}", "jours": f"dans {ecart} jours"}[genre]
        mail = f"Bonjour, l'atelier sera fermé {ecrire(cible, tirage.choice(['tout', 'sans an', 'chiffres']))}."
        if dates_du_mail.a_verifier(mail, None, f"Préviens tous mes clients que je ferme {dit}", aujourd_hui=aujourd_hui):
            faux.append((aujourd_hui, dit, mail))
        autre = cible + timedelta(days=tirage.randrange(15, 40))
        if genre == "date" and not dates_du_mail.a_verifier(f"Fermé {ecrire(autre, 'tout')}.", None, f"Je ferme {dit}", aujourd_hui=aujourd_hui):
            muets.append((aujourd_hui, dit, autre))
    assert not faux, f"{len(faux)} : {faux[:3]}"
    assert not muets, f"{len(muets)} : {muets[:3]}"


@pytest.mark.parametrize(("dit", "mail", "doute"), [
    ("qu'on rouvre lundi", "Réouverture le lundi 11 janvier 2027.", True), ("qu'on rouvre lundi prochain", "Réouverture le lundi 11 janvier 2027.", True),
    ("que je suis fermé mardi", "Fermé mardi 12 janvier.", True), ("que je suis fermé mardi", "Fermé mardi 5 janvier.", True),
    ("qu'on rouvre lundi", "Réouverture le lundi 4 janvier 2027.", False), ("qu'on rouvre lundi en huit", "Réouverture le lundi 11 janvier 2027.", False),
    ("qu'on rouvre le lundi d'après", "Réouverture le lundi 11 janvier 2027.", False), ("qu'on rouvre mardi dans deux semaines", "Réouverture le mardi 12 janvier.", False),
    ("que je ferme de lundi à vendredi", "Fermé du lundi 4 au vendredi 8 janvier.", False), ("que je ferme de mercredi à lundi", "Fermé du mercredi 30 décembre au lundi 4 janvier.", False),
    ("que je ferme vendredi prochain", "Fermé vendredi 8 janvier.", False), ("que je ferme le deuxième lundi de janvier", "Fermé lundi 11 janvier.", False),
    ("que je ferme tous les lundis", "Fermé lundi 4 janvier, lundi 11 janvier et lundi 25 janvier.", False),
])
def test_un_jour_nomme_est_le_premier_qui_vient(dit, mail, doute):
    """« On rouvre lundi », et toute la clientèle lisait le lundi d'après, sans un mot sur la carte."""
    assert bool(dates_du_mail.a_verifier(mail, None, f"Préviens tous mes clients {dit}", aujourd_hui=LUNDI_28)) is doute
