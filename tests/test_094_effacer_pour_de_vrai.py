"""0.94, relecture du 28/12. Ce qu'on efface ne revient pas.

« Mme Le Goff préfère le matin, 06… », notée sans lien, survivait à l'effacement de Mme Le Goff et repartait au modèle ;
« Supprimer définitivement cette conversation » gardait le texte de ses pièces jointes dans l'index. Données inventées."""

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import pytest
from app.models.database import get_session_context
from app.models.entities import Contact, Conversation, FileMetadata, MemoryCard
from app.services import memory_cards as service
from sqlmodel import select

NUMERO, MAIL = "06 12 34 56 78", "zoe@exemple.test"
#: (sujet, titre, contenu, part avec Zoé Le Goff ?)
NOTES = {
    "au nom de la cliente": ("mme le goff", "Mme Le Goff", "Mme Le Goff préfère le matin", True),
    "son numéro, sous un autre sujet": ("rappels", "À rappeler", "Rappeler le 06.12.34.56.78 après 18 h", True),
    "son adresse mail": ("factures", "Où envoyer", "Les factures partent à Zoe@exemple.test", True),
    "son nom dans le texte": ("tarif", "Tarif particulier", "Le tarif de Zoé Le Goff est de 40 €", True),
    "mon tarif": ("tarif horaire", "Tarif", "Mon tarif est de 45 €", False),
    "une couleur": ("plinthes", "Blanc cassé", "Blanc cassé pour les plinthes", False),
    "un autre client": ("paul martin", "Paul Martin", "Paul Martin paie en trois fois", False),
    "deux clients à la fois": ("portail", "Portail commun", "Zoé Le Goff et Paul Martin partagent un portail", False),
}


@pytest.fixture
async def carnet(client):
    lignes = {"zoe": Contact(first_name="Zoé", last_name="Le Goff", phone=NUMERO, email=MAIL), "paul": Contact(first_name="Paul", last_name="Martin", phone="06 00 00 00 01"),
              "blanc": Contact(first_name="Marc", last_name="Blanc")}
    async with get_session_context() as session:
        session.add_all(lignes.values())
        await session.commit()
        for ligne in lignes.values():
            await session.refresh(ligne)
    for sujet, titre, contenu, _ in NOTES.values():
        await service.ecrire({"kind": "fait", "subject": sujet, "title": titre, "content": contenu})
    return lignes


async def _restent():
    async with get_session_context() as session:
        return {c.title for c in (await session.execute(select(MemoryCard))).scalars().all()}


@pytest.mark.parametrize("geste", ["supprimer", "anonymiser"])
async def test_effacer_une_cliente_efface_ce_qui_la_nomme(client, carnet, geste):
    cle = carnet["zoe"].id
    reponse = (await client.delete(f"/api/memory/contacts/{cle}") if geste == "supprimer"
               else await client.post(f"/api/rgpd/anonymize/{cle}", json={"reason": "demande de la personne"}))
    assert reponse.status_code == 200, reponse.text
    assert await _restent() == {titre for _, titre, _, part in NOTES.values() if not part}


async def test_effacer_m_blanc_garde_le_blanc_casse(client, carnet):
    assert (await client.delete(f"/api/memory/contacts/{carnet['blanc'].id}")).status_code == 200
    assert "Blanc cassé" in await _restent()


async def test_l_export_rgpd_contient_les_fiches_qui_la_nomment(client, carnet):
    donnees = (await client.get(f"/api/rgpd/export/{carnet['zoe'].id}")).json()
    assert {f["title"] for f in donnees["memory_cards"]} == {titre for _, titre, _, part in NOTES.values() if part}


async def test_le_numero_du_couple_ne_suffit_pas(client, carnet):
    async with get_session_context() as session:
        session.add(Contact(first_name="Yann", last_name="Le Goff", phone=NUMERO))
        await session.commit()
    assert (await client.delete(f"/api/memory/contacts/{carnet['zoe'].id}")).status_code == 200
    assert "À rappeler" in await _restent()


async def test_supprimer_un_fil_retire_ses_pieces_de_l_index(client, monkeypatch):
    from app.services import indexation

    index = AsyncMock()
    monkeypatch.setattr(indexation, "get_qdrant_service", lambda: index)
    async with get_session_context() as session:
        fils = {nom: Conversation(title=nom) for nom in ("supprimé", "gardé")}
        session.add_all(fils.values())
        await session.flush()
        cles = {nom: fil.id for nom, fil in fils.items()}
        hier, vieux = datetime.now(UTC), datetime.now(UTC) - timedelta(days=30)
        for nom, portee, a_qui, provisoire, quand in (
                ("a.pdf", "conversation", cles["supprimé"], False, hier), ("b.pdf", "conversation", cles["gardé"], False, vieux), ("c.pdf", "global", None, False, vieux),
                ("d.pdf", "conversation", "fil-disparu", False, vieux), ("e.pdf", "conversation", "brouillon-du-composeur", True, vieux), ("f.pdf", "conversation", "fil-tout-neuf", False, hier)):
            session.add(FileMetadata(id=nom, name=nom, path=f"/essai/{nom}", extension=".pdf", size=10, chunk_count=1, scope=portee, scope_id=a_qui, scope_provisoire=provisoire, indexed_at=quand))
        await session.commit()
    assert (await client.delete(f"/api/chat/conversations/{cles['supprimé']}")).status_code == 200
    async with get_session_context() as session:
        assert set((await session.execute(select(FileMetadata.id))).scalars()) == {"b.pdf", "c.pdf", "e.pdf", "f.pdf"}
    assert {appel.args[0] for appel in index.async_delete_by_entity.await_args_list} == {"a.pdf", "d.pdf"}
