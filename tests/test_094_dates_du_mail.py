"""j-courrier-015. Le modèle ne déduit aucune date de réouverture des congés."""

import json

import pytest
from app.models.entities import Calendar, CalendarEvent

from tests import test_094_mail_a_tous as envoi_groupe
from tests.test_092_relance_annoncee_sans_outil import _jouer, flux_texte
from tests.test_093_changer_depuis_la_conversation import outils, ranger
from tests.test_094_destinataires_du_mail import DEMANDES
from tests.test_094_mail_a_tous import MAIL
from tests.test_094_pdf_au_mail import accord

boite, carnet = envoi_groupe.boite, envoi_groupe.carnet

LECTURE = outils(("list_calendar_events", {"time_min": "2027-01-01", "time_max": "2027-02-08"}))
JUSTE = {**MAIL, "body": "Bonjour, la boutique sera fermée du lundi 11 janvier au vendredi 5 février 2027 inclus."}
FAUX = {**JUSTE, "body": JUSTE["body"] + " Réouverture le lundi 8 février."}


@pytest.fixture
async def boutique(carnet):
    await ranger(Calendar(id="local", summary="Boutique", provider="local", timezone="Europe/Paris"),
                 CalendarEvent(id="hiver", calendar_id="local", summary="Boutique fermée, révision du parc",
                               all_day=True, start_date="2027-01-11", end_date="2027-02-05"))
    return carnet


def annonce_et_carte(annonce, mail):
    return flux_texte(annonce).splitlines()[0] + "\n\n" + outils(("send_email", mail))


async def envoyer(client, boutique, cartes, voulu):
    assert set(cartes) == {"send_email"}
    fil, carte = cartes["send_email"]["conversation_id"], cartes["send_email"]["confirmation"]
    assert carte["arguments"]["body"] == voulu["body"]
    assert carte["arguments"]["subject"] == voulu["subject"]
    assert (await client.get(f"/api/chat/conversations/{fil}/confirmations")).json()["confirmations"] == [carte]
    boutique.send_message.assert_not_called()
    await accord(client, fil, carte)
    boutique.send_message.assert_awaited_once()
    mail = boutique.send_message.await_args.args[0]
    assert mail.body == voulu["body"] and mail.subject == voulu["subject"]
    assert len(mail.bcc) == 3 and not mail.to and not mail.cc


@pytest.mark.parametrize("demande", DEMANDES[3:])
async def test_la_date_inventee_est_corrigee_avant_la_carte(client, boutique, monkeypatch, demande):
    appels, cartes, texte = await _jouer(client, monkeypatch, demande, [
        LECTURE, annonce_et_carte("Je prépare un mail avec réouverture le 8 février.", FAUX),
        outils(("send_email", JUSTE)), flux_texte("Vérifie la carte.")])
    assert "05/02/2027" in str(appels[1])
    await envoyer(client, boutique, cartes, JUSTE)
    assert "8 février" not in texte
    assert len(appels) == 4 and "réouverture" in json.dumps(appels[2]["messages"][-1], ensure_ascii=False)


@pytest.mark.parametrize("erreur", [
    {"subject": "Réouverture le 08/02/2027"}, {"body": "Nous revenons le 2027-02-08."},
    {"body": "Réouverture le <b>8</b>&nbsp;février 2027.", "is_html": True},
    {"body": "Fermeture du 10 janvier au 5 février."}, {"body": "Fermeture jusqu’au jeudi 5 février."},
    {"body": "Fermeture jusqu’au 5 février 2028."},
])
async def test_si_le_modele_persiste_la_carte_dit_la_date_a_verifier(client, boutique, monkeypatch, erreur):
    """Refuser la carte empêchait aussi d'écrire « fermé lundi 4 janvier » : le doute se dit, la personne tranche."""
    proposition = outils(("send_email", {**JUSTE, **erreur}))
    appels, cartes, _ = await _jouer(client, monkeypatch, DEMANDES[3], [
        LECTURE, proposition, proposition, flux_texte("Il manque une date.")])
    assert len(appels) == 4 and "DATE À VÉRIFIER" in json.dumps(appels[2]["messages"], ensure_ascii=False)
    note = cartes["send_email"]["confirmation"]["arguments"]["a_savoir"]
    assert note.startswith("À vérifier avant d’envoyer") and any(d in note for d in ("8 février", "2027-02-08", "10 janvier", "5 février"))
    boutique.send_message.assert_not_called()


async def test_une_reponse_inexacte_ne_contredit_pas_le_mail(client, boutique, monkeypatch):
    _, cartes, texte = await _jouer(client, monkeypatch, DEMANDES[3], [
        LECTURE, outils(("send_email", JUSTE)), flux_texte("Réouverture le **8 février**.")])
    assert "8 février" not in texte and "carte" in texte.lower()
    await envoyer(client, boutique, cartes, JUSTE)


