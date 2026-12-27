"""0.93 : « reporte mon rappel », « décale à vendredi même heure », « c'est fait », « son numéro a changé »,
« oublie ce que je t'ai dit sur le mercredi » finissaient par « va dans tel écran ».

Un seul outil retrouve l'élément, montre une carte (avant, après) et n'écrit rien avant l'accord. Le doute
ne pose jamais de carte. Personnes, numéros et rendez-vous inventés."""
import json
from datetime import UTC, date, datetime, time, timedelta

import pytest
from app.models.database import get_session_context
from app.models.entities import (
    Calendar,
    CalendarEvent,
    Contact,
    Conversation,
    MemoryCard,
    Programmation,
    Task,
)
from app.services import changements, memory_cards
from app.services.providers.base import LLMProvider
from app.services.workspace_tools import execute_workspace_tool
from sqlmodel import select

from tests.test_092_relance_annoncee_sans_outil import _jouer, flux_texte
from tests.test_chat_contact_puis_tache import flux_outils

OUTIL = changements.OUTIL
JEUDI = date.today() + timedelta(days=(3 - date.today().weekday()) % 7 + 7)
VENDREDI = JEUDI + timedelta(days=1)


async def ranger(*lignes):
    async with get_session_context() as session:
        session.add_all(lignes)
        await session.commit()
        return [ligne.id for ligne in lignes]


async def preparer(**arguments):
    async with get_session_context() as session:
        return await changements.preparer(arguments, session, None, "global", None)


async def confirmer(carte):
    async with get_session_context() as session:
        return json.loads(await execute_workspace_tool(OUTIL, carte, session))


async def relire(classe, identifiant):
    async with get_session_context() as session:
        return await session.get(classe, identifiant)


def rappel(texte, jours=1, heure="09:00"):
    return Programmation(genre="rappel", texte=texte, heure=heure, derniere_echeance="2026-01-01T00:00",
                         le=(date.today() + timedelta(days=jours)).isoformat())


def rendez_vous(titre, jour=JEUDI, debut=17, duree=1, **champs):
    return CalendarEvent(id=f"rdv-{titre}-{jour}-{debut}", calendar_id="local", summary=titre,
                         start_datetime=datetime.combine(jour, time(debut)), end_datetime=datetime.combine(jour, time(debut)) + timedelta(hours=duree), **champs)


@pytest.fixture
async def agenda(client, poste_a_paris):
    await ranger(Calendar(id="local", summary="Mon calendrier", provider="local", timezone="Europe/Paris"))
    return client


# --- Les cinq gestes demandés, jusqu'à la base ------------------------------------------------------


async def test_un_rappel_se_reporte_sans_se_dedoubler(client):
    (identifiant,) = await ranger(rappel("Appeler l'assurance", jours=2))
    demain = date.today() + timedelta(days=1)
    carte = await preparer(quoi="rappel", geste="modifier", cible="assurance", date=demain.isoformat(), heure="10:00")
    assert carte["element"] == "Rappel « Appeler l'assurance »" and "9\u00a0h" in carte["avant"] and carte["apres"] == "demain à 10\u00a0h"
    assert (await relire(Programmation, identifiant)).heure == "09:00", "rien ne s'écrit avant l'accord"
    recu = await confirmer(carte)
    assert recu["success"] and "demain à 10\u00a0h" in recu["message"]
    async with get_session_context() as session:
        actifs = (await session.execute(select(Programmation).where(Programmation.actif))).scalars().all()
    assert [(p.id, p.le, p.heure, p.texte) for p in actifs] == [(identifiant, demain.isoformat(), "10:00", "Appeler l'assurance")]


