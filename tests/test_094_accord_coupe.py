"""La carte est acceptée au moment où tout casse : arrêt, disque plein, base occupée. Au retour, le fil dit ce qui est vrai (relecture des pannes)."""
import json
from datetime import date, timedelta

import pytest
from app.models.database import get_session_context
from app.models.entities import Activity, Contact, Message, Task
from app.routers import chat
from app.services import action_journal, cartes_au_retour, tool_confirmations
from sqlalchemy.exc import OperationalError
from sqlmodel import select

from tests.test_092_relance_annoncee_sans_outil import _jouer, flux_texte
from tests.test_093_changer_depuis_la_conversation import outils
from tests.test_094_pdf_au_mail import boite  # noqa: F401

DEMAIN = date.today() + timedelta(days=1)
MAIL = ("send_email", {"to": "zoe@exemple.test", "subject": "Demain", "body": "Bonjour Zoé,\n\nJe passe demain.\n\nAda"})
TACHE = ("create_task", {"title": "Commander le carrelage"})
CAS = {
    "mail": ("Écris à Zoé que je passe demain", MAIL, "l’envoi de ton mail"),
    "facture": ("Fais la facture de Zoé Vidal, plinthes 100 € HT, TVA 10 %",
                ("create_invoice", {"document_type": "facture", "contact_id": "zoe", "lines": [
                    {"description": "Plinthes", "quantity": 1, "unit_price_ht": 100, "tva_rate": 10}]}), "Devis et factures"),
    "rendez-vous": ("Mets un rendez-vous avec Zoé demain à 14 h",
                    ("create_calendar_event", {"summary": "Zoé Vidal", "start": f"{DEMAIN}T14:00:00", "end": f"{DEMAIN}T15:00:00"}), "Agenda"),
    "tâche": ("Ajoute une tâche pour commander le carrelage", TACHE, "Tâches"),
}
PLEIN = OperationalError("INSERT", {}, Exception("database or disk is full"))


class Coupure(BaseException):
    """Le courant tombe : rien ne la rattrape, comme un moteur tué."""


async def proposer(client, monkeypatch, cas):
    async with get_session_context() as session:
        session.add(Contact(id="zoe", first_name="Zoé", last_name="Vidal", email="zoe@exemple.test", address="2 rue des Essais, 04100 Manosque"))
    demande, appel, dit = CAS[cas]
    _, cartes, _ = await _jouer(client, monkeypatch, demande, [outils(appel), flux_texte("Vérifie la carte."), flux_texte("Vérifie la carte.")])
    carte = cartes[appel[0]]
    return carte["conversation_id"], carte["confirmation"]["confirmation_id"], dit


async def accepter(fil, carte):
    async with get_session_context() as session:
        return await chat.confirm_tool(chat.ConfirmToolRequest(confirmation_id=carte, approved=True, conversation_id=fil), session)


async def relancer_le_moteur():
    for registre in (tool_confirmations._pending, tool_confirmations._tour_du_fil, tool_confirmations._tour_des_cartes,
                     tool_confirmations._retirees, action_journal._en_cours):
        registre.clear()
    return await cartes_au_retour.raconter_les_interrompues()


async def lire(client, fil):
    return [m["content"] for m in (await client.get(f"/api/chat/conversations/{fil}/messages")).json() if m["role"] == "assistant"]


def tomber(monkeypatch, quand, erreur):
    """Coupe avant ou après l'effet, ou au moment d'écrire le reçu."""
    def autour(vrai):
        async def appel(*a, **k):
            if quand != "avant":
                await vrai(*a, **k)
            raise erreur
        return appel
    if quand == "au reçu":
        async def recu(*_a, **_k):
            raise erreur
        monkeypatch.setattr(chat, "_ecrire_reponse", recu)
        return
    for outil in ("execute_workspace_tool", "execute_memory_tool"):
        monkeypatch.setattr(chat, outil, autour(getattr(chat, outil)))


@pytest.mark.parametrize("quand", ["avant", "après"])
@pytest.mark.parametrize("cas", CAS)
async def test_l_arret_pendant_l_action_se_dit_une_fois(client, poste_a_paris, monkeypatch, boite, cas, quand):  # noqa: F811
    fil, carte, dit = await proposer(client, monkeypatch, cas)
    with monkeypatch.context() as m:
        tomber(m, quand, Coupure())
        with pytest.raises(Coupure):
            await accepter(fil, carte)
    assert await relancer_le_moteur() == 1
    assert await relancer_le_moteur() == 0
    premier, recit = await lire(client, fil)
    assert premier == "Vérifie la carte."
    assert "s’est arrêtée pendant" in recit and "Je ne sais pas" in recit and dit in recit
    # Le modèle ne lit pas « l'action a été exécutée ».
    async with get_session_context() as session:
        message = (await session.execute(select(Message).where(Message.content == recit))).scalar_one()
        assert "ne dis pas qu'elle est faite" in chat._contenu_rejoue(message)
        assert json.loads(message.extra_data)["provenance_documents"] == "sans_document"