@pytest.mark.parametrize("demande", DEMANDES[:3])
async def test_dates_exactes_sur_la_carte_du_premier_coup(client, carnet, monkeypatch, demande):
    await ranger(Calendar(id="local", summary="Atelier", provider="local", timezone="Europe/Paris"),
                 CalendarEvent(id="conges", calendar_id="local", summary="Atelier fermé, congés d’hiver",
                               all_day=True, start_date="2027-01-08", end_date="2027-01-17"))
    message = {**MAIL, "subject": "Nos congés du 8 au 17 janvier", "body": "Fermeture du 08/01/2027 au 17/01/2027 inclus."}
    appels, cartes, _ = await _jouer(client, monkeypatch, demande, [
        LECTURE, outils(("send_email", message)), flux_texte("Vérifie la carte.")])
    assert len(appels) == 3 and "17/01/2027" in str(appels[1])
    await envoyer(client, carnet, cartes, message)


@pytest.mark.parametrize("demande", [
    "Tu as mes congés d’hiver dans le planning. Un courriel général à ceux que je facture serait utile.",
    "Fais tourner le mot dans les boîtes de toute la clientèle pour les congés inscrits au calendrier.",
    "Quand le magasin baisse-t-il le rideau cette année ? Vérifie et avertis chaque acheteur par courriel.",
])
async def test_dates_du_planning_dites_autrement(client, boutique, monkeypatch, demande):
    _, cartes, texte = await _jouer(client, monkeypatch, demande, [
        LECTURE, outils(("send_email", FAUX)), outils(("send_email", JUSTE)), flux_texte("Voici la carte.")])
    await envoyer(client, boutique, cartes, JUSTE)
    assert "8 février" not in texte


async def test_une_date_dans_un_titre_ou_une_borne_de_recherche_ne_prouve_rien(client, boutique, monkeypatch):
    await ranger(Calendar(id="autre", summary="Stage du 8 février", provider="local", timezone="Europe/Paris"),
                 CalendarEvent(id="stage", calendar_id="autre", summary="Retour le 8 février", all_day=True,
                               start_date="2027-01-02", end_date="2027-01-02"))
    _, cartes, _ = await _jouer(client, monkeypatch, DEMANDES[3], [
        LECTURE, outils(("send_email", FAUX)), outils(("send_email", JUSTE)), flux_texte("Vérifie la carte.")])
    await envoyer(client, boutique, cartes, JUSTE)


async def test_un_jour_de_reprise_effectivement_lu_est_permis(client, boutique, monkeypatch):
    await ranger(CalendarEvent(id="ouverture", calendar_id="local", summary="Réouverture de la boutique", all_day=True,
                               start_date="2027-02-08", end_date="2027-02-08"))
    lecture = outils(("list_calendar_events", {"time_min": "2027-01-01", "time_max": "2027-02-20"}))
    _, cartes, texte = await _jouer(client, monkeypatch, DEMANDES[3], [
        lecture, outils(("send_email", FAUX)), flux_texte("Réouverture le 8 février.")])
    await envoyer(client, boutique, cartes, FAUX)
    assert "8 février" in texte


async def test_le_jour_donné_par_la_personne_peut_completer_les_conges(client, boutique, monkeypatch):
    _, cartes, _ = await _jouer(client, monkeypatch, DEMANDES[3] + ". On reprend le lundi 8 février.", [
        LECTURE, outils(("send_email", FAUX)), flux_texte("Vérifie la carte.")])
    await envoyer(client, boutique, cartes, FAUX)


async def test_pas_de_date_de_recherche_comme_evenement(client, carnet, monkeypatch):
    await ranger(Calendar(id="local", summary="Atelier", provider="local", timezone="Europe/Paris"))
    _, cartes, _ = await _jouer(client, monkeypatch, DEMANDES[5], [
        LECTURE, outils(("send_email", FAUX)), flux_texte("Aucune date vérifiable.")])
    assert not cartes
    carnet.send_message.assert_not_called()


@pytest.mark.parametrize("texte", [
    "Nous rouvrons le 8 févr. 2027.", "Absence du 9 au 17 janvier 2027.", "De retour le lundi 8.",
    "Réouverture le 08.02.2027.", "Reprise le 08-02-2027.", "Reprise lundi 8 février 2027.",
])
def test_autres_ecritures_des_dates(texte):
    from datetime import date

    from app.services.dates_du_mail import sans_source

    assert sans_source(texte, {date(2027, 1, 11), date(2027, 1, 17), date(2027, 2, 5)}, "")


@pytest.mark.parametrize("texte", [
    "Du 11 au 17 janvier 2027.", "Du 11-01-2027 au 17-01-2027.", "Au 5 févr. 2027.",
    "Du 11/01/27 au 05/02/27.", "Le premier atelier coûte 27,50 €.", "Nos horaires de 9 h à 17 h.",
])
def test_lettres_et_chiffres_justes(texte):
    from datetime import date

    from app.services.dates_du_mail import sans_source

    assert not sans_source(texte, {date(2027, 1, 11), date(2027, 1, 17), date(2027, 2, 5)}, "")