async def test_celui_de_9_h_designe_un_rappel_parmi_deux(client):
    neuf, quatorze = await ranger(rappel("Appeler Karim"), rappel("Appeler Karim", heure="14:00"))
    demain = date.today() + timedelta(days=1)
    with pytest.raises(changements.Refus, match="Plusieurs rappels"):
        await preparer(quoi="rappel", geste="annuler", cible="Appeler Karim")
    carte = await preparer(quoi="rappel", geste="annuler", cible="Appeler Karim", moment_actuel=f"{demain.isoformat()}T09:00")
    assert (await confirmer(carte))["success"]
    assert not (await relire(Programmation, neuf)).actif and (await relire(Programmation, quatorze)).actif


async def test_un_rendez_vous_se_decale_a_la_meme_heure_et_garde_sa_duree(agenda):
    (identifiant,) = await ranger(rendez_vous("Rendez-vous chez Mme Delorme", duree=2, location="Chez elle"))
    carte = await preparer(quoi="rendez_vous", geste="modifier", cible="rendez-vous Delorme", date=VENDREDI.isoformat())
    assert "17\u00a0h à 19\u00a0h" in carte["avant"] and "vendredi" in carte["apres"] and "17\u00a0h à 19\u00a0h" in carte["apres"]
    assert (await confirmer(carte))["success"]
    evenement = await relire(CalendarEvent, identifiant)
    assert (evenement.start_datetime, evenement.end_datetime) == (datetime.combine(VENDREDI, time(17)), datetime.combine(VENDREDI, time(19)))
    assert evenement.location == "Chez elle"


async def test_la_carte_dit_ce_qui_occupe_deja_le_nouveau_creneau(agenda):
    await ranger(rendez_vous("Comptable", debut=14), rendez_vous("Gaines", jour=VENDREDI, debut=14))
    carte = await preparer(quoi="rendez_vous", geste="modifier", cible="comptable", date=VENDREDI.isoformat())
    assert "« Gaines »" in carte["a_savoir"]


async def test_des_conges_se_deplacent_en_journees_entieres(agenda):
    (identifiant,) = await ranger(CalendarEvent(id="conges", calendar_id="local", summary="Congés", all_day=True,
                                                start_date=JEUDI.isoformat(), end_date=(JEUDI + timedelta(days=3)).isoformat()))
    nouveau = JEUDI + timedelta(days=7)
    carte = await preparer(quoi="rendez_vous", geste="modifier", cible="congés", date=nouveau.isoformat())
    assert (await confirmer(carte))["success"]
    evenement = await relire(CalendarEvent, identifiant)
    assert (evenement.start_date, evenement.end_date, evenement.all_day) == (nouveau.isoformat(), (nouveau + timedelta(days=3)).isoformat(), True)


async def test_des_conges_poses_de_minuit_a_minuit_se_prolongent(agenda):
    """Posés avant que l'agenda ne sache dire des journées : du jeudi au lundi inclus."""
    (identifiant,) = await ranger(CalendarEvent(id="vieux", calendar_id="local", summary="Congés", start_datetime=datetime.combine(JEUDI, time.min),
                                                end_datetime=datetime.combine(JEUDI + timedelta(days=5), time.min)))
    fin = JEUDI + timedelta(days=6)
    carte = await preparer(quoi="rendez_vous", geste="modifier", cible="congés", fin=fin.isoformat())
    assert carte["element"] == "Dans ton agenda, « Congés »" and "journées entières" in carte["avant"] and "lundi" in carte["avant"]
    assert (await confirmer(carte))["success"]
    evenement = await relire(CalendarEvent, identifiant)
    assert (evenement.start_date, evenement.end_date, evenement.all_day) == (JEUDI.isoformat(), fin.isoformat(), True)


async def test_le_rappel_du_rendez_vous_deplace_se_signale(agenda):
    ecart = (JEUDI - date.today()).days
    await ranger(rendez_vous("Rendez-vous chez le comptable", debut=14), rappel("Rendez-vous chez le comptable à 14 h", jours=ecart, heure="13:00"),
                 rappel("Appeler Karim", jours=ecart))
    carte = await preparer(quoi="rendez_vous", geste="modifier", cible="comptable", date=VENDREDI.isoformat())
    assert carte["element"] == "« Rendez-vous chez le comptable »", "le genre ne se redit pas"
    assert "Un rappel en parle aussi" in carte["a_savoir"] and "13\u00a0h" in carte["a_savoir"] and "Karim" not in carte["a_savoir"]


