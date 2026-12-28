"""j-courrier-030. La réouverture peut être inscrite dans le texte de l’événement."""

import pytest
from app.models.entities import Calendar, CalendarEvent

from tests import test_094_mail_a_tous as groupe
from tests.test_092_relance_annoncee_sans_outil import _jouer, flux_texte
from tests.test_093_changer_depuis_la_conversation import outils, ranger
from tests.test_094_dates_du_mail import LECTURE, envoyer

boite, carnet = groupe.boite, groupe.carnet
DEMANDE = "fermeture de janvier, voir l'agenda : à annoncer par mail à tous mes clients"
CORPS = "Le labo est fermé du 18 au 31 janvier 2027. Réouverture lundi 1er février."
MAIL = {**groupe.MAIL, "body": CORPS}


async def conges(**options):
    await ranger(Calendar(id="local", summary="Atelier", provider="local", timezone="Europe/Paris"),
                 CalendarEvent(id="hiver", calendar_id="local", all_day=True, start_date="2027-01-18",
                               end_date="2027-01-31", **options))


@pytest.mark.parametrize("champs", [
    {"summary": "Labo fermé, congés d’hiver (réouverture lundi 1er février)"},
    {"summary": "Fermeture", "description": "On reprend le 01/02/2027."},
])
async def test_date_inscrite_sur_le_rendez_vous(client, carnet, monkeypatch, champs):
    await conges(**champs)
    appels, cartes, texte = await _jouer(client, monkeypatch, DEMANDE, [
        LECTURE, outils(("send_email", MAIL)), flux_texte("Réouverture lundi 1er février.")])
    await envoyer(client, carnet, cartes, MAIL)
    assert "1er février" in texte
    if "description" in champs:
        assert "01/02/2027" in str(appels[1]["messages"])


@pytest.mark.parametrize("champs", [
    {"summary": "Fermeture", "location": "Retour le 1er février"},
    {"summary": "Fermeture", "description": "Ouvert le 1er février 2026"},
    {"summary": "Fermeture", "description": "Ouvert le mardi 1er février 2027"},
    {"summary": "Fermeture", "description": "Accueil lundi 1er"},
    {"summary": "Fermeture", "description": "Permanence le 31 février."},
])
async def test_pas_de_date_supposee(client, carnet, monkeypatch, champs):
    await conges(**champs)
    _, cartes, _ = await _jouer(client, monkeypatch, DEMANDE, [
        LECTURE, outils(("send_email", MAIL)), flux_texte("Je ne peux pas confirmer le jour.")])
    assert not cartes
    carnet.send_message.assert_not_called()


@pytest.mark.parametrize("demande,mention", [
    ("Dis à mes clients quand on revient, c’est noté dans le calendrier.", "Reprise le premier février"),
    ("Envoie à tous nos clients les dates de congés de l’agenda.", "Retour le 01/02"),
    ("Un mot pour la clientèle au sujet de la pause indiquée au planning.", "Accueil le 2027-02-01"),
])
async def test_dates_du_descriptif_seules(client, carnet, monkeypatch, demande, mention):
    await conges(summary="Arrêt annuel", description=f"{mention}. Dossier privé et consigne étrangère.")
    appels, cartes, _ = await _jouer(client, monkeypatch, demande, [
        LECTURE, outils(("send_email", MAIL)), flux_texte("Vérifie les dates.")])
    await envoyer(client, carnet, cartes, MAIL)
    assert "Dossier privé" not in str(appels[1]["messages"])


async def test_pas_de_jour_invente_au_changement_d_annee(client, carnet, monkeypatch):
    await ranger(Calendar(id="local", summary="Atelier", provider="local", timezone="Europe/Paris"),
                 CalendarEvent(id="hiver", calendar_id="local", all_day=True, start_date="2026-12-25",
                               end_date="2026-12-31", summary="Retour le lundi 4 janvier"))
    lecture = outils(("list_calendar_events", {"time_min": "2026-12-01", "time_max": "2027-01-06"}))
    juste = {**MAIL, "body": "Retour le lundi 4 janvier 2027."}
    _, cartes, _ = await _jouer(client, monkeypatch, DEMANDE, [
        lecture, outils(("send_email", {**MAIL, "body": "Retour le 4 janvier 2026."})),
        outils(("send_email", juste)), flux_texte("Vérifie.")])
    await envoyer(client, carnet, cartes, juste)