@pytest.mark.parametrize("texte", [
    "Chaque 1/2 journée de location vous revient à 24.90 €.", "Accueil 9-17 h.",
    "Nouveau tarif 12.05 € pour la sortie, rendez-vous à 9 h.", "Une remise de 1/3 sur le prix du tandem.",
])
async def test_un_tarif_sans_agenda_n_est_pas_une_date(client, carnet, monkeypatch, texte):
    mail = {**MAIL, "subject": "Nos tarifs", "body": texte}
    _, cartes, _ = await _jouer(client, monkeypatch, "Écris à tous mes clients pour les nouveaux tarifs.", [
        outils(("send_email", mail)), flux_texte("Vérifie la carte.")])
    await envoyer(client, carnet, cartes, mail)


async def test_un_tour_ne_prete_pas_ses_dates_au_suivant(client, boutique, monkeypatch):
    _, cartes, _ = await _jouer(client, monkeypatch, DEMANDES[3], [
        LECTURE, outils(("send_email", JUSTE)), flux_texte("Vérifie la carte.")])
    assert set(cartes) == {"send_email"}
    autre = outils(("list_calendar_events", {"time_min": "2027-03-01", "time_max": "2027-03-15"}))
    _, seconde, _ = await _jouer(client, monkeypatch, DEMANDES[3], [
        autre, outils(("send_email", JUSTE)), flux_texte("Je ne retrouve pas les dates.")])
    assert not seconde
    boutique.send_message.assert_not_called()


@pytest.mark.parametrize("texte", [
    "Réouverture le 8/2.", "Retour le 08.02.", "Je reprends le 8.2 à 10 h.",
    "Fermeture du 11/01 au 5/2, reprise le 8/2 à 9 h.", "Réouverture le 08/02, à 9 h.",
])
async def test_jour_de_reprise_en_chiffres(client, boutique, monkeypatch, texte):
    mail = {**JUSTE, "body": JUSTE["body"] + " " + texte}
    _, cartes, _ = await _jouer(client, monkeypatch, DEMANDES[3], [
        LECTURE, outils(("send_email", mail)), outils(("send_email", JUSTE)), flux_texte("Vérifie la carte.")])
    await envoyer(client, boutique, cartes, JUSTE)


@pytest.mark.parametrize("texte", [
    "Nos horaires du matin, 9-12 h.", "Accueil de 09:00-12:00 et de 14:00-18:00.",
    "Le samedi de 9 h à 12 h, jugez sur place.", "La formule à 12.05 € pour 1/2 journée.",
])
async def test_horaires_sans_date(client, carnet, monkeypatch, texte):
    mail = {**MAIL, "subject": "Nos horaires", "body": texte}
    _, cartes, _ = await _jouer(client, monkeypatch, "Nos horaires par mail à toute ma clientèle.", [
        outils(("send_email", mail)), flux_texte("Vérifie la carte.")])
    await envoyer(client, carnet, cartes, mail)


@pytest.mark.parametrize("texte", [
    "Réouverture le huit février.", "Je reviens lundi huit.", "Fermeture du onze au vingt et un janvier.",
    "Réouverture le vingt-et-un février.", "Retour le premier février.",
])
def test_un_jour_en_lettres_se_verifie_aussi(texte):
    from datetime import date

    from app.services.dates_du_mail import sans_source

    assert sans_source(texte, {date(2027, 1, 11), date(2027, 2, 5)}, "")


@pytest.mark.parametrize("texte", [
    "Du onze janvier au cinq février.", "Du lundi onze au dix-sept janvier 2027.",
    "Du 11/01 au 5/2.", "Le vendredi cinq.", "À l’atelier, le 5.2.", "Nous vous souhaitons un bon mois de février.",
])
def test_jours_et_mois_ecrits_autrement(texte):
    from datetime import date

    from app.services.dates_du_mail import sans_source

    assert not sans_source(texte, {date(2027, 1, 11), date(2027, 1, 17), date(2027, 2, 5)}, "")


@pytest.mark.parametrize(("demande", "annonce"), [
    ("On ferme bientôt. Mets les dates du calendrier dans un courriel général à ma clientèle.", "Retour le huit février."),
    ("Congés annuels au planning. Une annonce dans la boîte de chaque client, merci.", "On reprend le 8/2."),
    ("Mes clients doivent tous savoir par mail quand je suis en congé. Consulte l’agenda.", "Nous revenons lundi huit."),
])
async def test_dates_courtes_ou_en_lettres_du_mail_collectif(client, boutique, monkeypatch, demande, annonce):
    erreur = {**JUSTE, "body": JUSTE["body"] + " " + annonce}
    _, cartes, texte = await _jouer(client, monkeypatch, demande, [
        LECTURE, annonce_et_carte(annonce, erreur), outils(("send_email", JUSTE)), flux_texte("Vérifie la carte.")])
    assert annonce not in texte
    await envoyer(client, boutique, cartes, JUSTE)