async def test_un_rendez_vous_s_annule(agenda):
    (identifiant,) = await ranger(rendez_vous("Visite Rossi"))
    recu = await confirmer(await preparer(quoi="rendez_vous", geste="annuler", cible="Rossi"))
    assert recu["success"] and "supprimé" in recu["message"] and await relire(CalendarEvent, identifiant) is None


async def test_une_tache_faite_se_note_faite(client):
    faite, autre = await ranger(Task(title="Tirer les gaines"), Task(title="Poser le tableau"))
    recu = await confirmer(await preparer(quoi="tache", geste="terminer", cible="les gaines"))
    assert recu["success"] and "terminée" in recu["message"]
    tache = await relire(Task, faite)
    assert tache.status == "done" and tache.completed_at is not None and (await relire(Task, autre)).status == "todo"


async def test_une_tache_se_reporte_et_garde_son_heure(client):
    (identifiant,) = await ranger(Task(title="Envoyer le devis", due_date=datetime.combine(JEUDI, time(11))))
    await confirmer(await preparer(quoi="tache", geste="modifier", cible="devis", date=VENDREDI.isoformat()))
    assert (await relire(Task, identifiant)).due_date == datetime.combine(VENDREDI, time(11))


async def test_un_numero_qui_change_se_corrige_sur_la_fiche(client):
    (identifiant,) = await ranger(Contact(first_name="Martine", last_name="Delorme", phone="06 00 22 33 44", email="martine@exemple.test"))
    carte = await preparer(quoi="contact", geste="modifier", cible="Mme Delorme", phone="06 99 88 77 66")
    assert carte["avant"] == "Téléphone : 06 00 22 33 44" and carte["apres"] == "Téléphone : 06 99 88 77 66"
    assert (await confirmer(carte))["success"]
    contact = await relire(Contact, identifiant)
    assert (contact.phone, contact.email) == ("06 99 88 77 66", "martine@exemple.test")


async def test_une_fiche_memoire_s_oublie(client):
    identifiant = (await memory_cards.ecrire({"kind": "preference", "subject": "disponibilité", "title": "Disponibilité du mercredi après-midi",
                                              "content": "Je ne travaille pas le mercredi après-midi"}))["id"]
    autre = (await memory_cards.ecrire({"kind": "preference", "subject": "style", "title": "Réponses courtes", "content": "Je veux des réponses courtes"}))["id"]
    assert (await confirmer(await preparer(quoi="fiche_memoire", geste="annuler", cible="mercredi")))["success"]
    assert await relire(MemoryCard, identifiant) is None and await relire(MemoryCard, autre) is not None


async def test_le_point_s_arrete(client):
    (identifiant,) = await ranger(Programmation(genre="point", heure="08:00", jours="12345", derniere_echeance="2026-01-01T00:00"))
    assert (await confirmer(await preparer(quoi="point", geste="annuler", cible="point du matin")))["success"]
    assert not (await relire(Programmation, identifiant)).actif


# --- Le doute ne pose pas de carte --------------------------------------------------------------------


async def test_rien_ne_correspond_et_la_personne_l_apprend(client):
    await ranger(Task(title="Tirer les gaines"))
    with pytest.raises(changements.Refus, match="Aucune tâche") as refus:
        await preparer(quoi="tache", geste="terminer", cible="carrelage")
    assert "Tirer les gaines" in str(refus.value)


async def test_une_fiche_introuvable_ne_revele_pas_les_autres(client):
    await memory_cards.ecrire({"kind": "preference", "subject": "horaires", "title": "Titre à ne pas dire", "content": "Contenu"})
    with pytest.raises(changements.Refus) as refus:
        await preparer(quoi="fiche_memoire", geste="annuler", cible="mercredi")
    assert "Titre à ne pas dire" not in str(refus.value)