async def test_l_arret_juste_apres_le_resultat_dit_que_c_est_fait(client, monkeypatch, boite):  # noqa: F811
    fil, carte, _ = await proposer(client, monkeypatch, "mail")
    with monkeypatch.context() as m:
        tomber(m, "au reçu", Coupure())
        with pytest.raises(Coupure):
            await accepter(fil, carte)
    await relancer_le_moteur()
    assert "c’est fait, ne me le redemande pas" in (await lire(client, fil))[-1]
    boite.send_message.assert_awaited_once()


async def test_l_arret_avant_que_l_accord_soit_note(client, monkeypatch, boite):  # noqa: F811
    """« Si tu n'avais pas encore confirmé, refais ta demande » : elle avait confirmé, et rien n'était fait."""
    fil, carte, _ = await proposer(client, monkeypatch, "mail")
    with monkeypatch.context() as m:
        async def coupe(*_a, **_k):
            raise Coupure
        m.setattr(action_journal, "commencer", coupe)
        with pytest.raises(Coupure):
            await accepter(fil, carte)
    assert await relancer_le_moteur() == 0
    assert "rien n’a été fait" in (await lire(client, fil))[-1]
    boite.send_message.assert_not_awaited()


async def test_une_action_qui_aboutit_ne_se_raconte_pas(client, monkeypatch, boite):  # noqa: F811
    fil, carte, _ = await proposer(client, monkeypatch, "mail")
    assert "E-mail envoyé" in (await accepter(fil, carte))["result"]
    async with get_session_context() as session:
        trace = (await session.execute(select(Activity).where(Activity.execution_id == carte))).scalar_one()
        assert json.loads(trace.extra_data) == {"outcome": "envoyee", "receipt": "recu-fictif"}
    assert await relancer_le_moteur() == 0
    assert len(await lire(client, fil)) == 2


async def test_disque_plein_avant_l_action_la_carte_attend_encore(client, monkeypatch, boite):  # noqa: F811
    fil, carte, _ = await proposer(client, monkeypatch, "mail")
    clic = {"confirmation_id": carte, "approved": True, "conversation_id": fil}
    with monkeypatch.context() as m:
        async def plein(*_a, **_k):
            raise PLEIN
        m.setattr(action_journal, "_prendre_la_main", plein)
        refus = await client.post("/api/chat/confirm-tool", json=clic)
    assert refus.status_code == 503
    assert "Rien n’a été fait" in refus.json()["message"] and "disque est plein" in refus.json()["message"]
    attend = (await client.get(f"/api/chat/conversations/{fil}/confirmations")).json()["confirmations"]
    assert [c["confirmation_id"] for c in attend] == [carte]
    assert "E-mail envoyé" in (await client.post("/api/chat/confirm-tool", json=clic)).json()["result"]
    boite.send_message.assert_awaited_once()


async def test_disque_plein_apres_l_envoi_le_vrai_resultat_se_lit(client, monkeypatch, boite):  # noqa: F811
    """« Une erreur inattendue s'est produite, réessaie » : le mail était parti."""
    fil, carte, _ = await proposer(client, monkeypatch, "mail")
    with monkeypatch.context() as m:
        tomber(m, "au reçu", PLEIN)
        vrai = action_journal.get_session_context
        m.setattr(action_journal, "get_session_context",
                  lambda: vrai() if boite.send_message.await_count == 0 else (_ for _ in ()).throw(PLEIN))
        rep = await client.post("/api/chat/confirm-tool", json={"confirmation_id": carte, "approved": True, "conversation_id": fil})
    assert rep.status_code == 200 and rep.json()["result"].startswith("E-mail envoyé à zoe@exemple.test")
    await relancer_le_moteur()
    assert "Je ne sais pas" in (await lire(client, fil))[-1]


async def test_une_panne_pendant_l_action_dit_ou_regarder(client, monkeypatch):
    fil, carte, _ = await proposer(client, monkeypatch, "tâche")
    with monkeypatch.context() as m:
        tomber(m, "avant", PLEIN)
        rep = (await client.post("/api/chat/confirm-tool", json={"confirmation_id": carte, "approved": True, "conversation_id": fil})).json()
    assert "Ton disque est plein" in rep["result"] and "Regarde dans Tâches" in rep["result"]
    assert (await lire(client, fil))[-1] == rep["result"]
    async with get_session_context() as session:
        assert not (await session.execute(select(Task))).scalars().all()


async def test_le_second_clic_dit_ce_qui_est_vrai(client, monkeypatch, boite):  # noqa: F811
    """Deux fenêtres, ou un moteur relancé : « introuvable ou déjà traitée » ne disait pas lequel."""
    fil, carte, _ = await proposer(client, monkeypatch, "mail")
    clic = {"confirmation_id": carte, "approved": True, "conversation_id": fil}
    await client.post("/api/chat/confirm-tool", json=clic)
    encore = await client.post("/api/chat/confirm-tool", json=clic)
    assert encore.status_code == 404 and encore.json()["message"] == cartes_au_retour.DEJA_ACCEPTEE
    boite.send_message.assert_awaited_once()

    autre = await client.post("/api/chat/confirm-tool", json={**clic, "confirmation_id": "perdue-au-redemarrage"})
    assert autre.status_code == 404 and "rien n’a été fait" in autre.json()["message"]
