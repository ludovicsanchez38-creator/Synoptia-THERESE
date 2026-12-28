"""0.94, relecture du 28/12. Reprendre une conversation trois semaines après.

« Je vois Zoé demain à 14 h », écrit le 7, était rejoué le 28 sans date : le rendez-vous passait pour le 29. Et deux fiches
mémoire qui se contredisent partaient sans dire laquelle est la plus récente. Données inventées."""

from datetime import UTC, datetime, timedelta

import pytest
from app.models.database import get_session_context
from app.models.entities import Conversation, Message
from app.services import memory_cards as service
from app.services.civil_time import jour_en_clair
from app.services.memory_card_context import bloc_fiches
from app.services.provenance_documents import memoriser_provenance
from app.services.reprise_du_fil import dates_du_fil

from tests.test_092_relance_annoncee_sans_outil import _jouer, flux_texte


async def _fil(*messages):
    async with get_session_context() as session:
        fil = Conversation(title="Cuisine de Zoé")
        session.add(fil)
        await session.flush()
        for ecart, role, contenu in messages:
            message = Message(conversation_id=fil.id, role=role, content=contenu, created_at=datetime.now(UTC) - timedelta(days=ecart))
            memoriser_provenance(message, contenu.startswith("D'après"))
            session.add(message)
        await session.commit()
        return fil.id


async def test_le_modele_sait_de_quel_jour_datent_les_messages(client, monkeypatch):
    fil = await _fil((21, "user", "Je vois Zoé [cuisine] demain à 14 h"), (21, "assistant", "C'est noté."), (16, "user", "Elle préfère le chêne clair"), (0, "user", "Bonjour"))
    envoyer = client.post

    async def dans_le_fil(chemin, **options):
        if chemin == "/api/chat/send":
            options["json"]["conversation_id"] = fil
        return await envoyer(chemin, **options)

    monkeypatch.setattr(client, "post", dans_le_fil)
    appels, _, _ = await _jouer(client, monkeypatch, "Mon rendez-vous avec Zoé, c'est quand ?", [flux_texte("C'était le lendemain.")])
    consigne = next(m["content"] for m in appels[0]["messages"] if m["role"] == "system")
    trois_semaines = (datetime.now() - timedelta(days=21)).date()
    assert f"- {jour_en_clair(trois_semaines)} {trois_semaines.year}, à partir de « Je vois Zoé (cuisine) demain à 14 h »" in consigne
    assert "Elle préfère le chêne clair" in consigne and "à la date du message, jamais à celle d'aujourd'hui" in consigne
    assert "« Bonjour »" not in consigne
    dits = [m["content"] for m in appels[0]["messages"] if m["role"] == "user"]
    assert dits[0] == "Je vois Zoé [cuisine] demain à 14 h", "les mots de la personne restent les siens"


@pytest.mark.parametrize("messages", [[], [(0, "user", "Bonjour")]], ids=["fil neuf", "fil du jour"])
async def test_un_fil_du_jour_ne_dit_rien(client, messages):
    fil = await _fil(*messages)
    async with get_session_context() as session:
        assert await dates_du_fil(session, fil) == ""


async def test_un_message_ne_d_un_document_ne_se_cite_pas(client):
    fil = await _fil((3, "user", "D'après le contrat de M. Roche, la clause 4"))
    async with get_session_context() as session:
        dites = await dates_du_fil(session, fil)
    assert "contrat" not in dites and "Date des messages" in dites


async def test_deux_fiches_contradictoires_disent_leur_date(client):
    from app.models.entities import MemoryCard

    ancienne = await service.ecrire({"kind": "preference", "subject": "tarif", "title": "Tarif", "content": "Mon tarif est de 45 € de l'heure"})
    await service.ecrire({"kind": "preference", "subject": "tarif horaire", "title": "Tarif horaire", "content": "Mon tarif horaire passe à 50 €"})
    async with get_session_context() as session:
        (await session.get(MemoryCard, ancienne["id"])).updated_at = datetime.now(UTC) - timedelta(days=30)
        await session.commit()
    lues = await service.lire_pour_chat("Fais un devis de 3 heures au tarif habituel", "global", None)
    dates = {f["content"]: f["notee_le"] for f in lues}
    assert dates["Mon tarif est de 45 € de l'heure"] < dates["Mon tarif horaire passe à 50 €"]
    assert "la plus récente (notee_le) vaut" in bloc_fiches(lues) and '"notee_le"' in bloc_fiches(lues)