async def test_une_serie_ne_se_change_qu_avec_un_choix_explicite(agenda):
    """0.94, demande 13. La carte remplace le refus, l’accord seul ne suffit pas."""
    (identifiant,) = await ranger(rendez_vous("Réunion d'équipe", recurrence=json.dumps(["RRULE:FREQ=WEEKLY"])))
    carte = await preparer(quoi="rendez_vous", geste="modifier", cible="réunion d'équipe", heure="10:00")
    assert "se répète" in carte["a_savoir"] and "série" in carte["_choix_serie"]["ensemble"]
    assert not (await confirmer(carte))["success"]
    assert (await relire(CalendarEvent, identifiant)).start_datetime == datetime.combine(JEUDI, time(17))
    assert (await confirmer({**carte, "_portee_rendez_vous": "serie"}))["success"]
    assert (await relire(CalendarEvent, identifiant)).start_datetime == datetime.combine(JEUDI, time(10))


@pytest.mark.parametrize("arguments,motif", [
    ({"quoi": "rappel", "geste": "modifier", "date": (date.today() - timedelta(days=3)).isoformat()}, "déjà passé"),
    ({"quoi": "rappel", "geste": "modifier", "date": "demain"}, "AAAA-MM-JJ"),
    ({"quoi": "rappel", "geste": "modifier", "heure": "10h"}, "HH:MM"),
    ({"quoi": "rappel", "geste": "modifier"}, "Rien ne change"),
    ({"quoi": "contact", "geste": "annuler"}, "Clients"),
    ({"quoi": "facture", "geste": "annuler"}, "Seul le geste modifier est possible sur un brouillon"),
    ({"quoi": "inconnu", "geste": "annuler"}, "quoi vaut"),
])
async def test_une_demande_impossible_repart_au_modele(client, arguments, motif):
    await ranger(rappel("Appeler Karim"))
    with pytest.raises(changements.Refus, match=motif):
        await preparer(cible="Karim", **arguments)


async def test_un_element_change_entre_temps_n_est_pas_ecrase(agenda):
    (tache, evenement) = await ranger(Task(title="Envoyer le devis"), rendez_vous("Comptable"))
    cartes = [await preparer(quoi="tache", geste="annuler", cible="devis"), await preparer(quoi="rendez_vous", geste="annuler", cible="comptable")]
    async with get_session_context() as session:
        (await session.get(Task, tache)).updated_at = datetime.now(UTC) + timedelta(minutes=1)
        deplace = await session.get(CalendarEvent, evenement)
        deplace.start_datetime, deplace.end_datetime = datetime.combine(VENDREDI, time(9)), datetime.combine(VENDREDI, time(10))
        await session.commit()
    for carte in cartes:
        recu = await confirmer(carte)
        assert not recu["success"] and "a changé depuis cette carte" in recu["message"]
    assert await relire(Task, tache) is not None and await relire(CalendarEvent, evenement) is not None


async def test_un_contact_d_un_autre_dossier_reste_invisible(client):
    await ranger(Contact(first_name="Paul", last_name="Ailleurs", phone="06 00 00 00 00", scope="project", scope_id="autre"))
    async with get_session_context() as session:
        with pytest.raises(changements.Refus) as refus:
            await changements.preparer({"quoi": "contact", "geste": "modifier", "cible": "Paul Ailleurs", "phone": "06 11 11 11 11"},
                                       session, None, "project", "celui-ci")
    assert "Ailleurs" not in str(refus.value)


# --- Après un document : ce qui n'enregistre aucun texte reste ouvert ----------------------------------


@pytest.mark.parametrize("arguments,ailleurs", [
    ({"geste": "annuler"}, False), ({"geste": "terminer"}, False), ({"geste": "modifier", "date": "2027-01-08"}, False),
    ({"geste": "modifier", "phone": "0699887766"}, False), ({"geste": "modifier", "phone": "0611223344"}, True),
    ({"geste": "modifier", "lieu": "12 rue du Marché"}, True),
])
def test_un_texte_que_la_personne_n_a_pas_dit_se_reconnait(arguments, ailleurs):
    assert changements.texte_venu_d_ailleurs(arguments, "Son numéro a changé, c'est le 06 99 88 77 66") is ailleurs


