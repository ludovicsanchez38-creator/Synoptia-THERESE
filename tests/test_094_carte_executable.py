"""0.94, relecture du 28/12. Une carte affichée s'exécute.

Le rappel demandé pour une heure passée, l'échéance écrite à la française, la fin avant le début : la carte se posait,
la personne disait oui, et rien n'était enregistré. Le modèle l'apprend maintenant avant la carte, et corrige. Le même
appel répété au même tour faisait deux cartes, donc deux factures. Données inventées."""

from datetime import date, datetime, timedelta

import pytest
from app.models.database import get_session_context
from app.models.entities import Calendar, CalendarEvent, Contact, Invoice, Programmation, Task
from app.services import carte_executable
from sqlmodel import select

from tests.test_092_relance_annoncee_sans_outil import flux_texte
from tests.test_093_changer_depuis_la_conversation import outils, ranger
from tests.test_094_cartes_voisines import client_de, demander
from tests.test_094_pdf_au_mail import accord, boite  # noqa: F401

DEMAIN = (date.today() + timedelta(days=1)).isoformat()
LIGNES = [{"description": "Pose", "quantity": 1, "unit_price_ht": 100, "tva_rate": 20}]


def rappel(**champs):
    return "programmer", {"type": "rappel", "texte": "Couper le four", "date": DEMAIN, "heure": "09:00", **champs}


def rendez_vous(**champs):
    return "create_calendar_event", {"summary": "Visite", "start": DEMAIN + "T10:00:00", "end": DEMAIN + "T11:00:00", **champs}


FAUX = {
    "rappel, heure passée": (rappel(date=date.today().isoformat(), heure=(datetime.now() - timedelta(minutes=2)).strftime("%H:%M")), "déjà passé"),
    "rappel, « 9h »": (rappel(heure="9h"), "HH:MM"),
    "rappel, date française": (rappel(date="31/01/2027"), "AAAA-MM-JJ"),
    "tâche, échéance française": (("create_task", {"title": "Commander", "due_date": "31/01/2027"}), "AAAA-MM-JJ"),
    "tâche, priorité française": (("create_task", {"title": "Commander", "priority": "haute"}), "medium"),
    "contact, adresse incomplète": (("create_contact", {"first_name": "Luc", "last_name": "Petit", "email": "luc@exemple"}), "nom@domaine"),
    "rendez-vous, sans titre": (rendez_vous(summary=""), "le titre"),
    "rendez-vous, fin avant début": (rendez_vous(end=DEMAIN + "T09:00:00"), "après son début"),
    "devis, validité française": (("create_invoice", {"document_type": "devis", "lines": LIGNES, "due_date": "31/01/2027"}), "AAAA-MM-JJ"),
    "facture, prestation en lettres": (("create_invoice", {"document_type": "facture", "lines": LIGNES, "service_date": "décembre 2026"}), "AAAA-MM-JJ"),
}
JUSTES = {
    "rappel, 9:00": rappel(heure="9:00"),
    "tâche, jour seul": ("create_task", {"title": "Commander", "due_date": DEMAIN}),
    "contact, entreprise seule": ("create_contact", {"company": "Durand SARL"}),
    "rendez-vous, journée entière": rendez_vous(start=DEMAIN, end=DEMAIN),
    "rendez-vous, participants en liste": rendez_vous(attendees=["zoe@exemple.test", "paul@exemple.test"]),
    "devis, validité": ("create_invoice", {"document_type": "devis", "lines": LIGNES, "due_date": (date.today() + timedelta(days=20)).isoformat()}),
    "facture à réception": ("create_invoice", {"document_type": "facture", "lines": LIGNES, "due_date": date.today().isoformat()}),
}


async def jouer(client, monkeypatch, *appels):
    await ranger(Calendar(id="local", summary="Mon calendrier", provider="local", timezone="Europe/Paris"))
    zoe = await client_de()
    prets = [outils(*[(nom, {**arguments, "contact_id": zoe} if nom == "create_invoice" else arguments) for nom, arguments in tour]) for tour in appels]
    return await demander(client, monkeypatch, "Pour Zoé : le rappel, la tâche, le contact, le rendez-vous, le devis ou la facture", *prets, flux_texte("Vérifie."))


async def compter():
    total = 0
    async with get_session_context() as session:
        for classe in (Programmation, Task, Contact, CalendarEvent, Invoice):
            total += len((await session.execute(select(classe))).scalars().all())
    return total


@pytest.mark.parametrize("cas", FAUX)
async def test_ce_que_le_clic_refuserait_revient_au_modele(client, poste_a_paris, monkeypatch, boite, cas):  # noqa: F811
    appel, attendu = FAUX[cas]
    _, cartes, _, appels = await jouer(client, monkeypatch, [appel])
    assert not cartes
    lu = appels[1]["messages"][-1]["content"]
    assert "Aucune carte posée" in lu and attendu in lu, lu