# --- Dans la conversation --------------------------------------------------------------------------------


def outils(*appels):
    return flux_outils(LLMProvider.SYNTHETIC, list(appels))


async def test_la_carte_se_pose_et_l_accord_fait_le_geste(agenda, monkeypatch):
    (identifiant,) = await ranger(rendez_vous("Rendez-vous chez Mme Delorme"))
    _, cartes, _ = await _jouer(agenda, monkeypatch, "Décale à vendredi, même heure", [
        outils((OUTIL, {"quoi": "rendez_vous", "geste": "modifier", "cible": "Mme Delorme", "date": VENDREDI.isoformat()})),
        flux_texte("Le rendez-vous passera à vendredi, 17 h, après ton accord.")])
    assert set(cartes) == {OUTIL} and "vendredi" in cartes[OUTIL]["confirmation"]["arguments"]["apres"]
    assert (await relire(CalendarEvent, identifiant)).start_datetime.date() == JEUDI
    reponse = await agenda.post("/api/chat/confirm-tool", json={
        "confirmation_id": cartes[OUTIL]["confirmation"]["confirmation_id"], "approved": True, "conversation_id": cartes[OUTIL]["conversation_id"]})
    assert reponse.status_code == 200 and "vendredi" in reponse.json()["result"]
    assert (await relire(CalendarEvent, identifiant)).start_datetime.date() == VENDREDI


async def test_annule_tout_ce_que_j_ai_jeudi_pose_une_carte_par_element(agenda, monkeypatch):
    """Un modèle qui les demande l'un après l'autre a toutes ses cartes, et jamais deux pour le même."""
    await ranger(rendez_vous("Delorme"), rendez_vous("Comptable", debut=9))

    def annuler(cible):
        return outils((OUTIL, {"quoi": "rendez_vous", "geste": "annuler", "cible": cible}))
    _, cartes, _ = await _jouer(agenda, monkeypatch, "Annule tout ce que j'ai jeudi", [
        annuler("Delorme"), annuler("Comptable"), annuler("Delorme"), flux_texte("Deux cartes attendent.")])
    async with get_session_context() as session:
        fil = (await session.execute(select(Conversation.id))).scalars().first()
    attente = (await agenda.get(f"/api/chat/conversations/{fil}/confirmations")).json()["confirmations"]
    assert sorted(c["arguments"]["element"] for c in attente) == ["Rendez-vous « Comptable »", "Rendez-vous « Delorme »"]
    assert all(not cle.startswith("_") for c in attente for cle in c["arguments"])


async def test_sans_element_trouve_aucune_carte(agenda, monkeypatch):
    _, cartes, _ = await _jouer(agenda, monkeypatch, "Annule mon rendez-vous chez le dentiste", [
        outils((OUTIL, {"quoi": "rendez_vous", "geste": "annuler", "cible": "dentiste"})), flux_texte("Je n'en trouve aucun à ce nom.")])
    assert cartes == {}


async def test_un_contact_deja_au_carnet_mene_a_sa_correction(client, monkeypatch):
    (identifiant,) = await ranger(Contact(first_name="Martine", last_name="Delorme", phone="06 00 22 33 44"))
    appels, cartes, _ = await _jouer(client, monkeypatch, "Le numéro de Mme Delorme a changé, c'est le 06 99 88 77 66", [
        outils(("create_contact", {"first_name": "Martine", "last_name": "Delorme", "phone": "06 99 88 77 66"})),
        outils((OUTIL, {"quoi": "contact", "geste": "modifier", "cible": identifiant, "phone": "06 99 88 77 66"})), flux_texte("La fiche attend ton accord.")])
    assert set(cartes) == {OUTIL}