@pytest.mark.parametrize("cas", JUSTES)
async def test_ce_que_le_clic_accepte_garde_sa_carte(client, poste_a_paris, monkeypatch, boite, cas):  # noqa: F811
    fil, (carte,), _, _ = await jouer(client, monkeypatch, [JUSTES[cas]])
    avant = await compter()
    rendu = (await accord(client, fil, carte)).json()
    assert rendu["status"] == "executed" and await compter() == avant + 1, rendu


@pytest.mark.parametrize("debut,duree", [(DEMAIN + "T10:00:00", "10:00"), (DEMAIN, "la journée")])
async def test_un_rendez_vous_sans_fin_en_recoit_une_sur_la_carte(client, poste_a_paris, monkeypatch, boite, debut, duree):  # noqa: F811
    nom, champs = rendez_vous(start=debut)
    champs.pop("end")
    fil, (carte,), _, appels = await jouer(client, monkeypatch, [(nom, champs)])
    assert carte["arguments"]["end"] and "Aucune fin donnée" in appels[1]["messages"][-1]["content"]
    assert "Événement créé" in (await accord(client, fil, carte)).json()["result"]
    async with get_session_context() as session:
        evenement, = (await session.execute(select(CalendarEvent))).scalars().all()
    if duree == "la journée":
        assert evenement.all_day
    else:
        assert (evenement.end_datetime - evenement.start_datetime) == timedelta(hours=1)


async def test_le_modele_corrige_et_la_carte_s_execute(client, poste_a_paris, monkeypatch, boite):  # noqa: F811
    fil, (carte,), _, _ = await jouer(client, monkeypatch, [rappel(heure="9h")], [rappel()])
    assert "9" in (await accord(client, fil, carte)).json()["result"]
    async with get_session_context() as session:
        assert len((await session.execute(select(Programmation))).scalars().all()) == 1


async def test_une_fiche_a_corriger_n_annonce_pas_sa_suite(client, poste_a_paris, monkeypatch, boite):  # noqa: F811
    """La fiche refusée n'a pas de carte : le devis qui l'attendait ne peut pas être « proposé juste après »."""
    luc = {"first_name": "Luc", "last_name": "Petit", "email": "luc@exemple"}
    devis = ("create_invoice", {"document_type": "devis", "lier_au_contact_en_attente": True, "lines": LIGNES})
    fil, cartes, texte, appels = await demander(client, monkeypatch, "Nouveau client Luc Petit, luc@exemple : fais-lui un devis", outils(
        ("create_contact", luc), devis), outils(("create_contact", {**luc, "email": "luc@exemple.test"}), devis))
    lus = [m["content"] for m in appels[1]["messages"] if m["role"] == "tool"]
    assert any("fiche est à corriger" in lu for lu in lus), lus
    fiche, = cartes
    suite, = (await accord(client, fil, fiche)).json()["confirmations"]
    assert suite["tool_name"] == "create_invoice"


@pytest.mark.parametrize("appel", [
    ("create_task", {"title": "Acheter du sable"}), rappel(), rendez_vous(), ("create_invoice", {"document_type": "facture", "lines": LIGNES}),
], ids=lambda a: a[0])
async def test_un_appel_repete_ne_fait_qu_une_carte(client, poste_a_paris, monkeypatch, boite, appel):  # noqa: F811
    _, cartes, _, _ = await jouer(client, monkeypatch, [appel, appel])
    assert len(cartes) == 1


async def test_deux_pieces_distinctes_gardent_deux_cartes(client, poste_a_paris, monkeypatch, boite):  # noqa: F811
    """« La facture de novembre et celle de décembre », puis deux devis identiques demandés expressément."""
    def facture(**champs):
        return "create_invoice", {"document_type": "facture", "lines": LIGNES, **champs}
    _, cartes, _, _ = await jouer(client, monkeypatch, [facture(service_date="2026-11-30"), facture(service_date="2026-12-28")])
    assert len(cartes) == 2
    _, cartes, _, _ = await demander(client, monkeypatch, "Deux devis identiques pour Zoé", outils(
        *[("create_invoice", {"document_type": "devis", "contact_id": cartes[0]["arguments"]["contact_id"], "lines": LIGNES, "piece_distincte": True})] * 2))
    assert len(cartes) == 2


def test_les_controles_portent_sur_toutes_les_creations():
    """Un nouvel outil de création rejoint la liste, ou dit pourquoi il n'a rien à vérifier."""
    assert carte_executable.CREATIONS - set(carte_executable._CONTROLES) == {"create_project"}
